"""Extend the replacement minute dataset with Rupeezy candles, as a new dataset.

The archive wins wherever it has a session; Rupeezy supplies only later sessions and
stocks the archive lacks. Overlapping closes decide the price basis: when Rupeezy has
since applied a split, the older archive prices are rescaled to match. A stock whose
overlap disagrees in any other way keeps its archive data and is reported. Rupeezy can
switch basis inside the overlap, so a mixed overlap is judged on its last sessions.
Unchanged files are hard links, so the new dataset needs little extra disk space.
"""
import argparse
from fractions import Fraction
import json
import os
from pathlib import Path
import shutil
import sys

import numpy as np
import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from scripts.build_canonical_data import COLS, clean_minutes, dump, sha
from scripts.build_indianmarkets_canonical import IST, RESERVE

SOURCE_ID = 4  # Same ID that data/canonical used for Rupeezy.
MIN_OVERLAP_SESSIONS = 10
LAST_SESSIONS = 5
# Rupeezy sessions on the wrong price scale, found by comparing neighbouring days.
BAD_SESSIONS = {'SPLPETRO': [('2023-01-02', '2023-01-05')]}


def false_spikes(quarantine):
    """Rupeezy follows a negative-volume minute with a matching false volume spike."""
    if not quarantine.exists():
        return []
    bad = pd.read_parquet(quarantine)
    dips = bad.loc[bad.dq_reason.str.contains('invalid_volume') & bad.volume.lt(0), 'timestamp']
    return pd.to_datetime(dips + 60, unit='s', utc=True).dt.tz_convert(IST)


def load_rupeezy(cache, history, symbol, ticker):
    """Join the paper-trading cache and the collector's monthly files for one stock."""
    # A renamed stock can have older candles under its old name.
    paths = [p for name in dict.fromkeys((symbol, ticker))
        for p in sorted((history / 'history-1m' / f'NSE_{name}').glob('*.parquet'))
        if not p.name.endswith('.quarantine.parquet')]
    saved = cache / f'{ticker}.parquet'
    if saved.exists():
        paths.append(saved)
    frames, rejected = [], 0
    for path in paths:
        good, bad = clean_minutes(pd.read_parquet(path))
        spikes = false_spikes(path.with_suffix('.quarantine.parquet'))
        frames.append(good.loc[~good.index.isin(spikes), COLS])
        rejected += len(bad) + int(good.index.isin(spikes).sum())
    if not frames:
        return pd.DataFrame(), [], 0
    joined = pd.concat(frames)
    joined = joined.loc[~joined.index.duplicated(keep='last')].sort_index()
    days = joined.index.normalize()
    for first, last in BAD_SESSIONS.get(symbol, []):
        bad = (days >= pd.Timestamp(first, tz=IST)) & (days <= pd.Timestamp(last, tz=IST))
        joined, days, rejected = joined.loc[~bad], days[~bad], rejected + int(bad.sum())
    return joined, paths, rejected


def price_basis(old_closes, new_closes):
    """Return (factor, reason): archive prices divided by factor match Rupeezy."""
    ratio = (old_closes / new_closes).dropna()
    if len(ratio) < MIN_OVERLAP_SESSIONS:
        return None, 'too_few_overlapping_sessions'
    middle = float(ratio.median())
    mixed = ''
    if ((ratio / middle - 1).abs() > .02).mean() > .1:
        ratio = ratio.iloc[-LAST_SESSIONS:]
        middle, mixed = float(ratio.median()), '_after_basis_change'
        if ((ratio / middle - 1).abs() > .02).any():
            return None, 'overlap_prices_inconsistent'
    if abs(middle - 1) <= .005:
        return 1., 'same_basis' + mixed
    simple = float(Fraction(middle).limit_denominator(5))
    if simple and abs(middle / simple - 1) <= .005 and abs(simple - 1) >= .1:
        return simple, 'later_split_applied' + mixed
    return None, 'unexplained_price_basis'


def daily_close(frame):
    return frame.close.groupby(frame.index.normalize()).last()


def link(source, target):
    target.parent.mkdir(parents=True, exist_ok=True)
    os.link(source, target)


def save(target, frame):
    target.parent.mkdir(parents=True, exist_ok=True)
    temp = target.with_suffix('.partial')
    frame.to_parquet(temp, compression='zstd', compression_level=9, use_dictionary=False,
        column_encoding={c: 'BYTE_STREAM_SPLIT' for c in COLS[:4]})
    temp.replace(target)
    return dict(sha256=sha(target), rows=len(frame), first=str(frame.index.min()), last=str(frame.index.max()))


def months(frame):
    return frame.groupby(frame.index.strftime('%Y-%m'))


