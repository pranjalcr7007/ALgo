"""Bounded historical signal-engine timing; no broker calls and no order journal."""
import argparse
import json
from pathlib import Path
import sys
import time
import pandas as pd

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))
from nifty_strategy.canonical import QUARTERS
from nifty_strategy.fundamental_screen import load_quarters
from nifty_strategy.live_signals import LiveSignalEngine,SessionCalendar
from nifty_strategy.live_market_data import atomic_json
from scripts.rupeezy_live import private_object


def main():
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('--max-symbols',type=int,default=10)
    p.add_argument('--warm-next-bar',action='store_true',help='Measure a new 15-minute close after same-session cache warmup')
    args=p.parse_args()
    if not 1<=args.max_symbols<=501:p.error('Bounded replay count required')
    review=private_object(ROOT/'runtime/rupeezy/live/review.local.json')
    d=private_object(review['calendar_file']);calendar=SessionCalendar(d['sessions'],source=d['source'])
    config=json.loads((ROOT/'config/rupeezy-production.json').read_text())
    engine=LiveSignalEngine(config,ROOT/config['signal_config'],calendar,load_quarters(QUARTERS))
    catalog=private_object(ROOT/'runtime/rupeezy/market-cache/catalog.local.json')
    rows=[]
    for symbol,item in sorted(catalog['stocks'].items())[:args.max_symbols]:
        started=time.monotonic();frame=pd.read_parquet(item['path'])
        read_seconds=time.monotonic()-started
        asof=frame.index[-1]+pd.Timedelta(minutes=1)
        if args.warm_next_bar:
            asof=frame.index[-1].normalize()+pd.Timedelta(hours=14,minutes=30)
            engine.swing(symbol,frame,asof-pd.Timedelta(minutes=15))
        started=time.monotonic()
        signal=engine.swing(symbol,frame,asof)
        elapsed=time.monotonic()-started
        rows.append(dict(symbol=symbol,read_seconds=read_seconds,signal_seconds=elapsed,
            replay_asof=asof.isoformat(),signal_present=signal is not None,rows=len(frame)))
        print(f'{symbol}: signal computation {elapsed:.3f}s',flush=True)
    mean=sum(r['signal_seconds'] for r in rows)/len(rows)
    report=dict(as_of=pd.Timestamp.now(tz='Asia/Kolkata').isoformat(),rows=rows,
        sampled_symbols=len(rows),mean_signal_seconds=mean,
        warm_next_bar=args.warm_next_bar,total_signal_seconds=sum(r['signal_seconds'] for r in rows),
        total_read_seconds=sum(r['read_seconds'] for r in rows),
        extrapolated_501_symbol_seconds=mean*501,
        caveat='Small sequential historical sample; extrapolation is not a measured full-universe scan or live latency.',
        broker_mutations_sent=0,signals_not_queued=True)
    path=ROOT/'runtime/rupeezy/offline-preparation'/('benchmark-'+pd.Timestamp.now(tz='Asia/Kolkata').strftime('%Y%m%d-%H%M%S')+'.json')
    atomic_json(path,report)
    print(json.dumps(dict(report=str(path),mean_signal_seconds=mean,extrapolated_seconds=mean*501),indent=2))


if __name__=='__main__':main()
