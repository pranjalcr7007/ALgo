"""Official daily Nifty/VIX history for point-in-time hedge signals."""
import argparse
import hashlib
import json
import sys
from pathlib import Path

import numpy as np
import pandas as pd
import requests

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from nifty_strategy.fyers import history

OUT = ROOT/'data/external/tactical-hedge-2024/benchmarks'


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--source', choices=['nse', 'fyers'], default='nse')
    args = parser.parse_args()
    OUT.mkdir(parents=True, exist_ok=True)
    audit = []
    for name, symbol in [('NIFTY50', 'NSE:NIFTY50-INDEX'), ('INDIAVIX', 'NSE:INDIAVIX-INDEX')]:
        frames = []
        for year in (2022, 2023, 2024, 2025, 2026):
            file = OUT/f'{name}-{year}.csv'
            if not file.exists():
                if args.source == 'fyers':
                    candles = history(dict(symbol=symbol, resolution='D', date_format='1',
                                           range_from=f'{year}-01-01', range_to=f'{year}-12-31', cont_flag='1'))
                    frame = pd.DataFrame(candles, columns=['timestamp', 'open', 'high', 'low', 'close', 'volume'])
                    frame['date'] = pd.to_datetime(frame.pop('timestamp'), unit='s', utc=True).dt.tz_convert('Asia/Kolkata').dt.tz_localize(None).dt.normalize()
                else:
                    index = 'NIFTY 50' if name == 'NIFTY50' else 'INDIA VIX'
                    url = 'https://niftyindices.com/BackPage/getHistoricaldatatabletoString'
                    params = dict(name=index, startDate=f'01-Jan-{year}', endDate='31-Aug-2026' if year == 2026 else f'31-Dec-{year}', indexName=index)
                    response = requests.post(url, json={'cinfo': str(params)},
                        headers={'User-Agent':'Mozilla/5.0', 'Referer':'https://niftyindices.com/reports/historical-data'}, timeout=30)
                    response.raise_for_status()
                    data = response.json()
                    (OUT/f'{name}-{year}-source.json').write_text(json.dumps(dict(url=url, params=params, data=data), indent=2))
                    frame = pd.DataFrame(data).rename(columns={'HistoricalDate':'date', 'OPEN':'open', 'HIGH':'high', 'LOW':'low', 'CLOSE':'close'})
                    frame['date'] = pd.to_datetime(frame.date, format='%d %b %Y')
                    frame[['open', 'high', 'low', 'close']] = frame[['open', 'high', 'low', 'close']].apply(pd.to_numeric, errors='raise')
                    frame['volume'] = 0  # Index volume is not supplied and is not an execution input.
                    frame = frame[['date', 'open', 'high', 'low', 'close', 'volume']]
                frame.to_csv(file, index=False)
            frame = pd.read_csv(file)
            frame['date'] = pd.to_datetime(frame.date)
            prices = frame[['open', 'high', 'low', 'close']]
            if (frame.date.duplicated().any() or frame.empty or not np.isfinite(prices).all().all()
                    or (prices <= 0).any().any() or (frame.high < prices.max(axis=1)).any()
                    or (frame.low > prices.min(axis=1)).any()):
                raise ValueError(f'{name} {year}: invalid daily index data')
            frames.append(frame)
            audit.append(dict(symbol=symbol, source=args.source, file=str(file.relative_to(ROOT)), rows=len(frame),
                              sha256=hashlib.sha256(file.read_bytes()).hexdigest()))
            print(name, year, len(frame), 'valid OHLC rows', flush=True)
        pd.concat(frames).sort_values('date').to_csv(OUT/f'{name}.csv', index=False)
    (OUT/'audit.json').write_text(json.dumps(audit, indent=2))


if __name__ == '__main__':
    main()
