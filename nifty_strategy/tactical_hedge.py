"""Point-in-time market warnings and cash-funded protective-put arithmetic."""
import math

import numpy as np
import pandas as pd

POLICIES = ('fast_weakness', 'support_break', 'bear_regime', 'vix_confirmed', 'monthly_control')


def pre_expiry_exit_day(expiry, sessions):
    if expiry > sessions[-1]:
        return None
    previous = sessions[sessions < expiry]
    if len(previous) < 2:
        raise ValueError('Insufficient calendar before expiry')
    return previous[-2]


def market_signals(nifty, vix):
    close = nifty.close
    result = pd.DataFrame(index=nifty.index)
    for period in (20, 50, 200):
        result[f'sma{period}'] = close.rolling(period, min_periods=period).mean()
    result['close'] = close
    result['prior20low'] = nifty.low.shift().rolling(20, min_periods=20).min()
    result['return5'] = close.pct_change(5, fill_method=None)
    result['vix'] = vix.close.reindex(nifty.index)
    result['prior_vix75'] = result.vix.shift().rolling(60, min_periods=60).quantile(.75)
    weak = (close < result.sma20) & (result.return5 < -.02)
    result['fast_weakness'] = weak & weak.shift(fill_value=False)
    result['support_break'] = (close < result.prior20low) & (close < result.sma50)
    regime = (close < result.sma200) & (result.sma50 < result.sma50.shift(5))
    result['bear_regime'] = regime & regime.shift(fill_value=False)
    result['vix_confirmed'] = weak & (result.vix > result.prior_vix75)
    for period in (20, 50):
        bullish = close > result[f'sma{period}']
        result[f'bull{period}'] = bullish & bullish.shift(fill_value=False)
    result['bear_regime'] &= ~result.bull50
    return result


def stop_risks(cost, quantity, mark, stop, slippage, fees):
    net_stop_value = quantity*stop*(1-slippage)*(1-fees)
    return max(0., cost-net_stop_value), max(0., quantity*mark-net_stop_value)


def option_proceeds(price, quantity, lots, slippage=.02, fee_rate=.0012):
    return price*(1-slippage)*quantity*(1-fee_rate)-20*lots


def target_price(debit, risk, quantity, lots, fraction=.5, slippage=.02, fee_rate=.0012):
    if quantity <= 0 or lots <= 0 or risk <= 0:
        raise ValueError('Target requires positive holdings and frozen stop risk')
    return (debit+fraction*risk+20*lots)/(quantity*(1-slippage)*(1-fee_rate))


def lots_to_buy(cash, exposure, spot, lot, premium, prior_volume):
    values = (cash, exposure, spot, lot, premium, prior_volume)
    if not all(math.isfinite(v) for v in values) or min(spot, lot, premium) <= 0:
        raise ValueError('Invalid hedge funding inputs')
    per_lot_debit = premium*1.02*lot*1.0012+20
    # Full underlying notional cap; reserve an extra fixed exit brokerage charge.
    return max(0, min(math.floor(exposure/(spot*lot)),
                      math.floor(cash/(per_lot_debit+20)), math.floor(prior_volume*.01/lot)))


def valid_option_row(row, expiry, strike):
    if pd.Timestamp(row.FH_EXPIRY_DT) != expiry or float(row.FH_STRIKE_PRICE) != strike:
        raise ValueError('Wrong option contract')
    if row.FH_SYMBOL != 'NIFTY' or row.FH_OPTION_TYPE != 'PE':
        raise ValueError('Wrong option underlying/type')
    fields = ['FH_OPENING_PRICE', 'FH_TRADE_HIGH_PRICE', 'FH_TRADE_LOW_PRICE',
              'FH_CLOSING_PRICE', 'FH_TOT_TRADED_QTY', 'FH_MARKET_LOT']
    values = [float(row[k]) for k in fields]
    if not np.isfinite(values).all() or min(values) <= 0:
        raise ValueError('Unpriced or untraded option row')
    o, h, l, c = values[:4]
    if h < max(o, c, l) or l > min(o, c):
        raise ValueError('Invalid option OHLC bounds')
    return row
