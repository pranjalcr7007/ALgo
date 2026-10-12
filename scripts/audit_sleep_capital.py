"""Replay observed option positions against dated NSE risk files; no invented BSE margin."""
import argparse
import hashlib
import io
import json
from pathlib import Path
import sys
import tempfile
import zipfile
import xml.etree.ElementTree as ET

import pandas as pd

sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from marginism import SpanCalculator, Position


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--run',type=Path,required=True)
    parser.add_argument('--references',type=Path,default=Path(__file__).resolve().parents[1]/'data/canonical/archives/derivatives-risk-aug2026')
    args=parser.parse_args()
    out=args.run/'capital-audit'
    out.mkdir(exist_ok=True)
    trades=pd.read_csv(args.run/'next_bar-trades.csv')
    trades['entry_time']=pd.to_datetime(trades.entry_time,utc=True).dt.tz_convert('Asia/Kolkata')
    trades['exit_time']=pd.to_datetime(trades.exit_time,utc=True).dt.tz_convert('Asia/Kolkata')
    lots, margins, gaps=[],[],[]
    for date,book in trades.groupby(trades.entry_time.dt.strftime('%Y-%m-%d')):
        print(f'Capital audit {date}',flush=True)
        day=pd.Timestamp(date)
        prior_masters=sorted(p for p in args.references.glob('contracts-*.parquet')
            if pd.to_datetime(p.stem.split('-')[-1],format='%Y%m%d')<day)
        master_path=prior_masters[-1] if prior_masters else None
        master=pd.read_parquet(master_path) if master_path is not None else None
        for row in book.itertuples():
            matching=master.loc[master.StockNm.eq(row.symbol.split(':',1)[1])] if master is not None else pd.DataFrame()
            if len(matching)==1:
                lot=int(matching.NewBrdLotQty.iloc[0])
                tick=float(matching.BidIntrvl.iloc[0])/100
                expiry_from_master=pd.Timestamp('1980-01-01')+pd.Timedelta(seconds=int(matching.XpryDt.iloc[0]))
                expiry_valid=expiry_from_master.date()==pd.Timestamp(row.expiry).date()
                lots.append(dict(date=date,symbol=row.symbol,quantity=row.quantity,lot=lot,tick=tick,
                    master_source=master_path.name,expiry_valid=expiry_valid,
                    multiple_valid=row.quantity%lot==0,status='prior_dated_NSE_master_match' if expiry_valid else 'expiry_mismatch'))
            else:
                lots.append(dict(date=date,symbol=row.symbol,quantity=row.quantity,status='no_dated_contract_match'))
        if (book['index']=='SENSEX').any():
            gaps.append(dict(date=date,reason='ICCL/Sensex historical SPAN and dated contract master unavailable'))
            continue
        snapshots=[]
        calculators={}
        for path in sorted(args.references.glob(f'nsccl.{day:%Y%m%d}.*.zip')):
            with zipfile.ZipFile(path) as archive:
                member=next((n for n in archive.namelist() if n.endswith('.spn')),None)
                if member is None:
                    continue
                with archive.open(member) as stream:
                    created=next(element.text for _,element in ET.iterparse(stream,events=['end']) if element.tag=='created')
            # Creation timezone is unspecified; UTC is the later of UTC/IST interpretations.
            available=pd.to_datetime(created,format='%Y%m%d%H%M',utc=True).tz_convert('Asia/Kolkata')
            snapshots.append((available,path.name,member,created))
        times=sorted(set(book.entry_time)|set(book.exit_time))
        for stamp in times:
            available=[s for s in snapshots if s[0]<=stamp]
            if not available:
                gaps.append(dict(date=date,timestamp=str(stamp),reason='no risk snapshot conservatively available'))
                continue
            available.sort(key=lambda s:(s[0],s[1]))
            _,file,member,created=available[-1]
            if file not in calculators:
                with zipfile.ZipFile(args.references/file) as archive, tempfile.TemporaryDirectory() as folder:
                    temp=Path(folder)/'risk.spn'
                    temp.write_bytes(archive.read(member))
                    calculators[file]=SpanCalculator.from_file(str(temp),symbols=['NIFTY'])
            calculator=calculators[file]
            active=book.loc[(book.entry_time<=stamp)&(book.exit_time>stamp)]
            positions=[]
            for row in active.itertuples():
                expiry=pd.Timestamp(row.expiry).strftime('%Y%m%d')
                symbol=row.symbol.split(':',1)[1]
                # Match strike by source contract master, not symbol-string slicing.
                matching=master.loc[master.StockNm.eq(symbol)] if master is not None else pd.DataFrame()
                if len(matching)!=1:
                    gaps.append(dict(date=date,timestamp=str(stamp),reason='position lacks dated strike/lot evidence',symbol=symbol))
                    positions=[]
                    break
                master_expiry=pd.Timestamp('1980-01-01')+pd.Timedelta(seconds=int(matching.XpryDt.iloc[0]))
                if master_expiry.date()!=pd.Timestamp(row.expiry).date():
                    gaps.append(dict(date=date,timestamp=str(stamp),reason='master expiry mismatch',symbol=symbol))
                    positions=[]
                    break
                strike=float(matching.StrkPric.iloc[0])/100
                positions.append(Position('NIFTY',row.option_type,quantity=-int(row.quantity),expiry=expiry,strike=strike))
            if not positions:
                continue
            result=calculator.calculate(positions,as_of_date=day.strftime('%Y%m%d'))
            if result.unmatched:
                gaps.append(dict(date=date,timestamp=str(stamp),reason='SPAN contract unmatched'))
                continue
            margins.append(dict(date=date,timestamp=str(stamp),snapshot=file,created=created,master_source=master_path.name,
                open_legs=len(positions),span=result.span_margin,exposure=result.exposure_margin,
                expiry_day_extra=result.expiry_day_elm,total=result.total_margin,net_option_value=result.net_option_value))
            # Sequential basket placement can temporarily require more than the completed basket.
            if (active.entry_time==stamp).any():
                for p in positions:
                    single=calculator.calculate([p],as_of_date=day.strftime('%Y%m%d'))
                    margins.append(dict(date=date,timestamp=str(stamp),snapshot=file,created=created,
                        open_legs=1,span=single.span_margin,exposure=single.exposure_margin,
                        expiry_day_extra=single.expiry_day_elm,total=single.total_margin,
                        net_option_value=single.net_option_value,scenario='single_leg_staging_stress'))
    pd.DataFrame(lots).to_csv(out/'lot-and-tick-evidence.csv',index=False)
    pd.DataFrame(margins).to_csv(out/'exchange-margin-events.csv',index=False)
    pd.DataFrame(gaps).to_csv(out/'missing-capital-inputs.csv',index=False)
    summary=dict(margin_verified=False,full_portfolio_capital_known=False,
        maximum_NSE_calculated_margin=max((r['total'] for r in margins),default=None),
        note='Dated exchange-array calculation, not independently reconciled broker margin. Sensex events uncomputed.',
        limitations=['Creation timezone/publication latency unverified; conservatively treat XML creation as UTC.',
            'Entry/exit events only, not every intraday margin update. Single-leg staging is a sensitivity, not actual order replay.',
            'Broker RMS buffers, crystallized obligations and real-time collateral valuation not reconstructed.',
            'Starting cash, original lot counts, mutual-fund names and pledged collateral history require user/source confirmation.',
            'No verified full-portfolio capital or ROI may be inferred from this partial audit.'],
        dependency='marginism==0.1.1',source_hashes={p.name:hashlib.sha256(p.read_bytes()).hexdigest() for p in args.references.glob('*.zip')})
    (out/'summary.json').write_text(json.dumps(summary,indent=2))
    print(json.dumps({k:v for k,v in summary.items() if k!='source_hashes'},indent=2))


if __name__=='__main__':
    main()
