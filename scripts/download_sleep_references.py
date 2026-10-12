"""Public historical risk, contract and fee evidence for the August option pilot."""
import gzip
import argparse
import hashlib
import io
import json
from pathlib import Path
import sys
import zipfile
import xml.etree.ElementTree as ET

import pandas as pd
import requests

ROOT=Path('data/external/sleep-strangle-reference-aug2026')


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--master-only',help='Download one extra dated master, preserving the existing manifest')
    args=parser.parse_args()
    ROOT.mkdir(parents=True,exist_ok=True)
    session=requests.Session()
    session.headers['User-Agent']='Mozilla/5.0'
    records=json.loads((ROOT/'download-manifest.json').read_text()) if args.master_only and (ROOT/'download-manifest.json').exists() else []
    def download(name,url,kind):
        path=ROOT/name
        if path.exists():
            raw=path.read_bytes()
            code=200
        else:
            try:
                response=session.get(url,timeout=30)
                code=response.status_code
                raw=response.content
            except requests.RequestException:
                records.append(dict(file=name,url=url,status='network_error'))
                return None
        valid=(code==200 and (raw.startswith(b'PK') if kind=='zip' else raw.startswith(b'\x1f\x8b') if kind=='gzip' else raw.startswith(b'%PDF') if kind=='pdf' else (len(raw)>100 and b'<html' not in raw[:1000].lower()) if kind=='csv' else len(raw)>100))
        if not valid:
            records.append(dict(file=name,url=url,status='unavailable_or_invalid',http=code))
            return None
        if not path.exists():
            path.write_bytes(raw)
        records.append(dict(file=name,url=url,status='downloaded',sha256=hashlib.sha256(raw).hexdigest(),bytes=len(raw)))
        (ROOT/'download-manifest.json').write_text(json.dumps(records,indent=2))
        return raw
    days=[pd.Timestamp(args.master_only)] if args.master_only else pd.bdate_range('2026-08-03','2026-08-27')
    if not args.master_only:
        days=days[days.weekday<=3]
    lots=[]
    spans=[]
    for day in days:
        print(f'{day.date()}: contract master and risk snapshots',flush=True)
        name=f'NSE_FO_contract_{day:%d%m%Y}.csv.gz'
        raw=download(name,'https://nsearchives.nseindia.com/content/fo/'+name,'gzip')
        if raw:
            master=pd.read_csv(io.BytesIO(gzip.decompress(raw)),low_memory=False)
            selected=master[master.TckrSymb.astype(str).isin(['NIFTY','SENSEX','SENSEX$'])].copy()
            selected['source_date']=str(day.date())
            selected.to_parquet(ROOT/f'contracts-{day:%Y%m%d}.parquet',index=False,compression='zstd')
            for symbol,group in selected.groupby('TckrSymb'):
                lots.append(dict(date=str(day.date()),symbol=symbol,lots=sorted(group.NewBrdLotQty.dropna().unique().astype(int).tolist()),
                                 ticks_paise=sorted(group.BidIntrvl.dropna().unique().astype(int).tolist()),source=name))
        if args.master_only:
            continue
        for phase in ['i1','i2','i3','i4','i5','s']:
            name=f'nsccl.{day:%Y%m%d}.{phase}.zip'
            raw=download(name,'https://nsearchives.nseindia.com/archives/nsccl/span/'+name,'zip')
            if raw:
                z=zipfile.ZipFile(io.BytesIO(raw))
                member=next((n for n in z.namelist() if n.endswith('.spn')),None)
                if member is None:
                    spans.append(dict(date=str(day.date()),file=name,status='missing_spn_member'))
                    continue
                root=ET.fromstring(z.read(member))
                spans.append(dict(date=str(day.date()),file=name,member=member,created=root.findtext('created'),
                    symbols=sorted(set(e.text for e in root.iter('pfCode') if e.text and ('NIFTY'==e.text or 'SENSEX' in e.text))),status='parsed'))
        bhav=f'BhavCopy_NSE_FO_0_0_0_{day:%Y%m%d}_F_0000.csv.zip'
        download(bhav,'https://nsearchives.nseindia.com/content/fo/'+bhav,'zip')
    if args.master_only:
        print('Extra dated master saved; prior reference manifest preserved')
        return
    for name,url in [('nse-fees-march2026.pdf','https://nsearchives.nseindia.com/content/circulars/FA73061.pdf'),
        ('nse-derivatives-hours-aug2026.pdf','https://nsearchives.nseindia.com/content/circulars/FAOP74467.pdf'),
        ('rupeezy-rms-feb2026.pdf','https://static.rupeezy.in/cms/file_resource/2026/02/26/RMS_POLICY_2602026.pdf')]:
        download(name,url,'pdf')
    # Probe published BSE/ICCL archive paths without bypassing any access restriction.
    probes=[('BSE_EQD_CONTRACT_abr_03082026.csv','https://www.bseindia.com/downloads/Derivatives/BSE_EQD_CONTRACT_abr_03082026.csv','csv'),
        ('BSE-20260803-span.zip','https://www.bseindia.com/download/SPAN/bserisk20260803.zip','zip'),
        ('ICCL-risk-page.html','https://www.icclindia.com/markets/RiskParameter.aspx','text')]
    for name,url,kind in probes:
        download(name,url,kind)
    (ROOT/'download-manifest.json').write_text(json.dumps(records,indent=2))
    (ROOT/'lot-evidence.json').write_text(json.dumps(lots,indent=2))
    (ROOT/'span-snapshots.json').write_text(json.dumps(spans,indent=2))
    print(f'Saved {sum(r["status"]=="downloaded" for r in records)} reference files; failures retained in manifest')


if __name__=='__main__':
    main()
