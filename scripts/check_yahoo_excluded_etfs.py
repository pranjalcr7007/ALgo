"""Download independent Yahoo daily evidence; never alters approved ETF inputs."""
import json
from pathlib import Path
import sys
import time

import numpy as np
import pandas as pd
import yfinance as yf

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from nifty_strategy.etf_rotation import validate_daily

SYMBOLS = 'MIDSELIETF PVTBANIETF SELECTIPO LOWVOLIETF NV20IETF QUAL30IETF'.split()
SOURCE = Path('data/fyers/etf_momentum_snapshots/2026-10-03-repair-network')
OUT = Path('data/external/yahoo-excluded-etfs-2026-10-05')


def main():
    OUT.mkdir(parents=True, exist_ok=True)
    benchmark = validate_daily(pd.read_csv(SOURCE / 'NIFTY500/daily.csv'))
    sessions = benchmark.index.union(pd.DatetimeIndex(['2020-08-10'])).sort_values()
    sessions = sessions[(sessions.dayofweek < 5) & ~sessions.strftime('%Y-%m-%d').isin(['2024-11-01', '2025-10-21'])]
    results = []
    for symbol in SYMBOLS:
        row = {'symbol': symbol, 'ticker': symbol + '.NS', 'status': 'unavailable'}
        try:
            raw = yf.Ticker(symbol + '.NS').history(start='2019-11-01', end='2026-09-01',
                                                    auto_adjust=False, actions=True, repair=False,
                                                    timeout=30, raise_errors=True)
            if raw.empty:
                raise ValueError('No daily history returned')
            raw.index = pd.DatetimeIndex(raw.index).tz_localize(None).normalize()
            frame = raw.rename(columns={c: c.lower().replace(' ', '_') for c in raw.columns}).rename_axis('date').reset_index()
            frame.to_csv(OUT / f'{symbol}.csv', index=False)
            yahoo = validate_daily(frame)
            fyers = validate_daily(pd.read_csv(SOURCE / symbol / 'daily.csv'))
            history = yahoo.loc[yahoo.index.isin(sessions)]
            expected = sessions[(sessions >= history.index.min()) & (sessions < '2026-09-01')]
            missing = expected.difference(history.index)
            jumps = history.open.div(history.close.shift()).sub(1).abs()
            flags = jumps[jumps.gt(.25)]
            common = history.index.intersection(fyers.index)
            recent = common[common >= '2025-09-01']
            error = abs(history.loc[recent, 'close'].div(fyers.loc[recent, 'close']) - 1)
            p95 = float(error.quantile(.95)) if len(error) else None
            split = int(yahoo.get('stock_splits', pd.Series(0, index=yahoo.index)).ne(0).sum())
            row.update(status='downloaded_requires_review', rows=len(yahoo), first=str(yahoo.index.min().date()),
                       last=str(yahoo.index.max().date()), missing_sessions=len(missing),
                       missing_dates=[str(d.date()) for d in missing], large_gap_flags=len(flags),
                       gap_dates=[str(d.date()) for d in flags.index], zero_volume_rows=int(yahoo.volume.eq(0).sum()),
                       split_events=split, recent_overlap_sessions=len(recent), recent_close_p95_relative_error=p95,
                       candidate_pass=(not len(missing) and not len(flags) and len(recent) >= 100 and p95 <= .02))
            print(f'{symbol}: missing={len(missing)}, large gaps={len(flags)}, recent overlap={len(recent)}, p95 error={p95}', flush=True)
        except Exception as exc:
            row['error'] = str(exc)
            print(f'{symbol}: {type(exc).__name__}: {exc}', flush=True)
        results.append(row)
        (OUT / 'qa.json').write_text(json.dumps(results, indent=2, allow_nan=False))
        time.sleep(1)
    pd.DataFrame(results).to_csv(OUT / 'qa.csv', index=False)
    print(f'Evidence saved to {OUT}; no approved inputs changed.', flush=True)


if __name__ == '__main__':
    main()
