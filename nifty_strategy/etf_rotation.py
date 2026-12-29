"""C54 economic rules and fail-closed execution checks. No broker integration."""
from dataclasses import dataclass
from decimal import Decimal, ROUND_CEILING, ROUND_FLOOR
import math

import pandas as pd

UNIVERSE = tuple('NIFTYBEES JUNIORBEES MID150BEES MIDSELIETF MONIFTY500 HDFCSML250 MOM100 BANKBEES PSUBNKBEES PVTBANIETF FINIETF ITBEES PHARMABEES AUTOBEES CONSUMBEES CONSUMER FMCGIETF CHEMICAL METALIETF OILIETF COMMOIETF INFRAIETF CPSEETF ICICIB22 MOCAPITAL MODEFENCE MOREALTY MOTOUR GROWWPOWER GROWWRAIL GROWWHOSPI DIVOPPBEES EVINDIA INTERNET MNC SELECTIPO TOP10ADD LOWVOLIETF NV20IETF QUAL30IETF NIFTYQLITY MONQ50 HDFCGROWTH MOM50 MOMENTUM50 MOVALUE MON100 MAFANG HNGSNGBEES GOLDBEES SILVERBEES LTGILTBEES EBBETF0430 GILT5YBEES'.split())


def validate_daily(frame):
    required = {'date', 'open', 'high', 'low', 'close', 'volume'}
    if not required <= set(frame):
        raise ValueError('Missing daily OHLCV columns')
    result = frame.copy()
    result['date'] = pd.to_datetime(result.date, errors='raise').dt.normalize()
    if result.date.isna().any() or result.date.duplicated().any():
        raise ValueError('Missing or duplicate daily dates')
    for name in required - {'date'}:
        result[name] = pd.to_numeric(result[name], errors='raise')
        if not result[name].map(math.isfinite).all():
            raise ValueError('Nonfinite daily data')
    if (result[['open', 'high', 'low', 'close']] <= 0).any().any() or (result.volume < 0).any():
        raise ValueError('Invalid prices or volume')
    if ((result.high < result[['open', 'close', 'low']].max(axis=1)) |
            (result.low > result[['open', 'close', 'high']].min(axis=1))).any():
        raise ValueError('Invalid price bounds')
    return result.sort_values('date').set_index('date')


def rank_at(frames, stamp, sessions, universe=None):
    """An unexplained gap blocks the entire ranking, not just one competitor."""
    rows = []
    for order, symbol in enumerate(UNIVERSE if universe is None else universe):
        if symbol not in frames:
            raise ValueError(f'{symbol}: missing cache')
        history = frames[symbol].loc[:stamp]
        if not history.empty:
            expected_history = sessions[(sessions >= history.index[0]) & (sessions <= stamp)]
            if len(expected_history) >= 262 and len(history) < 262:
                raise ValueError(f'{symbol}: insufficient rows caused by unexplained session gaps')
        if history.empty or len(history) < 262:
            rows.append(dict(symbol=symbol, status='insufficient_history', score=None))
            continue
        window = history.iloc[-262:]
        expected = sessions[(sessions >= window.index[0]) & (sessions <= stamp)]
        if stamp not in window.index or not expected.equals(window.index):
            raise ValueError(f'{symbol}: missing or extra sessions in active window')
        close = float(history.close.iloc[-1])
        returns = [(close / float(history.close.iloc[-1-k])-1)*100 for k in (21, 63, 126, 252)]
        score = sum(w*r for w, r in zip((.15, .40, .30, .15), returns))
        dma = float(history.close.iloc[-200:].mean())
        rows.append(dict(symbol=symbol, status='eligible', score=score, close=close,
                         dma200=dma, entry_gate=close > dma, order=order,
                         median_volume=float(history.volume.iloc[-20:].median()),
                         **{f'return_{k}': r for k, r in zip((21, 63, 126, 252), returns)}))
    ranked = sorted((r for r in rows if r['status']=='eligible'), key=lambda r: (-r['score'], r['order']))
    for rank, row in enumerate(ranked, 1):
        row['rank'] = rank
        row['target'] = rank <= 6
    return rows, ranked[:6]


