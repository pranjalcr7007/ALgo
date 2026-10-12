"""Disclosed daily-data proxy for C54. Never submits orders or certifies live fills."""
import argparse
import hashlib
import json
import sys
from decimal import Decimal, ROUND_FLOOR
from pathlib import Path

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from nifty_strategy.etf_rotation import UNIVERSE, validate_daily, rank_at, exit_reason, momentum_exit_flags


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--data', type=Path, default=ROOT/'data/canonical/etfs/daily')
    parser.add_argument('--start', default='2023-05-02')
    parser.add_argument('--end', default='2026-08-31')
    parser.add_argument('--capital', type=float, default=500000)
    parser.add_argument('--fee-bps', type=float, required=True, help='Explicit all-in per-side charge approximation')
    parser.add_argument('--slippage-bps', type=float, required=True)
    parser.add_argument('--acknowledge-daily-proxy', action='store_true')
    parser.add_argument('--out', type=Path, required=True)
    parser.add_argument('--exclude-symbols', default='', help='Explicit research-universe exclusions, comma separated')
    parser.add_argument('--mtf-leverage',type=float,default=1)
    parser.add_argument('--mtf-annual-rate',type=float,default=0)
    parser.add_argument('--profit-deleverage-to', type=float, help='Permanently reduce leverage after net equity doubles; apply next session open')
    parser.add_argument('--daily-momentum-exit', action='store_true', help='Two consecutive completed closes below selected SMA; next session open exit')
    parser.add_argument('--momentum-sma-period', type=int, default=50)
    parser.add_argument('--virtual-capital',type=float,help='Record sizing reference; ETF allocations remain leverage times real NAV divided by six')
    args = parser.parse_args()
    snapshot = None
    if args.data.resolve() == (ROOT/'data/canonical/etfs/daily').resolve():
        from nifty_strategy.canonical import require_dataset
        require_dataset()
        snapshot = json.loads((args.data/'manifest.json').read_text())
        blocked = [s for s in snapshot.get('qa', {}) if snapshot['qa'][s].get('status') == 'blocked']
        requested_exclusions = {s.strip() for s in args.exclude_symbols.split(',') if s.strip()}
        if set(blocked).intersection(UNIVERSE) - requested_exclusions:
            parser.error('Canonical QA-blocked ETFs require explicit exclusion: ' + ', '.join(sorted(set(blocked).intersection(UNIVERSE)-requested_exclusions)))
    if not args.acknowledge_daily_proxy:
        parser.error('Daily OHLCV cannot validate live execution. Explicit --acknowledge-daily-proxy is required.')
    if args.capital <= 0 or min(args.fee_bps, args.slippage_bps) < 0:
        parser.error('Invalid capital or costs')
    if args.mtf_leverage<1 or args.mtf_annual_rate<0:
        parser.error('Invalid financing parameters')
    if args.profit_deleverage_to is not None and not 1 <= args.profit_deleverage_to < args.mtf_leverage:
        parser.error('Reduced leverage must be at least 1 and below starting leverage')
    if args.momentum_sma_period < 2:
        parser.error('Momentum SMA period must be at least two sessions')
    start, end = pd.Timestamp(args.start), pd.Timestamp(args.end)
    if start > end:
        parser.error('Start must precede end')
    excluded=set(filter(None,(s.strip() for s in args.exclude_symbols.split(','))))
    if excluded-set(UNIVERSE):
        parser.error('Unknown excluded ETF symbol')
    universe=tuple(s for s in UNIVERSE if s not in excluded)
    if not universe:
        parser.error('At least one ETF required')
    frames, hashes = {}, {}
    for symbol in (*universe, 'NIFTY500'):
        file = args.data/symbol/'daily.csv'
        hashes[symbol] = hashlib.sha256(file.read_bytes()).hexdigest()
        if snapshot is not None and hashes[symbol] != snapshot['hashes'].get(symbol):
            raise ValueError(f'Canonical daily file changed or is uncatalogued: {file}')
        frames[symbol] = validate_daily(pd.read_csv(file))
    sessions = frames['NIFTY500'].index
    # Official archive confirmed this session omitted by the cached benchmark.
    sessions = sessions.union(pd.DatetimeIndex(['2020-08-10'])).sort_values()
    if end > sessions[-1] or start < sessions[0]:
        parser.error('Requested interval exceeds cached benchmark sessions')
    days = sessions[(sessions >= start) & (sessions <= end)]
    if len(days) < 2:
        parser.error('At least two sessions required')
    args.out.mkdir(parents=True, exist_ok=False)
    fee, slip = Decimal(str(args.fee_bps))/10000, Decimal(str(args.slippage_bps))/10000
    dec = lambda x: Decimal(str(x))
    cash = dec(args.capital)
    positions, trades, fills, decisions, scores, equity = {}, [], [], [], [], []
    pending = None
    episode = 0
    interest=Decimal(0)
    leverage=dec(args.mtf_leverage)
    last_date=days[0]
    margin_liquidations=0
    deleverage_pending=False
    deleverage_trigger=None
    policy_liquidations=0
    momentum_flags = {s: momentum_exit_flags(frames[s].close, sessions, period=args.momentum_sma_period) for s in universe} if args.daily_momentum_exit else {}
    momentum_pending = {}
    momentum_blocked = {}

    def sell(symbol,stamp,reason,mark='open'):
        nonlocal cash
        p=positions[symbol]
        price=dec(frames[symbol].loc[stamp,mark])*(1-slip)
        charge=price*p['quantity']*fee
        proceeds=price*p['quantity']-charge
        cash+=proceeds
        trades.append(dict(symbol=symbol,entry_time=p['entry_time'],exit_time=str(stamp.date()),
            entry_price=float(p['entry']),exit_price=float(price),quantity=p['quantity'],
            pnl=float(proceeds-p['cost']),fees=float(charge+p['buy_fee']),
            return_bps=float((proceeds/p['cost']-1)*10000),exit_reason=reason,
            holding_calendar_days=(stamp-p['entry_stamp']).days))
        fills.append(dict(timestamp=str(stamp.date()),symbol=symbol,side='sell',price=float(price),quantity=p['quantity'],fees=float(charge)))
        del positions[symbol]

    def maintenance(stamp,mark,reason='mtf_margin_liquidation'):
        nonlocal margin_liquidations, policy_liquidations
        while positions:
            if any(stamp not in frames[s].index for s in positions):
                raise ValueError('Missing held mark for margin check')
            gross=sum(dec(frames[s].loc[stamp,mark])*p['quantity'] for s,p in positions.items())
            nav=cash+gross
            if nav>0 and gross<=leverage*nav:
                break
            symbol=max(positions,key=lambda s:dec(frames[s].loc[stamp,mark])*positions[s]['quantity'])
            exit_label=reason
            if reason=='mtf_margin_liquidation' and leverage<dec(args.mtf_leverage) and nav>0 and gross<=dec(args.mtf_leverage)*nav:
                exit_label='profit_deleveraging'
            sell(symbol,stamp,exit_label,mark)
            if exit_label=='profit_deleveraging':
                policy_liquidations+=1
            else:
                margin_liquidations+=1

    for stamp in days:
        for _ in range((stamp-last_date).days):
            charge=max(Decimal(0),-cash)*dec(args.mtf_annual_rate)/365
            cash-=charge
            interest+=charge
        last_date=stamp
        if deleverage_pending:
            leverage=dec(args.profit_deleverage_to)
            maintenance(stamp,'open','profit_deleveraging')
            deleverage_pending=False
        if leverage>1:
            maintenance(stamp,'open')
        for symbol, signal_stamp in momentum_pending.items():
            if symbol in positions:
                sell(symbol,stamp,f'daily_momentum_sma{args.momentum_sma_period}')
                momentum_blocked[symbol]=signal_stamp
        momentum_pending={}
        if pending:
            rows, targets, exits, signal = pending
            failed = False
            for symbol, reason in exits:
                if symbol not in positions:
                    continue
                p = positions[symbol]
                if stamp not in frames[symbol].index:
                    decisions.append(dict(date=str(stamp.date()), symbol=symbol, reason='EXIT_EXCEPTION'))
                    failed = True
                    continue
                sell(symbol,stamp,reason)
            if not failed:
                if any(stamp not in frames[s].index for s in positions):
                    failed = True
                    decisions.append(dict(date=str(stamp.date()), reason='SIZING_DATA_EXCEPTION'))
                else:
                    nav = cash+sum(dec(frames[s].loc[stamp, 'open'])*p['quantity'] for s,p in positions.items())
                    allocation = leverage*max(Decimal(0),nav)/6
                    reserve = max(Decimal('500'), nav*Decimal('.001'))
                    for row in targets:
                        symbol = row['symbol']
                        if symbol in positions or not row['entry_gate']:
                            continue
                        if symbol in momentum_blocked and signal<=momentum_blocked[symbol]:
                            decisions.append(dict(date=str(stamp.date()),symbol=symbol,reason='MOMENTUM_REENTRY_BLOCKED'))
                            continue
                        if stamp not in frames[symbol].index or row['median_volume'] <= 0:
                            decisions.append(dict(date=str(stamp.date()), symbol=symbol, reason='ENTRY_DATA_OR_VOLUME_SKIP'))
                            continue
                        raw = dec(frames[symbol].loc[stamp, 'open'])
                        price = raw*(1+slip)
                        if price > dec(row['close'])*Decimal('1.02') or slip > Decimal('.005'):
                            decisions.append(dict(date=str(stamp.date()), symbol=symbol, reason='ENTRY_GAP_OR_PROXY_COLLAR_SKIP'))
                            continue
                        if leverage==1:
                            budget = max(Decimal(0), min(allocation, cash-reserve))
                            capacity=budget/(price*(1+fee))
                        else:
                            gross=sum(dec(frames[s].loc[stamp,'open'])*p['quantity'] for s,p in positions.items())
                            current_nav=cash+gross
                            # Entry slippage and fees reduce collateral immediately.
                            capacity=max(Decimal(0),(leverage*current_nav-gross-reserve)/(raw+leverage*(price-raw+price*fee)))
                            capacity=min(capacity,allocation/(price*(1+fee)))
                        quantity = min(int(capacity.to_integral_value(rounding=ROUND_FLOOR)), int(row['median_volume']*.01))
                        if quantity < 1 or len(positions) >= 6:
                            continue
                        charge = price*quantity*fee
                        cost = price*quantity+charge
                        cash -= cost
                        if leverage==1:
                            assert cash >= reserve
                        episode += 1
                        positions[symbol] = dict(entry_time=str(stamp.date()), entry_stamp=stamp,
                            entry=price, peak=float(price), quantity=quantity, cost=cost, buy_fee=charge, episode=episode)
                        fills.append(dict(timestamp=str(stamp.date()), symbol=symbol, side='buy', price=float(price), quantity=quantity, fees=float(charge)))
            pending = None
        # No forward-filled prices: broken marks stop the run rather than invent NAV.
        if any(stamp not in frames[s].index for s in positions):
            raise ValueError(f'{stamp.date()}: missing held daily mark; run incomplete')
        if leverage>1:
            maintenance(stamp,'close')
        nav = cash+sum(dec(frames[s].loc[stamp, 'close'])*p['quantity'] for s,p in positions.items())
        equity.append(dict(date=str(stamp.date()), equity=float(nav), cash=float(cash), positions=len(positions)))
        for symbol in positions:
            if args.daily_momentum_exit and momentum_flags[symbol].loc[stamp]:
                momentum_pending[symbol]=stamp
                decisions.append(dict(date=str(stamp.date()),symbol=symbol,reason='MOMENTUM_EXIT_SIGNAL'))
        if args.profit_deleverage_to is not None and deleverage_trigger is None and nav>=dec(args.capital)*2:
            deleverage_trigger=str(stamp.date())
            deleverage_pending=True
        month_sessions = sessions[sessions.to_period('M') == stamp.to_period('M')]
        if stamp != month_sessions[0]:
            continue
        try:
            rows, targets = rank_at(frames, stamp, sessions, universe=universe)
            scores.extend(dict(signal_date=str(stamp.date()), **r) for r in rows)
            names = {r['symbol'] for r in targets}
            exits = []
            for symbol,p in sorted(positions.items(), key=lambda item:item[1]['episode']):
                if stamp not in frames[symbol].index:
                    raise ValueError(f'{symbol}: missing held signal close')
                peak, reason, flags = exit_reason(float(p['entry']), p['peak'], float(frames[symbol].loc[stamp,'close']), symbol in names)
                p['peak'] = peak
                decisions.append(dict(date=str(stamp.date()), symbol=symbol, reason=reason or 'RETAIN', **flags))
                if reason:
                    exits.append((symbol,reason))
            pending = rows, targets, exits, stamp
        except ValueError as exc:
            decisions.append(dict(date=str(stamp.date()), reason='DATA_EXCEPTION', detail=str(exc)))
    eq = pd.DataFrame(equity)
    ledger = pd.DataFrame(trades, columns=['symbol','entry_time','exit_time','entry_price','exit_price','quantity','pnl','fees','return_bps','exit_reason','holding_calendar_days'])
    returns = eq.equity.pct_change().dropna()
    final = float(eq.equity.iloc[-1])
    pnl = ledger.pnl
    elapsed = (days[-1]-days[0]).days/365.25
    drawdown = eq.equity/eq.equity.cummax().clip(lower=args.capital)-1
    open_pnl = sum(dec(frames[s].loc[days[-1],'close'])*p['quantity']-p['cost'] for s,p in positions.items())
    blocked_cycles = sum(row['reason']=='DATA_EXCEPTION' for row in decisions)
    summary = dict(policy='c54_monthly_daily_proxy', initial_cash=args.capital, final_equity=final,
        total_return=final/args.capital-1, cagr=(final/args.capital)**(1/elapsed)-1 if elapsed and final>0 else None,
        max_drawdown_daily_marks=float(drawdown.min()), trades=len(ledger), win_rate=float((pnl>0).mean()) if len(pnl) else None,
        profit_factor=float(pnl[pnl>0].sum()/-pnl[pnl<0].sum()) if (pnl<0).any() else None,
        daily_sharpe_zero_risk_free=float(returns.mean()/returns.std()*np.sqrt(252)) if returns.std()>0 else None,
        worst_trade_pnl=float(pnl.min()) if len(pnl) else None, start=str(days[0].date()), end=str(days[-1].date()),
        interest_paid=float(interest), trading_pnl_before_interest=float(pnl.sum()), open_position_pnl=float(open_pnl),
        margin_liquidations=margin_liquidations,
        daily_momentum_exit=dict(enabled=args.daily_momentum_exit, average=f'SMA{args.momentum_sma_period}', consecutive_closes=2,
            execution='Next session open', reentry='Only after a later monthly signal',
            completed_exits=sum(t['exit_reason']==f'daily_momentum_sma{args.momentum_sma_period}' for t in trades), pending_end_symbols=list(momentum_pending)),
        profit_deleveraging=dict(trigger_date=deleverage_trigger, threshold_equity=args.capital*2,
            reduced_leverage=args.profit_deleverage_to, final_leverage=float(leverage), policy_liquidations=policy_liquidations,
            rule='Net marked equity doubles; permanent reduction next session open; sell largest whole positions until compliant; later reduced-cap exits are policy exits, not broker margin calls'),
        mtf=dict(leverage=args.mtf_leverage,annual_rate=args.mtf_annual_rate,virtual_capital=args.virtual_capital),
        total_transaction_fees=sum(f['fees'] for f in fills), data_exception_cycles=blocked_cycles,
        execution_model='daily_proxy_unvalidated', live_ready=False,
        excluded_symbols=sorted(excluded), universe_size=len(universe),
        research_caveats=['DAILY PROXY ONLY: next-session open, not verified 09:20 quotes or fills.',
        'Cached benchmark dates are a calendar proxy, not a verified official calendar.',
        'No historical spread, depth, cumulative intraday volume, price bands, partial fills, or broker settlement capacity.',
        'Price adjustment basis, ETF identities, listing boundaries and corporate actions are not independently certified.',
        'Fees/slippage are explicit approximations, not an itemized broker charge schedule.',
        'Stops and peaks observed monthly only. End positions remain marked, not forcibly sold.',
        'Current fixed ETF universe: selection and data availability bias. Not authorized for live trading.'])
    if leverage>1:
        summary['policy']='c54_monthly_leveraged_daily_proxy'
        summary['research_caveats'].append('New leveraged variant: margin checks at daily open/close only; forced close fills are idealized; uniform ETF eligibility and immediate settlement credit assumed. Monthly strategy stops do not cap aggregate risk.')
    assert abs(float(pnl.sum()+float(open_pnl)-float(interest))-(final-args.capital)) < .01
    ledger.to_csv(args.out/'trades.csv', index=False)
    eq.to_csv(args.out/'equity.csv', index=False)
    pd.DataFrame(scores).to_csv(args.out/'scores.csv', index=False)
    pd.DataFrame(decisions).to_csv(args.out/'decisions.csv', index=False)
    pd.DataFrame(fills).to_csv(args.out/'fills.csv', index=False)
    pd.DataFrame([dict(symbol=s,quantity=p['quantity'],entry_price=float(p['entry']),peak=p['peak'],cost=float(p['cost'])) for s,p in positions.items()]).to_csv(args.out/'holdings.csv',index=False)
    (args.out/'summary.json').write_text(json.dumps(summary,indent=2,allow_nan=False))
    (args.out/'metadata.json').write_text(json.dumps(dict(status='complete', research_status='data_exceptions' if blocked_cycles else 'proxy_only', config=vars(args), hashes=hashes,
        version='C54-MONTHLY-NEXTSESSION-DAILY-PROXY-v1', live_trading_enabled=False),default=str,indent=2))
    print(json.dumps(summary,indent=2))
    print(f'Report: {args.out.resolve()}')


if __name__=='__main__':
    main()
