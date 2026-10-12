"""Audit/repair C54 daily caches into an immutable new snapshot; no orders."""
import argparse
import hashlib
import json
import os
import sys
import time
from pathlib import Path

import numpy as np
import pandas as pd
import requests

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from nifty_strategy.etf_rotation import UNIVERSE

COLS = ['date','open','high','low','close','volume']


def load(path):
    if not path.exists():
        return pd.DataFrame(columns=COLS)
    frame = pd.read_csv(path)
    for col in COLS:
        if col not in frame:
            frame[col] = np.nan
    frame['date'] = pd.to_datetime(frame.date, errors='coerce').dt.normalize()
    for col in COLS[1:]:
        frame[col] = pd.to_numeric(frame[col], errors='coerce')
    return frame[COLS]


def bad_rows(frame):
    if frame.empty:
        return pd.Series(False,index=frame.index,dtype=bool)
    prices = frame[['open','high','low','close']]
    return (frame.date.isna() | ~np.isfinite(frame[COLS[1:]]).all(axis=1) |
            (prices <= 0).any(axis=1) | (frame.volume < 0) |
            (frame.high < prices.max(axis=1)) | (frame.low > prices.min(axis=1)))


def audit(frame, sessions, end):
    invalid = bad_rows(frame)
    valid = frame.loc[~invalid & (frame.date <= end)].sort_values('date')
    first = valid.date.min() if len(valid) else None
    expected = sessions[(sessions >= first) & (sessions <= end)] if first is not None else sessions[sessions <= end]
    actual = pd.DatetimeIndex(valid.date.unique())
    missing = expected.difference(actual)
    return dict(rows=len(frame), invalid_rows=int(invalid.sum()), duplicate_dates=int(frame.date.duplicated(keep=False).sum()),
        zero_volume_rows=int((frame.volume==0).sum()), first=str(first.date()) if first is not None else None,
        last=str(valid.date.max().date()) if len(valid) else None,
        missing_count=len(missing), missing_dates=[str(d.date()) for d in missing],
        extra_dates=[str(d.date()) for d in actual.difference(sessions)])


