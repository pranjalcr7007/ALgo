"""Strict combined-provider minute coverage selection; does not certify corporate actions."""
import json
import argparse
from pathlib import Path
import sys

import numpy as np
import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from nifty_strategy.data import read_symbol
from nifty_strategy.canonical import STOCK_MINUTES, UNIVERSE, ETF_DAILY


RAW = Path('/Volumes/Stuff/Movies/sockdata/external/IndianMarkets_DataBackfill')
LOCAL = Path('data/fyers/candles')
GAPS = Path('data/fyers/history-gapfill-2021-2026')
OUT = Path('reports/complete-history-2021-2026')
START = pd.Timestamp('2021-01-01', tz='Asia/Kolkata')
END = pd.Timestamp('2026-09-01', tz='Asia/Kolkata')


def legacy_combined(symbol, start=START):
    frames = []
    raw = RAW/f'{symbol}.parquet'
    if raw.exists():
        d = pd.read_parquet(raw, columns=['Date', 'Open', 'High', 'Low', 'Close', 'Volume'])
        d.columns = ['timestamp', 'open', 'high', 'low', 'close', 'volume']
        index = pd.DatetimeIndex(pd.to_datetime(d.pop('timestamp')))
        d.index = index.tz_localize('Asia/Kolkata') if index.tz is None else index.tz_convert('Asia/Kolkata')
        frames.append(d)
    for root in (LOCAL, GAPS):
        if (root/symbol).exists():
            try:
                frames.append(read_symbol(root, symbol, str(start.date()), '2026-08-31'))
            except FileNotFoundError:
                pass
    if not frames:
        raise FileNotFoundError(symbol)
    d = pd.concat(frames)
    d = d.loc[~d.index.duplicated(keep='last')].sort_index()
    return d.loc[(d.index >= start) & (d.index < END)]


def combined(symbol, start=START):
    return read_symbol(STOCK_MINUTES, symbol, str(start.date()), str((END-pd.Timedelta(days=1)).date()))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--min-minute-coverage', type=float, default=1.)
    parser.add_argument('--out', type=Path, default=OUT)
    args = parser.parse_args()
    if not 0 < args.min_minute_coverage <= 1:
        parser.error('Coverage must be in (0, 1]')
    out = args.out
    out.mkdir(parents=True, exist_ok=True)
    u = pd.read_csv(UNIVERSE)
    benchmark = pd.read_csv(ETF_DAILY/'NIFTY500/daily.csv')
    sessions = pd.DatetimeIndex(pd.to_datetime(benchmark.date)).tz_localize('Asia/Kolkata').normalize()
    sessions = sessions[(sessions >= START) & (sessions < END) & (sessions.dayofweek < 5)]
    special = pd.DatetimeIndex(pd.to_datetime(['2021-11-04', '2022-10-24', '2024-11-01', '2025-10-21'])).tz_localize('Asia/Kolkata')
    sessions = sessions.difference(special)
    rows = []
    for i, symbol in enumerate(u.symbol, 1):
        r = dict(symbol=symbol, status='excluded', reason='')
        try:
            if symbol == 'DUMMYHEG':
                raise ValueError('placeholder_symbol')
            d = combined(symbol)
            if d.empty:
                raise ValueError('no_candles_in_range')
            clock = d.index.hour*60+d.index.minute
            d = d.loc[(clock >= 555) & (clock <= 929) & (d.index.second == 0)]
            d = d.loc[d.index.normalize().isin(sessions)]
            if d.empty:
                raise ValueError('no_regular_session_candles')
            values = d[['open', 'high', 'low', 'close', 'volume']].to_numpy()
            valid = np.isfinite(values).all(axis=1) & (values[:, :4] > 0).all(axis=1) & (values[:, 4] >= 0)
            valid &= d.high.ge(d[['open', 'close', 'low']].max(axis=1)).to_numpy()
            valid &= d.low.le(d[['open', 'close', 'high']].min(axis=1)).to_numpy()
            invalid = int((~valid).sum())
            first = d.index.min().normalize()
            # A late start is an observed availability boundary, not a verified IPO date.
            expected = sessions[sessions >= first]
            counts = d.groupby(d.index.normalize()).size().reindex(expected, fill_value=0)
            missing = int(counts.eq(0).sum())
            short = int(((counts > 0) & (counts != 375)).sum())
            minute_coverage = float(counts.clip(upper=375).sum()/(375*len(expected))) if len(expected) else 0.
            absent = counts.eq(0).to_numpy()
            longest = current = 0
            for value in absent:
                current = current+1 if value else 0
                longest = max(longest, current)
            r.update(first=str(d.index.min()), last=str(d.index.max()), invalid_bars=invalid,
                     missing_sessions=missing, incomplete_sessions=short,
                     late_start=bool(first > sessions.min()), expected_sessions=len(expected),
                     availability_boundary_verified=False)
            r.update(minute_coverage=minute_coverage, longest_missing_session_run=longest)
            issues = []
            if invalid:
                issues.append('invalid_ohlcv')
            if missing and args.min_minute_coverage == 1:
                issues.append('missing_regular_sessions')
            if short and args.min_minute_coverage == 1:
                issues.append('incomplete_regular_sessions')
            if minute_coverage < args.min_minute_coverage:
                issues.append('below_minute_coverage_threshold')
            if longest > 5:
                issues.append('more_than_5_consecutive_missing_sessions')
            if len(expected) < 262:
                issues.append('insufficient_observed_history')
            r.update(status='excluded' if issues else 'eligible', reason='|'.join(issues))
        except Exception as exc:
            r['reason'] = str(exc)
        rows.append(r)
        if i % 20 == 0:
            pd.DataFrame(rows).to_csv(out/'stock-dq.csv', index=False)
            print(f'Audited {i}/{len(u)}; eligible {sum(x["status"] == "eligible" for x in rows)}', flush=True)
    result = pd.DataFrame(rows)
    result.to_csv(out/'stock-dq.csv', index=False)
    u.loc[u.symbol.isin(result.loc[result.status.eq('eligible'), 'symbol'])].to_csv(out/'universe.csv', index=False)
    (out/'selection.json').write_text(json.dumps(dict(start='2021-01-01', end='2026-08-31',
        counts=result.status.value_counts().to_dict(), source_priority=[str(RAW), str(LOCAL), str(GAPS)],
        min_minute_coverage=args.min_minute_coverage,
        criteria='No invalid OHLCV; minimum minute coverage after observed start; no >5-session gaps; at least 262 sessions.',
        caveats=['Benchmark calendar is cached, not externally revalidated.', 'Late availability is not verified listing history.',
                 'Four weekday Muhurat dates excluded from regular-session completeness, based on NSE circulars.',
                 'No corporate-action consistency certification; current-universe and selection survivorship bias.',
                 'Full-period completeness selection uses future availability; not a point-in-time universe.']), indent=2))
    print(result.status.value_counts().to_dict(), flush=True)


if __name__ == '__main__':
    main()
