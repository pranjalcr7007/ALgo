"""Run integrated paper fixtures, event replay or bounded read-only live-shadow observation."""
import argparse
from dataclasses import replace
import json
import math
from pathlib import Path
import sys

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))

from nifty_strategy.canonical import STOCK_MINUTES, dataset_id
from nifty_strategy.data import read_symbol
from nifty_strategy.execution import ExecutionLedger, Fill
from nifty_strategy.live_signals import LiveSignalEngine, SessionCalendar
from nifty_strategy.paper_broker import QuotedPaperBroker
from nifty_strategy.runtime_safety import PaperSessionRiskGuard
from nifty_strategy.runtime_supervisor import RuntimeLease
from nifty_strategy.rupeezy_events import ReadOnlyMarginEstimator, audit_broker, quote_from_tick
from nifty_strategy.rupeezy_marketdata import cash_instruments, collect_live, ensure_space, parse_history
from nifty_strategy.rupeezy_readonly import BrokerCheckError, RupeezyReadOnly, load_settings
from nifty_strategy.strategy import signals
from nifty_strategy.trading_runtime import BookQuote, TradingRuntime
from scripts.rupeezy_preflight import private_json


def make_runtime(config,calendar,out,instruments,margin,quarters=None,ledger_path=None):
    ledger = ExecutionLedger(ledger_path or out/'paper.sqlite3',config)
    ledger.reconcile_paper()
    engine = LiveSignalEngine(config,ROOT/config['signal_config'],calendar,quarters)
    return TradingRuntime(ledger,engine,instruments,margin)


def save_result(out,result):
    private_json(out/'result.json',result)
    print(json.dumps(result,indent=2,allow_nan=False))