def fetch(symbol, left, right, credentials):
    app, token = credentials
    params=dict(symbol='NSE:NIFTY500-INDEX' if symbol=='NIFTY500' else f'NSE:{symbol}-EQ',
        resolution='D', date_format='1', range_from=str(left.date()), range_to=str(right.date()), cont_flag='1')
    for attempt in range(4):
        try:
            r=requests.get('https://api-t1.fyers.in/data/history',params=params,
                headers={'Authorization':f'{app}:{token}'},timeout=35)
            if r.status_code==429 or r.status_code>=500:
                time.sleep(2**attempt)
                continue
            body=r.json()
        except (requests.RequestException,ValueError):
            if attempt==3:
                raise RuntimeError('FYERS network/response failure') from None
            time.sleep(2**attempt)
            continue
        code=str(body.get('code',''))
        if r.status_code in (401,403) or code in ('-16','-17','-18','-19'):
            raise PermissionError('FYERS credentials rejected; renew the saved access token')
        if body.get('s')=='no_data':
            return pd.DataFrame(columns=COLS)
        if r.status_code!=200 or body.get('s')!='ok':
            raise RuntimeError(f'FYERS history error for {symbol}: HTTP {r.status_code}, code {code}')
        candles=body.get('candles',[])
        if not isinstance(candles,list) or any(len(row)!=6 for row in candles):
            raise RuntimeError('Unexpected FYERS candle shape')
        result=pd.DataFrame(candles,columns=['timestamp',*COLS[1:]])
        result['date']=pd.to_datetime(result.pop('timestamp'),unit='s',utc=True).dt.tz_convert('Asia/Kolkata').dt.tz_localize(None).dt.normalize()
        return result[COLS].loc[result.date.between(left,right)]
    raise RuntimeError('FYERS unavailable after retries')


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--data',type=Path,default=ROOT/'data/fyers/etf_momentum_daily')
    p.add_argument('--out',type=Path,required=True)
    p.add_argument('--end',default='2026-08-31')
    p.add_argument('--audit-only',action='store_true')
    args=p.parse_args()
    end=pd.Timestamp(args.end)
    args.out.mkdir(parents=True,exist_ok=True)
    benchmark=load(args.data/'NIFTY500/daily.csv')
    sessions=pd.DatetimeIndex(benchmark.loc[~bad_rows(benchmark)&(benchmark.date<=end),'date'].unique()).sort_values()
    if sessions.empty:
        raise ValueError('Valid benchmark sessions required; obtain a calendar before repair')
    originals={s:load(args.data/s/'daily.csv') for s in (*UNIVERSE,'NIFTY500')}
    before={s:audit(f,sessions,end) for s,f in originals.items()}
    (args.out/'dq-before.json').write_text(json.dumps(before,indent=2))
    print('Before DQ:',sum(r['missing_count'] for r in before.values()),'missing bars;',sum(r['invalid_rows'] for r in before.values()),'invalid rows',flush=True)
    failures=[]
    changes=[]
    requests_log=[]
    if not args.audit_only:
        saved=json.loads((ROOT/'data/fyers/auth.json').read_text())
        credentials=(os.environ.get('FYERS_APP_ID') or saved.get('app_id'),os.environ.get('FYERS_ACCESS_TOKEN') or saved.get('access_token'))
        if not all(credentials):
            raise PermissionError('Missing FYERS credentials')
        for i,(symbol,old) in enumerate(originals.items(),1):
            folder=args.out/symbol
            target=folder/'daily.csv'
            if target.exists():
                print(f'[{i}/55] {symbol}: existing snapshot retained',flush=True)
                continue
            folder.mkdir(exist_ok=True)
            todo=set(pd.to_datetime(before[symbol]['missing_dates']))
            todo.update(old.loc[bad_rows(old)|(old.volume==0)|old.date.duplicated(keep=False),'date'].dropna())
            todo.update(sessions[-15:])
            additions=[]
            ordered=sorted(d for d in todo if d<=end)
            windows=[]
            for d in ordered:
                if windows and (d-windows[-1][1]).days<=7 and (d-windows[-1][0]).days<300:
                    windows[-1]=(windows[-1][0],d)
                else:
                    windows.append((d,d))
            print(f'[{i}/55] {symbol}: {len(windows)} request windows',flush=True)
            for left,right in windows:
                try:
                    added=fetch(symbol,left,right,credentials)
                    added.to_csv(folder/f'raw-{left.date()}-{right.date()}.csv',index=False)
                    requests_log.append(dict(symbol=symbol,start=str(left.date()),end=str(right.date()),rows=len(added)))
                    valid=added.loc[~bad_rows(added)]
                    if valid.date.duplicated().any():
                        raise RuntimeError('Duplicate provider dates require reconciliation')
                    additions.append(valid)
                except PermissionError:
                    (args.out/'requests.json').write_text(json.dumps(requests_log,indent=2))
                    raise
                except RuntimeError as exc:
                    failures.append(dict(symbol=symbol,start=str(left.date()),error=str(exc)))
                time.sleep(.25)
            merged=old.copy()
            for added in additions:
                for row in added.to_dict('records'):
                    previous=old.loc[old.date==row['date']]
                    if len(previous)==1 and any(not np.isclose(previous.iloc[0][c],row[c],equal_nan=True) for c in COLS[1:]):
                        changes.append(dict(symbol=symbol,date=str(row['date'].date()),old=previous.iloc[0].to_dict(),new=row))
                merged=merged.loc[~merged.date.isin(added.date)]
                merged=pd.concat([merged,added],ignore_index=True)
            merged.sort_values('date').to_csv(target,index=False)
        (args.out/'requests.json').write_text(json.dumps(requests_log,indent=2))
    final=originals if args.audit_only else {s:load(args.out/s/'daily.csv') for s in originals}
    after={s:audit(f,sessions,end) for s,f in final.items()}
    changes=[]
    for symbol,new in final.items():
        old=originals[symbol]
        for row in new.to_dict('records'):
            previous=old.loc[old.date==row['date']]
            if len(previous)==1 and any(not np.isclose(previous.iloc[0][c],row[c],equal_nan=True) for c in COLS[1:]):
                changes.append(dict(symbol=symbol,date=str(row['date'].date()),old=previous.iloc[0].to_dict(),new=row))
    for symbol,row in after.items():
        row['status']='fail' if row['invalid_rows'] or row['duplicate_dates'] else 'warn' if row['missing_count'] or row['zero_volume_rows'] or row['extra_dates'] else 'ok'
    (args.out/'dq-after.json').write_text(json.dumps(after,indent=2))
    pd.DataFrame([dict(symbol=s,**r) for s,r in after.items()]).to_csv(args.out/'dq-after.csv',index=False)
    (args.out/'revisions.json').write_text(json.dumps(changes,default=str,indent=2))
    (args.out/'manifest.json').write_text(json.dumps(dict(end=str(end.date()),failures=failures,
        revision_count=len(changes),revision_review_required=bool(changes),
        calendar_basis='Cached NIFTY500 sessions; not independently certified',
        original_cache_unchanged=True,hashes={s:hashlib.sha256((args.out/s/'daily.csv').read_bytes()).hexdigest() for s in final if (args.out/s/'daily.csv').exists()}),indent=2))
    print('After DQ:',pd.Series([r['status'] for r in after.values()]).value_counts().to_dict(),flush=True)
    print('Unresolved missing bars:',sum(r['missing_count'] for r in after.values()),'; changed overlap rows:',len(changes),flush=True)


if __name__=='__main__':
    main()
