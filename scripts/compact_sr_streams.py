"""Retain all possible held minutes and daily boundaries under a fixed session cap."""
import numpy as np
import pandas as pd


def retained_rows(entries, holding_sessions):
    if not isinstance(holding_sessions, int) or holding_sessions < 1:
        raise ValueError('A positive fixed holding-session cap is required')
    timestamps = pd.DatetimeIndex(entries.timestamp)
    if timestamps.has_duplicates or not timestamps.is_monotonic_increasing:
        raise ValueError('Expected unique chronological cache timestamps')
    if not len(entries):
        return np.array([], dtype=np.int64)
    codes, dates = pd.factorize(timestamps.normalize(), sort=True)
    _, first, counts = np.unique(codes, return_index=True, return_counts=True)
    keep = np.zeros(len(entries), dtype=bool)
    keep[first] = True
    keep[first+counts-1] = True
    active = np.zeros(len(dates), dtype=bool)
    for day in np.unique(codes[entries.buy.to_numpy(dtype=bool)]):
        active[day:min(day+holding_sessions+1, len(dates))] = True
    keep |= active[codes]
    return np.flatnonzero(keep)


def add_timeline(timeline, timestamps, start):
    index = pd.DatetimeIndex(timestamps).as_unit('ns')
    if np.any((index.asi8-start.value) % 60000000000):
        raise ValueError('Expected exact minute-aligned timestamps')
    slots = (index.asi8-start.value)//60000000000
    if np.any(slots < 0) or np.any(slots >= len(timeline)):
        raise ValueError('Observed timestamps outside the run clock')
    timeline[slots] = True


def clock_rows(timeline, start):
    index = pd.to_datetime(start.value+np.flatnonzero(timeline)*60000000000, utc=True).tz_convert(start.tz)
    for stamp in index:
        yield (stamp, 0., 0., 0., 0., 0., False, False, np.nan, 0., False, np.nan, np.nan)
