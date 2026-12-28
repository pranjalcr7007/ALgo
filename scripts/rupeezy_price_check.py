"""Check the saved paper trading prices against NSE's official daily files. Read-only; no broker requests.

Stocks: missing sessions, price jumps NSE does not show, differences from NSE, how many
complete days the support rule can use, and whether older history changes recent buy
signals. ETFs: gaps and closes in the 262 sessions the ranking needs, and the ranking
from the saved closes beside the ranking from NSE's closes.
"""
import argparse
from concurrent.futures import ProcessPoolExecutor, ThreadPoolExecutor
from dataclasses import replace
import io
import json
from pathlib import Path
import sys
import time
import zipfile

import numpy as np
import pandas as pd
import requests

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT), str(ROOT/'scripts')]
from nifty_strategy.config import load_config
from nifty_strategy.etf_rotation import rank_at, validate_daily
from nifty_strategy.strategy import TZ, resample_closed, signals
from nifty_strategy.support_resistance import SRSettings, build_level_book
from rupeezy_paper import CACHE, paper_calendar

NSE = 'https://nsearchives.nseindia.com/content/cm/BhavCopy_NSE_CM_0_0_0_{:%Y%m%d}_F_0000.csv.zip'
COLUMNS = dict(TckrSymb='symbol', SctySrs='series', OpnPric='open', HghPric='high', LwPric='low', ClsPric='close', TtlTradgVol='volume')
RENAMED = dict(ICICILIFE='ICICIPRULI')  # New name: old name in NSE's files.
STEP = .05  # A daily move this different from NSE's is a scale change, not noise.


def official(days, folder):
    folder.mkdir(parents=True, exist_ok=True)

    def one(day):
        path = folder/f'{day:%Y-%m-%d}.zip'
        for attempt in range(4):
            try:
                if not path.exists():
                    reply = requests.get(NSE.format(day), timeout=30, headers={'User-Agent': 'Mozilla/5.0'})
                    if reply.status_code == 404:
                        return None
                    reply.raise_for_status()
                    zipfile.ZipFile(io.BytesIO(reply.content)).testzip()
                    path.write_bytes(reply.content)
                archive = zipfile.ZipFile(path)
                frame = pd.read_csv(archive.open(archive.namelist()[0]), usecols=list(COLUMNS)).rename(columns=COLUMNS)
                return frame.loc[frame.series.isin(['EQ', 'BE'])].assign(date=day)
            except (requests.RequestException, zipfile.BadZipFile):
                time.sleep(2**attempt)
        raise RuntimeError(f'NSE file unavailable: {day.date()}')

    with ThreadPoolExecutor(4) as pool:
        frames = list(pool.map(one, days))
    print('NSE has no file for:', [str(d.date()) for d, f in zip(days, frames) if f is None])
    return pd.concat([f for f in frames if f is not None], ignore_index=True)


def reference(table, symbol):
    rows = table.loc[table.symbol.isin([symbol, RENAMED.get(symbol, symbol)])]
    return rows.sort_values(['date', 'series']).drop_duplicates('date', keep='last').set_index('date')


def steps(ours, theirs):
    """Days whose close-to-close move differs from NSE's unadjusted move, and what that means."""
    both = pd.DataFrame(dict(ours=ours, nse=theirs)).dropna()
    # Compared only across the same pair of days, so gaps cannot look like steps.
    move, raw = both.ours/both.ours.shift(), both.nse/both.nse.shift()
    rows = []
    for day in both.index[((move/raw-1).abs() > STEP) | (raw < .75) | (move < .75) | (move > 1.33)]:
        same = abs(move[day]/raw[day]-1) <= STEP
        kind = ('split_not_adjusted_or_real_move' if same else
            'adjusted_split' if (raw[day] < .85 or raw[day] > 1.25) and .8 < move[day] < 1.25 else 'wrong_scale_change')
        rows.append(dict(date=str(day.date()), kind=kind, our_move=round(float(move[day]), 3), nse_move=round(float(raw[day]), 3)))
    return rows


