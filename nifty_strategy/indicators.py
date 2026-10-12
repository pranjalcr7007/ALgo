"""Wilder smoothing with an SMA seed; no TA library convention ambiguity."""
import numpy as np
import pandas as pd
import math


def rma(s: pd.Series, period: int):
    values = s.to_numpy(dtype=float)
    result = np.full(len(values), np.nan)
    seed = []
    last = np.nan
    for i, value in enumerate(values.tolist()):
        if not math.isfinite(value):
            seed, last = [], np.nan
            continue
        if math.isnan(last):
            seed.append(value)
            if len(seed) == period:
                last = float(np.mean(seed))
        else:
            last = (last * (period - 1) + value) / period
        result[i] = last
    return pd.Series(result, index=s.index)


def ema(s, period):
    # SMA seed followed by the standard recursive EMA.
    out = np.full(len(s), np.nan)
    if len(s) >= period:
        out[period - 1] = s.iloc[:period].mean()
        values = s.to_numpy(dtype=float)
        for i in range(period, len(s)):
            out[i] = out[i-1] + 2 / (period + 1) * (values[i] - out[i-1])
    return pd.Series(out, index=s.index)


def trend_indicators(bars, cfg):
    h, l, c = bars.high, bars.low, bars.close
    tr = pd.concat([h-l, (h-c.shift()).abs(), (l-c.shift()).abs()], axis=1).max(axis=1)
    atr = rma(tr, cfg.supertrend_period)
    up, down = h.diff(), -l.diff()
    plus = up.where((up > down) & (up > 0), 0.)
    minus = down.where((down > up) & (down > 0), 0.)
    di_atr = rma(tr, cfg.di_period).replace(0, np.nan)
    di_plus, di_minus = 100*rma(plus, cfg.di_period)/di_atr, 100*rma(minus, cfg.di_period)/di_atr
    di_sum = di_plus + di_minus
    dx = (100*(di_plus-di_minus).abs()/di_sum.replace(0, np.nan)).mask(di_sum.eq(0), 0.)
    adx = rma(dx, cfg.di_period)
    trend_ema = ema(c, cfg.ema_period)
    upper = ((h+l)/2 + cfg.supertrend_multiplier*atr).to_numpy().copy()
    lower = ((h+l)/2 - cfg.supertrend_multiplier*atr).to_numpy().copy()
    line, direction = np.full(len(c), np.nan), np.zeros(len(c), dtype=int)
    closes = c.to_numpy()
    for i in range(cfg.supertrend_period-1, len(c)):
        if i == cfg.supertrend_period-1:
            line[i], direction[i] = upper[i], -1
            continue
        if not (upper[i] < upper[i-1] or closes[i-1] > upper[i-1]):
            upper[i] = upper[i-1]
        if not (lower[i] > lower[i-1] or closes[i-1] < lower[i-1]):
            lower[i] = lower[i-1]
        bullish = closes[i] > upper[i] if direction[i-1] == -1 else closes[i] >= lower[i]
        direction[i] = 1 if bullish else -1
        line[i] = lower[i] if bullish else upper[i]
    return pd.DataFrame({"trend_close": c, "previous_trend_close": c.shift(),
                         "ema": trend_ema, "previous_ema": trend_ema.shift(), "adx": adx, "atr": atr,
                         "supertrend": line, "direction": direction,
                         "di_plus": di_plus, "di_minus": di_minus,
                         "turnover": bars.volume*c}, index=bars.index)
