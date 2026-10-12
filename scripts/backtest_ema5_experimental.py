"""Experimental EMA5 backtest with added context filters."""
import argparse
import json
from pathlib import Path
import sys
import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from scripts.backtest_ema5_futures import load_contracts, charges, INSTRUMENTS, api

def simulate_exp(frame, symbol, lot, start, end, reward, slippage, account=None,
             dual_tf=True, min_sl_points=0, max_sl_points=None, trail=False,
             trend_filter=False, time_filter=False):
    
    # 5-min bars
    bars_5m = frame.resample('5min', origin='start_day', offset='15min').agg(
        {'open': 'first', 'high': 'max', 'low': 'min', 'close': 'last', 'volume': 'sum'}).dropna()
    bars_5m['ema'] = bars_5m.close.ewm(span=5, adjust=False, min_periods=5).mean()
    if trend_filter:
        bars_5m['ema50'] = bars_5m.close.ewm(span=50, adjust=False, min_periods=50).mean()

    # 15-min bars
    bars_15m = frame.resample('15min', origin='start_day', offset='15min').agg(
        {'open': 'first', 'high': 'max', 'low': 'min', 'close': 'last', 'volume': 'sum'}).dropna()
    bars_15m['ema'] = bars_15m.close.ewm(span=5, adjust=False, min_periods=5).mean()
    if trend_filter:
        bars_15m['ema50'] = bars_15m.close.ewm(span=50, adjust=False, min_periods=50).mean()

    trades = []
    for date, day in frame.groupby(frame.index.date):
        if not start.date() <= date <= end.date(): continue
        position = last_exit_5m = last_exit_15m = None
        daily_stops = 0

        for timestamp, row in day.iterrows():
            minute = timestamp.hour * 60 + timestamp.minute
            
            # Time filter: only trade between 10:00 and 14:00 (avoid opening volatility and closing choppiness)
            if time_filter and (minute < 600 or minute > 840):
                continue
                
            entry_now = False
            allowed = account is None or (account['cash'] > 0 and daily_stops < account['daily_stop_limit'])

            if position is None and allowed and minute < 920:
                block_5m = timestamp.floor('5min')
                alert_5m = block_5m - pd.Timedelta(minutes=5)
                candidates = []
                
                if last_exit_5m != block_5m and alert_5m.date() == date:
                    candidates.append(('sell', alert_5m, bars_5m, '5m'))
                    if not dual_tf: candidates.append(('buy', alert_5m, bars_5m, '5m'))
                if dual_tf:
                    block_15m = timestamp.floor('15min')
                    alert_15m = block_15m - pd.Timedelta(minutes=15)
                    if last_exit_15m != block_15m and alert_15m.date() == date:
                        candidates.append(('buy', alert_15m, bars_15m, '15m'))

                for direction, alert_time, bars, tf in candidates:
                    if position is not None: break
                    if alert_time not in bars.index: continue
                    alert = bars.loc[alert_time]
                    if pd.isna(alert.ema): continue

                    # Trend filter: Sell only if price < 50 EMA, Buy only if price > 50 EMA
                    if trend_filter and not pd.isna(alert.get('ema50')):
                        if direction == 'sell' and alert.close > alert.ema50: continue
                        if direction == 'buy' and alert.close < alert.ema50: continue

                    if direction == 'sell' and alert.low > alert.ema:
                        side, trigger, raw_stop = -1, alert.low, alert.high
                    elif direction == 'buy' and alert.high < alert.ema:
                        side, trigger, raw_stop = 1, alert.high, alert.low
                    else: continue

                    sl_dist = abs(raw_stop - trigger)
                    crossed = (row.high > trigger) if side == 1 else (row.low < trigger)
                    if not crossed or sl_dist < min_sl_points: continue

                    stop = raw_stop
                    if max_sl_points and sl_dist > max_sl_points:
                        stop = trigger - side * max_sl_points

                    entry = max(row.open, trigger) if side == 1 else min(row.open, trigger)
                    entry *= 1 + side * slippage / 10000
                    risk = side * (entry - stop)
                    if risk <= 0: continue

                    quantity = lot
                    if account is not None:
                        stop_fill = stop * (1 - side * slippage / 10000)
                        unit_loss = side * (entry - stop_fill) * lot
                        budget = account['cash'] * account['risk_fraction']
                        margin_lots = int(account['cash'] * .8 / (entry * lot * account['margin_fraction']))
                        lots = min(margin_lots, int(budget / max(unit_loss, .01)))
                        while lots > 0 and (unit_loss * lots + charges(entry, stop_fill, lot * lots, side) > budget):
                            lots -= 1
                        if lots == 0:
                            account['rejected_signals'] += 1
                            continue
                        quantity = lots * lot

                    target_price = (entry + side * reward * risk if not trail else None)
                    position = dict(entry_time=timestamp, entry=entry, stop=stop, target=target_price, side=side, tf=tf,
                                    alert_time=alert_time, alert_ema=alert.ema, risk_points=risk, quantity=quantity,
                                    max_r=0, effective_stop=stop)
                    entry_now = True

            if position is None: continue

            p = position
            side = p['side']
            if trail:
                favorable = row.high if side == 1 else row.low
                current_r = side * (favorable - p['entry']) / p['risk_points']
                if current_r >= 1: p['max_r'] = max(p['max_r'], int(current_r))
                if p['max_r'] >= 1:
                    trail_level = p['entry'] + side * (p['max_r'] - 1) * p['risk_points']
                    p['effective_stop'] = max(p['effective_stop'], trail_level) if side == 1 else min(p['effective_stop'], trail_level)

            effective_stop = p['effective_stop']
            stop_hit = (row.low <= effective_stop if side == 1 else row.high >= effective_stop)
            target_hit = ((not trail) and p['target'] is not None and (row.high >= p['target'] if side == 1 else row.low <= p['target']))
            ambiguous = ((stop_hit and target_hit) or (entry_now and (stop_hit or target_hit)))

            if stop_hit:
                price = effective_stop if entry_now else (min(row.open, effective_stop) if side == 1 else max(row.open, effective_stop))
                reason = 'trail' if p['max_r'] >= 1 else 'stop'
            elif target_hit and not entry_now:
                price, reason = p['target'], 'target'
            elif minute >= 920 or timestamp == day.index[-1]:
                price = row.open if minute >= 920 else row.close
                reason = 'square_off'
            else: continue

            price *= 1 - side * slippage / 10000
            gross = side * (price - p['entry']) * p['quantity']
            fees = charges(p['entry'], price, p['quantity'], side)
            if account is not None:
                account['cash'] += gross - fees
                if reason == 'stop': daily_stops += 1

            blk5, blk15 = timestamp.floor('5min'), timestamp.floor('15min') if dual_tf else timestamp.floor('5min')
            trades.append(dict(symbol=symbol, reward_r=reward if not trail else 'trail', entry_time=p['entry_time'], entry=p['entry'],
                               stop=p['stop'], side=p['side'], tf=p['tf'], risk_points=p['risk_points'], quantity=p['quantity'],
                               max_r_achieved=p['max_r'], exit_time=timestamp, exit=price, reason=reason, gross_pnl=gross,
                               charges=fees, net_pnl=gross - fees))
            position = None
            last_exit_5m, last_exit_15m = blk5, blk15
    return trades

