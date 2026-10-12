"""Completed daily momentum features and point-in-time cross-sectional ranks."""
from dataclasses import dataclass

import numpy as np
import pandas as pd

from .indicators import ema, rma


@dataclass(frozen=True)
class MomentumSettings:
    breakout_sessions: int = 20
    strength_sessions: int = 63
    volume_sessions: int = 20
    minimum_relative_volume: float = 2.
    minimum_strength_percentile: float = .8
    minimum_daily_turnover: float = 1_000_000_000
    stop_loss_pct: float = .06
    partial_target_pct: float = .20
    partial_fraction: float = .5
    breakeven_gain: float = .10
    max_holding_sessions: int = 60

    def __post_init__(self):
        for key in ('breakout_sessions', 'strength_sessions', 'volume_sessions', 'max_holding_sessions'):
            if isinstance(getattr(self, key), bool) or not isinstance(getattr(self, key), int) or getattr(self, key) < 1:
                raise ValueError(f'{key} must be a positive integer')
        for key in ('stop_loss_pct', 'partial_target_pct', 'partial_fraction', 'breakeven_gain', 'minimum_strength_percentile'):
            if not 0 < getattr(self, key) < 1:
                raise ValueError(f'{key} must be between zero and one')
        if not np.isfinite(self.minimum_relative_volume) or self.minimum_relative_volume <= 0:
            raise ValueError('Relative volume must be finite and positive')
        if not np.isfinite(self.minimum_daily_turnover) or self.minimum_daily_turnover < 0:
            raise ValueError('Daily turnover must be finite and nonnegative')


def daily_features(daily, settings):
    out = daily.copy()
    for period in (10, 20, 50):
        out[f'ema{period}'] = ema(out.close, period)
    out['breakout_high'] = out.high.shift(1).rolling(settings.breakout_sessions).max()
    out['relative_volume'] = out.volume / out.volume.shift(1).rolling(settings.volume_sessions).mean().replace(0, np.nan)
    out['strength_return'] = out.close / out.close.shift(settings.strength_sessions) - 1
    out['prior_252_high'] = out.high.shift(1).rolling(252).max()
    out['new_252_high'] = out.close.gt(out.prior_252_high)
    out['breakout_ok'] = out.close.gt(out.breakout_high)
    out['ema_stack_ok'] = out.close.gt(out.ema10) & out.ema10.gt(out.ema20) & out.ema20.gt(out.ema50)
    out['ema_slope_ok'] = out[['ema10', 'ema20', 'ema50']].gt(out[['ema10', 'ema20', 'ema50']].shift()).all(axis=1)
    out['volume_ok'] = out.relative_volume.ge(settings.minimum_relative_volume)
    out['liquidity_ok'] = (out.volume * out.close).ge(settings.minimum_daily_turnover)
    previous = out.close.shift()
    tr = pd.concat([out.high-out.low, (out.high-previous).abs(), (out.low-previous).abs()], axis=1).max(axis=1)
    out['atr'] = rma(tr, 14)
    out['exit'] = out.close.lt(out.ema20)
    out.index.name = 'timestamp'
    return out


def rank_candidates(features, settings):
    out = features.copy()
    eligible_returns = out.strength_return.where(np.isfinite(out.strength_return))
    out['strength_percentile'] = eligible_returns.groupby(out.timestamp).rank(pct=True)
    out['strength_ok'] = out.strength_return.gt(0) & out.strength_percentile.ge(settings.minimum_strength_percentile)
    out['buy'] = (out[['breakout_ok', 'ema_stack_ok', 'ema_slope_ok', 'volume_ok',
                      'liquidity_ok', 'strength_ok']].all(axis=1) & out.timestamp.dt.dayofweek.lt(5))
    return out


def momentum_rows(path, decisions, start, end):
    from scripts.research_sr_exits import parquet_rows

    events = list(decisions.sort_values('timestamp').itertuples(index=False))
    position = 0
    latest = None
    for original in parquet_rows(path, start, end):
        stamp = original[0]
        newly_available = False
        while position < len(events) and events[position].timestamp <= stamp:
            latest = events[position]
            newly_available = True
            position += 1
        row = list(original)
        row[6] = bool(newly_available and latest is not None and latest.buy and stamp.dayofweek < 5)
        row[7] = bool(newly_available and latest is not None and latest.exit)
        row[8] = latest.atr if latest is not None else np.nan
        row[11] = latest.ema20 if latest is not None else np.nan
        row[12] = latest.strength_percentile if latest is not None else np.nan
        yield tuple(row)
