"""Download split-adjusted daily NSE bars from Yahoo into one parquet per symbol (resumable)."""
import argparse
from pathlib import Path
import time

import pandas as pd
import requests

HOST = 'https://query1.finance.yahoo.com/v8/finance/chart/'


def parse(payload):
    result = payload['chart']['result'][0]
    quote = result['indicators']['quote'][0]
    index = pd.to_datetime(result['timestamp'], unit='s', utc=True).tz_convert('Asia/Kolkata').normalize().tz_localize(None)
    frame = pd.DataFrame({k: quote[k] for k in ('open', 'high', 'low', 'close', 'volume')}, index=index, dtype=float)
    frame.index.name = 'date'
    return frame.dropna()[lambda f: ~f.index.duplicated(keep='last')]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--universe', type=Path, default=Path('config/nifty500.csv'))
    parser.add_argument('--out', type=Path, default=Path('data/yahoo_daily'))
    parser.add_argument('--start', default='2018-01-01')
    parser.add_argument('--end', default=None, help='exclusive; default today')
    parser.add_argument('--symbols', nargs='*', help='e.g. RELIANCE, or ^CRSLDX for the Nifty 500 index')
    args = parser.parse_args()
    args.out.mkdir(parents=True, exist_ok=True)
    begin = int(pd.Timestamp(args.start, tz='Asia/Kolkata').timestamp())
    end = int((pd.Timestamp(args.end, tz='Asia/Kolkata') if args.end else pd.Timestamp.now('Asia/Kolkata').normalize()).timestamp())
    failed = []
    for symbol in args.symbols or pd.read_csv(args.universe).symbol.tolist()+['^CRSLDX']:
        path = args.out/f'{symbol}.parquet'
        if path.exists():
            continue
        ticker = symbol if symbol.startswith('^') else symbol+'.NS'
        for attempt in range(4):
            try:
                response = requests.get(HOST+requests.utils.quote(ticker), timeout=30, headers={'User-Agent': 'Mozilla/5.0'},
                    params=dict(period1=begin, period2=end, interval='1d', events='split'))
                if response.status_code == 404:
                    failed.append((symbol, 'not found'))
                    break
                response.raise_for_status()
                parse(response.json()).to_parquet(path)
                break
            except (requests.RequestException, KeyError, TypeError, IndexError) as error:
                if attempt == 3:
                    failed.append((symbol, type(error).__name__))
                time.sleep(2**attempt)
        time.sleep(.15)
    print(f'{len(list(args.out.glob("*.parquet")))} files; failed: {failed}')


if __name__ == '__main__':
    main()
