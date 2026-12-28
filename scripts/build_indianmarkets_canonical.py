"""Build a canonical-layout minute dataset from the raw IndianMarkets_DataBackfill archive.

The FYERS-based data/canonical archive was lost in December 2026. This rebuilds stock
minutes only, from a different source, so it goes to its own root and never claims to
be the old dataset. Raw files are read, never modified, and no minute is filled in.
Prices before each split listed in config/indianmarkets-corrections.json are rescaled.
"""
import argparse
import json
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path
import shutil
import sys

import numpy as np
import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from scripts.build_canonical_data import COLS, clean_minutes, dump, sha

IST = 'Asia/Kolkata'
CORRECTIONS = Path(__file__).resolve().parents[1] / 'config/indianmarkets-corrections.json'
RESERVE = 2 * 1024**3
RAW_COLUMNS = dict(Date='timestamp', Open='open', High='high', Low='low', Close='close', Volume='volume')
SOURCE_ID = 5
POLICY = dict(version=1, source_ids={SOURCE_ID: 'IndianMarkets_DataBackfill (GitHub)'},
    invalid_rows='quarantine, never fill',
    duplicates='identical, or same volume with prices within 0.1%: keep first; otherwise quarantine',
    weekend_sessions='kept only when at least 300 minutes long (mock and disaster-recovery drills excluded)',
    price_adjustment='splits and selected demergers applied; see corrections in this manifest',
    corporate_action_certified=False, exchange_calendar_certified=False,
    warning='Not the FYERS-based dataset used by earlier backtests; do not compare results as if it were.')


def load_raw(path, start, end):
    frame = pd.read_parquet(path, columns=list(RAW_COLUMNS)).rename(columns=RAW_COLUMNS)
    stamps = pd.to_datetime(frame.timestamp)
    frame['timestamp'] = stamps.dt.tz_localize(IST) if stamps.dt.tz is None else stamps.dt.tz_convert(IST)
    return frame.loc[(frame.timestamp >= start) & (frame.timestamp < end + pd.Timedelta(days=1))]


def collapse_near_duplicates(frame):
    """The archive repeats whole days with openings that differ only by rounding."""
    frame = frame.sort_values('timestamp', kind='stable')
    grouped = frame.groupby('timestamp')[COLS]
    low, high = grouped.transform('min'), grouped.transform('max')
    near = (high.volume == low.volume) & ((high[COLS[:4]] / low[COLS[:4]] - 1) <= .001).all(axis=1)
    return frame.loc[~(near & frame.timestamp.duplicated())]


def correct(good, symbol, corrections):
    """Return (kept, removed) after dropping bad sessions and applying split factors."""
    days = good.index.normalize()
    reason = pd.Series('', index=good.index)
    minutes = pd.Series(1, index=good.index).groupby(days).transform('size')
    reason[(days.dayofweek >= 5) & (minutes < 300).to_numpy()] = 'short_weekend_session'
    for first, last in corrections['excluded'].get(symbol, []):
        reason[(days >= pd.Timestamp(first, tz=IST)) & (days <= pd.Timestamp(last, tz=IST))] = 'wrong_price_basis'
    removed = good.loc[reason.ne('')].assign(_reason=reason[reason.ne('')])
    kept = good.loc[reason.eq(''), COLS].copy()
    factor = np.ones(len(kept))
    for date, ratio in corrections['adjustments'].get(symbol, []):
        factor[kept.index < pd.Timestamp(date, tz=IST)] *= ratio
    kept[COLS[:4]] = kept[COLS[:4]].div(factor, axis=0).round(4)
    kept['volume'] = (kept.volume * factor).round().astype('int64')
    return kept, removed


