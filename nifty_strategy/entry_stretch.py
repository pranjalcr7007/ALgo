"""Causal hourly overextension veto; does not create or postpone entries."""
import numpy as np
import pandas as pd

from .indicators import ema, rma
from .strategy import resample_closed


def hourly_stretch(minutes, *, resampler=None):
    bars = resampler(60) if resampler is not None else resample_closed(minutes, 60)
    previous = bars.close.shift()
    tr = pd.concat([bars.high-bars.low, (bars.high-previous).abs(),
                    (bars.low-previous).abs()], axis=1).max(axis=1)
    average, atr = ema(bars.close, 20), rma(tr, 14)
    return pd.DataFrame({'hour_close': bars.close, 'ema20': average, 'atr14': atr,
        'stretch': (bars.close-average)/atr.replace(0, np.nan)}, index=bars.index)


def entry_features(entries, features):
    """Allow a just-completed candle; never use the active hour's eventual close."""
    left = entries[['timestamp']].sort_values('timestamp')
    right = features.rename_axis('feature_available_at').reset_index()
    left['timestamp'] = left.timestamp.dt.as_unit('ns')
    right['feature_available_at'] = right.feature_available_at.dt.as_unit('ns')
    return pd.merge_asof(left, right.sort_values('feature_available_at'),
        left_on='timestamp', right_on='feature_available_at', direction='backward')


def gated_rows(rows, stretches, threshold):
    for row in rows:
        if row[6]:
            value = stretches.get(row[0], np.nan)
            if not np.isfinite(value) or value > threshold:
                changed = list(row)
                changed[6] = False
                row = tuple(changed)
        yield row
