"""Market-triggered put overlay with frozen stop-risk profit taking; no equity edits."""
import itertools
import json
import sys
from pathlib import Path

import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from nifty_strategy.tactical_hedge import (POLICIES, lots_to_buy, option_proceeds,
    target_price, valid_option_row, pre_expiry_exit_day)

OUT = ROOT/'reports/tactical-hedge-research-v1'
RAW = ROOT/'data/external/tactical-hedge-2024'


def read_dates(path):
    frame = pd.read_csv(path, index_col='date')
    frame.index = pd.to_datetime(frame.index)
    if frame.index.has_duplicates:
        raise ValueError('Duplicate session marks')
    return frame.sort_index()


def contract_row(frame, day, contract, full=True):
    if day not in frame.index:
        raise ValueError(f'Missing held/required contract quote: {day.date()}')
    row = frame.loc[day]
    if isinstance(row, pd.DataFrame):
        raise ValueError('Duplicate option quotes')
    expiry, strike = pd.Timestamp(contract['expiry']), contract['strike']
    if full:
        return valid_option_row(row, expiry, strike)
    if (pd.Timestamp(row.FH_EXPIRY_DT) != expiry or float(row.FH_STRIKE_PRICE) != strike
            or row.FH_SYMBOL != 'NIFTY' or row.FH_OPTION_TYPE != 'PE'
            or not 0 < float(row.FH_OPENING_PRICE) < float('inf')
            or not 0 < float(row.FH_MARKET_LOT) < float('inf')):
        raise ValueError('Invalid opening quote or contract')
    return row


def performance(series, initial):
    years = (series.index[-1]-series.index[0]).days/365.25
    returns = series.pct_change().dropna()
    return dict(final_equity=float(series.iloc[-1]), total_return=float(series.iloc[-1]/initial-1),
        cagr=float((series.iloc[-1]/initial)**(1/years)-1),
        drawdown=float((series/series.cummax().clip(lower=initial)-1).min()),
        worst_day=float(returns.min()))


