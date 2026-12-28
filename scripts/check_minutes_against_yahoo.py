"""Compare a minute dataset's daily closes with Yahoo to find split and scale errors.

Read-only. A constant ratio is harmless (Yahoo applied a later split); a step in the
ratio, or a day far away from its neighbours, needs a look. Yahoo can be wrong too.
"""
import argparse
from concurrent.futures import ProcessPoolExecutor, ThreadPoolExecutor
from pathlib import Path
import time

import pandas as pd
import requests

IST = 'Asia/Kolkata'
URL = 'https://query1.finance.yahoo.com/v8/finance/chart/{}.NS'


def yahoo_closes(symbol, start, end):
    params = dict(period1=int(start.timestamp()), period2=int(end.timestamp()), interval='1d')
    for attempt in range(4):
        try:
            reply = requests.get(URL.format(requests.utils.quote(symbol)), params=params,
                headers={'User-Agent': 'Mozilla/5.0'}, timeout=20)
            reply.raise_for_status()
            data = reply.json()['chart']['result'][0]
            days = pd.to_datetime(data['timestamp'], unit='s', utc=True).tz_convert(IST).tz_localize(None).normalize()
            closes = pd.Series(data['indicators']['quote'][0]['close'], index=days, dtype=float)
            return symbol, closes[~closes.index.duplicated()].dropna()
        except (requests.RequestException, KeyError, TypeError, IndexError, ValueError):
            time.sleep(1.5 * (attempt + 1))
    return symbol, None


def minute_closes(folder):
    closes = pd.concat(pd.read_parquet(p, columns=['close']).close for p in sorted(folder.glob('????-??.parquet')))
    daily = closes.groupby(closes.index.normalize()).last()
    daily.index = daily.index.tz_localize(None)
    return folder.name, daily


def findings(symbol, ours, yahoo):
    both = pd.DataFrame(dict(ours=ours, yahoo=yahoo)).dropna()
    both = both.loc[both.index.dayofweek < 5]
    ratio = both.ours / both.yahoo
    before = ratio.shift(1).rolling(5, min_periods=2).median()
    after = ratio[::-1].shift(1).rolling(5, min_periods=2).median()[::-1]
    lone = ((ratio / before - 1).abs() > .15) & ((ratio / after - 1).abs() > .15)
    rows = [dict(symbol=symbol, date=day.date(), kind='single_day', change=round(ratio[day] / before[day], 3))
        for day in ratio.index[lone]]
    ratio, both = ratio[~lone], both[~lone]
    before = ratio.shift(1).rolling(5, min_periods=2).median()
    after = ratio[::-1].rolling(5, min_periods=2).median()[::-1]
    step = after / before
    for day in ratio.index[((step - 1).abs() > .05) & ((ratio / ratio.shift() - 1).abs() > .05)]:
        i = both.index.get_loc(day)
        rows.append(dict(symbol=symbol, date=day.date(), kind='step', change=round(step[day], 3),
            our_return=round(both.ours.iloc[i] / both.ours.iloc[i - 1] - 1, 3),
            yahoo_return=round(both.yahoo.iloc[i] / both.yahoo.iloc[i - 1] - 1, 3)))
    return rows


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--data', type=Path, required=True)
    parser.add_argument('--start', default='2021-01-01')
    parser.add_argument('--renamed', default='', help='Comma-separated OLD=NEW Yahoo symbols')
    parser.add_argument('--out', type=Path, required=True, help='CSV of findings')
    args = parser.parse_args()
    if args.out.exists():
        parser.error(f'{args.out} already exists')
    renamed = dict(pair.split('=') for pair in args.renamed.split(',') if pair)
    folders = sorted(p for p in (args.data / 'stocks/minute').iterdir() if p.is_dir())
    with ProcessPoolExecutor(4) as pool:
        ours = dict(pool.map(minute_closes, folders, chunksize=8))
    start, end = pd.Timestamp(args.start, tz=IST), pd.Timestamp.now(tz=IST)
    with ThreadPoolExecutor(6) as pool:
        yahoo = dict(pool.map(lambda s: yahoo_closes(renamed.get(s, s), start, end), ours))
    rows, unchecked = [], []
    for symbol, closes in ours.items():
        reference = yahoo.get(renamed.get(symbol, symbol))
        if reference is None or len(reference.index.intersection(closes.index)) < 10:
            unchecked.append(symbol)
            continue
        rows += findings(symbol, closes, reference)
    pd.DataFrame(rows, columns=['symbol', 'date', 'kind', 'change', 'our_return', 'yahoo_return']).to_csv(args.out, index=False)
    sessions = pd.concat([pd.Series(1, c.index) for c in ours.values()]).groupby(level=0).sum()
    every = pd.concat([c for c in yahoo.values() if c is not None]).groupby(level=0).size()
    expected = every.index[every > .5 * len(ours)]
    print('Days Yahoo has but most of our stocks lack:', [str(d.date()) for d in expected if sessions.get(d, 0) < .5 * every[d]])
    print(f'{len(ours)} stocks, {len(rows)} findings, not checked: {unchecked}')


if __name__ == '__main__':
    main()
