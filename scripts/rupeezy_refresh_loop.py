"""Refresh available Rupeezy stock/ETF history continuously; no trading mutations."""
import argparse
import json
from pathlib import Path
import signal
import sys
import threading
import time

import pandas as pd

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))
from nifty_strategy.canonical import UNIVERSE
from nifty_strategy.etf_rotation import UNIVERSE as ETFS
from nifty_strategy.live_market_data import LiveMarketCache,atomic_json,LIVE_CACHE_RESERVE_BYTES
from nifty_strategy.live_signals import SessionCalendar,stamp
from nifty_strategy.rupeezy_marketdata import ensure_space
from nifty_strategy.rupeezy_readonly import BrokerCheckError,RupeezyReadOnly,load_settings
from nifty_strategy.runtime_supervisor import RuntimeLease
from scripts.rupeezy_live import private_object
from scripts.rupeezy_market_cache import history_frame


def refresh_one(client,cache,category,symbol,spec,*,now):
    prior=cache.catalog[category].get(symbol)
    if not prior:raise ValueError('historical_warmup_missing')
    last=stamp(prior['last']) if category=='stocks' else pd.Timestamp(prior['last']).tz_localize('Asia/Kolkata')
    begin=int((last.normalize()-pd.Timedelta(days=7)).timestamp())
    end=int(stamp(now).floor('min').timestamp())
    body=client.request('GET','/data/history',params=dict(ticker=spec['ticker'],
        resolution='1' if category=='stocks' else '1D',**{'from':begin,'to':end}))
    frame=history_frame(body,begin,end,category)
    observed=pd.Timestamp.now(tz='Asia/Kolkata')
    return cache.ingest(category,symbol,frame,available_at=observed,source='rupeezy_history',now=observed)


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--duration',type=int,default=21600)
    parser.add_argument('--review',type=Path,default=ROOT/'runtime/rupeezy/live/review.local.json')
    args=parser.parse_args()
    if not 1<=args.duration<=21600:parser.error('Duration must be at most six hours')
    root=ROOT/'runtime/rupeezy/market-refresh'
    stop=threading.Event()
    for name in (signal.SIGINT,signal.SIGTERM):signal.signal(name,lambda *_:stop.set())
    client=None
    try:
        review=private_object(args.review)
        config=json.loads((ROOT/'config/rupeezy-production.json').read_text())
        cal=private_object(review['calendar_file'])
        calendar=SessionCalendar(cal['sessions'],source=cal['source'])
        stocks=pd.read_csv(UNIVERSE).symbol.astype(str).tolist()
        etfs=[s for s in ETFS if s not in config['etf_excluded_symbols']]
        cache=LiveMarketCache(ROOT/'runtime/rupeezy/market-cache',calendar,stocks,etfs,calendar_verified=cal.get('verified'))
        specs=private_object(review['instrument_file'])
        app,secret,_=load_settings(ROOT/'runtime/rupeezy/login.local.json')
        client=RupeezyReadOnly(secret)
        client.restore_session(ROOT/'runtime/rupeezy/session.local.json',app)
        root.mkdir(parents=True,exist_ok=True,mode=0o700)
        status=dict(status='history_refresh_running',broker_mutations_sent=0,sources={},passes=0)
        deadline=time.monotonic()+args.duration
        with RuntimeLease(root,'live-shadow'):
            while not stop.is_set() and time.monotonic()<deadline:
                # Daily ETF reviews get their completed close before the larger stock pass.
                for category,names in [('etfs',etfs),('stocks',stocks)]:
                    for symbol in names:
                        if stop.is_set() or time.monotonic()>=deadline:break
                        if symbol not in specs:
                            status['sources'][category+':'+symbol]=dict(status='skipped',reason='instrument_unavailable')
                            continue
                        try:
                            ensure_space(cache.root,LIVE_CACHE_RESERVE_BYTES)
                            item=refresh_one(client,cache,category,symbol,specs[symbol],
                                now=pd.Timestamp.now(tz='Asia/Kolkata'))
                            result=dict(status='updated',rows=item['rows'],last=item['last'])
                        except BrokerCheckError as exc:
                            # Auth and storage failures affect the whole worker, not one instrument.
                            if str(exc) not in {'history_rejected_request','broker_rejected_request'}:raise
                            result=dict(status='skipped',reason=str(exc))
                        except (ValueError,OSError,KeyError,TypeError) as exc:
                            result=dict(status='skipped',reason=type(exc).__name__)
                        status['sources'][category+':'+symbol]=result
                        status['as_of']=pd.Timestamp.now(tz='Asia/Kolkata').isoformat()
                        atomic_json(root/'status.local.json',status)
                status['passes']+=1
                stop.wait(5)
        status['status']='history_refresh_stopped'
        atomic_json(root/'status.local.json',status)
        return 0
    except (BrokerCheckError,ValueError,OSError,KeyError,TypeError) as exc:
        print(json.dumps(dict(status='history_refresh_stopped',reason=type(exc).__name__,broker_mutations_sent=0)))
        return 2
    finally:
        if client:client.close()


if __name__=='__main__':raise SystemExit(main())
