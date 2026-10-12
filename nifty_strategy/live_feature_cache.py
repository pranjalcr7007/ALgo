"""Content-bound completed-session resampling, never a timestamp-only cache."""
import hashlib

import pandas as pd

from .strategy import OHLCV, TZ, validate_minutes, resample_closed


class SessionFeatureCache:
    def __init__(self, calendar, limit=550):
        self.calendar = calendar
        self.limit = limit
        self.entries = {}

    def prepare(self, symbol, frame, now):
        if not isinstance(frame.index, pd.DatetimeIndex) or frame.index.tz is None:
            raise ValueError('Minute index must be timezone-aware')
        eligible = frame.loc[frame.index <= now-pd.Timedelta(minutes=1), OHLCV].astype(float)
        eligible.index = eligible.index.tz_convert(TZ).rename('timestamp')
        if not eligible.index.is_monotonic_increasing:
            eligible = eligible.sort_index()
        if eligible.index.has_duplicates:
            raise ValueError('Duplicate candle timestamps')
        if eligible.empty:
            return eligible, lambda interval, asof=None: resample_closed(eligible, interval, asof)
        split = eligible.index.searchsorted(now.normalize())
        prefix, current = eligible.iloc[:split], eligible.iloc[split:]
        digest = hashlib.sha256(prefix.index.as_unit('ns').asi8.tobytes())
        digest.update(prefix.to_numpy().tobytes())
        # Calendar amendments invalidate previous validation as well.
        digest.update(self.calendar.sessions.as_unit('ns').asi8.tobytes())
        key = digest.hexdigest()
        old = self.entries.get(symbol)
        if old is None or old['key'] != key:
            self.validate(prefix)
            old = dict(key=key, bars={})
            if symbol not in self.entries and len(self.entries) >= self.limit:
                self.entries.pop(next(iter(self.entries)))
            self.entries[symbol] = old
        self.validate(current)

        def bars(interval, asof=None):
            if interval not in old['bars']:
                old['bars'][interval] = resample_closed(prefix, interval)
            result = pd.concat([old['bars'][interval], resample_closed(current, interval, asof)])
            return result.loc[result.index <= asof] if asof is not None else result

        return eligible, bars

    def validate(self, frame):
        if ((frame.index.microsecond != 0) | (frame.index.nanosecond != 0)).any():
            raise ValueError('Off-minute timestamps')
        validate_minutes(frame)
        if not frame.index.tz_localize(None).normalize().isin(self.calendar.sessions).all():
            raise ValueError('Candle session absent from supplied calendar')
