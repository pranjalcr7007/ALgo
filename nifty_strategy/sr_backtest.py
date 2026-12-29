"""Isolated shared-cash simulator for fixed-risk support/resistance exit research."""
from dataclasses import dataclass
import heapq

import numpy as np
import pandas as pd

from .backtest import COLUMNS


SR_COLUMNS = COLUMNS + ["hour_close", "hour_low_pivot"]


@dataclass(frozen=True)
class ExitPolicy:
    name: str
    support_exit: bool = False
    resistance_exit: bool = False
    runner: bool = False


POLICIES = (
    ExitPolicy("baseline"),
    ExitPolicy("support_only", support_exit=True),
    ExitPolicy("resistance_only", resistance_exit=True),
    ExitPolicy("hybrid_a", True, True),
    ExitPolicy("runner_b", True, True, True),
)


def validate_baseline(cfg, allow_stop_override=False):
    if (not cfg.stop_loss_enabled or not cfg.target_enabled or cfg.trailing_stop_enabled
            or cfg.trend_exit or cfg.intraday or cfg.max_holding_sessions < 1):
        raise ValueError("SR research requires enabled stop/target, a holding cap, and no trailing, trend or intraday exits")
    if (not np.isclose(cfg.target_pct, .06)
            or (not allow_stop_override and not np.isclose(cfg.stop_loss_pct, .06))):
        raise ValueError("This first SR experiment freezes the baseline stop and target at 6%")
    if not 0 < cfg.stop_loss_pct < 1:
        raise ValueError('Stop must be between zero and 100%')