def demo(config,out,*,quoted=False):
    days=pd.bdate_range('2025-09-01',periods=32)
    index=pd.DatetimeIndex([t for d in days[:30] for t in pd.date_range(f'{d.date()} 09:15',periods=375,freq='min',tz='Asia/Kolkata')])
    rng=np.random.default_rng(31)
    n=len(index)
    close=100*np.exp(np.cumsum(.000012+.00038*np.sin(np.arange(n)/210)+rng.normal(0,.0007,n)))
    opening=np.r_[close[0],close[:-1]]
    frame=pd.DataFrame(dict(open=opening,high=np.maximum(opening,close)+.05,
        low=np.minimum(opening,close)-.05,close=close,volume=500000.),index=index.rename('timestamp'))
    spec=dict(verified=True,exchange='NSE_EQ',series='EQ',instrument_name='EQUITIES',isin='SYNTHETIC_NOT_A_SECURITY',
        tick_inr=.05,lot_size=1,fee_reserve_inr=250 if quoted else 50)
    margin=lambda symbol,product,q,price,now:dict(verified=True,as_of=now,required_margin=q*price*(1 if product=='DELIVERY' else .25))
    rt=make_runtime(config,SessionCalendar(days,source='synthetic integration fixture, NOT exchange calendar'),out,{'SYNTH_A':spec},margin)
    try:
        raw=signals(frame,replace(rt.engine.config,fundamental_screen='none'))
        found=None
        for when in raw.loc[raw.buy].index:
            if rt.engine.swing('SYNTH_A',frame,when):
                found=when
                break
        if found is None:
            raise ValueError('Synthetic fixture produced no complete strategy signal')
        rt.on_minutes('SYNTH_A',frame,found)
        price=math.ceil(float(raw.loc[found,'close'])/.05)*.05
        q=BookQuote('SYNTH_A',price-.05,price,100000,100000,10000000,
            found.isoformat(),found.isoformat(),price*.5,price*1.5)
        if quoted:
            broker=QuotedPaperBroker(rt)
            first=broker.on_quote(q)
            if len(first['intents'])!=1 or first['fills']:
                raise ValueError('Quoted fixture did not wait for a later market quote')
            second=found+pd.Timedelta(seconds=1)
            filled=broker.on_quote(replace(q,updated_at=second.isoformat(),observed_at=second.isoformat()))
            if len(filled['fills'])!=1:
                raise ValueError('Quoted fixture did not fill the entry')
            later=found+pd.Timedelta(minutes=1)
            bid=math.ceil(price*1.061/.05)*.05
            target=replace(q,bid=bid,ask=bid+.05,updated_at=later.isoformat(),observed_at=later.isoformat())
            result=broker.on_quote(target)
            if not result['intents'] or result['fills']:
                raise ValueError('Exit must also wait for a later quote')
            final=later+pd.Timedelta(seconds=1)
            result=broker.on_quote(replace(target,updated_at=final.isoformat(),observed_at=final.isoformat()))
            if not result['fills']:
                raise ValueError('Quoted fixture did not fill the exit')
            rt.ledger.reconcile_paper()
            snapshot=rt.ledger.snapshot()
            private_json(out/'snapshot.json',snapshot)
            save_result(out,dict(status='quoted_paper_demo_passed',synthetic_fixture=True,
                historical_or_live_performance_claim=False,simulated_quote_fills=2,
                used_existing_strategy_signal=True,broker_orders_sent=0,accounting_error=snapshot['reconciliation_error'],
                debt_repaid=snapshot['debt']==0,
                fee_model='dated_RupeezyCosts_without_provisional_refunds_not_contract_note',output=str(out)))
            return
        orders=rt.on_quote(q)
        if len(orders)!=1:
            raise ValueError('Integration fixture did not reserve an entry')
        order=orders[0]
        first=order['quantity']//2
        rt.ledger.apply_fill(Fill('paper-fill-1',order['intent_id'],first,price,10,found.isoformat()))
        rt.ledger.acknowledge_protection(order['intent_id'],1,'paper:partial-oco')
        second=found+pd.Timedelta(seconds=1)
        rt.ledger.apply_fill(Fill('paper-fill-2',order['intent_id'],order['quantity']-first,price,10,second.isoformat()))
        rt.ledger.confirm_protection_cancelled(order['intent_id'],'paper:partial-oco')
        rt.ledger.acknowledge_protection(order['intent_id'],2,'paper:full-oco')
        later=found+pd.Timedelta(minutes=1)
        bid=math.ceil(price*1.061/.05)*.05
        target=replace(q,bid=bid,ask=bid+.05,updated_at=later.isoformat(),observed_at=later.isoformat())
        assert rt.on_quote(target)==[]
        rt.ledger.confirm_protection_cancelled(order['intent_id'],'paper:full-oco')
        exits=rt.on_quote(target)
        rt.ledger.apply_fill(Fill('paper-exit',exits[0]['intent_id'],order['quantity'],bid,10,later.isoformat()))
        rt.ledger.charge('paper-interest',10,'interest')
        rt.ledger.charge('paper-interest-gst',1.8,'financing_gst')
        rt.ledger.reconcile_paper()
        snapshot=rt.ledger.snapshot()
        private_json(out/'snapshot.json',snapshot)
        save_result(out,dict(status='integrated_paper_demo_passed',synthetic_fixture=True,
            historical_performance_claim=False,signal_calculation='existing technical + missing-fundamental veto skip + 2 ATR',
            explicit_paper_fills=3,partial_fill_protection_checked=True,
            protection_cancel_before_exit_checked=True,debt_repaid=snapshot['debt']==0,
            accounting_error=snapshot['reconciliation_error'],broker_orders_sent=0,output=str(out)))
    finally:
        rt.ledger.close()


def replay(config,args,out):
    calendar_data=json.loads(args.calendar.read_text())
    calendar=SessionCalendar(calendar_data['sessions'],source=calendar_data['source'])
    specs=json.loads(args.instrument_review.read_text())
    # Replay margins are explicitly supplied fixtures, never broker confirmations.
    margin=lambda s,p,q,price,now:dict(verified=True,as_of=now,
        required_margin=q*price*(1 if p=='DELIVERY' else specs[s]['paper_margin_fraction']))
    rt=make_runtime(config,calendar,out,specs,margin)
    processed=0
    try:
        with args.events.open() as stream:
            for line in stream:
                if processed>=args.max_events:
                    raise ValueError('Replay event budget reached')
                event=json.loads(line)
                kind=event.pop('type')
                if kind=='minutes':
                    frame=pd.read_parquet(event['path'])
                    rt.on_minutes(event['symbol'],frame,event['asof'])
                elif kind=='daily':
                    rt.on_daily({s:pd.read_csv(p) for s,p in event['frames'].items()},event['asof'],event['availability'])
                elif kind=='quote':
                    rt.on_quote(BookQuote(**event))
                elif kind=='fill':
                    rt.ledger.apply_fill(Fill(**event))
                elif kind=='order_state':
                    rt.ledger.set_order_state(**event)
                elif kind=='protect_ack':
                    rt.ledger.acknowledge_protection(**event)
                elif kind=='protect_cancel':
                    rt.ledger.confirm_protection_cancelled(**event)
                elif kind=='charge':
                    rt.ledger.charge(**event)
                elif kind=='halt_entries':
                    rt.ledger.halt_entries(event['reason'])
                else:
                    raise ValueError('Unsupported replay event')
                processed+=1
        private_json(out/'snapshot.json',rt.ledger.snapshot())
        private_json(out/'signals.json',rt.pending_signals())
        save_result(out,dict(status='paper_replay_complete',processed_events=processed,broker_orders_sent=0,
            paper_fills_are_explicit_not_inferred_from_candles=True,output=str(out)))
    finally:
        rt.ledger.close()