def main():
    root = Path('data/fyers/ema5-expired-futures')
    contracts = load_contracts(root)
    
    configs = [
        {"name": "No Filters", "trend": False, "time": False},
        {"name": "Trend Filter (50 EMA)", "trend": True, "time": False},
        {"name": "Time Filter (10:00-14:00)", "trend": False, "time": True},
        {"name": "Trend + Time", "trend": True, "time": True}
    ]
    
    results = []
    for cfg in configs:
        rows = []
        accounts = {}
        for name, symbol, lot, start, end, frame in contracts:
            account = dict(cash=1000000., risk_fraction=0.005, margin_fraction=0.20, daily_stop_limit=3, rejected_signals=0)
            trades = simulate_exp(frame, symbol, lot, start, end, 3, 1, account, 
                                  dual_tf=True, min_sl_points=20, max_sl_points=120, trail=True,
                                  trend_filter=cfg['trend'], time_filter=cfg['time'])
            for t in trades:
                t['config'] = cfg['name']
                t['index'] = name
            rows.extend(trades)
        results.extend(rows)
        
    df = pd.DataFrame(results)
    if df.empty:
        print("No trades generated")
        return
        
    summary = []
    for (conf, idx), group in df.groupby(['config', 'index']):
        pnl = group.net_pnl.sum()
        win_rate = (group.net_pnl > 0).mean()
        pf_pos = group[group.net_pnl > 0].net_pnl.sum()
        pf_neg = abs(group[group.net_pnl < 0].net_pnl.sum())
        profit_factor = pf_pos / pf_neg if pf_neg != 0 else float('inf')
        summary.append({
            'Config': conf,
            'Index': idx,
            'Trades': len(group),
            'Win Rate': f"{win_rate:.1%}",
            'Net PnL': f"{pnl:,.0f}",
            'Profit Factor': f"{profit_factor:.2f}"
        })
        
    sum_df = pd.DataFrame(summary).sort_values(['Config', 'Index'])
    print(sum_df.to_string(index=False))

if __name__ == '__main__':
    main()