def buys(minutes, config, last):
    rows = signals(minutes, config)
    return rows.loc[rows.index >= last, 'buy'], rows.iloc[-1]


def check_stock(job):
    symbol, path, nse, sessions, config = job
    result = dict(symbol=symbol)
    try:
        frame = pd.read_parquet(path)
        frame.index = frame.index.tz_convert(TZ)
        day = frame.index.tz_localize(None).normalize()
        groups = frame.groupby(day)
        daily = groups.agg(dict(open='first', high='max', low='min', close='last', volume='sum'))
        counts = groups.size().reindex(sessions, fill_value=0)
        missing = [d for d in sessions if counts[d] == 0]
        result.update(first=str(daily.index[0].date()), last=str(frame.index[-1]), sessions=len(daily),
            missing_since_start=[str(d.date()) for d in missing if d >= daily.index[0]],
            missing_last_60=int((counts.iloc[-60:] == 0).sum()), missing_last_120=int((counts.iloc[-120:] == 0).sum()),
            thin_days_last_60=int((counts.iloc[-60:] < 300).sum()))
        found = steps(daily.close, nse.close)
        result['steps'] = found
        bad = [r for r in found if r['kind'] != 'adjusted_split']
        result['sessions_since_bad_step'] = int((sessions >= bad[-1]['date']).sum()) if bad else None
        # Same scale as NSE after the latest split, so prices can be compared directly.
        clean_from = pd.Timestamp(found[-1]['date']) if found else daily.index[0]
        both = daily.join(nse[['high', 'low', 'close', 'volume']].add_suffix('_nse'), how='inner').iloc[-60:]
        both = both.loc[both.index >= clean_from]
        close = both.close/both.close_nse-1
        result.update(compared=len(both), last_close_diff=float(close.iloc[-1]), worst_close_diff=float(close.abs().max()),
            worst_close_day=str(close.abs().idxmax().date()), days_close_off_2pct=int((close.abs() > .02).sum()),
            high_above_nse=float((both.high/both.high_nse-1).max()), low_below_nse=float((1-both.low/both.low_nse).max()),
            volume_ratio=float((both.volume/both.volume_nse).median()), volume_ratio_low=float((both.volume/both.volume_nse).min()))
        hourly = resample_closed(frame, 60)
        full = resample_closed(frame, 375)
        full_days = full.index.tz_localize(None).normalize()
        expected = 7*60
        result.update(hour_bars_last_60=float((hourly.index >= sessions[-60].tz_localize(TZ)).sum()/expected),
            full_days_last_60=int((full_days >= sessions[-60]).sum()), full_days_last_120=int((full_days >= sessions[-120]).sum()),
            last_full_day=str(full_days[-1].date()) if len(full) else None)
        last = sessions[-20].tz_localize(TZ)
        with np.errstate(all='ignore'):
            whole, row = buys(frame, config, last)
            recent, _ = buys(frame.loc[frame.index >= sessions[-60].tz_localize(TZ)], config, last)
        whole, recent = whole.align(recent, fill_value=False)
        result.update(buys_last_20=int(whole.sum()), buys_changed_by_old_history=int((whole != recent).sum()),
            rsi=float(row.rsi), direction=int(row.direction), liquid=bool(row.turnover > config.min_turnover))
        zone = build_level_book(frame, SRSettings()).nearest(frame.index[-1]+pd.Timedelta(minutes=1), float(frame.close.iloc[-1]), 'support')
        result.update(support=None if zone is None else round(zone.upper/float(frame.close.iloc[-1])-1, 4),
            support_calculated=None if zone is None else str(zone.available_at.date()))
    except Exception as exc:
        result['error'] = f'{type(exc).__name__}: {exc}'
    return result


