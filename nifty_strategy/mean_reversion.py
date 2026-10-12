"""Long-only translation of the supplied hourly/4-hour Bollinger strategy."""
import numpy as np
import pandas as pd

from .config import Config
from .indicators import rma, trend_indicators
from .strategy import resample_closed


def full_bars(minutes, interval):
    bars = resample_closed(minutes, interval)
    # Do not treat the final 135-minute session remainder as a four-hour candle.
    elapsed = (bars.index-bars.index.normalize()).total_seconds()/60-555
    return bars[(elapsed % interval) == 0]


def decisions(minutes):
    hourly, higher = full_bars(minutes, 60), full_bars(minutes, 240)
    config = Config(supertrend_period=14, di_period=14)
    h = trend_indicators(hourly, config)
    t = trend_indicators(higher, config)
    change = higher.close.diff()
    gain, loss = rma(change.clip(lower=0), 14), rma((-change).clip(lower=0), 14)
    rsi = 100-100/(1+gain/loss.replace(0, np.nan))
    rsi = rsi.mask(loss.eq(0) & gain.gt(0), 100.).mask(loss.eq(0) & gain.eq(0), 50.)
    center = hourly.close.rolling(20).mean()
    width = hourly.close.rolling(20).std(ddof=0)*2
    result = pd.DataFrame(dict(close=hourly.close, atr=h.atr, adx=h.adx,
                               lower=center-width, upper=center+width))
    higher_features = pd.DataFrame(dict(htf_rsi=rsi, htf_adx=t.adx))
    result = pd.merge_asof(result, higher_features, left_index=True, right_index=True, direction='backward')
    result['buy'] = result.close.lt(result.lower) & result.adx.gt(20) & result.htf_adx.gt(25) & result.htf_rsi.gt(55)
    result['exit'] = result.close.gt(result.upper)
    result['stop_reference'] = result.close-4.5*result.atr
    return result


def potential_trade_rows(frame):
    """Retain every entry through its next exit decision, plus end-of-data mark."""
    buys = np.flatnonzero(frame.buy.to_numpy())
    exits = np.flatnonzero(frame.exit.to_numpy())
    delta = np.zeros(len(frame)+1, dtype=np.int32)
    for begin in buys:
        index = np.searchsorted(exits, begin, side='right')
        end = exits[index] if index < len(exits) else len(frame)-1
        delta[begin] += 1
        delta[end+1] -= 1
    keep = np.cumsum(delta[:-1]) > 0
    if len(keep):
        keep[-1] = True
    return np.flatnonzero(keep)
