"""Explicit daily-chart approximation of the supplied Ashwin Porwal interview."""
import numpy as np
import pandas as pd

from .indicators import rma


def transcript_features(daily):
    out = daily.copy()
    out['sma10'] = out.close.rolling(10).mean()
    out['sma50'] = out.close.rolling(50).mean()
    out['sma200'] = out.close.rolling(200).mean()
    out['prior_252_high'] = out.high.shift().rolling(252).max()
    out['turnover'] = out.close*out.volume
    out['average_turnover10'] = out.turnover.rolling(10).mean()
    out['trend_ok'] = (out.close.gt(out.sma50) & out.sma50.gt(out.sma200)
                       & out.sma200.gt(out.sma200.shift(20)))
    breakout = out.close.gt(out.prior_252_high)
    out['buy'] = (breakout & ~breakout.shift(fill_value=False) & out.trend_ok
                  & out.average_turnover10.ge(1e9) & (out.index.dayofweek < 5))
    out['exit'] = out.close.lt(out.sma10)
    previous = out.close.shift()
    tr = pd.concat([out.high-out.low, (out.high-previous).abs(), (out.low-previous).abs()], axis=1).max(axis=1)
    out['atr'] = rma(tr, 14)
    out['previous_close'] = previous
    out.index.name = 'timestamp'
    return out


def transcript_rows(path, features, start, end):
    from scripts.research_sr_exits import parquet_rows

    events = list(features.sort_index().itertuples())
    cursor, latest = 0, None
    for original in parquet_rows(path, start, end):
        updated = False
        while cursor < len(events) and events[cursor].Index <= original[0]:
            latest = events[cursor]
            cursor += 1
            updated = True
        row = list(original)
        row[6] = bool(updated and latest is not None and latest.buy and original[0].dayofweek < 5)
        row[7] = bool(updated and latest is not None and latest.exit)
        row[8] = latest.atr if latest is not None else np.nan
        row[11] = latest.sma10 if latest is not None else np.nan
        row[12] = latest.turnover if latest is not None else np.nan
        yield (*row, updated, latest.close if latest is not None else np.nan,
               latest.previous_close if latest is not None else np.nan)
