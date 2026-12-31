"""Fill gaps in the minute dataset with real candles from a second source, as a new dataset.

Nothing is interpolated: a minute is added only when the second source has a traded candle
(volume above zero) for it. Existing candles always win. Both sources must agree on price
around a gap: the scale is measured from minutes they share in the nearest sessions, and a
gap whose two sides disagree is left empty and reported. Unchanged files are hard links.
"""
import argparse
from concurrent.futures import ProcessPoolExecutor
from fractions import Fraction
import json
from pathlib import Path
import shutil
import sys

import numpy as np
import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from scripts.build_canonical_data import COLS, clean_minutes, dump, sha
from scripts.build_indianmarkets_canonical import IST
from scripts.extend_minutes_with_rupeezy import link, load_rupeezy, months, save

SOURCE_ID = 6  # Upstox candles from the public Hugging Face copy.
RUPEEZY_ID = 4
SOURCES = {'5': 'IndianMarkets_DataBackfill (GitHub)', '4': 'Rupeezy', '6': 'Upstox (public Hugging Face copy)'}
RESERVE = 3 * 1024**3
NEAR = 5  # Sessions on each side of a gap that set the price scale.
SAME_SCALE = .005
MAX_HOLE = 10  # Older history is added only back to the first break longer than this many sessions.
# NSE closing auction: F&O stocks stopped trading at 15:15 until it moved to 15:30 on 7 December.
AUCTION_START, AUCTION_END = pd.Timestamp('2026-08-03', tz=IST), pd.Timestamp('2026-12-07', tz=IST)
AUCTION_CLOCK = 15 * 60 + 15
# Official NSE low and high (daily bhavcopy) for days with candles outside that range.
NSE_RANGE = {('JWL', '2021-04-27'): (16.50, 17.40)}
MIN_SHARED = 30  # Minutes both sources need in a session before it can set the scale.


def second_source(path):
    if not path.exists():
        return pd.DataFrame(columns=COLS, index=pd.DatetimeIndex([], tz=IST))
    good, _ = clean_minutes(pd.read_parquet(path))
    good = good.loc[good.volume > 0, COLS]
    good = good.astype({c: 'float64' for c in COLS[:4]}).round(2)  # Published in single precision.
    return good.loc[~good.index.duplicated()].sort_index()


def without_auction(frame):
    """Drop closing-auction prints: the existing data has none, and they are not continuous trading.

    A stock is in the auction when it hardly ever trades from 15:15 to 15:19 in that period.
    """
    recent = (frame.index >= AUCTION_START) & (frame.index < AUCTION_END)
    clock = frame.index.hour * 60 + frame.index.minute
    first = recent & (clock >= AUCTION_CLOCK) & (clock < AUCTION_CLOCK + 5)
    days = frame.index[recent].normalize().nunique()
    if not days or frame.index[first].normalize().nunique() > .1 * days:
        return frame
    return frame.loc[~(recent & (clock >= AUCTION_CLOCK))]


def unbroken_history(new, start, sessions):
    """Drop sessions older than the last long break before our own first session."""
    calendar = pd.Series(range(len(sessions)), index=sessions.sort_values())
    held = new.index.normalize().unique()
    held = held[held < start]
    places = calendar.reindex(held.append(pd.DatetimeIndex([start]))).dropna()
    breaks = places.index[places.diff() > MAX_HOLE + 1]
    return new.loc[new.index >= breaks[-1]] if len(breaks) else new


def outside_official_range(frame, symbol):
    bad = np.zeros(len(frame), bool)
    for (name, day), (low, high) in NSE_RANGE.items():
        if name == symbol:
            bad |= (frame.index.strftime('%Y-%m-%d') == day) & ((frame.high > high) | (frame.low < low)).to_numpy()
    return bad


def session_scale(old, new):
    """Per shared session: median of our price / their price, and how tightly the minutes agree."""
    both = old[['close']].join(new[['close']], how='inner', rsuffix='_new')
    ratio = both.close / both.close_new
    groups = ratio.groupby(ratio.index.normalize())
    scale = groups.median()
    spread = (ratio / scale.reindex(ratio.index.normalize()).to_numpy() - 1).abs()
    spread = spread.groupby(spread.index.normalize()).quantile(.9)
    enough = groups.size() >= MIN_SHARED
    return pd.DataFrame(dict(scale=scale, spread=spread))[enough & (spread <= SAME_SCALE)]


