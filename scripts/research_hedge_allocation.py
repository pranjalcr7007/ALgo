"""Funded allocation/exit experiments using actual cached NIFTY put histories."""
import itertools
import hashlib
import json
import sys
from pathlib import Path

import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT/'scripts'))
from research_tactical_hedges import read_dates, contract_row, performance
from nifty_strategy.tactical_hedge import pre_expiry_exit_day, option_proceeds
from nifty_strategy.tactical_hedge import valid_option_row
from nifty_strategy.hedge_allocation import implied_delta, funded_lots, partial_lots

BASE = ROOT/'reports/tactical-hedge-research-v1'
RAW = ROOT/'data/external/tactical-hedge-2024'
OUT = ROOT/'reports/hedge-allocation-research-v1'


def experiment(exposure, signals, discovery, frames, config):
    cash, receivable, position = 25000., 0., None
    buy, sell, add = None, None, False
    trades, decisions, curve = [], [], []
    spent, years, invalid = {}, {}, None
    market = signals.reindex(exposure.index)
    monthly = exposure.index.to_series().groupby(exposure.index.to_period('M')).first()
    monthly_signal = pd.Series(exposure.index.isin(monthly), index=exposure.index)
    if config['timing'] == 'events':
        dates = pd.to_datetime(json.loads((BASE/'event-signals.json').read_text()))
        trigger = pd.Series(exposure.index.isin(dates), index=exposure.index)
    elif config['timing'] == 'immediate':
        trigger = pd.Series(False, index=exposure.index)
        eligible = exposure.index[exposure.domestic_notional > 0]
        if len(eligible):
            trigger.loc[eligible[0]] = True
    elif config['timing'] == 'monthly':
        trigger = monthly_signal
    elif config['timing'] == 'strength':
        trigger = monthly_signal & market.bull20
    else:
        condition = market[config['timing']].astype(bool)
        trigger = condition & ~signals[config['timing']].shift(fill_value=False).reindex(exposure.index)
    all_premium, total_fees, stages_missed = 0., 0., 0

    def execute_sale(day, row, lots, reason):
        nonlocal cash, receivable, position, total_fees, add
        quantity = lots * position['lot']
        raw = float(row.FH_OPENING_PRICE)
        proceeds = option_proceeds(raw, quantity, lots, slippage=config['slippage'])
        basis = position['remaining_debit'] * lots / position['lots']
        fees = raw*(1-config['slippage'])*quantity*.0012 + 20*lots
        total_fees += fees
        trades.append(dict(entry=position['entry'], exit=str(day.date()), expiry=position['contract']['expiry'],
            strike=position['contract']['strike'], lots=lots, quantity=quantity,
            entry_debit=basis, exit_proceeds=proceeds, pnl=proceeds-basis, reason=reason,
            frozen_risk=position['risk'], initial_delta=position['delta'], initial_iv=position['iv'],
            entry_model_delta_exposure=position['delta_exposure'], initial_nav=position['initial_nav'],
            initial_budget=position['budget']))
        receivable += proceeds
        position['remaining_debit'] -= basis
        position['lots'] -= lots
        position['realized'] += proceeds-basis
        if position['lots'] == 0:
            position = None
            add = False

    for day in exposure.index:
        cash += receivable
        receivable = 0.
        years.setdefault(day.year, float(curve[-1]['equity']) if curve else 500000.)
        spent.setdefault(day.year, 0.)
        try:
            if position:
                row = contract_row(frames[position['contract']['file']], day, position['contract'], full=False)
                if int(row.FH_MARKET_LOT) != position['lot']:
                    raise ValueError('Held contract lot size changed')
                expiry_day = pre_expiry_exit_day(pd.Timestamp(position['contract']['expiry']), signals.index)
                if sell or (expiry_day is not None and day >= expiry_day):
                    lots, reason = sell if sell else (position['lots'], 'pre_expiry')
                    execute_sale(day, row, min(lots, position['lots']), reason)
                    sell = None
                    if reason == 'pre_expiry' and config['roll'] and bool(signals.loc[day, 'bear_regime']):
                        # The roll is signalled at this close, funded only after settlement.
                        buy = day
            if position and add:
                add = False
                previous = exposure.index[exposure.index < day][-1]
                frame = frames[position['contract']['file']]
                prior = contract_row(frame, previous, position['contract'])
                opening = contract_row(frame, day, position['contract'], full=False)
                unit = float(opening.FH_OPENING_PRICE)*(1+config['slippage'])*position['lot']*1.0012+20
                remaining = min(cash-20*position['lots'], position['budget']-position['initial_debit'],
                                .05*years[day.year]-spent[day.year])
                exposure_cap = int(config['notional_multiple']*exposure.loc[previous, 'domestic_notional']//(position['lot']*signals.loc[previous, 'close']))
                more = max(0, min(position['desired']-position['lots'], int(remaining//(unit+20)),
                                 int(float(prior.FH_TOT_TRADED_QTY)*.01//position['lot']), exposure_cap-position['lots']))
                if more:
                    debit = unit*more
                    cash -= debit
                    all_premium += debit
                    total_fees += (unit-float(opening.FH_OPENING_PRICE)*(1+config['slippage'])*position['lot'])*more
                    spent[day.year] += debit
                    position['lots'] += more
                    position['initial_debit'] += debit
                    position['remaining_debit'] += debit
                else:
                    decisions.append(dict(date=str(day.date()), reason='staged_add_unfundable_or_exposure_cap'))
            if buy and not position and buy < day:
                prior_day = buy
                buy = None
                item = discovery.get(str(prior_day.date()), {}).get('contracts', {}).get(config['contract'])
                if not item:
                    decisions.append(dict(date=str(day.date()), reason='missing_contract_discovery'))
                else:
                    frame = frames[item['file']]
                    try:
                        prior = contract_row(frame, prior_day, item)
                        opening = contract_row(frame, day, item, full=False)
                        iv, delta = implied_delta(float(signals.loc[prior_day, 'close']), item['strike'],
                            (pd.Timestamp(item['expiry'])-prior_day).days/365.25, float(prior.FH_CLOSING_PRICE))
                    except ValueError as exc:
                        decisions.append(dict(date=str(day.date()), reason='unavailable_entry_or_model', detail=str(exc)))
                        opening = None
                    if opening is not None:
                        e = exposure.loc[prior_day]
                        nav = float(e.cash_control - 25000 + cash)
                        risk = float(e.entry_stop_risk)
                        denominator = nav if config['budget_basis'] in ('nav', 'minimum') else risk
                        requested = config['budget_fraction']*denominator
                        if config['budget_basis'] == 'minimum':
                            requested = min(requested, .1*risk)
                        budget = min(requested,
                                     max(0., .05*years[day.year]-spent[day.year]))
                        lot = int(opening.FH_MARKET_LOT)
                        lots = funded_lots(cash, budget, float(e.domestic_notional),
                            float(signals.loc[prior_day, 'close']), lot, float(opening.FH_OPENING_PRICE),
                            float(prior.FH_TOT_TRADED_QTY), delta, config['coverage'], config['slippage'], config['notional_multiple'])
                        desired = lots
                        if config['gradual']:
                            lots = (lots+1)//2
                        if not lots:
                            decisions.append(dict(date=str(day.date()), reason='unfundable', budget=budget, cash=cash))
                        else:
                            debit = float(opening.FH_OPENING_PRICE)*(1+config['slippage'])*lots*lot*1.0012+20*lots
                            fees = float(opening.FH_OPENING_PRICE)*(1+config['slippage'])*lots*lot*.0012+20*lots
                            total_fees += fees
                            cash -= debit
                            all_premium += debit
                            spent[day.year] += debit
                            position = dict(contract=item, entry=str(day.date()), lots=lots, lot=lot,
                                remaining_debit=debit, initial_debit=debit, realized=0., risk=risk,
                                delta=delta, iv=iv, initial_control=float(e.cash_control), stage=0,
                                desired=desired, budget=budget, initial_nav=nav,
                                delta_exposure=delta*lots*lot*float(signals.loc[prior_day, 'close']))
                            if config['timing'] == 'events':
                                for event in pd.to_datetime(['2024-02-01', '2024-07-23', '2025-02-01', '2026-02-01']):
                                    if prior_day < event and (event-prior_day).days <= 7:
                                        after = exposure.index[exposure.index >= event]
                                        position['event_exit_close'] = after[1]
                                        break
            if position:
                row = contract_row(frames[position['contract']['file']], day, position['contract'])
                quantity = position['lots']*position['lot']
                net = option_proceeds(float(row.FH_CLOSING_PRICE), quantity, position['lots'], slippage=config['slippage'])
                profit = position['realized'] + net-position['remaining_debit']
                loss = max(0., position['initial_control']-float(exposure.loc[day, 'cash_control']))
                mode = config['exit']
                stage = position['stage']
                threshold = (config['profit_fraction'] * position['risk'] if mode == 'risk'
                    else config['profit_fraction'] * position['initial_debit'] if mode == 'premium'
                    else config['profit_fraction'] * loss if mode == 'loss_offset' else float('inf'))
                if profit > 0 and profit >= threshold and (mode != 'loss_offset' or loss > 0) and stage == 0:
                    lots = partial_lots(position['lots'], config['sale_fraction'])
                    if lots:
                        sell = (lots, f'{mode}_target_stage1')
                        position['stage'] = 1
                    else:
                        stages_missed += 1
                        position['stage'] = 1
                elif stage == 1 and profit >= 2*threshold and threshold < float('inf'):
                    sell = (position['lots'], f'{mode}_target_stage2')
                bull = bool(signals.loc[day, 'bull50' if config['timing'] == 'bear_regime' else 'bull20'])
                if config['recovery'] and bull:
                    sell = (position['lots'], 'bullish_recovery')
                if config['adjust'] and position['lots']*position['lot']*float(signals.loc[day, 'close']) > exposure.loc[day, 'domestic_notional']:
                    allowed = int(exposure.loc[day, 'domestic_notional'] // (position['lot']*signals.loc[day, 'close']))
                    sell = (position['lots']-allowed, 'exposure_reduction')
                if exposure.loc[day, 'domestic_notional'] <= 0:
                    sell = (position['lots'], 'no_domestic_exposure')
                if 'event_exit_close' in position and day >= position['event_exit_close']:
                    sell = (position['lots'], 'post_event')
                if config['gradual'] and position['lots'] < position['desired'] and not sell and bool(signals.loc[day, 'bear_regime']):
                    add = True
            if not position and bool(trigger.loc[day]) and exposure.loc[day, 'domestic_notional'] > 0:
                buy = day
            mark = float(row.FH_CLOSING_PRICE)*position['lots']*position['lot'] if position else 0.
            account = cash+receivable+mark
            if cash < -1e-7:
                raise AssertionError('Unfunded hedge')
            curve.append(dict(date=str(day.date()), equity=float(exposure.loc[day, 'cash_control']-25000+account),
                hedge_account=account, control=float(exposure.loc[day, 'cash_control']), option_value=mark,
                hedge_cash=cash, receivable=receivable))
        except ValueError as exc:
            invalid = dict(date=str(day.date()), error=str(exc))
            break
    path = pd.DataFrame(curve).set_index('date')
    path.index = pd.to_datetime(path.index)
    open_pnl = float(path.option_value.iloc[-1])-position['remaining_debit'] if position else 0.
    if not invalid and abs(path.hedge_account.iloc[-1]-25000-sum(t['pnl'] for t in trades)-open_pnl) > .01:
        raise AssertionError('Hedge ledger fails reconciliation')
    return path, trades, decisions, dict(invalid=invalid, premium_debits=all_premium, fees=total_fees,
        missed_fractional_sales=stages_missed, open_pnl=open_pnl)


def configs():
    # One-factor screens, not a Cartesian search followed by an in-sample winner.
    base = dict(timing='bear_regime', contract='otm3', budget_basis='nav', budget_fraction=.02,
                coverage=.5, exit='risk', profit_fraction=.5, sale_fraction=1., recovery=True, adjust=False,
                gradual=False, roll=False, slippage=.02, notional_multiple=1.)
    yield 'reference', base
    for basis, fractions in [('nav', (.005, .01, .02, .05)), ('risk', (.05, .1, .2, .4))]:
        for fraction, coverage in itertools.product(fractions, (.25, .5, 1.)):
            yield f'budget-{basis}-{fraction}-coverage-{coverage}', dict(base, budget_basis=basis, budget_fraction=fraction, coverage=coverage)
    for timing, contract in itertools.product(('monthly', 'strength', 'fast_weakness', 'support_break', 'vix_confirmed'), ('atm', 'otm3')):
        yield f'timing-{timing}-{contract}', dict(base, timing=timing, contract=contract)
    for mode, fractions in [('risk', (.25, .5, .75)), ('premium', (.5, 1., 2.)), ('loss_offset', (.25, .5, 1.))]:
        for fraction, sale in itertools.product(fractions, (.25, .5, 1.)):
            yield f'exit-{mode}-{fraction}-sale-{sale}', dict(base, exit=mode, profit_fraction=fraction, sale_fraction=sale)
    for recovery, adjust in itertools.product((False, True), (False, True)):
        yield f'management-recovery-{recovery}-adjust-{adjust}', dict(base, recovery=recovery, adjust=adjust)
    for contract in itertools.product(('atm', 'otm3', 'otm5'), (14, 30, 60)):
        name = f'{contract[0]}-dte{contract[1]}'
        yield f'contract-{name}', dict(base, contract=name)
    for gradual, roll in itertools.product((False, True), (False, True)):
        yield f'purchase-gradual-{gradual}-roll-{roll}', dict(base, contract='otm3-dte14', gradual=gradual, roll=roll)
    for strike in ('atm', 'otm3', 'otm5'):
        yield f'immediate-{strike}', dict(base, timing='immediate', contract=f'{strike}-dte14', recovery=False)
    yield 'monthly-hold-atm', dict(base, timing='monthly', contract='atm', recovery=False, exit='hold')
    yield 'monthly-hold-otm3', dict(base, timing='monthly', contract='otm3', recovery=False, exit='hold')
    yield 'stress-cost-bear-otm3', dict(base, slippage=.04)
    yield 'stress-cost-monthly-atm', dict(base, timing='monthly', contract='atm', slippage=.04)
    for cap, timing in itertools.product((2., 4.), ('bear_regime', 'monthly', 'immediate')):
        yield f'delta-sizing-cap-{cap}-{timing}', dict(base, notional_multiple=cap, timing=timing,
            contract='otm3-dte14' if timing == 'immediate' else 'otm3')
    for strike, cap in itertools.product(('atm', 'otm3', 'otm5'), (1., 2.)):
        yield f'events-{strike}-cap-{cap}', dict(base, timing='events', contract=f'{strike}-dte14',
            recovery=False, notional_multiple=cap)
    yield 'candidate-budget-minimum-loss-offset', dict(base, budget_basis='minimum', coverage=.25,
        exit='loss_offset', profit_fraction=.5)


def main():
    OUT.mkdir(parents=True, exist_ok=True)
    signals = read_dates(BASE/'market-signals.csv')
    discovery = {r['signal']: r for r in json.loads((RAW/'contract-audit.json').read_text()) if r['status']=='downloaded'}
    for extended in (RAW/'extended-contract-audit.json', RAW/'management-contract-audit.json', RAW/'event-contract-audit.json'):
        if extended.exists():
            for record in json.loads(extended.read_text()):
                if record['status'] == 'downloaded':
                    discovery.setdefault(record['signal'], dict(contracts={}))['contracts'].update(record['contracts'])
    frames = {}
    for record in discovery.values():
        for item in record['contracts'].values():
            if item['file'] not in frames:
                frame = pd.read_csv(ROOT/item['file'])
                frame.index = pd.to_datetime(frame.FH_TIMESTAMP, format='%d-%b-%Y')
                frames[item['file']] = frame.sort_index()
    quality = []
    for filename, frame in frames.items():
        errors = []
        expiry, strike = pd.Timestamp(frame.FH_EXPIRY_DT.iloc[0]), float(frame.FH_STRIKE_PRICE.iloc[0])
        for day, quote in frame.iterrows():
            try:
                valid_option_row(quote, expiry, strike)
            except ValueError as exc:
                errors.append(dict(date=str(day.date()), error=str(exc)))
        quality.append(dict(file=filename, rows=len(frame), duplicate_dates=int(frame.index.duplicated().sum()),
            invalid_rows=errors, sha256=hashlib.sha256((ROOT/filename).read_bytes()).hexdigest()))
    (OUT/'data-quality.json').write_text(json.dumps(quality, indent=2))
    results, regimes, stability = [], [], []
    for profile in ('original4x', 'balanced1x'):
        exposure = read_dates(BASE/f'{profile}-exposure.csv')
        control = performance(exposure.cash_control, 500000.)
        results.append(dict(profile=profile, name='cash_control', valid=True, **control, hedge_pnl=0., trades=0))
        for name, config in configs():
            curve, trades, decisions, audit = experiment(exposure, signals, discovery, frames, config)
            path = OUT/profile/name
            path.mkdir(parents=True, exist_ok=True)
            curve.to_csv(path/'equity.csv', index_label='date')
            pd.DataFrame(trades).to_csv(path/'hedge-trades.csv', index=False)
            pd.DataFrame(decisions).to_csv(path/'decisions.csv', index=False)
            (path/'audit.json').write_text(json.dumps(dict(config=config, **audit), indent=2))
            row = dict(profile=profile, name=name, valid=audit['invalid'] is None, **config,
                hedge_pnl=float(curve.hedge_account.iloc[-1]-25000), trades=len(trades), skips=len(decisions),
                premium_debits=audit['premium_debits'], fees=audit['fees'], missed_fractional_sales=audit['missed_fractional_sales'])
            if row['valid']:
                row.update(performance(curve.equity, 500000.))
                row['benefit_vs_control'] = row['final_equity']-control['final_equity']
                row['closed_win_rate'] = sum(t['pnl']>0 for t in trades)/len(trades) if trades else None
                previous_hedge, previous_control = 25000., 500000.
                for year, group in curve.groupby(curve.index.year):
                    stability.append(dict(profile=profile, name=name, year=int(year),
                        hedge_pnl=float(group.hedge_account.iloc[-1]-previous_hedge),
                        control_return=float(group.control.iloc[-1]/previous_control-1),
                        daily_drawdown=float((group.equity/group.equity.cummax()-1).min())))
                    previous_hedge = float(group.hedge_account.iloc[-1])
                    previous_control = float(group.control.iloc[-1])
                market = signals.reindex(curve.index)
                returns = curve.control.pct_change(fill_method=None)
                portfolio_returns = curve.equity.pct_change(fill_method=None).dropna()
                row['tail_5pct_mean_daily_return'] = float(portfolio_returns.nsmallest(max(1, int(len(portfolio_returns)*.05))).mean())
                row['mean_closed_leg_calendar_days'] = (sum((pd.Timestamp(t['exit'])-pd.Timestamp(t['entry'])).days for t in trades)/len(trades) if trades else None)
                control_pnl = curve.control.diff()
                hedge_change = curve.hedge_account.diff()
                positive_bull = market.bull50 & (control_pnl>0)
                upside = control_pnl.where(positive_bull).sum()
                row['bullish_upside_retained_dollar_ratio'] = float(1+hedge_change.where(positive_bull).sum()/upside) if upside else None
                losses = -control_pnl.clip(upper=0).sum()
                row['net_loss_day_offset_ratio'] = float(hedge_change.where(control_pnl<0).sum()/losses) if losses else None
                nifty = read_dates(RAW/'benchmarks/NIFTY50.csv').reindex(curve.index)
                gap = nifty.open/nifty.close.shift()-1
                masks = dict(bullish=market.bull50, sideways=~market.bull50 & ~market.bear_regime,
                    gradual_bear=market.bear_regime & (market.return5>-.05),
                    sharp_bear=market.return5<=-.05, gap_down=gap<=-.02)
                for label, mask in masks.items():
                    gains = curve.hedge_account.diff().where(mask).dropna()
                    losses = (-(returns*curve.control.shift()).clip(upper=0)).where(mask).sum()
                    regimes.append(dict(profile=profile, name=name, regime=label, days=int(mask.sum()),
                        hedge_pnl_on_days=float(gains.sum()), control_losses_on_days=float(losses),
                        net_loss_offset_ratio=float(gains.sum()/losses) if losses else None,
                        loss_offset_ratio=float(gains.clip(lower=0).sum()/losses) if losses else None))
            results.append(row)
        print(profile, 'completed', flush=True)
    pd.DataFrame(results).to_csv(OUT/'comparison.csv', index=False)
    pd.DataFrame(regimes).to_csv(OUT/'regimes.csv', index=False)
    pd.DataFrame(stability).to_csv(OUT/'annual-stability.csv', index=False)
    print('Results:', OUT/'comparison.csv', flush=True)


if __name__ == '__main__':
    main()