def simulate(exposure, signals, discovery, frames, policy, strike_name, fill_mode, risk_basis):
    cash, receivable, position, pending_buy, pending_exit = 25000., 0., None, None, None
    armed, path, trades, decisions = True, [], [], []
    monthly = policy.startswith('monthly')
    take_profit = policy != 'monthly_expiry'
    month_first = exposure.index.to_series().groupby(exposure.index.to_period('M')).first()
    condition = (pd.Series(exposure.index.isin(month_first), index=exposure.index) if monthly else signals[policy])
    fresh = condition & ~condition.shift(fill_value=False)
    invalid = None

    def sell(day, raw_price, reason):
        nonlocal position, receivable
        proceeds = option_proceeds(raw_price, position['quantity'], position['lots'])
        receivable += proceeds
        pnl = proceeds-position['debit']
        trades.append(dict(signal=str(position['signal'].date()), entry=str(position['entry'].date()),
            exit=str(day.date()), expiry=position['contract']['expiry'], strike=position['contract']['strike'],
            lots=position['lots'], quantity=position['quantity'], frozen_risk=position['risk'],
            profit_target=position['target_profit'], entry_debit=position['debit'], exit_proceeds=proceeds,
            pnl=pnl, target_achieved=pnl+1e-7 >= position['target_profit'], reason=reason))
        position = None

    for day in exposure.index:
        cash += receivable
        receivable = 0.
        try:
            if position:
                frame = frames[position['contract']['file']]
                row = contract_row(frame, day, position['contract'], full=False)
                if int(row.FH_MARKET_LOT) != position['lot']:
                    raise ValueError('Held contract lot size changed')
                expiry_exit = pre_expiry_exit_day(pd.Timestamp(position['contract']['expiry']), signals.index)
                if pending_exit or (expiry_exit is not None and day >= expiry_exit):
                    sell(day, float(row.FH_OPENING_PRICE), pending_exit or 'pre_expiry')
                    pending_exit = None
            if pending_buy and position is None:
                signal_day = pending_buy
                pending_buy = None
                signal_exposure = exposure.loc[signal_day]
                record = discovery.get(str(signal_day.date()))
                contract = record.get('contracts', {}).get(strike_name) if record else None
                risk = float(signal_exposure[risk_basis])
                if contract is None:
                    decisions.append(dict(date=str(day.date()), signal=str(signal_day.date()), reason='missing_signal_contract'))
                elif (pd.Timestamp(contract['expiry'])-day).days <= 2:
                    decisions.append(dict(date=str(day.date()), reason='too_close_to_expiry'))
                else:
                    frame = frames[contract['file']]
                    entry_error = False
                    try:
                        prior = contract_row(frame, signal_day, contract)
                        row = contract_row(frame, day, contract, full=False)
                    except ValueError as exc:
                        decisions.append(dict(date=str(day.date()), reason='unavailable_entry_quote', detail=str(exc)))
                        entry_error = True
                    lot = int(row.FH_MARKET_LOT) if not entry_error else 1
                    lots = (lots_to_buy(cash, float(signal_exposure.domestic_notional), float(record['spot']),
                                       lot, float(row.FH_OPENING_PRICE), float(prior.FH_TOT_TRADED_QTY)) if not entry_error else 0)
                    if (not lots or (take_profit and risk <= 0)) and not entry_error:
                        decisions.append(dict(date=str(day.date()), reason='unfundable_or_no_stop_risk',
                            reserve_cash=cash, domestic_notional=float(signal_exposure.domestic_notional)))
                    elif lots and not entry_error:
                        quantity = lots*lot
                        debit = float(row.FH_OPENING_PRICE)*1.02*quantity*1.0012+20*lots
                        cash -= debit
                        position = dict(contract=contract, quantity=quantity, lot=lot, lots=lots, debit=debit,
                            entry=day, signal=signal_day, risk=risk, target_profit=.5*risk,
                            target=target_price(debit, risk, quantity, lots) if take_profit else float('inf'))
                        armed = False
            if position:
                row = contract_row(frames[position['contract']['file']], day, position['contract'])
                if fill_mode == 'standing_limit_proxy' and float(row.FH_TRADE_HIGH_PRICE) >= position['target']:
                    if position['quantity'] > float(row.FH_TOT_TRADED_QTY)*.01:
                        raise ValueError('Target fill exceeds daily liquidity proxy')
                    raw_price = max(float(row.FH_OPENING_PRICE), position['target'])
                    sell(day, raw_price, 'half_frozen_stop_risk')
                elif (take_profit and fill_mode == 'close_then_open'
                      and option_proceeds(float(row.FH_CLOSING_PRICE), position['quantity'], position['lots'])-position['debit'] >= position['target_profit']):
                    pending_exit = 'half_frozen_stop_risk'
                if position and exposure.loc[day, 'domestic_notional'] <= 0:
                    pending_exit = pending_exit or 'no_domestic_equity_exposure'
            bullish = bool(signals.loc[day, 'bull50' if policy == 'bear_regime' else 'bull20'])
            if bullish and not monthly:
                armed = True
                if position:
                    pending_exit = pending_exit or 'bullish_recovery'
            if not position and not pending_buy and (armed or monthly) and bool(fresh.loc[day]):
                if exposure.loc[day, 'domestic_notional'] > 0 and (not take_profit or exposure.loc[day, risk_basis] > 0):
                    pending_buy = day
            mark = 0.
            if position:
                row = contract_row(frames[position['contract']['file']], day, position['contract'])
                mark = float(row.FH_CLOSING_PRICE)*position['quantity']
            if cash < -1e-7 or cash+receivable < -1e-7:
                raise AssertionError('Hedge account borrowed cash')
            path.append(dict(date=str(day.date()), equity=float(exposure.loc[day, 'cash_control']-25000+cash+receivable+mark),
                cash_control=float(exposure.loc[day, 'cash_control']), hedge_cash=cash,
                unsettled_proceeds=receivable, option_value=mark, hedge_account=cash+receivable+mark))
        except ValueError as exc:
            invalid = dict(date=str(day.date()), error=str(exc), contract=position['contract'] if position else None)
            break
    curve = pd.DataFrame(path).set_index('date')
    curve.index = pd.to_datetime(curve.index)
    open_pnl = float(curve.option_value.iloc[-1])-position['debit'] if position else 0.
    if not invalid and abs(float(curve.hedge_account.iloc[-1])-25000-sum(t['pnl'] for t in trades)-open_pnl) > .01:
        raise AssertionError('Hedge cash and P&L reconciliation failed')
    return curve, trades, decisions, invalid, open_pnl