def tidy(scale):
    """Use the exact split ratio when the measured one is within 0.2% of it."""
    for value in (scale, 1 / scale):
        simple = Fraction(value).limit_denominator(10)
        if simple and abs(value / float(simple) - 1) <= .002:
            return float(simple) if value is scale else float(1 / simple)
    return scale


def gap_scale(scales, day):
    before = scales.scale[scales.index < day].iloc[-NEAR:]
    after = scales.scale[scales.index > day].iloc[:NEAR]
    sides = [float(s.median()) for s in (before, after) if len(s)]
    if not sides:
        return None, 'no_shared_sessions'
    if len(sides) == 2 and abs(sides[0] / sides[1] - 1) > SAME_SCALE:
        return None, f'scale_differs_{sides[0]:.4f}_{sides[1]:.4f}'
    return tidy(sides[0]), 'ok'


def rescale(frame, scale):
    frame = frame.copy()
    if scale != 1:
        frame[COLS[:4]] = (frame[COLS[:4]] * scale).round(4)
        frame['volume'] = frame.volume / scale
    frame['volume'] = frame.volume.round().astype('int64')
    return frame


def fill(old, new, source_id, sessions):
    """Return (added candles, one report row per session or month touched)."""
    if old.empty or new.empty:
        return pd.DataFrame(), []
    new = unbroken_history(new.loc[new.index.normalize().isin(sessions)], old.index[0].normalize(), sessions)
    scales = session_scale(old, new)
    held = set(old.index.normalize())
    fresh = new.loc[~new.index.isin(old.index)]
    added, rows = [], []
    for day, part in fresh.groupby(fresh.index.normalize()):
        whole = day not in held
        if whole:
            scale, status = gap_scale(scales, day)
        elif day in scales.index:
            scale, status = tidy(float(scales.scale[day])), 'ok'
        else:
            scale, status = None, 'session_prices_disagree'
        rows.append(dict(date=day.date(), kind='session' if whole else 'minutes', minutes=len(part),
            scale=scale, status=status, source=source_id))
        if scale is not None:
            added.append(rescale(part, scale).assign(_source_id=np.uint8(source_id)))
    return (pd.concat(added) if added else pd.DataFrame()), rows


def fill_symbol(job):
    base, base_files, out, symbol, donor, cache, dropped, sessions, preview = job
    if shutil.disk_usage(out).free < RESERVE:
        raise RuntimeError('Less than 3 GiB free; stopped. The base dataset was not changed.')
    relative = Path('stocks/minute') / symbol
    paths = {p.stem: p for p in sorted((base / relative).glob('????-??.parquet'))}
    old = pd.concat([pd.read_parquet(p) for p in paths.values()]).sort_index()
    bad = old.index.normalize().isin(pd.to_datetime(dropped).tz_localize(IST)) if dropped else np.zeros(len(old), bool)
    impossible = outside_official_range(old, symbol) & ~bad
    touched = set(old.index[bad | impossible].strftime('%Y-%m'))
    rows = [dict(date=d, kind='dropped', minutes=int(bad.sum()), status='wrong_price_scale') for d in dropped]
    rows += [dict(date=t.date(), kind='dropped', minutes=1, status='outside_nse_day_range') for t in old.index[impossible]]
    old = old.loc[~(bad | impossible)]
    sources = [(without_auction(second_source(donor)), SOURCE_ID)]
    if cache is not None:
        fresh, _, _ = load_rupeezy(cache[0], Path('/nonexistent'), symbol, cache[1])
        sources.append((fresh, RUPEEZY_ID))
    for new, source_id in sources:
        added, report = fill(old, new, source_id, sessions)
        rows += report
        if len(added):
            touched |= set(added.index.strftime('%Y-%m'))
            old = pd.concat([old, added]).sort_index()
    if old.index.has_duplicates:
        raise RuntimeError(f'Duplicate minutes for {symbol}')
    if preview:
        return {}, [dict(symbol=symbol, **r) for r in rows], sum(paths[m].stat().st_size for m in touched & set(paths))
    files = {}
    for month, path in paths.items():
        if month not in touched:
            key = str(relative / path.name)
            link(path, out / key)
            files[key] = base_files[key]
    for month, part in months(old.loc[old.index.strftime('%Y-%m').isin(touched)]):
        key = str(relative / f'{month}.parquet')
        ids = {str(i): int(n) for i, n in part._source_id.value_counts().items()}
        files[key] = dict(save(out / key, part), source_rows=ids)
    return files, [dict(symbol=symbol, **r) for r in rows], 0


