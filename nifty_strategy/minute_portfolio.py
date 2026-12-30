"""One cash portfolio for comparing strategies on minute bars.

Exits depend only on prices, so `walk_exit` resolves each candidate once and `portfolio` then allocates cash.
"""
import heapq

import numpy as np
import pandas as pd

from .mstock_costs import limit_quantity
from .rupeezy_costs import RupeezyCosts

SLIP = .0005
MINUTE = pd.Timedelta(minutes=1)


def walk_exit(bars, k, stop, target, max_hold, partial=np.nan, support=None, hold_exit='close'):
    """First exit after entering at the open of minute k: (index, price, reason, at_open, partial index).

    bars: open/high/low/close arrays, session numbers, sorted, plus hour_close when support is used. In one
    minute the order is gap stop, target at the open, support break, stop, target. The entry minute's own open
    cannot trigger an exit. hold_exit 'close' leaves at the last close of session entry+max_hold, 'open' at its open.
    """
    session = bars['session']
    side = 'right' if hold_exit == 'close' else 'left'
    limit = int(np.searchsorted(session, session[k]+max_hold, side=side))
    end = min(limit+(hold_exit == 'open'), len(session))
    o, h, l = (bars[name][k:end] for name in ('open', 'high', 'low'))
    later = np.ones(end-k, dtype=bool)
    later[0] = False
    broken = later & (bars['hour_close'][k:end] < support) if support is not None else np.zeros(end-k, dtype=bool)
    rules = [(later & (o <= stop), o, 'gap_stop', True), (later & (o >= target), target, 'target', True),
             (broken, o, 'support_break', True)]
    if hold_exit == 'open' and limit < len(session):
        expired = np.zeros(end-k, dtype=bool)
        expired[-1] = True
        rules.append((expired, o, 'max_holding', True))
    rules += [(l <= stop, stop, 'stop', False), (h >= target, target, 'target', False)]
    best = None
    for mask, price, reason, at_open in rules:
        j = int(mask.argmax())
        if mask[j] and (best is None or j < best[0]):
            best = j, float(price[j]) if isinstance(price, np.ndarray) else price, reason, at_open
    if best is None:
        reason = 'max_holding' if limit < len(session) else 'end_of_data'
        best = end-k-1, float(bars['close'][end-1]), reason, False
    j, price, reason, at_open = best
    half = None
    if np.isfinite(partial):
        reached = h[:j+1] >= partial
        first = int(reached.argmax())
        # In the final minute only a target proves the partial level was reached before the exit.
        if reached[first] and (first < j or reason == 'target'):
            half = k+first
    return k+j, price, reason, at_open, half


def portfolio(candidates, closes, risk, cap=.1, max_positions=10, initial=500000., seed=None):
    """Cash only, next-session reuse of sale proceeds, Rupeezy Trader delivery charges.

    closes: forward-filled daily closes for every session. seed ranks simultaneous signals at random;
    otherwise they are ranked by symbol.
    """
    broker = RupeezyCosts(set(), {}, 'trader')
    order = candidates.assign(rank=np.random.default_rng(seed).random(len(candidates)) if seed is not None
                              else candidates.symbol)
    order = order.sort_values(['entry_time', 'rank'])
    by_day = dict(tuple(order.groupby(order.entry_time.dt.normalize().dt.tz_localize(None))))
    cash, locked, fees, held, exits, trades, curve = initial, 0., 0., {}, [], [], []
    count = 0

    def fee(symbol, side, quantity, price, stamp, entry=None):
        return sum(broker.quote(symbol, 'swing', side, quantity, price, stamp, entry=entry, cash_funded=True).values())

    def settle(until):
        nonlocal cash, locked, fees
        while exits and exits[0][0] <= until:
            stamp, _, symbol, price, reason, whole = heapq.heappop(exits)
            p = held[symbol]
            quantity = p['quantity'] if whole else p['entered']//2
            if not quantity:
                continue
            fill = price*(1-SLIP)
            charge = fee(symbol, 'sell', quantity, fill, stamp, p)
            proceeds = quantity*fill-charge
            cash, locked, fees = cash+proceeds, locked+max(0., proceeds), fees+charge
            p['quantity'] -= quantity
            p['proceeds'] += proceeds
            if whole:
                trades.append(dict(symbol=symbol, entry_time=p['entry_time'], exit_time=stamp, quantity=p['entered'],
                    entry_price=p['entry_price'], exit_price=fill, exit_reason=reason, pnl=p['proceeds']-p['cost'],
                    cost=p['cost']))
                del held[symbol]

    previous = None
    for day in closes.index:
        locked = 0.
        for c in by_day.get(day, order.iloc[:0]).itertuples(index=False):
            settle(c.entry_time)
            if c.symbol in held or len(held) >= max_positions:
                continue
            price = c.entry_open*(1+SLIP)
            nav = cash+sum(p['quantity']*(p['entry_price'] if p['day'] == day else previous[s]) for s, p in held.items())
            spendable = cash-locked
            quantity = int(max(0., min(nav*risk/(price-c.stop+price*.005), nav*cap/price, spendable/price, c.volume_limit)))
            quantity = limit_quantity(quantity, lambda q: q*price+fee(c.symbol, 'buy', q, price, c.entry_time) <= spendable)
            if quantity < 1:
                continue
            charge = fee(c.symbol, 'buy', quantity, price, c.entry_time)
            cash, fees, count = cash-quantity*price-charge, fees+charge, count+1
            held[c.symbol] = dict(entry_time=c.entry_time, day=day, entry_price=price, quantity=quantity, entered=quantity,
                                  cost=quantity*price+charge, proceeds=0.)
            if pd.notna(c.partial_time):
                heapq.heappush(exits, (c.partial_time, count-.5, c.symbol, c.partial_price, 'partial', False))
            heapq.heappush(exits, (c.exit_time, count, c.symbol, c.exit_price, c.exit_reason, True))
        settle(day.tz_localize('Asia/Kolkata')+pd.Timedelta(hours=23))
        previous = closes.loc[day]
        invested = sum(p['quantity']*previous[s] for s, p in held.items())
        curve.append((day, cash+invested, invested/(cash+invested)))
    if held:
        raise ValueError('A position outlived the calendar')
    trades = pd.DataFrame(trades, columns=['symbol', 'entry_time', 'exit_time', 'quantity', 'entry_price', 'exit_price',
                                           'exit_reason', 'pnl', 'cost'])
    curve = pd.DataFrame(curve, columns=['date', 'equity', 'exposure']).set_index('date')
    final, pnl = curve.equity.iloc[-1], trades.pnl
    if abs(pnl.sum()-(final-initial)) > .01:
        raise ValueError('Ledger mismatch')
    years = (curve.index[-1]-curve.index[0]).days/365.25
    summary = dict(total_return=final/initial-1, cagr=(final/initial)**(1/years)-1 if years else 0.,
        max_drawdown_daily=float((curve.equity/curve.equity.cummax().clip(lower=initial)-1).min()), positions=len(trades),
        win_rate=float((pnl > 0).mean()), profit_factor=float(pnl[pnl > 0].sum()/-pnl[pnl < 0].sum()) if (pnl < 0).any() else None,
        average_capital_used=float(curve.exposure.mean()), fees=fees)
    return summary, trades, curve
