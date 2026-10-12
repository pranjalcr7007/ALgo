"""Bounded observed-bar intake into a separate live cache. Never writes the archive or orders."""
import argparse
import json
from pathlib import Path
import sys

import pandas as pd

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))
from nifty_strategy.canonical import ETF_DAILY,STOCK_MINUTES,UNIVERSE,require_dataset
from nifty_strategy.data import read_symbol
from nifty_strategy.etf_rotation import UNIVERSE as ETFS
from nifty_strategy.live_market_data import LiveMarketCache,LIVE_CACHE_RESERVE_BYTES
from nifty_strategy.live_signals import SessionCalendar,stamp
from nifty_strategy.rupeezy_marketdata import ensure_space,parse_history
from nifty_strategy.rupeezy_readonly import RupeezyReadOnly,BrokerCheckError,load_settings
from scripts.rupeezy_live import private_object


def history_frame(body,begin,end,category):
    clean,bad,quality=parse_history(body,begin,end)
    if len(bad) or quality['status']!='ok':
        raise ValueError('Provider history contains invalid or absent bars; no silent repairs')
    frame=clean.set_index('timestamp')
    if category=='etfs':
        frame.index=frame.index.tz_localize(None).normalize().rename('date')
        if frame.index.has_duplicates:
            raise ValueError('Ambiguous provider daily timestamps')
    return frame


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('command',choices=['seed','refresh','publish'])
    parser.add_argument('--review',type=Path,default=ROOT/'runtime/rupeezy/live/review.local.json')
    parser.add_argument('--symbols',nargs='+',help='Bounded intake only; publication still checks the whole frozen universe')
    parser.add_argument('--max-symbols',type=int,default=1)
    parser.add_argument('--category',choices=['stocks','etfs'],default='stocks')
    parser.add_argument('--data-policy',choices=['available','strict'],default='available')
    args=parser.parse_args()
    if not 1<=args.max_symbols<=550:parser.error('Bounded symbol budget must be between one and 550')
    client=None
    try:
        review=private_object(args.review)
        calendar_data=private_object(review['calendar_file'])
        calendar=SessionCalendar(calendar_data['sessions'],source=calendar_data['source'])
        config=json.loads((ROOT/'config/rupeezy-production.json').read_text())
        stocks=pd.read_csv(UNIVERSE).symbol.astype(str).tolist()
        etfs=[s for s in ETFS if s not in config['etf_excluded_symbols']]
        cache=LiveMarketCache(ROOT/'runtime/rupeezy/market-cache',calendar,stocks,etfs,
            calendar_verified=calendar_data.get('verified'))
        selected=args.symbols or list(cache.universe[args.category])
        if len(selected)!=len(set(selected)) or set(selected)-set(cache.universe[args.category]):
            raise ValueError('Only exact unique frozen-universe symbols may be ingested')
        count=0
        if args.command!='publish':
            ensure_space(cache.root,LIVE_CACHE_RESERVE_BYTES)
            if args.command=='refresh':
                if calendar_data.get('verified') is not True:
                    raise ValueError('Review exchange sessions before requesting current data')
                specs=private_object(review['instrument_file'])
                app,secret,_=load_settings(ROOT/'runtime/rupeezy/login.local.json')
                client=RupeezyReadOnly(secret)
                client.restore_session(ROOT/'runtime/rupeezy/session.local.json',app)
            else:
                canonical=require_dataset()
            for symbol in selected[:args.max_symbols]:
                now=pd.Timestamp.now(tz='Asia/Kolkata')
                if args.command=='seed':
                    completed=calendar.sessions[calendar.sessions.tz_localize('Asia/Kolkata')+
                        pd.Timedelta(hours=15,minutes=30)<=now]
                    if not len(completed):raise ValueError('Historical calendar warmup required')
                    start=completed[max(0,len(completed)-300)]
                    if args.category=='stocks':
                        frame=read_symbol(STOCK_MINUTES,symbol,str(start.date()),str(now.date()))
                    else:
                        path=ETF_DAILY/symbol/'daily.csv'
                        import hashlib
                        key=str(path.relative_to(ROOT/'data/canonical'))
                        if path.is_symlink() or hashlib.sha256(path.read_bytes()).hexdigest()!=canonical['files'].get(key,{}).get('sha256'):
                            raise ValueError('Canonical ETF source identity/hash is unverified')
                        frame=pd.read_csv(path)
                        frame=frame.loc[pd.to_datetime(frame.date).ge(start)&pd.to_datetime(frame.date).le(now.tz_localize(None).normalize())]
                    source='canonical_seed'
                else:
                    spec=specs.get(symbol,{})
                    if spec.get('verified') is not True or spec.get('exchange')!='NSE_EQ' or spec.get('series')!='EQ':
                        raise ValueError('Independently reviewed current instrument mapping required')
                    prior=cache.catalog[args.category].get(symbol)
                    if not prior:raise ValueError('Seed warmup before a bounded current refresh')
                    # Include actual overlap; conflicting revisions must be reviewed, not overwritten.
                    last=stamp(prior['last']) if args.category=='stocks' else pd.Timestamp(prior['last']).tz_localize('Asia/Kolkata')
                    begin=int((last.normalize()-pd.Timedelta(days=7)).timestamp())
                    end=int(now.floor('min').timestamp())
                    body=client.request('GET','/data/history',params=dict(ticker='NSE:'+symbol,
                        resolution='1' if args.category=='stocks' else '1D',**{'from':begin,'to':end}))
                    frame=history_frame(body,begin,end,args.category)
                    source='rupeezy_history'
                observed=pd.Timestamp.now(tz='Asia/Kolkata')
                cache.ingest(args.category,symbol,frame,available_at=observed,source=source,now=observed)
                count+=1
            # The read-only client shares a conservative one-request/second session budget.
        report=cache.publish(asof=pd.Timestamp.now(tz='Asia/Kolkata'),data_policy=args.data_policy)
        print(json.dumps(dict(status=report['qa_status'],ingested_symbols=count,
            frozen_stocks=len(stocks),frozen_etfs=len(etfs),issues=len(report['issues']),
            broker_mutations_sent=0,manifest=str(cache.root/'manifest.local.json'))))
        return 0 if report['qa_status']=='passed' else 2
    except (BrokerCheckError,ValueError,OSError,KeyError,TypeError):
        print(json.dumps(dict(status='market_cache_blocked',broker_mutations_sent=0,
            reason=f'reviewed_calendar_instruments_complete_observed_sources_or_{LIVE_CACHE_RESERVE_BYTES//1024**3}gib_reserve_required')))
        return 2
    finally:
        if client:client.close()


if __name__=='__main__':raise SystemExit(main())
