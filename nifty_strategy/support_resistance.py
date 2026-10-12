"""Point-in-time daily zones for the support/resistance exit experiment."""
from dataclasses import asdict, dataclass
import hashlib
import json

import numpy as np
import pandas as pd

from .indicators import rma
from .strategy import resample_closed


@dataclass(frozen=True)
class SRSettings:
    lookback: int = 120
    pivot_bars: int = 2
    atr_period: int = 14
    zone_width: float = .25
    cluster_span: float = .5
    min_reactions: int = 2
    reaction_atr: float = 1.
    reaction_sessions: int = 5
    separation_sessions: int = 3
    recent_sessions: int = 60
    break_buffer: float = .1
    profit_buffer: float = .1
    min_profit: float = .02
    partial_fraction: float = .5
    confirmation_minutes: int = 120

    def __post_init__(self):
        for name in ("lookback", "pivot_bars", "atr_period", "min_reactions",
                     "reaction_sessions", "separation_sessions", "recent_sessions",
                     "confirmation_minutes"):
            value = getattr(self, name)
            if isinstance(value, bool) or not isinstance(value, int) or value < 1:
                raise ValueError(f"{name} must be a positive integer")
        for name in ("zone_width", "cluster_span", "reaction_atr", "break_buffer",
                     "profit_buffer", "min_profit"):
            if not 0 < getattr(self, name) < float("inf"):
                raise ValueError(f"{name} must be finite and positive")
        if not 0 < self.partial_fraction < 1:
            raise ValueError("partial_fraction must be in (0, 1)")

    @property
    def fingerprint(self):
        return hashlib.sha256(json.dumps(asdict(self), sort_keys=True).encode()).hexdigest()[:12]


@dataclass(frozen=True)
class Zone:
    zone_id: str
    side: str
    lower: float
    upper: float
    atr: float
    available_at: pd.Timestamp
    invalid_at: pd.Timestamp | None
    reactions: int
    last_reaction: pd.Timestamp
    pivot_times: tuple
    confirmation_times: tuple

    def record(self):
        result = asdict(self)
        for key in ("pivot_times", "confirmation_times"):
            result[key] = "|".join(map(str, result[key]))
        return result


def confirmed_pivots(bars, width=2):
    """Return pivot price/date at its availability timestamp, never at its center."""
    records = []
    for i in range(width, len(bars) - width):
        for side, column, compare in (("support", "low", np.less),
                                      ("resistance", "high", np.greater)):
            prices = bars[column].to_numpy()
            neighbors = np.r_[prices[i-width:i], prices[i+1:i+width+1]]
            if compare(prices[i], neighbors).all():
                records.append({"side": side, "price": float(prices[i]), "position": i,
                                "pivot_time": bars.index[i],
                                "available_at": bars.index[i+width]})
    return records


def bounded_clusters(pivots, span):
    """Deterministic sorted clusters whose full price diameter is bounded."""
    groups = []
    for pivot in sorted(pivots, key=lambda p: (p["price"], p["position"])):
        if not groups or pivot["price"] - groups[-1][0]["price"] > span:
            groups.append([])
        groups[-1].append(pivot)
    return groups


def reaction_episodes(group, daily, day, atr, side, lower, upper, last_break, settings):
    episodes = []
    last_touch = -settings.separation_sessions
    last_completion = None
    for pivot in sorted(group, key=lambda item: item["position"]):
        i = pivot["position"]
        touch_start = daily.index[i].normalize() + pd.Timedelta(hours=9, minutes=15)
        if i-last_touch < settings.separation_sessions:
            continue
        if last_completion is not None and touch_start <= last_completion:
            continue
        if last_break is not None and touch_start <= last_break:
            continue
        stop = min(day+1, i+settings.reaction_sessions+1)
        closes = daily.close.iloc[i:stop]
        reacted = (closes >= upper+settings.reaction_atr*atr if side == "support"
                   else closes <= lower-settings.reaction_atr*atr)
        if reacted.any():
            last_completion = closes.index[np.flatnonzero(reacted)[0]]
            episodes.append((i, last_completion))
            last_touch = i
    return episodes


