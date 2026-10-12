"""Local live-feed capture, completed-bar reconciliation and calendar preparation."""
import argparse
import json
from pathlib import Path
import sys
import time

import pandas as pd

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))
from nifty_strategy.canonical import UNIVERSE
from nifty_strategy.etf_rotation import UNIVERSE as ETFS
from nifty_strategy.live_bar_store import LiveBarStore
from nifty_strategy.live_market_data import atomic_json,LIVE_CACHE_RESERVE_BYTES
from nifty_strategy.live_market_data import LiveMarketCache
from nifty_strategy.live_data_pipeline import VerifiedBarPublisher
from nifty_strategy.live_signals import SessionCalendar
from nifty_strategy.rupeezy_marketdata import collect_live,ensure_space
from nifty_strategy.rupeezy_readonly import RupeezyReadOnly,BrokerCheckError,load_settings
from nifty_strategy.runtime_supervisor import RuntimeLease
from scripts.rupeezy_live import private_object
from scripts.rupeezy_market_cache import history_frame


def failure_status(exc):
    # Only locally defined error codes are public; broker text may contain secrets.
    known = {'disk_reserve_reached', 'external_drive_not_mounted',
        'auth_code_invalid_or_expired', 'session_file_not_private',
        'session_file_invalid', 'network_or_response_error',
        'conservative_daily_request_budget_reached', 'session_rate_state_invalid',
        'live_subscription_count_outside_limits', 'untrusted_feed_endpoint_override'}
    reason = str(exc) if isinstance(exc, BrokerCheckError) and str(exc) in known else type(exc).__name__
    local_errors = {
        'Provider history contains invalid or absent bars; no silent repairs': 'provider_history_invalid_or_empty',
        'Provider revised already verified history; explicit repair review required': 'verified_history_revision_detected',
        'Historical candle outside verified calendar': 'history_outside_calendar',
        'Empty data': 'empty_history',
    }
    if isinstance(exc, ValueError):
        reason = local_errors.get(str(exc), reason)
    return dict(status='live_data_stopped', reason=reason, broker_mutations_sent=0)


def prepare_calendar(source):
    days=pd.bdate_range(source['valid_from'],source['valid_through']).difference(pd.to_datetime(source['holidays']))
    days=days.union(pd.to_datetime(source['additional_full_sessions'])).sort_values()
    return dict(verified=True,source=source['source'],source_urls=source['source_urls'],
        sessions=[str(d.date()) for d in days],valid_from=source['valid_from'],
        valid_through=source['valid_through'],excluded_special_sessions=source['excluded_special_sessions'],
        verification_scope='cited_NSE_ordinary_session_circulars_not_future_amendments')


def session_coverage(frame, day, available_at, calendar):
    day = pd.Timestamp(day).normalize()
    if day.tzinfo is None:
        day = day.tz_localize('Asia/Kolkata')
    else:
        day = day.tz_convert('Asia/Kolkata').normalize()
    opening = day + pd.Timedelta(hours=9, minutes=15)
    if not calendar.is_open(opening):
        raise ValueError('Ordinary trading session required')
    end = min(day + pd.Timedelta(hours=15, minutes=30), pd.Timestamp(available_at).tz_convert('Asia/Kolkata').floor('min'))
    expected = pd.date_range(opening, end, freq='min', inclusive='left') if end > opening else pd.DatetimeIndex([], tz='Asia/Kolkata')
    missing = expected.difference(frame.index)
    return dict(expected_minutes=len(expected), observed_minutes=len(expected.intersection(frame.index)),
        missing_minutes=len(missing), missing_timestamps=[t.isoformat() for t in missing],
        complete=bool(len(expected)) and len(missing)==0)


def select_instruments(master,stocks,etfs):
    expected={r.symbol:r.isin for r in stocks.itertuples()}
    expected.update({s:expected.get(s) for s in etfs})
    chosen=[];missing=[]
    for symbol,isin in sorted(expected.items()):
        rows=master.loc[master.exchange.eq('NSE_EQ')&master.series.eq('EQ')&master.symbol.eq(symbol)]
        if 'instrument_name' in rows:
            rows=rows.loc[rows.instrument_name.eq('EQUITIES')]
        if isin:rows=rows.loc[rows.isin_code.eq(isin)]
        if len(rows)!=1:
            missing.append(dict(symbol=symbol,reason='missing_or_ambiguous_current_EQ_mapping'))
        else:chosen.append(rows.iloc[0])
    return pd.DataFrame(chosen),missing