def base_days(folder):
    return pd.DatetimeIndex(sorted({d for p in folder.glob('????-??.parquet')
        for d in pd.read_parquet(p, columns=['close']).index.normalize().unique()}))


def pairs(text):
    return dict(item.split('=') for item in text.split(',') if item)


def summarise(rows):
    summary = pd.DataFrame(rows)
    summary['result'] = summary.status.str.replace(r'_[\d.]+_[\d.]+$', '', regex=True)
    print(summary.groupby(['source', 'kind', 'result'], dropna=False).minutes.agg(['size', 'sum']).to_string())


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--base', type=Path, default=Path('data/canonical-2021-2026-v2'))
    parser.add_argument('--donor', type=Path, default=Path('data/external/huggingface-upstox-488771a/stocks'))
    parser.add_argument('--cache', type=Path, default=Path('runtime/rupeezy/paper-cache/stocks'))
    parser.add_argument('--renamed', default='ICICIPRULI=ICICILIFE', help='Comma-separated OLD=NEW symbols')
    parser.add_argument('--rupeezy-tail', default='VEDL,ICICIPRULI', help='Stocks to finish from the Rupeezy cache')
    parser.add_argument('--drop', default='BERGEPAINT=2023-09-21', help='Comma-separated SYMBOL=wrong day to replace')
    parser.add_argument('--days', default='2026-06-01,2026-06-02,2026-06-03', help='Sessions the whole base lacks')
    parser.add_argument('--out', type=Path, default=Path('data/canonical-2021-2026-v3'))
    parser.add_argument('--preview', action='store_true', help='Write only the report, to see what would change')
    parser.add_argument('--workers', type=int, default=4)
    args = parser.parse_args()
    if args.out.exists():
        parser.error(f'{args.out} exists; choose a new --out')
    manifest = json.loads((args.base / 'manifest.json').read_text())
    if manifest.get('status') != 'complete':
        parser.error('The base dataset is not complete')
    folders = sorted(p for p in (args.base / 'stocks/minute').iterdir() if p.is_dir())
    renamed, dropped, tail = pairs(args.renamed), pairs(args.drop), set(args.rupeezy_tail.split(','))
    args.out.mkdir(parents=True)
    files, rows, rewritten = {}, [], 0
    with ProcessPoolExecutor(args.workers) as pool:
        # A day counts as a session when at least a quarter of the stocks have it, so mock sessions stay out.
        counts = pd.Series(np.concatenate([d.to_numpy() for d in pool.map(base_days, folders)])).value_counts()
        sessions = pd.DatetimeIndex(counts.index[counts >= len(folders) / 4])
        sessions = sessions.tz_localize('UTC').tz_convert(IST) if sessions.tz is None else sessions
        sessions = sessions.union(pd.DatetimeIndex(args.days.split(',')).tz_localize(IST))
        jobs = []
        for folder in folders:
            symbol, name = folder.name, renamed.get(folder.name, folder.name)
            own = {k: v for k, v in manifest['files'].items() if k.startswith(f'stocks/minute/{symbol}/')}
            jobs.append((args.base, own, args.out, symbol, args.donor / f'{name}.parquet',
                (args.cache, name) if symbol in tail else None, [dropped[symbol]] if symbol in dropped else [], sessions, args.preview))
        for i, (written, report, size) in enumerate(pool.map(fill_symbol, jobs), 1):
            files.update(written)
            rows += report
            rewritten += size
            if i % 50 == 0 or i == len(jobs):
                print(f'{i}/{len(jobs)} stocks', flush=True)
    report = args.out / 'gap-fill-report.csv'
    pd.DataFrame(rows).to_csv(report, index=False)
    if args.preview:
        print(f'Preview only: about {rewritten / 1024**3:.2f} GiB of month files would be rewritten')
        summarise(rows)
        return
    files[report.name] = dict(sha256=sha(report), rows=len(rows))
    dump(args.out / 'manifest.json', dict(status='complete', scope=manifest['scope'], until=manifest.get('until'),
        base_manifest_sha256=sha(args.base / 'manifest.json'),
        donor_manifest_sha256=sha(args.donor.parent / 'manifest.json'),
        policy=dict(source_ids=SOURCES, precedence='existing candles first; Upstox, then Rupeezy, only for absent minutes',
            invalid_rows='never filled or interpolated; zero-volume candles are not added'), files=files))
    summarise(rows)
    print(f"Done: {sum(f['rows'] for k, f in files.items() if k.startswith('stocks/')):,} rows")


if __name__ == '__main__':
    main()
