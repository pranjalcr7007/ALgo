"""Flag unobserved regular-minute slots during held swing trades, without removing losers."""
from pathlib import Path
import argparse

import numpy as np
import pandas as pd

ROOT = Path('reports/zerodha-2atr-90pct-2021-aug2026-v1')


def main():
    global ROOT
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--run', type=Path, default=ROOT)
    ROOT = parser.parse_args().run
    trades = pd.read_csv(ROOT/'trades.csv')
    benchmark = pd.read_csv('data/fyers/etf_momentum_snapshots/2026-10-03-repair-network/NIFTY500/daily.csv')
    sessions = pd.DatetimeIndex(pd.to_datetime(benchmark.date)).tz_localize('Asia/Kolkata').as_unit('ns')
    sessions = sessions[(sessions.dayofweek < 5) & ~sessions.strftime('%Y-%m-%d').isin(
        ['2021-11-04', '2022-10-24', '2024-11-01', '2025-10-21'])]
    rows = []
    for symbol, group in trades.loc[trades.strategy.eq('swing')].groupby('symbol'):
        observed = pd.DatetimeIndex(pd.read_parquet(ROOT/'execution'/f'{symbol}.parquet', columns=['timestamp']).timestamp)
        for trade in group.itertuples():
            entry, exit = pd.Timestamp(trade.entry_time), pd.Timestamp(trade.exit_time)
            days = sessions[(sessions >= entry.normalize()) & (sessions <= exit.normalize())]
            expected = pd.DatetimeIndex(np.repeat(days.asi8, 375)+
                np.tile(np.arange(555, 930, dtype=np.int64)*60000000000, len(days))).tz_localize('UTC').tz_convert('Asia/Kolkata')
            expected = expected[(expected >= entry) & (expected < exit)]
            missing = expected.difference(observed)
            rows.append(dict(symbol=symbol, entry_time=entry, exit_time=exit,
                expected_minute_slots=len(expected), unobserved_minute_slots=len(missing),
                observed_fraction=1-len(missing)/len(expected) if len(expected) else 1.,
                first_unobserved=str(missing.min()) if len(missing) else '',
                last_unobserved=str(missing.max()) if len(missing) else ''))
    result = pd.DataFrame(rows, columns=['symbol', 'entry_time', 'exit_time', 'expected_minute_slots',
        'unobserved_minute_slots', 'observed_fraction', 'first_unobserved', 'last_unobserved'])
    result.to_csv(ROOT/'exact-trade-gap-flags.csv', index=False)
    print('Swing trades with unobserved regular-minute slots:', int(result.unobserved_minute_slots.gt(0).sum()), '/', len(result))
    print('These flags may include exchange halts/no-trade minutes; no outcomes were removed or repaired.')


if __name__ == '__main__':
    main()
