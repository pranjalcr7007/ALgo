"""Download missing FYERS sessions and refetch discontinuous histories into a new cache."""
import argparse
import json
from pathlib import Path
import sys

import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from nifty_strategy.fyers import download_fyers, history
from scripts.qa_stretch_inputs import raw_minutes

QA = Path('reports/qa-original-2atr-2023-2026-v1')
OUT = Path('data/fyers/stretch-repair-2026-10-05')


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--etf-warmup-only', action='store_true')
    args = parser.parse_args()
    OUT.mkdir(parents=True, exist_ok=True)
    universe = pd.read_csv('data/fyers/universe.csv')
    dq = pd.read_csv(QA/'stocks.csv')
    benchmark = pd.read_csv('data/fyers/etf_momentum_snapshots/2026-10-03-repair-network/NIFTY500/daily.csv')
    sessions = pd.DatetimeIndex(pd.to_datetime(benchmark.date)).tz_localize('Asia/Kolkata')
    sessions = sessions[(sessions.dayofweek < 5) & ~sessions.strftime('%Y-%m-%d').isin(['2024-11-01', '2025-10-21'])]
    start, end = pd.Timestamp('2023-05-02', tz='Asia/Kolkata'), pd.Timestamp('2026-09-01', tz='Asia/Kolkata')
    flagged = set(dq.loc[dq.raw_large_gap_flags.gt(0) | dq.raw_invalid.gt(0) | dq.raw_duplicates.gt(0), 'symbol'])
    plan, errors = [], []
    for row in dq.itertuples():
        if row.symbol in flagged:
            plan.append(dict(symbol=row.symbol, start='2023-05-02', end='2026-08-31', reason='refetch entire discontinuous history'))
        elif row.raw_missing_sessions > 0:
            frame = raw_minutes(row.symbol, start, end)
            expected = sessions[(sessions >= frame.index.min().normalize()) & (sessions < end)]
            missing = expected.difference(frame.index.normalize().unique())
            windows = []
            for stamp in missing:
                left, right = stamp-pd.Timedelta(days=1), stamp+pd.Timedelta(days=1)
                if windows and (left-windows[-1][1]).days <= 7:
                    windows[-1] = (windows[-1][0], right)
                else:
                    windows.append((left, right))
            plan.extend(dict(symbol=row.symbol, start=str(a.date()), end=str(b.date()), reason='missing observed-era sessions with overlap') for a, b in windows)
    (OUT/'plan.json').write_text(json.dumps(plan, indent=2)+'\n')
    for i, request in enumerate([] if args.etf_warmup_only else plan, 1):
        print(f'Repair {i}/{len(plan)}: {request}', flush=True)
        try:
            download_fyers(OUT, universe.loc[universe.symbol.eq(request['symbol'])], request['start'], request['end'])
        except PermissionError:
            raise
        except (RuntimeError, ValueError) as exc:
            errors.append(dict(**request, error=str(exc)))
            (OUT/'repair-errors.json').write_text(json.dumps(errors, indent=2)+'\n')
    # Fresh daily observations for ETF discontinuities are evidence, not replacements until reconciled.
    etfs = pd.read_csv(QA/'etfs.csv')
    for symbol in etfs.loc[etfs.large_gap_flags.gt(0), 'symbol']:
        folder = OUT/'etf-evidence'/symbol
        folder.mkdir(parents=True, exist_ok=True)
        original = pd.read_csv(Path('data/fyers/etf_momentum_snapshots/2026-10-03-repair-network')/symbol/'daily.csv')
        earliest = str(pd.to_datetime(original.date).min().date())
        years = range(pd.Timestamp(earliest).year, 2024) if args.etf_warmup_only else range(2023, 2027)
        for year in years:
            target = folder/f'warmup-{year}.csv' if args.etf_warmup_only else folder/f'{year}.csv'
            if target.exists():
                continue
            left, right = (max(f'{year}-01-01', earliest), min(f'{year}-12-31', '2023-05-01')) if args.etf_warmup_only else (max(f'{year}-01-01', '2023-05-02'), min(f'{year}-12-31', '2026-08-31'))
            if left > right:
                continue
            try:
                rows = history(dict(symbol=f'NSE:{symbol}-EQ', resolution='D', date_format='1', range_from=left, range_to=right, cont_flag='1'))
                frame = pd.DataFrame(rows, columns=['timestamp','open','high','low','close','volume'])
                frame['date'] = pd.to_datetime(frame.pop('timestamp'), unit='s', utc=True).dt.tz_convert('Asia/Kolkata').dt.tz_localize(None).dt.normalize()
                frame.to_csv(target, index=False)
                print(f'ETF evidence {symbol} {year}: {len(frame)} rows', flush=True)
            except (RuntimeError, ValueError) as exc:
                errors.append(dict(symbol=symbol, year=year, error=str(exc)))
    error_path = OUT/'etf-warmup-errors.json' if args.etf_warmup_only else OUT/'repair-errors.json'
    error_path.write_text(json.dumps(errors, indent=2)+'\n')
    print(f'Download stage completed with {len(errors)} errors; QA must validate before use.', flush=True)


if __name__ == '__main__':
    main()
