"""Additional completed-bar momentum exits; cached swing entries remain unchanged."""
from dataclasses import dataclass

import pandas as pd

from .indicators import ema


@dataclass(frozen=True)
class MomentumExitSettings:
    bar_minutes: int = 60
    ema_period: int = 10
    macd_fast: int = 12
    macd_slow: int = 26
    macd_signal: int = 9
    falling_bars: int = 2
    min_hold_minutes: int = 60


def weakening_features(bars, settings):
    out = bars.copy()
    out['exit_ema'] = ema(out.close, settings.ema_period)
    out['macd'] = ema(out.close, settings.macd_fast)-ema(out.close, settings.macd_slow)
    # Seed on valid MACD values, rather than its leading NaNs.
    out['macd_signal'] = ema(out.macd.dropna(), settings.macd_signal).reindex(out.index)
    out['macd_histogram'] = out.macd-out.macd_signal
    falling = pd.Series(True, index=out.index)
    for lag in range(settings.falling_bars):
        falling &= out.macd_histogram.shift(lag).lt(out.macd_histogram.shift(lag+1))
    out['momentum_fade'] = out.close.lt(out.exit_ema) & out.macd_histogram.lt(0) & falling
    out.index.name = 'timestamp'
    return out


def overlay_rows(path, features, start, end):
    from scripts.research_sr_exits import parquet_rows

    events = list(features.sort_index().itertuples())
    cursor, latest = 0, None
    for row in parquet_rows(path, start, end):
        updated = False
        while cursor < len(events) and events[cursor].Index <= row[0]:
            latest = events[cursor]
            cursor += 1
            updated = True
        yield (*row, bool(updated and latest is not None and latest.momentum_fade))
