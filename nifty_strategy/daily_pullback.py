"""Independent cash-only daily pullback experiment, not the preferred strategy."""
import numpy as np
import pandas as pd

from .indicators import rma
from .mstock_costs import limit_quantity


def decisions(daily):
    result = daily.copy()
    result['sma50'] = daily.close.rolling(50).mean()
    result['sma200'] = daily.close.rolling(200).mean()
    tr = pd.concat([daily.high-daily.low, (daily.high-daily.close.shift()).abs(),
                    (daily.low-daily.close.shift()).abs()], axis=1).max(axis=1)
    result['atr'] = rma(tr, 14)
    result['setup'] = (daily.close <= result.sma50-2*result.atr) & (result.sma200 > result.sma200.shift(20))
    result['buy'] = False
    result['stop_reference'] = np.nan
    result['target_reference'] = np.nan
    result['setup_time'] = pd.Series(pd.NaT, index=daily.index, dtype=daily.index.dtype)
    result['volume_reference'] = daily.volume.rolling(20).median()
    active = None
    for i, (stamp, row) in enumerate(result.iterrows()):
        if active is not None:
            begin, stop, target, setup_stamp = active
            if i-begin > 10 or row.low <= stop or row.close >= target:
                active = None
            elif i > begin and row.close > daily.high.iloc[i-1]:
                result.loc[stamp, ['buy', 'stop_reference', 'target_reference']] = [True, stop, target]
                result.loc[stamp, 'setup_time'] = setup_stamp
                active = None
                continue
        if active is None and row.setup:
            active = (i, row.low-.1*row.atr, row.sma50, stamp)
    return result


