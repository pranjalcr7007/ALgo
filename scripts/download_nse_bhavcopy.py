"""Download NSE's official daily cash-market files into one parquet: every symbol, unadjusted prices, ISINs."""
import argparse
from concurrent.futures import ThreadPoolExecutor
import io
from pathlib import Path
import time
import zipfile

import pandas as pd
import requests

ROOT = 'https://nsearchives.nseindia.com/content'
UDIFF_FROM = pd.Timestamp('2024-07-08')
OLD = dict(SYMBOL='symbol', SERIES='series', ISIN='isin', OPEN='open', HIGH='high', LOW='low', CLOSE='close', TOTTRDQTY='volume')
NEW = dict(TckrSymb='symbol', SctySrs='series', ISIN='isin', OpnPric='open', HghPric='high', LwPric='low', ClsPric='close', TtlTradgVol='volume')


def url(day):
    if day >= UDIFF_FROM:
        return f'{ROOT}/cm/BhavCopy_NSE_CM_0_0_0_{day:%Y%m%d}_F_0000.csv.zip'
    month = day.strftime('%b').upper()
    return f'{ROOT}/historical/EQUITIES/{day:%Y}/{month}/cm{day:%d}{month}{day:%Y}bhav.csv.zip'


def fetch(job):
    """Return True when the day is stored, False when NSE has no file (a holiday)."""
    day, folder = job
    path = folder/f'{day:%Y-%m-%d}.zip'
    if path.exists():
        return True
    for attempt in range(5):
        try:
            response = requests.get(url(day), timeout=30, headers={'User-Agent': 'Mozilla/5.0'})
            if response.status_code == 404:
                return False
            response.raise_for_status()
            zipfile.ZipFile(io.BytesIO(response.content)).testzip()
            path.write_bytes(response.content)
            return True
        except (requests.RequestException, zipfile.BadZipFile):
            time.sleep(2**attempt)
    raise RuntimeError(f'Could not download {day:%Y-%m-%d}')


def parse(path):
    archive = zipfile.ZipFile(path)
    columns = NEW if pd.Timestamp(path.stem) >= UDIFF_FROM else OLD
    frame = pd.read_csv(archive.open(archive.namelist()[0]), usecols=list(columns)).rename(columns=columns)
    frame['date'] = pd.Timestamp(path.stem)
    return frame.loc[frame.series.isin(['EQ', 'BE'])]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--start', default='2018-01-01')
    parser.add_argument('--end', required=True)
    parser.add_argument('--folder', type=Path, default=Path('data/nse_bhavcopy'))
    args = parser.parse_args()
    args.folder.mkdir(parents=True, exist_ok=True)
    days = pd.bdate_range(args.start, args.end)
    with ThreadPoolExecutor(4) as pool:
        stored = list(pool.map(fetch, [(d, args.folder) for d in days]))
    print(f'{sum(stored)} sessions; no file on: {[str(d.date()) for d, ok in zip(days, stored) if not ok]}')
    table = pd.concat([parse(p) for p in sorted(args.folder.glob('*.zip'))], ignore_index=True)
    table.to_parquet(args.folder/'all.parquet', index=False)
    print(len(table), 'rows')


if __name__ == '__main__':
    main()
