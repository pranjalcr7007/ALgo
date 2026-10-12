"""Long-only 15-minute, detached-candle 5 EMA reversal experiment."""
import numpy as np

from .indicators import ema


def ema5_features(bars):
    out = bars.copy()
    out['ema5'] = ema(out.close, 5)
    out['alert'] = out.high.lt(out.ema5)
    out['trigger'] = out.high*1.0001
    out['stop'] = out.low
    out.index.name = 'timestamp'
    return out


def ema5_rows(path, features, start, end):
    from scripts.research_sr_exits import parquet_rows
    import pandas as pd

    events = list(features.sort_index().itertuples())
    cursor, latest, consumed = 0, None, True
    for original in parquet_rows(path, start, end):
        stamp = original[0]
        while cursor < len(events) and events[cursor].Index <= stamp:
            latest = events[cursor]
            cursor += 1
            consumed = False
        valid = (latest is not None and latest.alert and not consumed
                 and latest.Index.date() == stamp.date()
                 and stamp < latest.Index+pd.Timedelta(minutes=15)
                 and stamp.strftime('%H:%M') < '15:00')
        buy = bool(valid and original[2] >= latest.trigger and stamp.dayofweek < 5)
        if buy:
            consumed = True
        row = list(original)
        row[6], row[7], row[8] = buy, False, 1.
        row[11] = latest.ema5 if latest is not None else np.nan
        row[12] = latest.close*latest.volume if latest is not None else np.nan
        yield (*row, latest.trigger if latest is not None else np.nan,
               latest.stop if latest is not None else np.nan)
