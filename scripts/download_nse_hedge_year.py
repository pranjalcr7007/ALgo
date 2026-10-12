"""Discover actual dated monthly Nifty contracts and download daily put histories."""
import hashlib
import io
import json
import zipfile
from pathlib import Path

import pandas as pd
import requests

OUT=Path('data/external/nse-hedge-2024')


def monthly_expiry(expiries, signal):
    eligible = [pd.Timestamp(e) for e in expiries
                if pd.Timestamp(e).year == signal.year
                and pd.Timestamp(e).month == signal.month
                and pd.Timestamp(e) >= signal]
    if not eligible:
        raise ValueError('No listed current-year monthly expiry')
    return max(eligible)


def main():
    OUT.mkdir(parents=True,exist_ok=True)
    session=requests.Session()
    session.headers.update({'User-Agent':'Mozilla/5.0','Referer':'https://www.nseindia.com/report-detail/eq_security'})
    session.get('https://www.nseindia.com/report-detail/eq_security',timeout=30).raise_for_status()
    calendar=pd.read_csv('data/fyers/etf_momentum_snapshots/2026-10-03-repair-network/NIFTY500/daily.csv')
    calendar.index=pd.to_datetime(calendar.date)
    audit=[]
    for month in range(1,13):
        record=dict(month=f'2024-{month:02d}')
        try:
            dates=calendar.index[(calendar.index.year==2024)&(calendar.index.month==month)]
            signal=dates[0]
            folder=OUT/record['month']
            folder.mkdir(exist_ok=True)
            archive_file=folder/'discovery.csv'
            if not archive_file.exists():
                url=(f"https://nsearchives.nseindia.com/content/historical/DERIVATIVES/2024/{signal.strftime('%b').upper()}/fo{signal.strftime('%d%b%Y').upper()}bhav.csv.zip") if month<7 else f'https://nsearchives.nseindia.com/content/fo/BhavCopy_NSE_FO_0_0_0_{signal:%Y%m%d}_F_0000.csv.zip'
                response=session.get(url,timeout=30)
                response.raise_for_status()
                with zipfile.ZipFile(io.BytesIO(response.content)) as z:
                    archive=pd.read_csv(z.open(next(n for n in z.namelist() if n.endswith('.csv'))))
                symbol_column='SYMBOL' if 'SYMBOL' in archive else 'TckrSymb'
                archive=archive[archive[symbol_column]=='NIFTY']
                archive.to_csv(archive_file,index=False)
                (folder/'source.json').write_text(json.dumps(dict(url=url,sha256=hashlib.sha256(response.content).hexdigest())))
            archive=pd.read_csv(archive_file)
            expcol='EXPIRY_DT' if 'EXPIRY_DT' in archive else 'XpryDt'
            expiries=pd.to_datetime(archive[expcol],format='mixed').dropna().unique()
            expiry=monthly_expiry(expiries, signal)
            params=dict(symbol='NIFTY',expiryDate=expiry.strftime('%d-%b-%Y').upper(),instrumentType='FUTIDX',year=2024,**{'from':signal.strftime('%d-%m-%Y'),'to':expiry.strftime('%d-%m-%Y')})
            future_file=folder/'future.csv'
            if not future_file.exists():
                r=session.get('https://www.nseindia.com/api/historicalOR/foCPV',params=params,timeout=30)
                r.raise_for_status()
                pd.DataFrame(r.json()['data']).to_csv(future_file,index=False)
            future=pd.read_csv(future_file)
            future.index=pd.to_datetime(future.FH_TIMESTAMP,format='%d-%b-%Y')
            spot=float(future.loc[signal,'FH_UNDERLYING_VALUE'])
            if not 0<spot<float('inf'):
                index_file=folder/'signal-indices.csv'
                if not index_file.exists():
                    url=f'https://nsearchives.nseindia.com/content/indices/ind_close_all_{signal:%d%m%Y}.csv'
                    response=session.get(url,timeout=30)
                    response.raise_for_status()
                    indices=pd.read_csv(io.BytesIO(response.content))
                    indices.to_csv(index_file,index=False)
                indices=pd.read_csv(index_file)
                indices.columns=indices.columns.str.strip()
                spot=float(indices.loc[indices['Index Name'].str.strip().str.upper()=='NIFTY 50','Closing Index Value'].iloc[0])
                record['spot_source']='NSE signal-day index close archive'
            if not 0<spot<float('inf'):
                raise ValueError('Missing signal spot; no future information substitute')
            strikecol='STRIKE_PR' if 'STRIKE_PR' in archive else 'StrkPric'
            typecol='OPTION_TYP' if 'OPTION_TYP' in archive else 'OptnTp'
            subset=archive[(pd.to_datetime(archive[expcol],format='mixed')==expiry)&(archive[typecol]=='PE')]
            available=pd.to_numeric(subset[strikecol]).dropna().unique()
            strikes={name:float(min(available,key=lambda v:abs(v-target))) for name,target in [('atm',spot),('otm3',spot*.97),('otm5',spot*.95)]}
            record.update(signal=str(signal.date()),expiry=str(expiry.date()),spot=spot,strikes=strikes,contracts={})
            for name,strike in strikes.items():
                file=folder/f'{name}.csv'
                if not file.exists():
                    request={**params,'instrumentType':'OPTIDX','strikePrice':f'{strike:.2f}','optionType':'PE'}
                    r=session.get('https://www.nseindia.com/api/historicalOR/foCPV',params=request,timeout=30)
                    r.raise_for_status()
                    data=pd.DataFrame(r.json()['data'])
                    if data.empty:
                        raise ValueError(f'No {name} option history')
                    data.to_csv(file,index=False)
                data=pd.read_csv(file)
                record['contracts'][name]=dict(strike=strike,rows=len(data),file=str(file))
            record['status']='downloaded'
        except (requests.RequestException,ValueError,KeyError,IndexError,zipfile.BadZipFile,StopIteration) as exc:
            record.update(status='failed',error=str(exc))
        audit.append(record)
        (OUT/'audit.json').write_text(json.dumps(audit,indent=2))
        print(record['month'],record['status'],record.get('error',''),flush=True)


if __name__=='__main__':
    main()