def simulate_sr(streams, books, cfg, settings, policy, progress=None, mtf=None, momentum=None,
                momentum_exit=None, shared=None, broker=None, swing_margins=None, swing_limits=None,
                mean_reversion=False):
    if shared is not None and mtf is None:
        raise ValueError('Shared funding requires explicit MTF limits')
    if momentum_exit is not None:
        if momentum or not np.isfinite(momentum_exit['min_hold_minutes']) or momentum_exit['min_hold_minutes'] < 0:
            raise ValueError('Invalid swing momentum exit settings')
    if mean_reversion:
        if momentum or shared or momentum_exit or policy.support_exit or policy.resistance_exit or policy.runner:
            raise ValueError('Mean reversion must be an isolated experiment')
    elif momentum:
        if (not cfg.stop_loss_enabled or not cfg.target_enabled or cfg.trailing_stop_enabled
                or cfg.trend_exit or cfg.intraday or cfg.max_holding_sessions < 1
                or policy.support_exit or policy.resistance_exit or policy.runner):
            raise ValueError('Momentum requires hard stop, partial target, holding cap and separate daily exit flags')
        if not 0 < momentum['partial_fraction'] < 1 or not 0 < momentum['breakeven_gain'] < 1:
            raise ValueError('Invalid momentum exit settings')
    else:
        validate_baseline(cfg, allow_stop_override=mtf is not None)
    heap, positions, marks, trades, fills, daily, audit = [], {}, {}, [], [], {}, []
    sessions, dates = {}, {}
    cash = cfg.initial_cash
    interest_total, financing_date, margin_liquidations = 0., None, 0
    peak, drawdown, rejected, skipped = cash, 0., 0, 0
    exposure_sum, exposure_peak, capital_minutes, n_marks = 0., 0., 0., 0
    fees, slip = cfg.fee_bps_per_side/10000, cfg.slippage_bps/10000
    production_sizing = bool(mtf and mtf.get('sizing_model') == 'production_planned_stop')
    entries_by_day = {}
    first = last = None
    for symbol, stream in sorted(streams.items()):
        iterator = iter(stream)
        row = next(iterator, None)
        if row is not None:
            heapq.heappush(heap, (row[0], symbol, row, iterator))

    def equity():
        return cash + sum(p["remaining"]*marks[s] for s, p in positions.items()) + (shared.gross() if shared else 0.)

    def margin_used():
        return (equity()-cash)/mtf['leverage'] + (shared.extra_margin() if shared else 0.) + swing_extra_margin()

    def swing_extra_margin():
        return sum(p['remaining']*marks[s]*(swing_margins[s]-1/mtf['leverage'])
                   for s, p in positions.items()) if swing_margins is not None else 0.

    def funding_breach():
        # 1 sells as soon as initial margin is short; 0 never sells for margin while equity is positive.
        return equity() <= 0 or margin_used()*mtf.get('forced_sale_level', 1.) > equity()

    def log(symbol, stamp, event, **details):
        audit.append({"symbol": symbol, "timestamp": stamp, "event": event, **details})

    def accrue_through(day):
        nonlocal cash, interest_total, financing_date
        while financing_date is not None and financing_date < day:
            debit = max(0., -cash)
            if broker and hasattr(broker, 'funded_debit'):
                debit = broker.funded_debit(financing_date)
            if broker:
                from .mstock_costs import daily_mstock_rate
                rate = broker.daily_rate(debit) if hasattr(broker, 'daily_rate') else daily_mstock_rate(debit)
            else:
                rate = mtf['annual_rate']/365
            charge = debit*rate
            cash -= charge
            interest_total += charge
            log(None, financing_date, 'mtf_interest', amount=charge, funded_balance=debit, daily_rate=rate)
            financing_date += pd.Timedelta(days=1)

    def sell(symbol, price, stamp, reason, quantity=None):
        nonlocal cash
        p = positions[symbol]
        qty = p["remaining"] if quantity is None else min(quantity, p["remaining"])
        fill = price*(1-slip)
        actual_fee = (broker.fee(symbol, 'swing', 'sell', qty, fill, stamp, entry=p, record=True)
                      if broker else qty*fill*fees)
        if broker and hasattr(broker, 'liquidation_fee') and 'margin_liquidation' in reason:
            actual_fee += broker.liquidation_fee(symbol, 'swing', stamp)
        proceeds = qty*fill-actual_fee if broker else qty*fill*(1-fees)
        cash += proceeds
        p["remaining"] -= qty
        p["proceeds"] += proceeds
        p["exit_notional"] += qty*fill
        if broker:
            p['paid_fees'] += actual_fee
        fills.append({"symbol": symbol, "entry_time": p["entry_time"], "timestamp": stamp,
                      "side": "sell", "quantity": qty, "price": fill,
                      "fees": actual_fee, "reason": reason})
        if p["remaining"] == 0:
            row = {k: v for k, v in p.items() if k not in ("support", "resistance")}
            row.update(symbol=symbol, exit_time=stamp, exit_reason=reason,
                       exit_price=p["exit_notional"]/p["quantity"], pnl=p["proceeds"]-p["cost"],
                       return_bps=(p["proceeds"]/p["cost"]-1)*10000,
                       holding_sessions=sessions[symbol]-p["entry_session"],
                       holding_calendar_days=(stamp-p["entry_time"]).total_seconds()/86400,
                       fees=p['paid_fees'] if broker else (p["entry_price"]*p["quantity"]+p["exit_notional"])*fees)
            trades.append(row)
            del positions[symbol]

    def partial(symbol, stamp):
        p = positions[symbol]
        qty = max(1, int(p["quantity"]*settings.partial_fraction))
        sell(symbol, p["front_target"], stamp, "resistance_partial", qty)
        if symbol in positions:
            p["partial_time"] = stamp
            close = stamp.normalize()+pd.Timedelta(hours=15, minutes=30)
            p["confirm_deadline"] = min(stamp+pd.Timedelta(minutes=settings.confirmation_minutes), close)
            # Only raise on the next observed minute, never against this bar's low.
            p["pending_stop"] = p["entry_price"]*(1+fees)/((1-fees)*(1-slip))

    def momentum_partial(symbol, stamp):
        p = positions[symbol]
        qty = max(1, int(p['quantity']*momentum['partial_fraction']))
        sell(symbol, p['target'], stamp, 'momentum_partial_target', qty)
        if symbol in positions:
            p['target'] = float('inf')
            p['pending_stop'] = max(p['stop'], p['entry_price']*(1+fees)/((1-fees)*(1-slip)))
            p['momentum_scaled'] = True
            log(symbol, stamp, 'momentum_partial', entry_time=p['entry_time'], quantity=qty)

    while heap:
        stamp = heap[0][0]
        if broker and hasattr(broker, 'advance'):
            broker.advance(stamp)
        if mtf:
            if financing_date is None:
                financing_date = stamp.normalize()
            accrue_through(stamp.normalize())
        first = first or stamp
        last = stamp
        batch = []
        while heap and heap[0][0] == stamp:
            _, symbol, row, iterator = heapq.heappop(heap)
            following = next(iterator, None)
            session_last = following is None or following[0].date() != stamp.date()
            batch.append((symbol, row, session_last))
            if following is not None:
                heapq.heappush(heap, (following[0], symbol, following, iterator))
        for symbol, r, _ in batch:
            if dates.get(symbol) != stamp.date():
                sessions[symbol] = sessions.get(symbol, -1)+1
                dates[symbol] = stamp.date()
            marks[symbol] = r[1]

        if shared and shared.is_open(stamp):
            shared.mark(stamp, 'open')
            cash += shared.exits(stamp)

        if mtf:
            available = {symbol: r for symbol, r, _ in batch}
            # Recheck maintenance at observed opens; liquidation pays normal exit costs.
            while (positions or (shared and shared.positions)) and funding_breach():
                candidates = [s for s in positions if s in available]
                etfs = list(shared.positions) if shared and shared.is_open(stamp) else []
                if not candidates and not etfs:
                    break
                options = [(positions[s]['remaining']*marks[s], 'swing', s) for s in candidates]
                options += [(shared.value(s), 'etf', s) for s in etfs]
                _, sleeve, symbol = max(options)
                if sleeve == 'etf':
                    cash += shared.sell(symbol, stamp, 'shared_mtf_margin_liquidation')
                else:
                    sell(symbol, available[symbol][1], stamp, 'mtf_margin_liquidation')
                margin_liquidations += 1

        for symbol, r, _ in batch:
            if symbol not in positions:
                continue
            p = positions[symbol]
            p["stop"] = max(p["stop"], p.pop("pending_stop", p["stop"]))
            if r[1] <= p["stop"]:
                sell(symbol, r[1], stamp, "gap_stop")
                continue
            if mean_reversion and r[7]:
                sell(symbol, r[1], stamp, 'opposite_bollinger_close')
                continue
            if momentum and momentum.get('ema5') and stamp.strftime('%H:%M') >= '15:20':
                sell(symbol, r[1], stamp, 'intraday_square_off')
                continue
            if momentum and r[7]:
                sell(symbol, r[1], stamp, 'daily_sma10_exit' if momentum.get('transcript') else 'daily_ema_exit')
                continue
            if (momentum and momentum.get('transcript') and r[13]
                    and sessions[symbol]-p['entry_session'] == 1):
                if r[14] < p['entry_price'] and r[14] < r[15]:
                    sell(symbol, r[1], stamp, 'failed_follow_through')
                    continue
            if policy.runner and p["front_target"] is not None and p["partial_time"] is None and r[1] >= p["front_target"]:
                partial(symbol, stamp)
            if symbol not in positions:
                continue
            if r[1] >= p["target"]:
                if momentum and not momentum.get('ema5'):
                    momentum_partial(symbol, stamp)
                else:
                    sell(symbol, p["target"], stamp, "target")
                continue
            if p["partial_time"] is not None and not p["runner_active"] and stamp >= p["confirm_deadline"]:
                sell(symbol, r[1], stamp, "confirmation_timeout")
                continue
            hour = r[11]
            support, resistance = p["support"], p["resistance"]
            if policy.support_exit and support and np.isfinite(hour) and hour < support.lower-settings.break_buffer*support.atr:
                sell(symbol, r[1], stamp, "support_break")
                continue
            if production_sizing and sessions[symbol]-p['entry_session'] >= cfg.max_holding_sessions:
                sell(symbol, r[1], stamp, 'max_holding')
                continue
            if p["partial_time"] is not None and np.isfinite(hour):
                if hour < resistance.lower-settings.break_buffer*resistance.atr:
                    sell(symbol, r[1], stamp, "resistance_rejection")
                    continue
                # A partial filled at this open cannot use an older close to confirm it.
                if (not p["runner_active"] and p["partial_time"] < stamp
                        and hour > resistance.upper+settings.break_buffer*resistance.atr):
                    p["runner_active"] = True
                    next_zone = books[symbol].nearest(stamp, max(hour, r[1]), "resistance")
                    p["target"] = (next_zone.lower-settings.profit_buffer*next_zone.atr
                                   if next_zone else float("inf"))
                    p["stop"] = max(p["stop"], resistance.lower-settings.break_buffer*resistance.atr)
                    log(symbol, stamp, "breakout_confirmed", entry_time=p["entry_time"],
                        next_zone_id=next_zone.zone_id if next_zone else None,
                        stop=p["stop"], target=p["target"])
            if p["runner_active"] and np.isfinite(r[12]):
                p["stop"] = max(p["stop"], r[12]-settings.break_buffer*p["zone_atr"])
            if r[1] <= p["stop"]:
                sell(symbol, r[1], stamp, "structural_stop")
            elif r[1] >= p["target"]:
                sell(symbol, r[1], stamp, "next_resistance")

            if momentum_exit is not None and symbol in positions and r[13]:
                if stamp-p['entry_time'] >= pd.Timedelta(minutes=momentum_exit['min_hold_minutes']):
                    sell(symbol, r[1], stamp, 'momentum_fade')

        if shared and shared.is_open(stamp):
            cash += shared.entries(stamp, equity(), equity()-cash, swing_extra_margin())
        if shared and getattr(shared, 'intraday', None) and shared.is_intraday_review(stamp):
            cash += shared.intraday_review(stamp)
            cash += shared.entries(stamp, equity(), equity()-cash, swing_extra_margin())
        entry_batch = sorted(batch, key=lambda item: (-(item[1][12] if np.isfinite(item[1][12]) else -np.inf), item[0])) if momentum else batch
        for symbol, r, _ in entry_batch:
            if not r[6]:
                continue
            if symbol in positions:
                skipped += 1
                continue
            if len(positions) >= cfg.max_positions or not np.isfinite(r[8]) or r[8] <= 0:
                rejected += 1
                continue
            ema5 = bool(momentum and momentum.get('ema5'))
            if ema5 and entries_by_day.get(stamp.date(), 0) >= 4:
                rejected += 1
                continue
            price, nav = (max(r[1], r[13]) if ema5 else r[1])*(1+slip), equity()
            stop_price = r[13] if mean_reversion else r[14] if ema5 else price*(1-cfg.stop_loss_pct)
            if not np.isfinite(stop_price) or stop_price <= 0 or stop_price >= price:
                rejected += 1
                continue
            sizing_nav = min(mtf['virtual_capital'], max(0., mtf['virtual_capital']+nav-cfg.initial_cash)) if mtf else nav
            if production_sizing:
                sizing_nav = mtf['virtual_capital']
            if mtf and mtf.get('mtf_eligible_only') and (swing_margins is None or swing_margins[symbol] >= 1):
                rejected += 1
                continue
            risk_per_share = (price-stop_price+price*2*(fees+slip) if ema5 or mean_reversion
                              else price*(cfg.stop_loss_pct+2*(fees+slip)))
            if production_sizing:
                risk_per_share = price-stop_price
            cash_quantity = cash/(price*(1+fees))
            risk_quantity = float('inf')
            if mtf:
                gross = nav-cash
                # Entry fees reduce equity, so account for their effect on the 4x ceiling.
                entry_equity_cost = price-r[1]+price*fees
                cash_quantity = max(0., (mtf['leverage']*nav-gross)/
                                    (r[1]+mtf['leverage']*entry_equity_cost))
                if shared and shared.margin_fractions is not None:
                    cash_quantity = min(cash_quantity, max(0., (nav-margin_used())/
                        (r[1]/mtf['leverage']+entry_equity_cost)))
                open_risk = sum(p['remaining']*(max(0., marks[s]-p['stop'])+marks[s]*2*(fees+slip))
                                for s, p in positions.items())
                if production_sizing:
                    open_risk = sum(p['remaining']*max(0., marks[s]-p['stop']) for s, p in positions.items())
                risk_quantity = max(0., (nav*mtf['risk_fraction']-open_risk)/
                                    (risk_per_share+price*fees*mtf['risk_fraction']))
            quantity = int(max(0., min(sizing_nav*cfg.risk_per_trade/risk_per_share,
                               sizing_nav*cfg.max_position_fraction/price,
                               cash_quantity, risk_quantity, r[9]*cfg.max_volume_participation)))
            if swing_limits is not None and np.isfinite(swing_limits[symbol]):
                quantity = min(quantity, int(swing_limits[symbol]/price))
            if broker and quantity > 0:
                from .mstock_costs import limit_quantity
                fraction = swing_margins[symbol] if swing_margins is not None else 1/mtf['leverage']
                headroom = nav-margin_used()
                if hasattr(broker, 'reserved_margin'):
                    headroom -= broker.reserved_margin()
                def admissible(q):
                    entry_cost = q*(price-r[1])+broker.fee(symbol, 'swing', 'buy', q, price, stamp)
                    return (q*r[1]*fraction+entry_cost <= headroom and
                            open_risk+q*risk_per_share <= (nav-entry_cost)*mtf['risk_fraction'])
                quantity = limit_quantity(quantity, admissible)
            if quantity < 1:
                rejected += 1
                continue
            support = books[symbol].nearest(stamp, price, "support")
            resistance = books[symbol].nearest(stamp, price, "resistance")
            target = price*(1+cfg.target_pct)
            if mean_reversion:
                target = float('inf')
            if ema5:
                target = price+3*(price-stop_price)
            front = resistance.lower-settings.profit_buffer*resistance.atr if resistance else None
            eligible = (policy.resistance_exit and front is not None
                        and price*(1+settings.min_profit) <= front < target
                        and front*(1-slip)*(1-fees) > price*(1+fees))
            if eligible and not policy.runner:
                target = front
            buy_fee = (broker.fee(symbol, 'swing', 'buy', quantity, price, stamp, record=True)
                       if broker else quantity*price*fees)
            cost = quantity*price+buy_fee if broker else quantity*price*(1+fees)
            positions[symbol] = {
                "entry_time": stamp, "entry_price": price, "quantity": quantity, "remaining": quantity,
                "stop": stop_price, "target": target, "cost": cost,
                "entry_session": sessions[symbol], "proceeds": 0., "exit_notional": 0.,
                "support": support, "resistance": resistance,
                "support_zone_id": support.zone_id if support else None,
                "resistance_zone_id": resistance.zone_id if resistance else None,
                "zone_atr": resistance.atr if resistance else np.nan,
                "front_target": front if eligible and policy.runner else None,
                "partial_time": None, "confirm_deadline": None, "runner_active": False,
                "initial_risk": quantity*risk_per_share,
            }
            if broker:
                positions[symbol]['paid_fees'] = buy_fee
            if momentum:
                positions[symbol]['momentum_scaled'] = False
                if momentum.get('transcript'):
                    positions[symbol]['target'] = float('inf')
            cash -= cost
            entries_by_day[stamp.date()] = entries_by_day.get(stamp.date(), 0)+1
            fills.append({"symbol": symbol, "entry_time": stamp, "timestamp": stamp, "side": "buy",
                          "quantity": quantity, "price": price, "fees": buy_fee, "reason": "entry"})
            log(symbol, stamp, "entry_levels", support_zone_id=support.zone_id if support else None,
                resistance_zone_id=resistance.zone_id if resistance else None, front_target=front,
                eligible_resistance=bool(eligible), stop=stop_price, target=target)

        for symbol, r, session_last in batch:
            end = stamp+pd.Timedelta(minutes=1)
            if symbol in positions:
                p = positions[symbol]
                if r[3] <= p["stop"]:
                    sell(symbol, p["stop"], end, "stop")
                else:
                    if policy.runner and p["front_target"] is not None and p["partial_time"] is None and r[2] >= p["front_target"]:
                        partial(symbol, end)
                    if symbol in positions:
                        if r[2] >= p["target"]:
                            if momentum and not momentum.get('ema5'):
                                momentum_partial(symbol, end)
                            else:
                                sell(symbol, p["target"], end, "target")
                        elif p["partial_time"] is not None and not p["runner_active"] and (session_last or end >= p["confirm_deadline"]):
                            sell(symbol, r[4], end, "confirmation_timeout")
                        elif session_last and sessions[symbol]-p["entry_session"] >= cfg.max_holding_sessions:
                            sell(symbol, r[4], end, "max_holding")
                        elif r[10]:
                            sell(symbol, r[4], end, "end_of_data")
            if momentum and symbol in positions:
                p = positions[symbol]
                if r[10]:
                    sell(symbol, r[4], end, 'end_of_data')
                elif session_last and sessions[symbol]-p['entry_session'] >= cfg.max_holding_sessions:
                    sell(symbol, r[4], end, 'max_holding')
                elif not momentum.get('transcript') and not momentum.get('ema5') and r[2] >= p['entry_price']*(1+momentum['breakeven_gain']):
                    p['pending_stop'] = max(p['stop'], p['entry_price']*(1+fees)/((1-fees)*(1-slip)))
            marks[symbol] = r[4]
        if shared and shared.is_close(stamp):
            if hasattr(shared, 'intraday_stops'):
                cash += shared.intraday_stops(stamp)
            shared.mark(stamp, 'close')
            available = {s: r for s, r, _ in batch}
            while (positions or shared.positions) and funding_breach():
                options = [(positions[s]['remaining']*marks[s], 'swing', s) for s in positions if s in available]
                options += [(shared.value(s), 'etf', s) for s in shared.positions]
                if not options:
                    break
                _, sleeve, symbol = max(options)
                if sleeve == 'etf':
                    cash += shared.sell(symbol, stamp+pd.Timedelta(minutes=1), 'shared_mtf_margin_liquidation')
                else:
                    sell(symbol, available[symbol][4], stamp+pd.Timedelta(minutes=1), 'mtf_margin_liquidation')
                margin_liquidations += 1
            shared.signals(stamp)
        nav = equity()
        if shared:
            shared.observe_nav(stamp, nav)
        gross = nav-cash
        peak = max(peak, nav)
        drawdown = min(drawdown, nav/peak-1)
        exposure = gross/nav if nav > 0 else 0.
        exposure_sum += exposure
        exposure_peak = max(exposure_peak, exposure)
        capital_minutes += gross
        n_marks += 1
        daily[stamp.date().isoformat()] = {"date": stamp.date().isoformat(), "equity": nav,
                                           "cash": cash, "positions": len(positions)+(len(shared.positions) if shared else 0)}
        if progress and n_marks % 25000 == 0:
            progress(f"{policy.name}: {stamp.date()}, {len(trades)} closed trades")

    if not daily:
        raise ValueError("No execution bars in requested range")
    if mtf:
        accrue_through(last.normalize()+pd.Timedelta(days=1))
        daily[last.date().isoformat()]['equity'] = equity()
        daily[last.date().isoformat()]['cash'] = cash
        drawdown = min(drawdown, equity()/peak-1)
    curve, result = pd.DataFrame(daily.values()), pd.DataFrame(trades)
    pnls = result.pnl if len(result) else pd.Series(dtype=float)
    losses, wins = -pnls[pnls < 0].sum(), pnls[pnls > 0].sum()
    returns = pd.concat([pd.Series([cfg.initial_cash]), curve.equity], ignore_index=True).pct_change().dropna()
    days = max(1, (last-first).days)
    final_nav = equity() if shared is not None else cash
    summary = {
        "policy": policy.name, "initial_cash": cfg.initial_cash, "final_equity": final_nav,
        "total_return": final_nav/cfg.initial_cash-1,
        "cagr": (final_nav/cfg.initial_cash)**(365.25/days)-1 if days >= 365 else None,
        "max_drawdown_minute_marks": drawdown, "trades": len(result),
        "win_rate": float((pnls > 0).mean()) if len(pnls) else None,
        "profit_factor": float(wins/losses) if losses else None,
        "daily_sharpe_zero_risk_free": float(returns.mean()/returns.std()*np.sqrt(252)) if len(returns)>1 and returns.std()>0 else None,
        "expectancy_pnl": float(pnls.mean()) if len(pnls) else None,
        "worst_trade_pnl": float(pnls.min()) if len(pnls) else None,
        "tail_5pct_mean_pnl": float(pnls.nsmallest(max(1, int(np.ceil(len(pnls)*.05)))).mean()) if len(pnls) else None,
        "tail_5pct_count": max(1, int(np.ceil(len(pnls)*.05))) if len(pnls) else 0,
        "mean_net_bps": float(result.return_bps.mean()) if len(result) else None,
        "mean_return_initial_risk": float((result.pnl/result.initial_risk).mean()) if len(result) else None,
        "mean_holding_sessions": float(result.holding_sessions.mean()) if len(result) else None,
        "mean_holding_calendar_days": float(result.holding_calendar_days.mean()) if len(result) else None,
        "average_gross_exposure": exposure_sum/n_marks, "peak_gross_exposure": exposure_peak,
        "capital_session_days": capital_minutes/375,
        "rejected_entries": rejected, "signals_while_holding": skipped,
        "start": str(first), "end": str(last),
    }
    if mtf:
        summary.update(mtf=mtf, interest_paid=interest_total,
                       trading_pnl_before_interest=float(pnls.sum()),
                       margin_liquidations=margin_liquidations)
    return summary, result, curve, pd.DataFrame(fills), pd.DataFrame(audit)