def main():
    signals = read_dates(OUT/'market-signals.csv')
    discovery = {r['signal']: r for r in json.loads((RAW/'contract-audit.json').read_text()) if r['status'] == 'downloaded'}
    frames = {}
    for record in discovery.values():
        for contract in record['contracts'].values():
            file = contract['file']
            if file not in frames:
                frame = pd.read_csv(ROOT/file)
                frame.index = pd.to_datetime(frame.FH_TIMESTAMP, format='%d-%b-%Y')
                frames[file] = frame.sort_index()
    comparison, yearly = [], []
    for profile in ('original4x', 'balanced1x'):
        exposure = read_dates(OUT/f'{profile}-exposure.csv')
        control = performance(exposure.cash_control, 500000.)
        comparison.append(dict(profile=profile, policy='cash_reserve_control', valid=True,
            **control, hedge_pnl=0., hedge_trades=0, target_hits=0, reserve_final=25000.))
        variants = itertools.product((*POLICIES, 'monthly_expiry'), ('atm', 'otm3'),
                                     ('standing_limit_proxy', 'close_then_open'), ('entry_stop_risk', 'mark_stop_risk'))
        for policy, strike, fill_mode, basis in variants:
            if policy == 'monthly_expiry' and (fill_mode != 'close_then_open' or basis != 'entry_stop_risk'):
                continue
            name = f'{profile}-{policy}-{strike}-{fill_mode}-{basis}'
            curve, trades, decisions, invalid, open_pnl = simulate(exposure, signals, discovery, frames, policy, strike, fill_mode, basis)
            path = OUT/'policies'/name
            path.mkdir(parents=True, exist_ok=True)
            curve.to_csv(path/'equity.csv', index_label='date')
            pd.DataFrame(trades).to_csv(path/'hedge-trades.csv', index=False)
            pd.DataFrame(decisions).to_csv(path/'decisions.csv', index=False)
            row = dict(profile=profile, policy=policy, strike=strike, target_fill=fill_mode, risk_basis=basis,
                valid=invalid is None, hedge_trades=len(trades), target_hits=sum(t['target_achieved'] for t in trades),
                premiums_paid=sum(t['entry_debit'] for t in trades), hedge_closed_pnl=sum(t['pnl'] for t in trades),
                open_option_pnl=open_pnl, hedge_pnl=float(curve.hedge_account.iloc[-1])-25000,
                reserve_final=float(curve.hedge_account.iloc[-1]), skipped_entries=len(decisions), invalid=invalid)
            if not invalid:
                row.update(performance(curve.equity, 500000.))
                row['net_benefit_vs_cash_control'] = row['final_equity']-control['final_equity']
                previous = 500000.
                for year, group in curve.groupby(curve.index.year):
                    yearly.append(dict(policy=name, year=int(year), initial=previous, final=float(group.equity.iloc[-1]),
                        net_return=float(group.equity.iloc[-1]/previous-1),
                        drawdown=float((group.equity/group.equity.cummax().clip(lower=previous)-1).min())))
                    previous = float(group.equity.iloc[-1])
            (path/'audit.json').write_text(json.dumps(row, indent=2))
            comparison.append(row)
    table = pd.DataFrame(comparison)
    table.drop(columns='invalid').to_csv(OUT/'comparison.csv', index=False)
    pd.DataFrame(yearly).to_csv(OUT/'annual-comparison.csv', index=False)
    primary = table[table.valid & (table.risk_basis == 'entry_stop_risk') & (table.target_fill == 'standing_limit_proxy') & ~table.policy.str.startswith('monthly')]
    print(primary[['profile','policy','strike','final_equity','cagr','drawdown','worst_day','hedge_pnl','hedge_trades','target_hits']].to_string(index=False), flush=True)
    print('Valid policies:', int(table.valid.sum()), '/', len(table), flush=True)


if __name__ == '__main__':
    main()
