"""Cross-check ETF gaps against Yahoo; preserve unmerged provider evidence."""
import json
from pathlib import Path

import pandas as pd
import yfinance as yf

ROOT=Path(__file__).resolve().parents[1]
BASE=ROOT/'data/fyers/etf_momentum_snapshots/2026-10-03-repair-network'
OUT=ROOT/'data/external/yahoo-etf-reconciliation-2026-10-03'


def main():
    OUT.mkdir(parents=True,exist_ok=True)
    dq=json.loads((BASE/'dq-after.json').read_text())
    report=[]
    for symbol in ('MOVALUE','HNGSNGBEES','GILT5YBEES','FMCGIETF','DIVOPPBEES'):
        cached=pd.read_csv(BASE/symbol/'daily.csv')
        record=dict(symbol=symbol,yahoo_symbol=symbol+'.NS',auto_adjust=False,repair=False)
        print('Fetching',symbol+'.NS',flush=True)
        try:
            frame=yf.Ticker(symbol+'.NS').history(start=str(cached.date.min())[:10],end='2026-09-01',
                interval='1d',auto_adjust=False,back_adjust=False,actions=True,repair=False,
                raise_errors=True,timeout=30)
            if frame.empty:
                record['status']='NO_DATA'
            else:
                frame.to_csv(OUT/f'{symbol}-yahoo-raw.csv')
                dates=frame.index.tz_localize(None).normalize()
                frame=frame.copy()
                frame.index=dates
                missing=dq[symbol]['missing_dates']
                returned=[d for d in missing if pd.Timestamp(d) in dates]
                zero_dates=cached.loc[cached.volume==0,'date']
                volume=frame.Volume.reindex(pd.to_datetime(zero_dates))
                record.update(status='DOWNLOADED',rows=len(frame),first=str(dates.min().date()),last=str(dates.max().date()),
                    requested_gap_dates=missing,returned_gap_dates=returned,
                    missing_dates_still_absent=[d for d in missing if d not in returned],
                    zero_volume_cache_rows=len(zero_dates),yahoo_positive_volume_on_cached_zero=int((volume>0).sum()),
                    yahoo_zero_volume_on_cached_zero=int((volume==0).sum()),
                    cached_zero_dates_absent_from_yahoo=int(volume.isna().sum()))
                old=cached.set_index(pd.to_datetime(cached.date))
                common=frame.index.intersection(old.index)
                compare=pd.DataFrame(dict(yahoo_close=frame.loc[common,'Close'],
                    yahoo_adj_close=frame.loc[common,'Adj Close'] if 'Adj Close' in frame else None,
                    yahoo_volume=frame.loc[common,'Volume'],fyers_close=old.loc[common,'close'],fyers_volume=old.loc[common,'volume']))
                compare['close_ratio']=compare.yahoo_close/compare.fyers_close
                compare.to_csv(OUT/f'{symbol}-comparison.csv',index_label='date')
                record['median_close_ratio']=float(compare.close_ratio.median())
                for col in ('Dividends','Stock Splits','Capital Gains'):
                    if col in frame:
                        record[col]=[{ 'date':str(d.date()),'value':float(v)} for d,v in frame[col].items() if v!=0]
        except Exception as exc:
            record.update(status='ERROR',error=str(exc))
        report.append(record)
        (OUT/'report.json').write_text(json.dumps(report,indent=2))
        print(json.dumps(record),flush=True)
    # Verify the sampled volumes directly against the downloaded official rows.
    official=pd.read_csv(ROOT/'data/external/nse-etf-reconciliation-2026-10-03/candidate-rows.csv')
    comparisons=[]
    for row in official.dropna(subset=['TOTTRDQTY']).to_dict('records'):
        raw=OUT/f"{row['current_symbol']}-yahoo-raw.csv"
        if not raw.exists():
            continue
        frame=pd.read_csv(raw)
        local_dates=pd.to_datetime(frame.iloc[:,0],utc=True).dt.tz_convert('Asia/Kolkata').dt.strftime('%Y-%m-%d')
        match=frame.loc[local_dates==row['date']]
        if len(match)==1:
            comparisons.append(dict(symbol=row['current_symbol'],date=row['date'],nse_close=row['CLOSE'],
                nse_volume=row['TOTTRDQTY'],yahoo_close=float(match.Close.iloc[0]),yahoo_volume=int(match.Volume.iloc[0])))
    pd.DataFrame(comparisons).to_csv(OUT/'nse-sample-comparison.csv',index=False)
    print('Saved unmerged evidence:',OUT,flush=True)


if __name__=='__main__':
    main()