def bounded_history(client,ticker,begin,end):
    frames=[]
    # Bounded windows avoid silently accepting a provider's per-response cap.
    for start in range(begin,end,120*60):
        stop=min(start+120*60,end)
        body=client.request('GET','/data/history',params=dict(ticker=ticker,resolution='1',**{'from':start,'to':stop}))
        if body.get('s')=='no_data':
            continue
        frame=history_frame(body,start,stop,'stocks')
        stamps=frame.index.as_unit('ns').asi8//1_000_000_000
        frames.append(frame.loc[(stamps>=start)&(stamps<stop)])
    if not frames:
        return pd.DataFrame(columns=['open','high','low','close','volume'],
            index=pd.DatetimeIndex([],tz='Asia/Kolkata',name='timestamp'))
    return pd.concat(frames).sort_index()


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('command',choices=['calendar','record','repair','promote','status'])
    p.add_argument('--duration',type=int,default=300)
    p.add_argument('--symbols',nargs='+')
    p.add_argument('--date',default=pd.Timestamp.now(tz='Asia/Kolkata').strftime('%Y-%m-%d'))
    p.add_argument('--master',type=Path,default=ROOT/'data/external'/f'rupeezy-{pd.Timestamp.now(tz="Asia/Kolkata"):%Y-%m-%d}'/'master.csv')
    p.add_argument('--review',type=Path,default=ROOT/'runtime/rupeezy/live/review.local.json')
    args=p.parse_args()
    if not 1<=args.duration<=21600:p.error('Duration must be between 1 and 21600 seconds')
    root=ROOT/'runtime/rupeezy/live-data'
    client=store=None
    try:
        review=private_object(args.review)
        if args.command=='calendar':
            source=json.loads((ROOT/'config/nse-ordinary-sessions-2025-2026.json').read_text())
            result=prepare_calendar(source)
            atomic_json(review['calendar_file'],result)
            print(json.dumps(dict(status='calendar_prepared',sessions=len(result['sessions']),
                source=result['source'],valid_through=result['valid_through'],broker_mutations_sent=0)))
            return 0
        data=private_object(review['calendar_file'])
        if data.get('verified') is not True:raise ValueError('Verified ordinary-session calendar required')
        calendar=SessionCalendar(data['sessions'],source=data['source'])
        config=json.loads((ROOT/'config/rupeezy-production.json').read_text())
        stocks=pd.read_csv(UNIVERSE,dtype=str)
        etfs=[s for s in ETFS if s not in config['etf_excluded_symbols']]
        universe=sorted(set(stocks.symbol)|set(etfs))
        store=LiveBarStore(root/'bars.sqlite3',universe,calendar)
        if args.command=='status':
            print(json.dumps(store.status()))
            return 0
        if args.command=='promote':
            cache=LiveMarketCache(ROOT/'runtime/rupeezy/market-cache',calendar,stocks.symbol.tolist(),etfs,
                calendar_verified=True)
            day=pd.Timestamp(args.date).tz_localize('Asia/Kolkata')
            with RuntimeLease(root,'live-shadow'):
                result=VerifiedBarPublisher(store,cache).promote(args.symbols or universe,start=day,
                    end=day+pd.Timedelta(days=1),now=pd.Timestamp.now(tz='Asia/Kolkata'))
                atomic_json(root/'publication.local.json',result)
            print(json.dumps(result,indent=2))
            return 0 if result['status']=='passed' else 2
        instruments,missing=select_instruments(pd.read_csv(args.master,dtype=str),stocks,etfs)
        atomic_json(root/'mapping.local.json',dict(expected_symbols=len(universe),mapped_symbols=len(instruments),
            missing=missing,as_of=pd.Timestamp.now(tz='Asia/Kolkata').isoformat(),execution_verified=False))
        if args.symbols:
            if set(args.symbols)-set(instruments.symbol):raise ValueError('Requested capture symbol not uniquely mapped')
            instruments=instruments.loc[instruments.symbol.isin(args.symbols)]
        ensure_space(root,LIVE_CACHE_RESERVE_BYTES)
        app,secret,_=load_settings(ROOT/'runtime/rupeezy/login.local.json')
        client=RupeezyReadOnly(secret)
        client.restore_session(ROOT/'runtime/rupeezy/session.local.json',app)
        with RuntimeLease(root,'live-shadow'):
            if args.command=='repair':
                day=pd.Timestamp(args.date).tz_localize('Asia/Kolkata')
                begin=int((day+pd.Timedelta(hours=9,minutes=15)).timestamp())
                end=int(min(day+pd.Timedelta(hours=15,minutes=30),pd.Timestamp.now(tz='Asia/Kolkata').floor('min')).timestamp())
                if begin>=end:raise ValueError('Completed session minutes required')
                counts={}
                coverage={}
                for row in instruments.itertuples():
                    ensure_space(root,LIVE_CACHE_RESERVE_BYTES)
                    frame=bounded_history(client,row.ticker,begin,end)
                    now=pd.Timestamp.now(tz='Asia/Kolkata')
                    frame=frame.loc[frame.index+pd.Timedelta(minutes=1)<=now]
                    counts[row.symbol]=store.reconcile(row.symbol,frame,available_at=now)
                    observed=store.frame(row.symbol,start=day,end=day+pd.Timedelta(days=1))
                    coverage[row.symbol]=session_coverage(observed,day,now,calendar)
                result=dict(status='history_reconciled' if all(r['complete'] for r in coverage.values())
                    else 'history_reconciled_with_gaps',symbols=counts,coverage=coverage)
            else:
                out=root/'captures'/pd.Timestamp.now(tz='Asia/Kolkata').strftime('%Y%m%d-%H%M%S-%f')
                out.mkdir(parents=True,mode=0o700)
                names=dict(zip(instruments.ticker,instruments.symbol))
                last_write=0
                rejected=0
                def consume(row):
                    nonlocal rejected
                    try:store.tick(names[row['ticker']],row)
                    except ValueError:
                        rejected+=1
                        store.disconnected()
                def heartbeat():
                    nonlocal last_write
                    if time.monotonic()-last_write<1:return
                    ensure_space(root,LIVE_CACHE_RESERVE_BYTES)
                    now=pd.Timestamp.now(tz='Asia/Kolkata')
                    store.flush(now=now)
                    atomic_json(root/'status.local.json',dict(as_of=now.isoformat(),**store.status(),
                        mapped_symbols=len(instruments),missing_symbols=missing,rejected_ticks=rejected,
                        broker_mutations_sent=0,provisional_bars_are_not_execution_inputs=True))
                    last_write=time.monotonic()
                result=collect_live(client,instruments,out,args.duration,args.master,consumer=consume,
                    heartbeat=heartbeat,reserve_bytes=LIVE_CACHE_RESERVE_BYTES)
                store.disconnected()
                store.flush(now=pd.Timestamp.now(tz='Asia/Kolkata'))
                result=dict(status=result['status'],capture=result,bar_store=store.status(),missing_symbols=missing)
            result.update(as_of=pd.Timestamp.now(tz='Asia/Kolkata').isoformat(),broker_mutations_sent=0)
            atomic_json(root/'status.local.json',result)
            print(json.dumps(result,indent=2))
        return 2 if result['status']=='history_reconciled_with_gaps' else 0
    except (BrokerCheckError,ValueError,OSError,KeyError,TypeError) as exc:
        result = failure_status(exc)
        result['as_of'] = pd.Timestamp.now(tz='Asia/Kolkata').isoformat()
        try:
            atomic_json(root/'status.local.json', result)
        except OSError:
            pass
        print(json.dumps(result))
        return 2
    finally:
        if store:store.close()
        if client:client.close()


if __name__=='__main__':raise SystemExit(main())