def live_shadow(config,args,out,*,lease):
    from nifty_strategy.fundamental_screen import load_quarters
    calendar_data=json.loads(args.calendar.read_text()) if args.calendar else dict(
        sessions=pd.read_csv(ROOT/'data/canonical/reference/observed-index-sessions.csv').date.tolist(),
        source='canonical observed benchmark dates; NOT verified current exchange sessions')
    calendar=SessionCalendar(calendar_data['sessions'],source=calendar_data['source'])
    specs=json.loads(args.instrument_review.read_text()) if args.instrument_review else {}
    master=pd.read_csv(args.master,low_memory=False)
    mapping,_=cash_instruments(master,pd.read_csv(ROOT/'data/canonical/reference/universe.csv'),ROOT/'data/canonical/etfs/daily')
    selected=mapping.loc[mapping.symbol.isin(args.symbols)].copy()
    if set(args.symbols)!=set(selected.symbol) or selected.empty:
        raise ValueError('Requested live-shadow symbol lacks an unambiguous mapping')
    for row in selected.itertuples():
        if row.symbol in specs:
            spec=specs[row.symbol]
            if spec.get('token')!=int(row.token) or spec.get('isin')!=row.isin_code or row.series!='EQ':
                raise ValueError('Reviewed specification disagrees with current identity')
    app,secret,_=load_settings(args.credentials_file)
    client=RupeezyReadOnly(secret)
    rt=None
    try:
        client.restore_session(args.session_file,app)
        audit=audit_broker(client)
        private_json(out/'broker-audit.json',audit)
        paper=args.mode=='live-paper'
        if paper:
            for symbol in args.symbols:
                fraction=specs.get(symbol,{}).get('paper_margin_fraction')
                if isinstance(fraction,bool) or not isinstance(fraction,(float,int)) or not 0<fraction<=1:
                    raise ValueError('Explicit per-symbol paper margin assumptions required')
            margin=lambda s,p,q,price,now:dict(verified=True,as_of=now,
                required_margin=q*price*(1 if p=='DELIVERY' else specs[s]['paper_margin_fraction']))
        else:
            margin=ReadOnlyMarginEstimator(client,specs)
        rt=make_runtime(config,calendar,out,specs,margin,
            load_quarters(ROOT/'data/canonical/fundamentals/screener_historical_quarters.csv'),
            ledger_path=args.paper_journal if paper else None)
        if paper:
            rollout=json.loads(args.rollout.read_text())
            if rollout.get('daily_loss_control')=='baseline_without_added_daily_cutoff':
                table=rt.ledger.db.execute("SELECT 1 FROM sqlite_master WHERE name='paper_session_risk'").fetchone()
                if table and rt.ledger._get('paper_session_risk','policy') is not None:
                    raise ValueError('Removing a persisted daily risk overlay requires explicit migration')
            else:
                rt.risk_guard=PaperSessionRiskGuard(rt.ledger,calendar,
                    rollout.get('daily_loss_limit_fraction_session_start_nav'))
        # Actual holdings/fill ownership is not certified; hypothetical shadow NAV is NOT broker NAV.
        if not paper:
            rt.ledger.halt_entries('live_shadow_only_broker_ownership_and_calendar_not_certified')
        broker=QuotedPaperBroker(rt) if paper else None
        lease.update(status='observing',paper_entry_halt=rt.ledger._account()['entry_halt'])
        stats=dict(received=0,valid_books=0,stale_or_unverified_books=0,candle_requests=0,signal_checks=0,
            paper_intents=0,simulated_fills=0,daily_reviews=0)
        warmed={}
        now=pd.Timestamp.now(tz='Asia/Kolkata')
        for row in selected.loc[selected.kind.eq('stock')].itertuples():
            warmed[row.symbol]=read_symbol(STOCK_MINUTES,row.symbol,str((now-pd.Timedelta(days=500)).date()),str(now.date()))
        refresh={}
        daily_seen=None
        tickers=dict(zip(selected.ticker,selected.symbol))
        def consume(row):
            nonlocal daily_seen
            stats['received']+=1
            symbol=tickers[row['ticker']]
            try:
                book=quote_from_tick(row,symbol,price_band_scale=specs.get(symbol,{}).get('price_band_scale'))
                book.validate()
                if not 0<=(pd.Timestamp.now(tz='Asia/Kolkata')-pd.Timestamp(book.observed_at)).total_seconds()<=2:
                    raise ValueError('Queued quote exceeded the processing freshness budget')
            except (ValueError,KeyError,TypeError):
                stats['stale_or_unverified_books']+=1
                return
            stats['valid_books']+=1
            if args.daily_manifest:
                modified=args.daily_manifest.stat().st_mtime_ns
                if modified!=daily_seen:
                    manifest=json.loads(args.daily_manifest.read_text())
                    rt.on_daily({s:pd.read_csv(p) for s,p in manifest['frames'].items()},book.observed_at,manifest['availability'])
                    stats['daily_reviews']+=1
                    daily_seen=modified
            if broker:
                event=broker.on_quote(book)
                stats['paper_intents']+=len(event['intents'])
                stats['simulated_fills']+=len(event['fills'])
            else:
                rt.on_quote(book)
            lease.update(quote_events=stats['received'],last_valid_quote_at=book.observed_at,
                paper_entry_halt=rt.ledger._account()['entry_halt'])
            when=pd.Timestamp(book.observed_at)
            if symbol not in warmed or not calendar.is_open(when) or stats['candle_requests']>=args.max_candle_requests:
                return
            if symbol in refresh and (when-refresh[symbol]).total_seconds()<60:
                return
            start=int((warmed[symbol].index[-1].normalize()-pd.Timedelta(days=1)).timestamp())
            end=int(when.floor('min').timestamp())-1
            stats['candle_requests']+=1
            refresh[symbol]=when
            body=client.request('GET','/data/history',params=dict(ticker=row['ticker'],resolution='1',**{'from':start,'to':end}))
            clean,bad,quality=parse_history(body,start,end)
            if len(bad) or clean.empty:
                return
            fresh=clean.set_index('timestamp').between_time('09:15','15:29')
            shared=warmed[symbol].index.intersection(fresh.index)
            if len(shared)<100 or np.quantile(abs(fresh.loc[shared,['open','high','low','close']].to_numpy()/
                    warmed[symbol].loc[shared,['open','high','low','close']].to_numpy()-1),.95)>.005:
                return
            warmed[symbol]=pd.concat([warmed[symbol],fresh.loc[~fresh.index.isin(warmed[symbol].index)]]).sort_index()
            rt.on_minutes(symbol,warmed[symbol],pd.Timestamp.now(tz='Asia/Kolkata'))
            stats['signal_checks']+=1
        captured=collect_live(client,selected,out/'feed',args.duration,out/'master.csv',consumer=consume)
        private_json(out/'snapshot.json',rt.ledger.snapshot())
        private_json(out/'signals.json',rt.pending_signals())
        save_result(out,dict(status='bounded_live_paper_simulation' if paper else 'bounded_live_shadow_observation',**stats,feed=captured,
            broker_audit_status=audit['status'],broker_orders_sent=0,shadow_nav_is_hypothetical=True,
            current_etf_daily_review_not_enabled_without_fresh_whole_universe_inputs=args.daily_manifest is None,
            paper_journal=str(args.paper_journal or out/'paper.sqlite3'),
            simulated_execution_not_actual_exchange_fills=paper,
            paper_margin_and_tariff_assumptions_not_broker_certified=paper,
            session_risk=(rt.ledger._get('paper_session_risk','latest') if rt.risk_guard
                else dict(status='baseline_without_added_daily_cutoff') if paper else None),
            canonical_dataset_id=dataset_id(),output=str(out)))
    finally:
        if rt:
            rt.ledger.close()
        client.close()


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('mode',choices=['demo','paper-demo','replay','live-shadow','live-paper'])
    p.add_argument('--config',type=Path,default=ROOT/'config/rupeezy-production.json')
    p.add_argument('--rollout',type=Path,default=ROOT/'config/rupeezy-rollout.json')
    p.add_argument('--out',type=Path)
    p.add_argument('--calendar',type=Path,help='JSON with explicit ordered sessions and source; no guessed holidays')
    p.add_argument('--instrument-review',type=Path,help='Reviewed current identity, INR tick, lot, band scale and fee-reserve JSON')
    p.add_argument('--events',type=Path,help='Explicit paper JSONL event sequence')
    p.add_argument('--daily-manifest',type=Path,help='Whole frozen ETF daily CSV paths and explicit provider availability; refreshed on file change')
    p.add_argument('--paper-journal',type=Path,help='Optional restart-persistent journal under runtime/rupeezy/paper-live; never the real observation ledger')
    p.add_argument('--symbols',nargs='+',default=['RELIANCE','NIFTYBEES'])
    p.add_argument('--master',type=Path,default=ROOT/'data/external'/f'rupeezy-{pd.Timestamp.now(tz="Asia/Kolkata"):%Y-%m-%d}'/'master.csv')
    p.add_argument('--credentials-file',type=Path,default=ROOT/'runtime/rupeezy/login.local.json')
    p.add_argument('--session-file',type=Path,default=ROOT/'runtime/rupeezy/session.local.json')
    p.add_argument('--duration',type=int,default=15)
    p.add_argument('--max-events',type=int,default=10000)
    p.add_argument('--max-candle-requests',type=int,default=0,help='Opt-in bounded REST final-candle reconciliation, at most ten watched symbols')
    args=p.parse_args()
    if not 1<=args.duration<=300 or args.max_events<1 or not 0<=args.max_candle_requests<=100 or len(args.symbols)>10:
        p.error('Invalid bounded observation/event/history budget')
    if args.mode=='replay' and not all((args.calendar,args.instrument_review,args.events)):
        p.error('Replay requires --calendar, --instrument-review and --events')
    if args.max_candle_requests and (not args.calendar or not args.instrument_review):
        p.error('Candle reconciliation requires explicit session and instrument review')
    if args.mode=='live-paper' and (not args.calendar or not args.instrument_review or not args.max_candle_requests):
        p.error('Live paper requires reviewed calendar/instruments and a positive bounded candle request budget')
    if args.paper_journal:
        if args.mode!='live-paper' or not args.paper_journal.resolve().is_relative_to(ROOT/'runtime/rupeezy/paper-live'):
            p.error('Persistent paper journal must be separate, under runtime/rupeezy/paper-live')
        args.paper_journal.parent.mkdir(mode=0o700,parents=True,exist_ok=True)
    config=json.loads(args.config.read_text())
    if config.get('live_enabled') is not False or config.get('mode')!='paper':
        p.error('Live order routing remains disabled')
    out=args.out or ROOT/'runtime/rupeezy/integration'/f'{args.mode}-{pd.Timestamp.now(tz="Asia/Kolkata"):%Y%m%d-%H%M%S-%f}'
    if out.exists():
        p.error('Output already exists; preserve old journals and choose a fresh directory')
    ensure_space(out.parent)
    out.mkdir(mode=0o700)
    if args.mode in {'demo','paper-demo'}:
        demo(config,out,quoted=args.mode=='paper-demo')
    elif args.mode=='replay':
        replay(config,args,out)
    else:
        with RuntimeLease(ROOT/'runtime/rupeezy',args.mode) as lease:
            live_shadow(config,args,out,lease=lease)


if __name__=='__main__':
    try:
        main()
    except (BrokerCheckError,ValueError,OSError,KeyError,TypeError) as exc:
        raise SystemExit('Runtime stopped safely; no broker orders sent. Review configuration/private diagnostics.') from None