def check_etfs(catalog, table, sessions):
    saved, nse, rows = {}, {}, []
    for symbol, item in catalog['etfs'].items():
        saved[symbol] = validate_daily(pd.read_csv(item['path']))
        theirs = reference(table, symbol)[['open', 'high', 'low', 'close', 'volume']].astype(float)
        nse[symbol] = theirs
        window = sessions[-262:]
        ours = saved[symbol].close.reindex(window)
        start = max(window[0], saved[symbol].index[0])
        diff = (ours/theirs.close.reindex(window)-1).dropna()
        rows.append(dict(symbol=symbol, sessions=int(ours.notna().sum()), missing=[str(d.date()) for d in window[(window >= start) & ours.isna()]],
            compared=len(diff), days_off_1pct={str(d.date()): round(v, 4) for d, v in diff[diff.abs() > .01].items()},
            last_diff=float(diff.iloc[-1]), steps=steps(saved[symbol].close, theirs.close)))
    ranks = {}
    for name, frames in (('saved', saved), ('nse', nse)):
        ranked = []
        for symbol in frames:
            try:
                row = rank_at(frames, sessions[-1], sessions, universe=[symbol])[0][0]
            except ValueError as exc:
                row = dict(symbol=symbol, status=str(exc))
            ranked.append(row)
        ranks[name] = dict(top=[(r['symbol'], round(r['score'], 2), bool(r['entry_gate'])) for r in
            sorted((r for r in ranked if r['status'] == 'eligible'), key=lambda r: -r['score'])[:10]],
            not_ranked={r['symbol']: r['status'] for r in ranked if r['status'] != 'eligible'})
    return rows, ranks


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--cache', type=Path, default=CACHE)
    parser.add_argument('--nse', type=Path, default=ROOT/'runtime/rupeezy/nse-daily', help='Folder for NSE files')
    parser.add_argument('--out', type=Path, default=ROOT/'runtime/rupeezy/price-check.json')
    parser.add_argument('--end', help='Last finished session; default: the newest one saved')
    parser.add_argument('--workers', type=int, default=4)
    args = parser.parse_args()
    catalog = json.loads((args.cache/'catalog.local.json').read_text())
    days = paper_calendar().sessions
    end = pd.Timestamp(args.end or max(pd.Timestamp(i['last']).tz_localize(None).normalize() for i in catalog['etfs'].values()))
    sessions = days[days <= end][-300:]
    table = official(sessions, args.nse)
    config = replace(load_config(ROOT/'config/support-only-quality-reversion.json'), fundamental_screen='none')
    jobs = [(s, i['path'], reference(table, s), sessions, config) for s, i in catalog['stocks'].items()]
    with ProcessPoolExecutor(args.workers) as pool:
        stocks = list(pool.map(check_stock, jobs, chunksize=4))
    etfs, ranks = check_etfs(catalog, table, sessions)
    args.out.write_text(json.dumps(dict(end=str(end.date()), stocks=stocks, etfs=etfs, ranks=ranks), indent=1))
    frame = pd.DataFrame(stocks)
    print(f'{len(stocks)} stocks, {len(etfs)} ETFs. Details: {args.out}')
    errors = frame.loc[frame.error.notna(), ['symbol', 'error']].values.tolist() if 'error' in frame else []
    print('Errors:', errors)
    print(frame.describe().T[['count', 'min', '50%', 'max']].round(4).to_string())
    for name in ('support_calculated', 'last_full_day', 'full_days_last_60', 'missing_last_60'):
        print(name, frame[name].value_counts(dropna=False).head(8).to_dict())
    print('Old history changes a recent buy signal:', frame.loc[frame.buys_changed_by_old_history > 0, 'symbol'].tolist())
    print('Wrong scale changes:', {r['symbol']: [s for s in r['steps'] if s['kind'] != 'adjusted_split']
        for r in stocks if any(s['kind'] != 'adjusted_split' for s in r.get('steps', []))})
    print('Missing days, most common:', pd.Series([d for r in stocks for d in r.get('missing_since_start', [])], dtype=object).value_counts().head(8).to_dict())
    print('ETF problems:', [r for r in etfs if r['missing'] or r['days_off_1pct'] or r['steps']])
    print('ETF ranking:', json.dumps(ranks, indent=1))


if __name__ == '__main__':
    main()
