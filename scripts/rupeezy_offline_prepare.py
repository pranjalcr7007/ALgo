"""Audit/seed the frozen production universe without modifying canonical data."""
import argparse
import hashlib
import json
from pathlib import Path
import sys

import pandas as pd
import requests

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))
from nifty_strategy.canonical import DATA,UNIVERSE,STOCK_MINUTES,ETF_DAILY,require_dataset,validate_canonical_files
from nifty_strategy.etf_rotation import UNIVERSE as ETFS,validate_daily
from nifty_strategy.live_market_data import LiveMarketCache,LIVE_CACHE_RESERVE_BYTES,atomic_json
from nifty_strategy.live_signals import SessionCalendar
from nifty_strategy.rupeezy_marketdata import ensure_space,BrokerCheckError
from nifty_strategy.runtime_supervisor import RuntimeLease
from nifty_strategy.strategy import validate_minutes
from scripts.rupeezy_live import private_object
from scripts.rupeezy_live_data import select_instruments


def missing_runs(index,expected):
    missing=expected.difference(index)
    return dict(expected=len(expected),observed=len(expected.intersection(index)),missing=len(missing),
        coverage_pct=round(100*len(expected.intersection(index))/len(expected),4) if len(expected) else None,
        first_missing=str(missing[0]) if len(missing) else None,last_missing=str(missing[-1]) if len(missing) else None,
        missing_by_day={str(k):int(v) for k,v in pd.Series(1,index=missing).groupby(missing.date).sum().items()})


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--seed',action='store_true')
    p.add_argument('--download-master',action='store_true')
    p.add_argument('--master',type=Path,default=ROOT/'data/external/rupeezy-2026-10-09/master.csv')
    p.add_argument('--max-symbols',type=int,default=550)
    args=p.parse_args()
    if not 1<=args.max_symbols<=550:p.error('Bounded symbol count required')
    now=pd.Timestamp.now(tz='Asia/Kolkata')
    out=ROOT/'runtime/rupeezy/offline-preparation'/now.strftime('%Y%m%d-%H%M%S-%f')
    out.mkdir(parents=True,mode=0o700)
    ensure_space(out,LIVE_CACHE_RESERVE_BYTES)
    manifest=require_dataset()
    review=private_object(ROOT/'runtime/rupeezy/live/review.local.json')
    data=private_object(review['calendar_file'])
    if data.get('verified') is not True:raise ValueError('Reviewed calendar required')
    calendar=SessionCalendar(data['sessions'],source=data['source'])
    config=json.loads((ROOT/'config/rupeezy-production.json').read_text())
    stocks=pd.read_csv(UNIVERSE,dtype=str)
    etfs=[s for s in ETFS if s not in config['etf_excluded_symbols']]
    days=calendar.sessions[calendar.sessions.tz_localize('Asia/Kolkata')+pd.Timedelta(hours=15,minutes=30)<=now][-300:]
    expected=pd.DatetimeIndex([d for day in days for d in pd.date_range(day.tz_localize('Asia/Kolkata')+
        pd.Timedelta(hours=9,minutes=15),periods=375,freq='min')])
    report=dict(as_of=now.isoformat(),warmup_start=str(days[0].date()),through=str(days[-1].date()),
        stock_universe=len(stocks),etf_universe=len(etfs),source='canonical_manifest_hash_checked',
        records=[],broker_mutations_sent=0,execution_specs_verified=False)
    master_path=args.master
    if args.download_master:
        response=requests.get('https://static.rupeezy.in/master.csv',timeout=45)
        response.raise_for_status()
        payload=response.content
        if len(payload)>100*1024**2:raise ValueError('Oversized instrument response')
        ensure_space(out,LIVE_CACHE_RESERVE_BYTES+len(payload))
        master_path=out/'master.csv'
        master_path.write_bytes(payload);master_path.chmod(0o600)
    master=pd.read_csv(master_path,dtype=str)
    selected,missing=select_instruments(master,stocks,etfs)
    mapping=dict(master_path=str(master_path),master_sha256=hashlib.sha256(master_path.read_bytes()).hexdigest(),
        mapped=len(selected),missing=missing,execution_specs_verified=False,unresolved=[])
    for row in missing:
        symbol=row['symbol'];original=stocks.loc[stocks.symbol.eq(symbol)]
        isin=original.iloc[0]['isin'] if len(original) else None
        candidates=master.loc[master.exchange.eq('NSE_EQ')&
            (master.symbol.eq(symbol)|(master.isin_code.eq(isin) if isin else False))]
        mapping['unresolved'].append(dict(symbol=symbol,candidates=json.loads(candidates[
            ['symbol','series','isin_code','token','tick','lot_size']].to_json(orient='records'))))
    atomic_json(out/'instrument-mapping.json',mapping)
    cache=LiveMarketCache(ROOT/'runtime/rupeezy/market-cache',calendar,stocks.symbol.tolist(),etfs,calendar_verified=True)
    with RuntimeLease(ROOT/'runtime/rupeezy/offline-preparation','live-shadow'):
        for n,(category,symbol) in enumerate([('stocks',s) for s in stocks.symbol]+[('etfs',s) for s in etfs]):
            if n>=args.max_symbols:break
            row=dict(category=category,symbol=symbol)
            try:
                ensure_space(out,LIVE_CACHE_RESERVE_BYTES)
                if category=='stocks':
                    files=sorted(p for p in (STOCK_MINUTES/symbol).glob('*.parquet') if p.stem>=str(days[0].date())[:7])
                    if not files:raise ValueError('No canonical minute files')
                    validate_canonical_files(STOCK_MINUTES,symbol,files)
                    frame=pd.concat([pd.read_parquet(f) for f in files]).sort_index()
                    frame=frame.loc[(frame.index>=expected[0])&(frame.index<=expected[-1])]
                    frame=validate_minutes(frame)
                    ordinary=frame.index.tz_localize(None).normalize().isin(days)
                    row['excluded_nonordinary_minutes']=int((~ordinary).sum())
                    frame=frame.loc[ordinary]
                    row.update(missing_runs(frame.index,expected))
                else:
                    path=ETF_DAILY/symbol/'daily.csv'
                    key=str(path.relative_to(DATA))
                    if path.is_symlink() or hashlib.sha256(path.read_bytes()).hexdigest()!=manifest['files'].get(key,{}).get('sha256'):
                        raise ValueError('ETF source hash mismatch')
                    frame=validate_daily(pd.read_csv(path))
                    frame=frame.loc[frame.index.isin(days)]
                    row.update(missing_runs(frame.index,days))
                row.update(first=str(frame.index[0]) if len(frame) else None,last=str(frame.index[-1]) if len(frame) else None,
                    status='complete' if row['missing']==0 else 'gapped',seeded=False)
                if args.seed:
                    cache.ingest(category,symbol,frame,available_at=now,source='canonical_seed',now=now)
                    row['seeded']=True
            except BrokerCheckError as exc:
                row.update(status='disk_or_provider_guard',reason=str(exc));report['records'].append(row)
                if str(exc)=='disk_reserve_reached':break
            except (ValueError,OSError,KeyError,TypeError) as exc:
                row.update(status='blocked',reason=type(exc).__name__)
            report['records'].append(row)
            if (n+1)%25==0:
                atomic_json(out/'progress.json',report)
                print(f'Prepared {n+1}/{len(stocks)+len(etfs)} symbols',flush=True)
    report['summary']={c:dict(audited=sum(r['category']==c for r in report['records']),
        complete=sum(r['category']==c and r['status']=='complete' for r in report['records']),
        seeded=sum(r['category']==c and r.get('seeded',False) for r in report['records'])) for c in ['stocks','etfs']}
    report['instrument_mapping']=mapping
    report['live_ready']=False
    atomic_json(out/'summary.json',report)
    print(json.dumps(dict(report=str(out/'summary.json'),summary=report['summary'],mapped=mapping['mapped'],
        missing=mapping['missing'],live_ready=False,broker_mutations_sent=0),indent=2))
    return 0


if __name__=='__main__':raise SystemExit(main())
