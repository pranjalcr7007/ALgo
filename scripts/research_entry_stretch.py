"""Build hourly feature audit from frozen full bars, then reuse reduced execution paths."""
from pathlib import Path

import pandas as pd

from nifty_strategy.data import read_symbol
from nifty_strategy.entry_stretch import entry_features, hourly_stretch
from scripts.research_shared_capital import SOURCE, START


def prepare_stretches(paths, out):
    audit = []
    for index, (symbol, path) in enumerate(paths.items(), 1):
        entries = pd.read_parquet(path, columns=['timestamp', 'buy'])
        entries = entries.loc[entries.buy]
        frame = pd.read_parquet(SOURCE/'execution/quality_reversion'/f'{symbol}.parquet',
            columns=['timestamp', 'open', 'high', 'low', 'close', 'volume']).set_index('timestamp')
        try:
            warmup = read_symbol('data/canonical/stocks/minute', symbol,
                start=str((START-pd.Timedelta(days=550)).date()), end=str((START-pd.Timedelta(days=1)).date()))
        except FileNotFoundError:
            warmup = frame.iloc[:0]
        frame = pd.concat([warmup, frame]).sort_index()
        frame = frame.loc[~frame.index.duplicated(keep='last')]
        result = entry_features(entries, hourly_stretch(frame))
        result['symbol'] = symbol
        audit.append(result)
        if index % 20 == 0:
            print(f'Hourly stretch features: {index}/{len(paths)} symbols', flush=True)
    audit = pd.concat(audit, ignore_index=True)
    audit.to_csv(out/'entry-stretch-audit.csv', index=False)
    return {s: dict(zip(g.timestamp, g.stretch)) for s, g in audit.groupby('symbol')}, audit
