"""Verify local archive hashes, candle structure and daily ETF calendar gaps."""
import argparse
import hashlib
import json
from pathlib import Path
import sys

import numpy as np
import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from nifty_strategy.canonical import DATA, require_dataset
from nifty_strategy.etf_rotation import validate_daily
from scripts.build_canonical_data import dump, sha, clean_minutes, COLS
from scripts.qa_stretch_inputs import price_flags


def audit(root):
    root = Path(root)
    manifest = json.loads((root/'manifest.json').read_text())
    if manifest.get('status') not in ('complete', 'built_pending_validation'):
        raise ValueError('Archive construction incomplete; resume its build first')
    manifest['status'] = 'validating'
    dump(root/'manifest.json', manifest)
    errors, candles, totals = [], [], {}
    for i, (relative, record) in enumerate(sorted(manifest['files'].items()), 1):
        path = root/relative
        if path.is_symlink() or not path.exists() or sha(path) != record['sha256']:
            errors.append(dict(path=relative, reason='missing_symlink_or_hash_mismatch'))
            continue
        grain = record.get('grain', '')
        if relative.startswith('quarantine/'):
            continue
        if path.suffix == '.parquet' and grain.startswith('1m'):
            frame = pd.read_parquet(path)
            good, bad = clean_minutes(frame, regular=relative.startswith(('stocks/', 'etfs/')))
            if len(bad) or len(good) != len(frame):
                errors.append(dict(path=relative, reason='invalid_or_duplicate_candles'))
            prefix = '/'.join(Path(relative).parts[:2])
            totals[prefix] = totals.get(prefix, 0) + len(frame)
            if relative.startswith(('stocks/', 'etfs/')):
                groups = frame.groupby(frame.index.normalize()).size()
                candles.append(dict(path=relative, rows=len(frame), observed_sessions=len(groups),
                    min_observed_minutes=int(groups.min()), max_observed_minutes=int(groups.max()),
                    zero_volume_bars=int(frame.volume.eq(0).sum()),
                    first=str(frame.index.min()), last=str(frame.index.max())))
        if i % 1000 == 0:
            print(f'Archive audit {i}/{len(manifest["files"])}; errors {len(errors)}', flush=True)
    daily_root = root/'etfs/daily'
    dmanifest = json.loads((daily_root/'manifest.json').read_text())
    benchmark = validate_daily(pd.read_csv(daily_root/'NIFTY500/daily.csv'))
    sessions = benchmark.index.union(pd.DatetimeIndex(['2020-08-10'])).sort_values()
    sessions = sessions[(sessions.dayofweek < 5) & ~sessions.strftime('%Y-%m-%d').isin(['2024-11-01','2025-10-21'])]
    rows = []
    for symbol in dmanifest['hashes']:
        if symbol == 'NIFTY500':
            continue
        try:
            frame = validate_daily(pd.read_csv(daily_root/symbol/'daily.csv'))
            frame = frame.loc[frame.index.isin(sessions)]
            expected = sessions[(sessions >= frame.index.min()) & (sessions <= benchmark.index.max())]
            absent = expected.difference(frame.index)
            jumps = len(price_flags(frame.loc[frame.index >= pd.Timestamp('2021-10-29')]))
            row = dict(symbol=symbol, rows=len(frame), missing_daily_sessions=len(absent),
                large_gap_flags=jumps, calendar_basis='existing_benchmark_proxy_not_independently_certified',
                missing_dates='|'.join(absent.strftime('%Y-%m-%d')))
            if len(absent) or jumps:
                prior = dmanifest.setdefault('qa', {}).setdefault(symbol, {})
                prior['status'] = 'blocked'
                prior['errors'] = list(dict.fromkeys(prior.get('errors', []) + [
                    f'Canonical QA: {len(absent)} missing daily benchmark sessions; {jumps} unresolved large-gap flags']))
            row['status'] = dmanifest.get('qa', {}).get(symbol, {}).get('status', 'structural_valid_calendar_uncertified')
            rows.append(row)
        except ValueError:
            errors.append(dict(path=f'etfs/daily/{symbol}/daily.csv', reason='invalid_daily'))
    pd.DataFrame(candles).to_csv(root/'minute-quality.csv', index=False)
    pd.DataFrame(rows).to_csv(root/'etf-daily-quality.csv', index=False)
    if errors:
        dump(root/'validation.json', dict(status='failed', errors=errors))
        manifest['status'] = 'validation_failed'
        dump(root/'manifest.json', manifest)
        raise ValueError('Canonical archive validation failed; inspect validation.json')
    dump(daily_root/'manifest.json', dmanifest)
    manifest['files']['etfs/daily/manifest.json']['sha256'] = sha(daily_root/'manifest.json')
    summary = dict(status='structural_checks_passed_with_disclosed_coverage_gaps',
        checked_files=len(manifest['files']), candle_rows_by_grain=totals,
        errors=errors, blocked_etfs=[r['symbol'] for r in rows if r['status']=='blocked'],
        calendar_certified=False, corporate_actions_certified=False,
        external_drive_required_for_reading=False)
    dump(root/'validation.json', summary)
    manifest['validation'] = summary
    manifest['status'] = 'complete'
    dump(root/'manifest.json', manifest)
    print(json.dumps(summary, indent=2), flush=True)
    return summary


if __name__ == '__main__':
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('--data-root', type=Path, default=DATA)
    audit(p.parse_args().data_root)