def extend_symbol(base, base_files, out, symbol, fresh):
    relative = Path('stocks/minute') / symbol
    old_files = sorted((base / relative).glob('????-??.parquet'))
    files, row = {}, dict(symbol=symbol, added_rows=0, factor=1.)

    def keep_old(paths):
        for path in paths:
            key = str(relative / path.name)
            link(path, out / key)
            files[key] = base_files[key]

    if fresh.empty:
        keep_old(old_files)
        return files, dict(row, status='no_rupeezy_data')
    if not old_files:
        for month, part in months(fresh.assign(_source_id=np.uint8(SOURCE_ID))):
            key = str(relative / f'{month}.parquet')
            files[key] = dict(save(out / key, part), source_id=SOURCE_ID)
        return files, dict(row, status='rupeezy_only', added_rows=len(fresh))
    recent = pd.concat([pd.read_parquet(p) for p in old_files[-6:]])
    factor, reason = price_basis(daily_close(recent), daily_close(fresh))
    if factor is None:
        keep_old(old_files)
        return files, dict(row, status=reason, factor=None)
    later = fresh.loc[fresh.index.normalize() > recent.index.max().normalize()].assign(_source_id=np.uint8(SOURCE_ID))
    if factor == 1:
        keep_old(old_files)
    else:
        for path in old_files:
            frame = pd.read_parquet(path)
            frame[COLS[:4]] = (frame[COLS[:4]] / factor).round(4)
            frame['volume'] = (frame.volume * factor).round().astype('int64')
            key = str(relative / path.name)
            files[key] = dict(save(out / key, frame), source_id=5, rescaled_by=factor)
    if len(later):
        later['volume'] = later.volume.round().astype('int64')
        for month, part in months(later):
            key = str(relative / f'{month}.parquet')
            if key in files:  # The archive ended mid-month: write a joined file, never edit the link.
                part = pd.concat([pd.read_parquet(out / key), part])
                (out / key).unlink()
            files[key] = dict(save(out / key, part), source_id=SOURCE_ID)
    return files, dict(row, status=reason, factor=factor, added_rows=len(later))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--base', type=Path, default=Path('data/canonical-indianmarkets'))
    parser.add_argument('--cache', type=Path, default=Path('runtime/rupeezy/paper-cache/stocks'))
    parser.add_argument('--history', type=Path, default=Path('data/external/Rupeezy_DataBackfill'))
    parser.add_argument('--universe', type=Path, default=Path('config/nifty500.csv'))
    parser.add_argument('--renamed', default='', help='Comma-separated OLD=NEW Rupeezy symbols')
    parser.add_argument('--until', required=True, help='Last completed session to include, YYYY-MM-DD')
    parser.add_argument('--out', type=Path, default=Path('data/canonical-2021-2026'))
    args = parser.parse_args()
    if (args.out / 'manifest.json').exists():
        parser.error(f'{args.out} is already built; choose a new --out')
    base_manifest = json.loads((args.base / 'manifest.json').read_text())
    if base_manifest.get('status') != 'complete':
        parser.error('The base dataset is not complete')
    renamed = dict(pair.split('=') for pair in args.renamed.split(',') if pair)
    cutoff = pd.Timestamp(args.until, tz=IST) + pd.Timedelta(days=1)
    listed = {str(s).strip() for s in pd.read_csv(args.universe).symbol} - {'DUMMYHEG'}
    symbols = sorted(listed | {p.name for p in (args.base / 'stocks/minute').iterdir() if p.is_dir()})
    args.out.mkdir(parents=True, exist_ok=True)
    files, rows, inputs = {}, [], {}
    for i, symbol in enumerate(symbols, 1):
        if shutil.disk_usage(args.out).free < RESERVE:
            raise SystemExit('Less than 2 GiB free; stopped. Nothing in the base dataset was changed.')
        fresh, used, rejected = load_rupeezy(args.cache, args.history, symbol, renamed.get(symbol, symbol))
        if len(fresh):
            fresh = fresh.loc[fresh.index < cutoff]
        written, row = extend_symbol(args.base, base_manifest['files'], args.out, symbol, fresh)
        jumps = []
        if len(fresh):
            opens, closes = fresh.open.groupby(fresh.index.normalize()).first(), daily_close(fresh)
            gap = (opens / closes.shift() - 1).abs()
            jumps = [str(d.date()) for d in gap.index[gap > .25]]
        files.update(written)
        inputs.update({str(p): sha(p) for p in used})
        rows.append(dict(row, rupeezy_rejected=rejected, rupeezy_jumps_over_25pct=';'.join(jumps),
            last=str(fresh.index.max()) if len(fresh) else None))
        if i % 50 == 0 or i == len(symbols):
            print(f'{i}/{len(symbols)} stocks', flush=True)
    quality = args.out / 'extension-quality.csv'
    pd.DataFrame(rows).to_csv(quality, index=False)
    files['extension-quality.csv'] = dict(sha256=sha(quality), rows=len(rows))
    dump(args.out / 'manifest.json', dict(status='complete', scope=base_manifest['scope'], until=args.until,
        base_manifest_sha256=sha(args.base / 'manifest.json'), base_policy=base_manifest['policy'],
        corrections=base_manifest.get('corrections'),
        policy=dict(source_ids={'5': 'IndianMarkets_DataBackfill (GitHub)', '4': 'Rupeezy'},
            precedence='archive sessions first; Rupeezy only for later sessions and missing stocks',
            note='Candles that the paper-trading cache rejected were dropped before this build and are not quarantined here.'),
        inputs=inputs, files=files))
    print(pd.DataFrame(rows).status.value_counts().to_string())
    print(f"Done: {sum(f['rows'] for k, f in files.items() if k.startswith('stocks/')):,} rows")


if __name__ == '__main__':
    main()