def simulate(frames, sessions, broker, initial_cash=500000., risk=.01, position_cap=.1,
             max_loss=.08, max_hold=60, slippage=.0005, monthly_entry_limit=None,
             min_reward_risk=0., strategy_name='daily_pullback'):
    """Daily OHLC proxy: next-session opens, gap-aware stops, stop-first ambiguity.

    An optional finite `partial_reference` on a signal sells half the shares at that price.
    """
    cash, locked = initial_cash, 0.
    holdings, marks, pending = {}, {}, {}
    trades, curve, audit = [], [], []
    monthly_entries = {}
    total_fees = 0.
    def nav():
        return cash+sum(p['quantity']*marks[s] for s, p in holdings.items())
    def fee(symbol, side, quantity, price, stamp, entry=None):
        nonlocal total_fees
        parts = broker.quote(symbol, 'swing', side, quantity, price, stamp, entry=entry, cash_funded=True)
        amount = sum(parts.values())
        broker.items.append(dict(symbol=symbol, side=side, timestamp=stamp, quantity=quantity,
                                 price=price, total=amount, **parts))
        total_fees += amount
        return amount
    def sell(symbol, price, stamp, reason, quantity=None):
        nonlocal cash, locked
        whole = holdings[symbol]
        p = whole
        if quantity is None:
            del holdings[symbol]
        else:
            share = whole['entry_fee']*quantity/whole['quantity']
            p = dict(whole, quantity=quantity, entry_fee=share)
            whole['quantity'] -= quantity
            whole['entry_fee'] -= share
        fill = price*(1-slippage)
        charge = fee(symbol, 'sell', p['quantity'], fill, stamp, p)
        proceeds = p['quantity']*fill-charge
        cash += proceeds
        locked += max(0., proceeds)
        pnl = proceeds-p['quantity']*p['entry_price']-p['entry_fee']
        trades.append(dict(symbol=symbol, strategy=strategy_name, entry_time=p['entry_time'],
            exit_time=stamp, quantity=p['quantity'], entry_price=p['entry_price'], exit_price=fill,
            stop=p['stop'], target=p['target'], pnl=pnl, fees=p['entry_fee']+charge,
            exit_reason=reason, return_pct=pnl/(p['quantity']*p['entry_price']),
            holding_sessions=p['held'], setup_time=p['setup_time']))
    def sell_partial(symbol, stamp):
        p = holdings[symbol]
        if p['quantity'] >= 2:
            sell(symbol, p['partial'], stamp, 'partial_target', p['quantity']//2)
        p['partial'] = np.nan
    for day in sessions:
        locked = 0.
        stamp = day.tz_localize('Asia/Kolkata')+pd.Timedelta(minutes=555)
        rows = {s: f.loc[day] for s, f in frames.items() if day in f.index}
        for s, row in rows.items():
            marks[s] = row.open
        for s in list(holdings):
            if s not in rows:
                continue
            p, row = holdings[s], rows[s]
            p['held'] += 1
            if row.open <= p['stop']:
                sell(s, row.open, stamp, 'gap_stop')
            elif p['held'] >= max_hold:
                sell(s, row.open, stamp, 'max_holding')
            elif row.open >= p['target']:
                sell(s, p['target'], stamp, 'target')
            elif row.open >= p['partial']:
                sell_partial(s, stamp)
        ranked = sorted(pending, key=lambda s: (-float(pending[s].get('selection_score', 0.)), s))
        month = day.strftime('%Y-%m')
        selected_symbols = monthly_entries.setdefault(month, [])
        for s in ranked:
            signal = pending[s]
            reason = None
            if s not in rows:
                reason = 'missing_next_session_bar'
            elif s in holdings or len(holdings) >= 10:
                reason = 'position_limit'
            elif monthly_entry_limit is not None and (len(selected_symbols) >= monthly_entry_limit or s in selected_symbols):
                reason = 'monthly_entry_limit'
            else:
                price = rows[s].open*(1+slippage)
                stop, target = signal.stop_reference, signal.target_reference
                if not 0 < stop < price < target or (price-stop)/price > max_loss:
                    reason = 'invalid_or_wide_stop_or_target'
                elif (target*(1-slippage)-price-price*.005)/(price-stop+price*.005) < min_reward_risk:
                    reason = 'insufficient_reward_risk'
                else:
                    equity = nav()
                    risk_per_share = price-stop+price*.005
                    quantity = int(max(0., min(equity*risk/risk_per_share, equity*position_cap/price,
                        (cash-locked)/price, signal.volume_reference*.01)))
                    quantity = limit_quantity(quantity, lambda q: q*price+sum(broker.quote(
                        s, 'swing', 'buy', q, price, stamp, cash_funded=True).values()) <= cash-locked)
                    if quantity < 1:
                        reason = 'cash_or_liquidity_limit'
                    else:
                        charge = fee(s, 'buy', quantity, price, stamp)
                        partial = signal.get('partial_reference', np.nan)
                        cash -= quantity*price+charge
                        holdings[s] = dict(quantity=quantity, entry_price=price, entry_fee=charge,
                            entry_time=stamp, stop=stop, target=target, held=0,
                            partial=partial if partial > price else np.nan,
                            setup_time=signal.setup_time, cash_funded=True)
                        selected_symbols.append(s)
                        audit.append(dict(symbol=s, timestamp=stamp, event='entry_selected',
                            selection_score=signal.get('selection_score', 0.),
                            support_reactions=signal.get('support_reactions', np.nan)))
            if reason:
                audit.append(dict(symbol=s, timestamp=stamp, event='rejected_entry', reason=reason))
        close_stamp = stamp.normalize()+pd.Timedelta(minutes=930)
        for s in list(holdings):
            if s not in rows:
                audit.append(dict(symbol=s, timestamp=close_stamp, event='stale_mark_missing_session'))
                continue
            p, row = holdings[s], rows[s]
            if row.low <= p['stop']:
                sell(s, p['stop'], close_stamp, 'stop')
            elif row.high >= p['target']:
                if row.high >= p['partial']:
                    sell_partial(s, close_stamp)
                sell(s, p['target'], close_stamp, 'target')
            elif row.high >= p['partial']:
                sell_partial(s, close_stamp)
        for s, row in rows.items():
            marks[s] = row.close
        pending = {s: row for s, row in rows.items() if row.buy}
        if day == sessions[-1]:
            for s in list(holdings):
                sell(s, marks[s], close_stamp, 'end_of_data')
        curve.append(dict(timestamp=close_stamp, equity=nav(), cash=cash,
                          gross_exposure=nav()-cash, positions=len(holdings)))
        if cash < -1e-6:
            raise ValueError('Cash-only portfolio overdrawn')
    trades, curve = pd.DataFrame(trades, columns=['symbol', 'strategy', 'entry_time', 'exit_time',
        'quantity', 'entry_price', 'exit_price', 'stop', 'target', 'pnl', 'fees', 'exit_reason',
        'return_pct', 'holding_sessions', 'setup_time']), pd.DataFrame(curve)
    pnl = trades.pnl if len(trades) else pd.Series(dtype=float)
    final = curve.equity.iloc[-1]
    years = (sessions[-1]-sessions[0]).days/365.25
    summary = dict(initial_cash=initial_cash, final_equity=final, total_return=final/initial_cash-1,
        cagr=(final/initial_cash)**(1/years)-1, trades=len(trades),
        win_rate=float((pnl>0).mean()) if len(pnl) else None,
        profit_factor=float(pnl[pnl>0].sum()/-pnl[pnl<0].sum()) if (pnl<0).any() else None,
        max_drawdown_daily=float((curve.equity/curve.equity.cummax().clip(lower=initial_cash)-1).min()),
        total_transaction_fees=total_fees, interest_paid=0., expectancy_pnl=float(pnl.mean()) if len(pnl) else None,
        mean_holding_sessions=float(trades.holding_sessions.mean()) if len(pnl) else None,
        average_capital_utilization=float((curve.gross_exposure/curve.equity).mean()),
        ledger_reconciliation_error=float(pnl.sum()-(final-initial_cash)), live_ready=False)
    if abs(summary['ledger_reconciliation_error']) > .001:
        raise ValueError('Ledger mismatch')
    return summary, trades, curve, pd.DataFrame(audit, columns=['symbol', 'timestamp', 'event',
        'reason', 'selection_score', 'support_reactions'])
