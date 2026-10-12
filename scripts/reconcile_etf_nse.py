"""Fetch official archive evidence for ETF gaps; never silently merge price bases."""
import hashlib
import io
import json
import time
import zipfile
from pathlib import Path

import pandas as pd
import requests

ROOT=Path(__file__).resolve().parents[1]
OUT=ROOT/'data/external/nse-etf-reconciliation-2026-10-03'
SOURCE=ROOT/'data/fyers/etf_momentum_snapshots/2026-10-03-repair-network'


def main():
    OUT.mkdir(parents=True,exist_ok=True)
    dq=json.loads((SOURCE/'dq-after.json').read_text())
    jobs=[(s,d) for s,r in dq.items() for d in r['missing_dates']]
    for symbol in ('FMCGIETF','DIVOPPBEES'):
        cached=pd.read_csv(SOURCE/symbol/'daily.csv')
        zero=cached.loc[cached.volume==0,'date']
        jobs.extend((symbol,date) for date in (zero.iloc[0],zero.iloc[-1]))
    session=requests.Session()
    session.headers.update({'User-Agent':'Mozilla/5.0','Referer':'https://www.nseindia.com/'})
    evidence=[]
    candidates=[]
    for symbol,date in jobs:
        stamp=pd.Timestamp(date)
        url=f'https://nsearchives.nseindia.com/products/content/sec_bhavdata_full_{stamp:%d%m%Y}.csv'
        file=OUT/f'bhavcopy-{date}.csv'
        record=dict(symbol=symbol,date=date,url=url)
        try:
            if not file.exists():
                response=session.get(url,timeout=30)
                if response.status_code!=200:
                    raise ValueError(f'Archive HTTP {response.status_code}')
                frame=pd.read_csv(io.BytesIO(response.content),skipinitialspace=True)
                if not {'SYMBOL','SERIES'}<=set(frame.columns):
                    raise ValueError('Archive does not contain expected columns')
                file.write_bytes(response.content)
            frame=pd.read_csv(file,skipinitialspace=True)
            frame.columns=frame.columns.str.strip()
            frame['SYMBOL']=frame.SYMBOL.astype(str).str.strip()
            alias='NETFGILT5Y' if symbol=='GILT5YBEES' and stamp<pd.Timestamp('2022-05-10') else symbol
            if symbol=='DIVOPPBEES' and stamp<pd.Timestamp('2022-05-10'):
                alias='NETFDIVOPP'
            if symbol=='FMCGIETF' and stamp<pd.Timestamp('2023-12-20'):
                alias='ICICIFMCG'
            record['archive_symbol']=alias
            rows=frame.loc[frame.SYMBOL==alias]
            record.update(archive_rows=len(frame),sha256=hashlib.sha256(file.read_bytes()).hexdigest())
            if rows.empty:
                record['status']='ABSENT_FROM_OFFICIAL_DAILY_REPORT'
            else:
                record['status']='OFFICIAL_ROW_FOUND_REQUIRES_PRICE_BASIS_REVIEW'
                for row in rows.to_dict('records'):
                    candidates.append(dict(current_symbol=symbol,archive_symbol=alias,date=date,**row))
            legacy_url=f'https://nsearchives.nseindia.com/content/historical/EQUITIES/{stamp:%Y}/{stamp.strftime("%b").upper()}/cm{stamp.strftime("%d%b%Y").upper()}bhav.csv.zip'
            legacy_file=OUT/f'legacy-bhavcopy-{date}.zip'
            if not legacy_file.exists():
                response=session.get(legacy_url,timeout=30)
                response.raise_for_status()
                with zipfile.ZipFile(io.BytesIO(response.content)) as archive:
                    csvs=[name for name in archive.namelist() if name.endswith('.csv')]
                    if len(csvs)!=1:
                        raise ValueError('Ambiguous legacy archive')
                legacy_file.write_bytes(response.content)
            with zipfile.ZipFile(legacy_file) as archive:
                name=next(name for name in archive.namelist() if name.endswith('.csv'))
                legacy=pd.read_csv(archive.open(name))
            legacy.columns=legacy.columns.str.strip()
            matches=legacy.loc[legacy.SYMBOL.astype(str).str.strip()==alias]
            record.update(legacy_url=legacy_url,legacy_rows=len(legacy),legacy_symbol_rows=len(matches),
                legacy_sha256=hashlib.sha256(legacy_file.read_bytes()).hexdigest())
            if rows.empty and matches.empty:
                record['status']='ABSENT_FROM_BOTH_OFFICIAL_REPORTS'
            elif len(matches):
                record['status']='OFFICIAL_ROW_FOUND_REQUIRES_PRICE_BASIS_REVIEW'
                for row in matches.to_dict('records'):
                    candidates.append(dict(current_symbol=symbol,archive_symbol=alias,date=date,**row))
        except (requests.RequestException,ValueError) as exc:
            record.update(status='ARCHIVE_UNAVAILABLE',error=str(exc))
        evidence.append(record)
        print(symbol,date,record['status'],flush=True)
        (OUT/'gap-evidence.json').write_text(json.dumps(evidence,indent=2))
        time.sleep(.3)
    # Official index archive independently checks the calendar discrepancy.
    url='https://nsearchives.nseindia.com/content/indices/ind_close_all_10082020.csv'
    record=dict(date='2020-08-10',url=url)
    try:
        response=session.get(url,timeout=30)
        response.raise_for_status()
        frame=pd.read_csv(io.BytesIO(response.content))
        frame.columns=frame.columns.str.strip()
        if 'Index Name' not in frame:
            raise ValueError('Unexpected index archive format')
        frame.to_csv(OUT/'indices-2020-08-10.csv',index=False)
        rows=frame.loc[frame['Index Name'].astype(str).str.upper().str.strip()=='NIFTY 500']
        record.update(status='OFFICIAL_INDEX_ROW_FOUND' if len(rows) else 'INDEX_NOT_FOUND',rows=rows.to_dict('records'))
    except (requests.RequestException,ValueError) as exc:
        record.update(status='ARCHIVE_UNAVAILABLE',error=str(exc))
    (OUT/'calendar-evidence.json').write_text(json.dumps(record,indent=2))
    pd.DataFrame(candidates).to_csv(OUT/'candidate-rows.csv',index=False)
    print('Calendar:',record['status'],flush=True)
    print('Evidence:',OUT,flush=True)


if __name__=='__main__':
    main()
