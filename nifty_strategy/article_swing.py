"""Six daily swing setups from velotrade.com/blog/swing-trading-strategies, long side only.

The article describes its setups in words. Every numeric threshold it leaves open is a named
constant here, fixed before any result was seen. Decisions use completed daily bars up to and
including the signal bar; `daily_pullback.simulate` enters at the next session's open.
"""
import numpy as np
import pandas as pd

from .indicators import ema, rma

PIVOT = 3            # a swing point needs this many lower/higher bars on each side
STOP_BUFFER = .1     # ATR, the article's "small buffer"
PULLBACK_BARS = 5
BASE_BARS, BASE_MAX_ATR, RETEST_BARS, RETEST_ATR = 30, 6., 10, .25
RANGE_BARS, RANGE_MIN_ATR, TOUCH_ATR, TOUCH_GAP, RANGE_MAX_ADX, RANGE_STOP_ATR = 60, 4., .5, 5, 25., .25
LEG_MAX_BARS, LEG_MIN_ATR, FIB_MIN_AGE, FIB_MAX_AGE = 40, 5., 3, 20
RSI_OVERSOLD, DIVERGENCE_GAP, CONFIRM_BARS, SUPPORT_ATR, SUPPORT_BARS = 30., (5, 40), 20, 1., 252
POLE_MAX_BARS, POLE_MIN_ATR, FLAG_BARS = 10, 5., (3, 15)


def features(daily):
    """Shared causal indicators."""
    f = daily[['open', 'high', 'low', 'close', 'volume']].astype(float).copy()
    prior = f.close.shift()
    tr = pd.concat([f.high-f.low, (f.high-prior).abs(), (f.low-prior).abs()], axis=1).max(axis=1)
    f['atr'] = rma(tr, 14)
    f['ema20'], f['sma50'] = ema(f.close, 20), f.close.rolling(50).mean()
    change = f.close.diff()
    gain, loss = rma(change.clip(lower=0), 14), rma(-change.clip(upper=0), 14)
    f['rsi'] = (100*gain/(gain+loss)).where(gain+loss > 0, 50.).where(gain.notna())
    up, down = f.high.diff(), -f.low.diff()
    plus = rma(up.where((up > down) & (up > 0), 0.), 14)
    minus = rma(down.where((down > up) & (down > 0), 0.), 14)
    f['adx'] = rma((100*(plus-minus).abs()/(plus+minus).replace(0, np.nan)).fillna(0.).where(plus.notna()), 14)
    f['volume_reference'] = f.volume.rolling(20).median()
    body, spread = (f.close-f.open).abs(), f.high-f.low
    hammer = ((f[['open', 'close']].min(axis=1)-f.low >= 2*body) & (f.close >= f.high-spread/3) & (spread > 0))
    engulfing = ((prior < f.open.shift()) & (f.close > f.open)
                 & (f.open <= prior) & (f.close >= f.open.shift()))
    f['rejection'] = hammer | engulfing
    return f


def pivots(values, sign):
    """Indices of strict swing highs (sign=1) or lows (sign=-1); usable only PIVOT bars later."""
    v = sign*np.asarray(values)
    return [i for i in range(PIVOT, len(v)-PIVOT)
            if v[i] > v[i-PIVOT:i].max() and v[i] > v[i+1:i+PIVOT+1].max()]


class _Bars:
    def __init__(self, f):
        for name in ('open', 'high', 'low', 'close', 'volume', 'atr', 'ema20', 'sma50', 'rsi', 'adx', 'rejection'):
            setattr(self, name, f[name].to_numpy())
        self.n = len(f)
        self.pivot_highs, self.pivot_lows = pivots(self.high, 1), pivots(self.low, -1)


def _two_r(b, i, stop):
    return b.close[i]+2*(b.close[i]-stop)


def ema_pullback(b):
    hi = lo = 0
    for i in range(55, b.n):
        while hi < len(b.pivot_highs) and b.pivot_highs[hi] <= i-PIVOT:
            hi += 1
        while lo < len(b.pivot_lows) and b.pivot_lows[lo] <= i-PIVOT:
            lo += 1
        if hi < 2 or lo < 2:
            continue
        w = slice(i-PULLBACK_BARS, i)
        highs, lows = b.pivot_highs[hi-2:hi], b.pivot_lows[lo-2:lo]
        touched = np.flatnonzero(b.low[w] <= b.ema20[w])
        if not (len(touched) and b.ema20[i] > b.ema20[i-5] and b.close[i] > max(b.ema20[i], b.sma50[i])
                and b.high[highs[1]] > b.high[highs[0]] and b.low[lows[1]] > b.low[lows[0]]
                and b.close[i] > b.open[i] and b.close[i] > b.high[i-1]
                and (b.close[w] >= b.ema20[w]-b.atr[w]).all()):
            continue
        first = i-PULLBACK_BARS+touched[0]
        # Only the first bullish close back above a prior high counts for this pullback.
        if any(b.close[j] > b.open[j] and b.close[j] > b.high[j-1] for j in range(first+1, i)):
            continue
        stop = b.low[first:i+1].min()-STOP_BUFFER*b.atr[i]
        swing, target = b.high[i-20:i].max(), _two_r(b, i, stop)
        yield i, stop, min(target, swing) if swing > b.close[i] else target, np.nan


def breakout_retest(b):
    active = None
    for i in range(BASE_BARS+20, b.n):
        if active:
            start, level, height = active
            if i-start > RETEST_BARS or b.close[i] < level:
                active = None
            elif b.low[i] <= level+RETEST_ATR*b.atr[i] and b.close[i] > b.open[i] \
                    and b.close[i] >= (b.high[i]+b.low[i])/2:
                yield i, b.low[start+1:i+1].min()-STOP_BUFFER*b.atr[i], level+height, np.nan
                active = None
            continue
        level, floor = b.high[i-BASE_BARS:i].max(), b.low[i-BASE_BARS:i].min()
        if level-floor <= BASE_MAX_ATR*b.atr[i-1] and b.close[i] > level:
            active = i, level, level-floor


