"""Audit the frozen 2 ATR experiment against current FYERS-only source candles."""
import argparse
import hashlib
import json
from pathlib import Path
import sys

import numpy as np
import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from nifty_strategy.data import read_symbol
from scripts.repair_etf_daily import load, audit, bad_rows

COLS = ['open', 'high', 'low', 'close', 'volume']


def price_flags(frame):
    daily = frame.groupby(frame.index.normalize()).agg(open=('open', 'first'), close=('close', 'last'))
    ratio = daily.open / daily.close.shift()
    return pd.DataFrame({'date': daily.index, 'previous_close': daily.close.shift(),
                         'open': daily.open, 'ratio': ratio}).loc[(ratio - 1).abs().gt(.25)]


def invalid_count(frame):
    prices = frame[COLS[:4]]
    return int((~np.isfinite(frame[COLS]).all(axis=1) | prices.le(0).any(axis=1)
                | frame.volume.lt(0) | frame.high.lt(prices.max(axis=1))
                | frame.low.gt(prices.min(axis=1))).sum())


def raw_minutes(symbol, start, end):
    files = [p for p in sorted((Path('data/fyers/candles')/symbol).glob('*.parquet'))
             if str(start.date())[:7] <= p.stem <= str((end-pd.Timedelta(days=1)).date())[:7]]
    if not files:
        raise FileNotFoundError(f'No raw FYERS files for {symbol}')
    frame = pd.concat([pd.read_parquet(p) for p in files]).sort_index()
    return frame.loc[(frame.index >= start) & (frame.index < end)]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--out', type=Path, required=True)
    args = parser.parse_args()
    args.out.mkdir(parents=True, exist_ok=True)
    start, end = pd.Timestamp('2023-05-02', tz='Asia/Kolkata'), pd.Timestamp('2026-09-01', tz='Asia/Kolkata')
    source = Path('reports/full')
    etf_root = Path('data/fyers/etf_momentum_snapshots/2026-10-03-repair-network')
    manifest = json.loads((etf_root/'manifest.json').read_text())
    excluded_etfs = {'MOVALUE', 'HNGSNGBEES', 'GILT5YBEES', 'FMCGIETF', 'DIVOPPBEES'}
    etf_hashes = {s: h for s, h in manifest['hashes'].items() if s not in excluded_etfs}
    benchmark = load(etf_root/'NIFTY500/daily.csv')
    calendar = pd.DatetimeIndex(benchmark.loc[~bad_rows(benchmark), 'date'].unique()).sort_values()
    regular_calendar = calendar[(calendar.dayofweek < 5) & ~calendar.strftime('%Y-%m-%d').isin(['2024-11-01', '2025-10-21'])]
    sessions = regular_calendar[(regular_calendar >= start.tz_localize(None)) & (regular_calendar < end.tz_localize(None))].tz_localize('Asia/Kolkata')
    symbols = pd.read_csv('data/fyers/universe.csv').symbol.tolist()
    symbols = [s for s in symbols if s != 'DUMMYHEG']
    rows, discontinuities = [], []
    for i, symbol in enumerate(symbols, 1):
        row = dict(symbol=symbol, status='fail')
        try:
            raw = raw_minutes(symbol, start, end)
            cache_path = source/'execution/quality_reversion'/f'{symbol}.parquet'
            cached = pd.read_parquet(cache_path, columns=['timestamp', *COLS]).set_index('timestamp') if cache_path.exists() else None
            if cached is not None:
                cached = cached.loc[cached.index.ge(start) & cached.index.lt(end)]
            row['prepared_cache_available'] = cached is not None
            datasets = [('raw', raw)] + ([('cached', cached)] if cached is not None else [])
            for name, frame in datasets:
                counts = frame.groupby(frame.index.normalize()).size()
                expected = sessions[sessions >= frame.index.min().normalize()] if len(frame) else sessions
                counts = counts.reindex(expected, fill_value=0)
                row.update({f'{name}_rows': len(frame), f'{name}_invalid': invalid_count(frame),
                            f'{name}_duplicates': int(frame.index.duplicated().sum()),
                            f'{name}_first': str(frame.index.min()), f'{name}_last': str(frame.index.max()),
                            f'{name}_missing_sessions': int(counts.eq(0).sum()),
                            f'{name}_short_sessions': int((counts.gt(0) & counts.lt(375)).sum()),
                            f'{name}_minute_coverage': float(counts.clip(upper=375).sum()/(375*len(expected))) if len(expected) else 0.})
                flags = price_flags(frame)
                row[f'{name}_large_gap_flags'] = len(flags)
                discontinuities.extend(dict(symbol=symbol, source=name, **r) for r in flags.to_dict('records'))
            common = raw.index.intersection(cached.index) if cached is not None else raw.index[:0]
            different = ~np.isclose(raw.loc[common, COLS].to_numpy(), cached.loc[common, COLS].to_numpy() if cached is not None else raw.loc[common, COLS].to_numpy(),
                                    rtol=1e-7, atol=1e-6, equal_nan=True).all(axis=1)
            row.update(overlap_rows=len(common), changed_cached_rows=int(different.sum()),
                       cached_slots_missing_from_raw=len(cached.index.difference(raw.index)) if cached is not None else 0,
                       raw_slots_missing_from_cache=len(raw.index.difference(cached.index)) if cached is not None else 0,
                       first_changed=str(common[different][0]) if different.any() else '')
            fatal = raw.empty or any(row.get(k, 0) for k in ['raw_invalid', 'cached_invalid', 'raw_duplicates',
                                        'cached_duplicates', 'changed_cached_rows', 'raw_large_gap_flags', 'cached_large_gap_flags'])
            warn = row['raw_short_sessions'] or row['raw_missing_sessions'] or row['raw_slots_missing_from_cache']
            row['status'] = 'fail' if fatal else 'warn' if warn else 'ok'
        except (ValueError, FileNotFoundError, KeyError) as exc:
            row['error'] = str(exc)
        rows.append(row)
        if i % 25 == 0:
            pd.DataFrame(rows).to_csv(args.out/'stocks.csv', index=False)
            print(f'QA {i}/{len(symbols)} stocks', flush=True)
    pd.DataFrame(rows).to_csv(args.out/'stocks.csv', index=False)
    pd.DataFrame(discontinuities, columns=['symbol', 'source', 'date', 'previous_close', 'open', 'ratio']).to_csv(args.out/'price-discontinuities.csv', index=False)
    etfs = []
    for symbol, expected_hash in etf_hashes.items():
        path = etf_root/symbol/'daily.csv'
        frame = load(path)
        record = audit(frame, calendar[calendar < end.tz_localize(None)], end.tz_localize(None)-pd.Timedelta(days=1))
        record['hash_matches_original'] = hashlib.sha256(path.read_bytes()).hexdigest() == expected_hash
        indexed = frame.set_index('date')
        record['large_gap_flags'] = len(price_flags(indexed))
        record['symbol'] = symbol
        etfs.append(record)
    pd.DataFrame(etfs).to_csv(args.out/'etfs.csv', index=False)
    stretch_path = Path('reports/shared-50l-entry-stretch-v1/entry-stretch-audit.csv')
    stretches = pd.read_csv(stretch_path) if stretch_path.exists() else pd.DataFrame(columns=['stretch'])
    summary = dict(start=str(start), end='2026-08-31', stock_status_counts=pd.DataFrame(rows).status.value_counts().to_dict(),
                   stock_count=len(rows), etf_count=len(etfs), etf_hash_mismatches=sum(not r['hash_matches_original'] for r in etfs),
                   etf_invalid_rows=sum(r['invalid_rows'] for r in etfs), etf_missing_daily_rows=sum(r['missing_count'] for r in etfs),
                   stretch_rows=len(stretches), missing_stretch=int(stretches.stretch.isna().sum()),
                   original_stretch_cache_available=stretch_path.exists(),
                   calendar_basis='Original cached NIFTY500 calendar; not independently certified',
                   large_gap_flags='Review required; may be genuine market moves or corporate actions, not automatic repairs',
                   late_start='Observed start is not independently verified listing date',
                   fundamental_availability='Missing/stale skips veto; modeled publication dates remain a limitation')
    (args.out/'summary.json').write_text(json.dumps(summary, indent=2)+'\n')
    print(json.dumps(summary, indent=2), flush=True)


if __name__ == '__main__':
    main()