def exit_reason(entry, peak, close, target):
    peak = max(peak, close)
    flags = dict(SL=close <= entry*.85, Trail=close <= peak*.80, Rotation=not target)
    return peak, next((name for name, hit in flags.items() if hit), None), flags


@dataclass(frozen=True)
class Quote:
    bid: float
    ask: float
    age_seconds: float
    opposite_depth: int
    cumulative_volume: int


def entry_ceiling(quote, initial_mid, signal_close, tick):
    """Highest price for an entry worked through the opening window; raises while the quote is unsuitable."""
    values = (quote.bid, quote.ask, quote.age_seconds, initial_mid, signal_close, tick)
    if not all(math.isfinite(v) for v in values) or not 0 <= quote.age_seconds <= 2:
        raise ValueError('Invalid/stale quote')
    if not 0 < quote.bid <= quote.ask or min(initial_mid, signal_close, tick) <= 0:
        raise ValueError('Invalid book or instrument')
    if (quote.ask-quote.bid)/((quote.ask+quote.bid)/2)*10000 > 25:
        raise ValueError('Gap between buy and sell prices above 0.25%')
    if quote.ask/signal_close-1 > .02:
        raise ValueError('Price more than 2% above the review close')
    d = lambda x: Decimal(str(x))
    ceiling = (d(min(initial_mid*1.005, signal_close*1.02))/d(tick)).to_integral_value(rounding=ROUND_FLOOR)*d(tick)
    if d(quote.ask) > ceiling:
        raise ValueError('Price more than 0.5% above the first usable quote')
    return ceiling


def execution_child(side, quote, initial_mid, signal_close, tick, lot, remaining,
                    filled_today=0, entry_volume_cap=None, band_low=None, band_high=None):
    """Return (limit, units); absent verified inputs block an attempt."""
    if side not in ('buy', 'sell'):
        raise ValueError('Unknown side')
    values = (quote.bid, quote.ask, quote.age_seconds, initial_mid, signal_close, tick)
    if not all(math.isfinite(v) for v in values) or not 0 <= quote.age_seconds <= 2:
        raise ValueError('Invalid/stale quote')
    if not 0 < quote.bid <= quote.ask or min(initial_mid, signal_close, tick, lot) <= 0:
        raise ValueError('Invalid book or instrument')
    if band_low is None or band_high is None or not 0 < band_low <= band_high:
        raise ValueError('Verified price bands required')
    mid = (quote.bid+quote.ask)/2
    if side == 'buy' and ((quote.ask-quote.bid)/mid*10000 > 25 or quote.ask/signal_close-1 > .02):
        raise ValueError('Spread/gap entry rejection')
    d = lambda x: Decimal(str(x))
    rounded = lambda value, rounding: (d(value)/d(tick)).to_integral_value(rounding=rounding)*d(tick)
    if side == 'buy':
        collar = rounded(min(initial_mid*1.005, signal_close*1.02), ROUND_FLOOR)
        limit = rounded(quote.ask, ROUND_CEILING)
        if limit > collar or entry_volume_cap is None:
            raise ValueError('Entry collar or volume cap unavailable')
    else:
        collar = rounded(initial_mid*.99, ROUND_CEILING)
        limit = rounded(quote.bid, ROUND_FLOOR)
        if limit < collar:
            raise ValueError('Exit collar rejection')
    if not d(band_low) <= limit <= d(band_high):
        raise ValueError('Price band rejection')
    cap = min(remaining, max(0, math.floor(.05*quote.cumulative_volume)-filled_today),
              math.floor(.1*quote.opposite_depth))
    if side == 'buy':
        cap = min(cap, max(0, entry_volume_cap-filled_today))
    units = int(cap//lot)*lot
    if units <= 0:
        raise ValueError('No verified executable volume/depth')
    return limit, units
def momentum_exit_flags(close, sessions, period=50, confirmations=2):
    """Completed-session SMA breaks; missing sessions interrupt confirmation."""
    aligned = close.reindex(sessions)
    average = aligned.rolling(period, min_periods=period).mean()
    below = aligned.lt(average)
    return below.rolling(confirmations, min_periods=confirmations).sum().eq(confirmations)
