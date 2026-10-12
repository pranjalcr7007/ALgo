"""Bounded NSE daily derivatives probe based on jugaad-data's public interface."""
import io
import json
import zipfile
from pathlib import Path

import pandas as pd
import requests

OUT = Path('data/external/nse-derivatives-probe-2026-10-03')


def main():
    OUT.mkdir(parents=True, exist_ok=True)
    session = requests.Session()
    session.headers.update({'User-Agent': 'Mozilla/5.0', 'Referer': 'https://www.nseindia.com/report-detail/eq_security'})
    audit = []
    try:
        response = session.get('https://www.nseindia.com/report-detail/eq_security', timeout=20)
        print('NSE session HTTP', response.status_code, flush=True)
    except requests.RequestException as exc:
        print('NSE session unavailable:', type(exc).__name__, flush=True)
    for symbol, expiry, instrument, strike in (
        ('NIFTY', '28-NOV-2024', 'OPTIDX', 24000),
        ('BANKNIFTY', '27-NOV-2024', 'OPTIDX', 52000),
        ('NIFTY', '28-NOV-2024', 'FUTIDX', None),
    ):
        params = dict(symbol=symbol, expiryDate=expiry, instrumentType=instrument,
                      year=2024, **{'from': '25-11-2024', 'to': '28-11-2024'})
        if strike:
            params.update(strikePrice=f'{strike:.2f}', optionType='PE')
        record = dict(source='NSE historical API used by jugaad-data', params=params)
        try:
            response = session.get('https://www.nseindia.com/api/historicalOR/foCPV', params=params, timeout=20)
            record['http'] = response.status_code
            response.raise_for_status()
            data = response.json()
            rows = data.get('data', [])
            record['rows'] = len(rows)
            if not rows:
                raise ValueError('Empty daily contract response')
            frame = pd.DataFrame(rows)
            file = OUT / f'{symbol}-{instrument}-{strike or "future"}.csv'
            frame.to_csv(file, index=False)
            record.update(status='downloaded', file=str(file), columns=list(frame.columns))
        except (requests.RequestException, ValueError) as exc:
            record.update(status='failed', error=str(exc))
        audit.append(record)
        print(symbol, instrument, record['status'], flush=True)
    # Contract-wide daily archive avoids requiring guessed strikes.
    url = 'https://nsearchives.nseindia.com/content/historical/DERIVATIVES/2024/NOV/fo28NOV2024bhav.csv.zip'
    record = dict(source='NSE official F&O bhavcopy', url=url)
    try:
        response = session.get(url, timeout=30)
        response.raise_for_status()
        with zipfile.ZipFile(io.BytesIO(response.content)) as archive:
            name = next(n for n in archive.namelist() if n.lower().endswith('.csv'))
            frame = pd.read_csv(archive.open(name))
        required = {'SYMBOL', 'INSTRUMENT', 'EXPIRY_DT', 'STRIKE_PR', 'OPTION_TYP', 'OPEN', 'HIGH', 'LOW', 'CLOSE', 'OPEN_INT'}
        if not required <= set(frame):
            raise ValueError('Unexpected archive schema')
        sample = frame[frame.SYMBOL.isin(['NIFTY', 'BANKNIFTY'])]
        if sample.empty:
            raise ValueError('No index contracts in archive')
        (OUT/'fo28NOV2024bhav.csv.zip').write_bytes(response.content)
        sample.to_csv(OUT/'index-contracts-2024-11-28.csv', index=False)
        record.update(status='downloaded', rows=len(sample), counts=sample.groupby(['SYMBOL', 'INSTRUMENT']).size().to_dict())
        record['counts'] = {str(k): int(v) for k,v in record['counts'].items()}
    except (requests.RequestException, ValueError, zipfile.BadZipFile, StopIteration) as exc:
        record.update(status='failed', error=str(exc))
    audit.append(record)
    (OUT/'audit.json').write_text(json.dumps(audit, indent=2))
    print(json.dumps(audit, indent=2), flush=True)


if __name__ == '__main__':
    main()
