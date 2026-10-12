"""Yahoo preferred for six ETFs, with explicit FYERS gap provenance and QA blocks."""
import hashlib
import json
from pathlib import Path
import shutil
import sys

import numpy as np
import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from nifty_strategy.etf_rotation import validate_daily
from scripts.check_yahoo_excluded_etfs import SYMBOLS
from scripts.qa_stretch_inputs import price_flags

BASE = Path('data/fyers/etf_momentum_snapshots/2026-10-03-repair-network')
YAHOO = Path('data/external/yahoo-excluded-etfs-2026-10-05')
OUT = Path('data/etf/hybrid-yahoo-fyers-2026-10-05')


def validated_fill(yahoo, fyers, date):
    if date not in fyers.index:
        raise ValueError('Missing FYERS donor candle')
    before = yahoo.index[yahoo.index < date][-1:]
    after = yahoo.index[yahoo.index > date][:1]
    if not len(before) or not len(after):
        raise ValueError('Cannot verify both sides of donor date')
    neighbors = before.union(after)
    if not neighbors.isin(fyers.index).all():
        raise ValueError('Missing donor neighbor evidence')
    for col in ['open', 'high', 'low', 'close']:
        error = abs(yahoo.loc[neighbors, col] / fyers.loc[neighbors, col] - 1)
        if not np.isfinite(error).all() or error.max() > .005:
            raise ValueError('Neighbor price-scale disagreement exceeds 0.5%')
    return fyers.loc[[date], ['open', 'high', 'low', 'close', 'volume']]


def main():
    if OUT.exists():
        raise SystemExit('Snapshot exists; do not overwrite frozen inputs')
    OUT.mkdir(parents=True)
    original = json.loads((BASE / 'manifest.json').read_text())
    sessions = validate_daily(pd.read_csv(BASE / 'NIFTY500/daily.csv')).index
    sessions = sessions.union(pd.DatetimeIndex(['2020-08-10'])).sort_values()
    sessions = sessions[(sessions.dayofweek < 5) & ~sessions.strftime('%Y-%m-%d').isin(['2024-11-01', '2025-10-21'])]
    manifest = {'parent': str(BASE), 'hashes': {}, 'providers': {}, 'qa': {}}
    records, provenance = [], []
    for symbol in original['hashes']:
        target = OUT / symbol / 'daily.csv'
        target.parent.mkdir(parents=True)
        source = BASE / symbol / 'daily.csv'
        if symbol not in SYMBOLS:
            shutil.copyfile(source, target)
            manifest['providers'][symbol] = 'FYERS'
        else:
            frame = validate_daily(pd.read_csv(YAHOO / f'{symbol}.csv'))
            donor = validate_daily(pd.read_csv(source))
            expected = sessions[(sessions >= frame.index.min()) & (sessions < '2026-09-01')]
            errors = []
            for date in expected.difference(frame.index):
                try:
                    fill = validated_fill(frame, donor, date)
                    frame = pd.concat([frame, fill]).sort_index()
                    provenance.append({'symbol': symbol, 'date': str(date.date()), 'provider': 'FYERS',
                                       'reason': 'Yahoo absent; both adjacent OHLC scales verified within 0.5%',
                                       'source_sha256': hashlib.sha256(source.read_bytes()).hexdigest()})
                except ValueError as exc:
                    errors.append(f'{date.date()}: {exc}')
            frame = validate_daily(frame.rename_axis('date').reset_index())
            remaining = len(expected.difference(frame.index))
            flags = len(price_flags(frame.loc[frame.index >= '2021-10-29']))
            zero_share = float(frame.loc[frame.index >= '2023-05-02', 'volume'].eq(0).mean())
            if remaining or flags:
                errors.append(f'{remaining} missing sessions; {flags} unexplained large gaps')
            if zero_share > .2:
                errors.append('More than 20% zero-volume daily rows: liquidity data needs independent verification')
            status = 'blocked' if errors else 'candidate'
            frame.rename_axis('date').reset_index().to_csv(target, index=False)
            manifest['providers'][symbol] = 'Yahoo daily primary + validated FYERS donor dates'
            manifest['qa'][symbol] = {'status': status, 'errors': errors}
            records.append({'symbol': symbol, 'status': status, 'remaining_missing': remaining,
                            'large_gap_flags': flags, 'zero_volume_fraction': zero_share, 'reason': '; '.join(errors)})
            print(symbol, status, errors, flush=True)
        manifest['hashes'][symbol] = hashlib.sha256(target.read_bytes()).hexdigest()
    (OUT / 'manifest.json').write_text(json.dumps(manifest, indent=2))
    pd.DataFrame(records).to_csv(OUT / 'hybrid-qa.csv', index=False)
    pd.DataFrame(provenance).to_csv(OUT / 'fyers-donor-dates.csv', index=False)
    print(f'Created separate snapshot {OUT}. No backtest or live deployment.', flush=True)


if __name__ == '__main__':
    main()