def build_symbol(job):
    path, out, start, end, corrections = job
    symbol = path.stem
    if shutil.disk_usage(out).free < RESERVE:
        raise RuntimeError('Less than 2 GiB free; stopped before writing')
    raw = load_raw(path, start, end)
    unique = collapse_near_duplicates(raw)
    good, bad = clean_minutes(unique)
    good, removed = correct(good, symbol, corrections)
    bad = pd.concat([bad, removed]) if len(removed) else bad
    row = dict(symbol=symbol, raw_rows=len(raw), repeated_rows=len(raw) - len(unique),
        invalid_or_outside_window=int((bad._reason == 'invalid_or_outside_regular_window').sum()) if len(bad) else 0,
        conflicting_duplicates=int((bad._reason == 'conflicting_duplicate').sum()) if len(bad) else 0,
        excluded_sessions_rows=len(removed), rows=len(good))
    files = {}

    def save(relative, frame):
        target = out / relative
        target.parent.mkdir(parents=True, exist_ok=True)
        temp = target.with_suffix('.partial')
        # Byte-stream-split prices are about a quarter smaller than the default encoding.
        frame.to_parquet(temp, compression='zstd', compression_level=9, use_dictionary=False,
            column_encoding={c: 'BYTE_STREAM_SPLIT' for c in COLS[:4]})
        temp.replace(target)
        files[str(relative)] = dict(sha256=sha(target), rows=len(frame), first=str(frame.index.min()),
            last=str(frame.index.max()), source_id=SOURCE_ID)

    if len(bad):
        save(Path('quarantine/stocks') / f'{symbol}.parquet', bad)
    if len(good):
        good['_source_id'] = pd.Series(SOURCE_ID, index=good.index, dtype='uint8')
        for month, part in good.groupby(good.index.strftime('%Y-%m')):
            save(Path('stocks/minute') / symbol / f'{month}.parquet', part)
        daily = good.close.groupby(good.index.date).agg(['first', 'last', 'size'])
        opens = good.open.groupby(good.index.date).first()
        jumps = (opens / daily['last'].shift() - 1).abs()
        row.update(first=str(good.index.min()), last=str(good.index.max()), sessions=len(daily),
            sessions_under_90pct=int((daily['size'] < 338).sum()), overnight_jumps_over_25pct=int((jumps > .25).sum()),
            jump_dates=';'.join(str(d) for d in jumps.index[jumps > .25][:20]))
    return row, files, dict(file=path.name, sha256=sha(path))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--source', type=Path, default=Path('data/external/IndianMarkets_DataBackfill'))
    parser.add_argument('--out', type=Path, default=Path('data/canonical-indianmarkets'))
    parser.add_argument('--start', default='2021-01-01')
    parser.add_argument('--end', default='2025-12-31')
    parser.add_argument('--symbols', default='')
    parser.add_argument('--workers', type=int, default=4)
    args = parser.parse_args()
    manifest = args.out / 'manifest.json'
    if manifest.exists():
        parser.error(f'{manifest} already exists; choose a new --out')
    paths = sorted(args.source.glob('*.parquet'))
    if args.symbols:
        wanted = set(args.symbols.split(','))
        paths = [p for p in paths if p.stem in wanted]
    if not paths:
        parser.error('No source files found')
    args.out.mkdir(parents=True, exist_ok=True)
    start, end = (pd.Timestamp(d, tz=IST) for d in (args.start, args.end))
    corrections = json.loads(CORRECTIONS.read_text())
    rows, files, inputs = [], {}, []
    with ProcessPoolExecutor(args.workers) as pool:
        for i, (row, written, source) in enumerate(pool.map(build_symbol, [(p, args.out, start, end, corrections) for p in paths]), 1):
            rows.append(row)
            files.update(written)
            inputs.append(source)
            if i % 25 == 0 or i == len(paths):
                print(f'{i}/{len(paths)} stocks', flush=True)
    quality = args.out / 'stock-quality.csv'
    pd.DataFrame(rows).to_csv(quality, index=False)
    files['stock-quality.csv'] = dict(sha256=sha(quality), rows=len(rows))
    dump(manifest, dict(status='complete', scope='stock minutes only; no ETFs, fundamentals, indices or universe',
        start=args.start, end=args.end, policy=POLICY, corrections=corrections, inputs=inputs, files=files))
    print(f"Done: {len(rows)} stocks, {sum(r['rows'] for r in rows):,} rows")


if __name__ == '__main__':
    main()