def _touches(mask):
    count, last = 0, -TOUCH_GAP
    for j in np.flatnonzero(mask):
        if j-last >= TOUCH_GAP:
            count, last = count+1, j
    return count


def range_bounce(b):
    for i in range(RANGE_BARS+1, b.n):
        if not b.rejection[i] or not b.adx[i] < RANGE_MAX_ADX:
            continue
        w, atr = slice(i-RANGE_BARS, i), b.atr[i]
        floor, ceiling = b.low[w].min(), b.high[w].max()
        if (ceiling-floor < RANGE_MIN_ATR*atr or b.low[i] > floor+TOUCH_ATR*atr or b.close[i] <= floor
                or _touches(b.low[w] <= floor+TOUCH_ATR*atr) < 2
                or _touches(b.high[w] >= ceiling-TOUCH_ATR*atr) < 2):
            continue
        yield i, min(floor, b.low[i])-RANGE_STOP_ATR*atr, ceiling-RANGE_STOP_ATR*atr, (floor+ceiling)/2


def fibonacci(b):
    used = -1
    for i in range(LEG_MAX_BARS+FIB_MAX_AGE, b.n):
        if not b.rejection[i]:
            continue
        w = i-FIB_MAX_AGE
        top = w+int(np.argmax(b.high[w:i+1]))
        if top == used or not FIB_MIN_AGE <= i-top < FIB_MAX_AGE:
            continue
        begin = top-LEG_MAX_BARS
        base = begin+int(np.argmin(b.low[begin:top+1]))
        high, leg = b.high[top], b.high[top]-b.low[base]
        if (leg < LEG_MIN_ATR*b.atr[top] or b.high[base:top].max(initial=0) >= high
                or b.low[i] > high-.382*leg or (b.close[top:i+1] < high-.618*leg).any()):
            continue
        used = top
        yield i, high-.786*leg-STOP_BUFFER*b.atr[i], high, np.nan


def rsi_divergence(b):
    lows, used = b.pivot_lows, -1
    for k in range(1, len(lows)):
        first, second = lows[k-1], lows[k]
        if not (DIVERGENCE_GAP[0] <= second-first <= DIVERGENCE_GAP[1] and b.low[second] < b.low[first]
                and b.rsi[first] < RSI_OVERSOLD and b.rsi[second] > b.rsi[first]):
            continue
        support = [b.low[p] for p in lows[:k-1] if p >= second-SUPPORT_BARS]
        if not any(abs(b.low[second]-s) <= SUPPORT_ATR*b.atr[second] for s in support):
            continue
        trigger = b.high[first+1:second].max()
        for i in range(second+PIVOT, min(second+CONFIRM_BARS+1, b.n)):
            if b.low[i] < b.low[second]:
                break
            if b.close[i] > trigger:
                if i > used:
                    stop = b.low[second]-STOP_BUFFER*b.atr[i]
                    yield i, stop, _two_r(b, i, stop), np.nan
                    used = i
                break


def flag(b):
    used = -1
    for i in range(30+FLAG_BARS[1], b.n):
        w = i-FLAG_BARS[1]
        top = w+int(np.argmax(b.high[w:i]))
        if top == used or i-top-1 < FLAG_BARS[0]:
            continue
        begin = top-POLE_MAX_BARS
        base = begin+int(np.argmin(b.low[begin:top+1]))
        pole = b.high[top]-b.low[base]
        if base == top or pole < POLE_MIN_ATR*b.atr[base]:
            continue
        inside = np.arange(top+1, i)
        low = b.low[top+1:i+1].min()
        if low < b.high[top]-.5*pole or b.volume[inside].mean() >= b.volume[base+1:top+1].mean():
            continue
        # Upper flag line: from the pole high, the shallowest line containing every flag high.
        slope = ((b.high[inside]-b.high[top])/(inside-top)).max()
        if b.close[i] <= b.high[top]+slope*(i-top):
            continue
        used = top
        stop = low-STOP_BUFFER*b.atr[i]
        yield i, stop, min(b.close[i]+pole, _two_r(b, i, stop)), np.nan


STRATEGIES = {'ema_pullback': ema_pullback, 'breakout_retest': breakout_retest, 'range_bounce': range_bounce,
              'fibonacci': fibonacci, 'rsi_divergence': rsi_divergence, 'flag': flag}
RISK = {name: .005 if name == 'rsi_divergence' else .01 for name in STRATEGIES}


def decisions(daily, strategy, target='article', prepared=None):
    """Frame for `daily_pullback.simulate`. target='two_r' replaces every target with plain 2R."""
    if target not in ('article', 'two_r'):
        raise ValueError('Unknown target mode')
    result = (features(daily) if prepared is None else prepared).copy()
    b = _Bars(result)
    buy = np.zeros(b.n, dtype=bool)
    stops, targets, partials = (np.full(b.n, np.nan) for _ in range(3))
    for i, stop, goal, partial in STRATEGIES[strategy](b):
        if target == 'two_r':
            goal, partial = _two_r(b, i, stop), np.nan
        if not 0 < stop < b.close[i] < goal:
            continue
        buy[i], stops[i], targets[i], partials[i] = True, stop, goal, partial
    result['buy'], result['stop_reference'], result['target_reference'] = buy, stops, targets
    result['partial_reference'], result['setup_time'] = partials, result.index
    return result