class LevelBook:
    def __init__(self, snapshots=None):
        self.snapshots = snapshots or {}
        self.times = pd.DatetimeIndex(sorted(self.snapshots))

    def at(self, timestamp, side=None):
        if not len(self.times):
            return []
        i = self.times.searchsorted(timestamp, side="right") - 1
        if i < 0:
            return []
        return [z for z in self.snapshots[self.times[i]]
                if (side is None or z.side == side)
                and (z.invalid_at is None or timestamp < z.invalid_at)]

    def nearest(self, timestamp, price, side):
        zones = self.at(timestamp, side)
        if side == "support":
            zones = [z for z in zones if z.upper < price]
            key = lambda z: (-z.upper, -min(z.reactions, 3), -z.last_reaction.value)
        else:
            zones = [z for z in zones if z.lower > price]
            key = lambda z: (z.lower, -min(z.reactions, 3), -z.last_reaction.value)
        return min(zones, key=key) if zones else None

    def records(self):
        return [z.record() for zones in self.snapshots.values() for z in zones]


def build_level_book(minutes, settings):
    daily = resample_closed(minutes, 375)
    hourly = resample_closed(minutes, 60)
    tr = pd.concat([daily.high-daily.low, (daily.high-daily.close.shift()).abs(),
                    (daily.low-daily.close.shift()).abs()], axis=1).max(axis=1)
    atr = rma(tr, settings.atr_period).to_numpy()
    pivots = confirmed_pivots(daily, settings.pivot_bars)
    hour_values = hourly.close.to_numpy()
    snapshots = {}
    for day, timestamp in enumerate(daily.index):
        snapshots[timestamp] = []
        a = atr[day]
        if not np.isfinite(a) or a <= 0:
            continue
        available = [p for p in pivots if p["available_at"] <= timestamp
                     and p["position"] > day-settings.lookback]
        for side in ("support", "resistance"):
            groups = bounded_clusters([p for p in available if p["side"] == side],
                                      settings.cluster_span*a)
            for number, group in enumerate(groups):
                center = float(np.median([p["price"] for p in group]))
                lower, upper = center-settings.zone_width*a, center+settings.zone_width*a
                broken = (hour_values < lower-settings.break_buffer*a if side == "support"
                          else hour_values > upper+settings.break_buffer*a)
                break_times = hourly.index[broken]
                previous_breaks = break_times[break_times <= timestamp]
                last_break = previous_breaks[-1] if len(previous_breaks) else None
                episodes = reaction_episodes(group, daily, day, a, side, lower, upper,
                                             last_break, settings)
                if len(episodes) < settings.min_reactions:
                    continue
                if day-episodes[-1][0] > settings.recent_sessions:
                    continue
                future_breaks = break_times[break_times > timestamp]
                zone = Zone(
                    f"{timestamp.isoformat()}:{side}:{number}", side, lower, upper, float(a),
                    timestamp, future_breaks[0] if len(future_breaks) else None,
                    len(episodes), episodes[-1][1],
                    tuple(p["pivot_time"] for p in group),
                    tuple(p["available_at"] for p in group))
                snapshots[timestamp].append(zone)
    return LevelBook(snapshots)


def add_hourly_features(frame, minutes):
    """Sparse events at actual hourly close times, including the final short bar."""
    hourly = resample_closed(minutes, 60)
    frame = frame.copy()
    frame["hour_close"] = np.nan
    frame["hour_low_pivot"] = np.nan
    positions = frame.timestamp.searchsorted(hourly.index)
    valid = positions < len(frame)
    # At overnight mappings keep only the latest event, as in execution_frame.
    mapped = pd.Series(hourly.close.to_numpy()[valid], index=positions[valid])
    mapped = mapped[~mapped.index.duplicated(keep="last")]
    frame.loc[mapped.index, "hour_close"] = mapped.to_numpy()
    for pivot in confirmed_pivots(hourly):
        if pivot["side"] != "support":
            continue
        pos = frame.timestamp.searchsorted(pivot["available_at"])
        if pos < len(frame):
            frame.loc[pos, "hour_low_pivot"] = pivot["price"]
    return frame
