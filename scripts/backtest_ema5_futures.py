"""Standalone April-June 2026 EMA5 experiment on actual expired futures.

Reworked to include all rules from the Power of Stocks video by Subasish Pani:
- Short signals: 5-minute chart, 5 EMA (candle fully above EMA)
- Long signals: 15-minute chart, 5 EMA (candle fully below EMA)
- R-step trailing: at 1R profit -> SL to breakeven; at 2R -> SL to 1R; etc.
- Minimum stop-loss distance filter
- Maximum stop-loss cap (for large 15-min candles)
- Max 3 stop-loss exits per index per day
"""
import argparse
import json
from pathlib import Path
import sys
import time

import pandas as pd
import requests

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from nifty_strategy.fyers import credentials, clean_regular_candles

BASE = 'https://api-t1.fyers.in/data/history/fno/expired/'
INSTRUMENTS = {'NIFTY': ('NSE:NIFTY50-INDEX', 65),
               'BANKNIFTY': ('NSE:NIFTYBANK-INDEX', 30)}


def api(endpoint, params):
    app, token = credentials()
    for attempt in range(5):
        try:
            response = requests.get(BASE + endpoint, params=params,
                headers={'Authorization': app + ':' + token}, timeout=60)
        except requests.RequestException:
            if attempt == 4:
                raise RuntimeError('FYERS network failure') from None
            time.sleep(2 ** attempt)
            continue
        if response.status_code in (401, 403):
            raise PermissionError('Renew FYERS API login')
        if response.status_code == 429 or response.status_code >= 500:
            time.sleep(2 ** attempt)
            continue
        result = response.json()
        if response.status_code != 200 or result.get('s') != 'ok':
            raise RuntimeError(f'FYERS rejected {endpoint}: HTTP {response.status_code}')
        return result
    raise RuntimeError('FYERS retry limit reached')


def load_contracts(root):
    contracts, audit = [], []
    for name, (underlying, lot) in INSTRUMENTS.items():
        expiries = api('expiry-dates', dict(symbol=underlying,
            range_from='2026-04-01', range_to='2026-06-30', date_format='1'))
        previous = pd.Timestamp('2026-03-31')
        for expiry in expiries['data']['expiry_dates']['futures']:
            symbols = api('underlying-symbols', dict(symbol=underlying, expiry_date=expiry))
            symbol = symbols['data']['contracts']['futures'][0]
            path = root / (symbol.replace(':', '_') + '.parquet')
            if path.exists():
                frame = pd.read_parquet(path)
            else:
                print(f'Downloading {symbol}', flush=True)
                result = api('historical-data', dict(symbol=symbol, resolution='1',
                    date_format='1', range_from='2026-03-25', range_to=expiry, include_oi='1'))
                frame = pd.DataFrame(result['candles'], columns=result['columns'])
                frame['timestamp'] = pd.to_datetime(frame.timestamp, unit='s', utc=True).dt.tz_convert('Asia/Kolkata')
                frame.to_parquet(path, index=False)
            frame = frame.sort_values('timestamp')
            clean, invalid = clean_regular_candles(frame)
            if frame.timestamp.duplicated().any():
                raise RuntimeError(f'{symbol}: duplicate candles; inspect raw cache')
            bad_dates = set(invalid.timestamp.dt.date)
            if len(invalid):
                invalid.to_parquet(root / (symbol.replace(':', '_') + '-invalid.parquet'), index=False)
                clean = clean.loc[~clean.timestamp.dt.date.isin(bad_dates)]
            minutes = clean.timestamp.dt.hour * 60 + clean.timestamp.dt.minute
            clean = clean.loc[minutes.between(555, 929)].set_index('timestamp')
            counts = clean.groupby(clean.index.date).size()
            incomplete = {str(k): int(v) for k, v in counts.items() if v != 375}
            clean = clean.loc[~pd.Index(clean.index.date).isin([pd.Timestamp(k).date() for k in incomplete])]
            print(f'{symbol}: {len(clean)} valid bars; excluded {len(bad_dates)} invalid and {len(incomplete)} short sessions', flush=True)
            contracts.append((name, symbol, lot, previous + pd.Timedelta(days=1), pd.Timestamp(expiry), clean))
            audit.append(dict(symbol=symbol, rows=len(clean), first=str(clean.index.min()),
                last=str(clean.index.max()), observed_sessions=len(counts),
                invalid_sessions=sorted(str(d) for d in bad_dates), short_sessions=incomplete))
            previous = pd.Timestamp(expiry)
    (root / 'audit.json').write_text(json.dumps(audit, indent=2))
    return contracts


def charges(entry, exit_price, qty, side):
    turnover = (entry + exit_price) * qty
    sell_value = (exit_price if side == 1 else entry) * qty
    buy_value = (entry if side == 1 else exit_price) * qty
    brokerage = 40.0  # Estimated Rs20 per executed order, not a verified user plan.
    exchange_sebi = turnover * (0.0000173 + 0.000001)
    return brokerage + exchange_sebi + .18 * (brokerage + exchange_sebi) + .0005 * sell_value + .00002 * buy_value


def simulate(frame, symbol, lot, start, end, reward, slippage, account=None,
             dual_tf=True, min_sl_points=0, max_sl_points=None, trail=False):
    """Run the EMA5 strategy on 1-minute data.

    When dual_tf=True (video rules):
      - Short alerts from completed 5-min bars where low > 5-EMA
      - Long alerts from completed 15-min bars where high < 5-EMA
    When dual_tf=False:
      - Both directions from 5-min bars (previous flat implementation)

    When trail=True (video rules):
      - R-step trailing: at 1R, move SL to entry; at 2R, to 1R; etc.
      - No fixed target; the ``reward`` parameter is ignored.
    When trail=False:
      - Fixed target at ``reward`` x risk.
    """
    # -- build 5-min bars (always: used for shorts and optionally buys) ------
    bars_5m = frame.resample('5min', origin='start_day', offset='15min').agg(
        {'open': 'first', 'high': 'max', 'low': 'min', 'close': 'last', 'volume': 'sum'})
    bars_5m = bars_5m.dropna()
    bars_5m['ema'] = bars_5m.close.ewm(span=5, adjust=False, min_periods=5).mean()

    # -- build 15-min bars (only when dual_tf, for longs) --------------------
    bars_15m = None
    if dual_tf:
        bars_15m = frame.resample('15min', origin='start_day', offset='15min').agg(
            {'open': 'first', 'high': 'max', 'low': 'min', 'close': 'last', 'volume': 'sum'})
        bars_15m = bars_15m.dropna()
        bars_15m['ema'] = bars_15m.close.ewm(span=5, adjust=False, min_periods=5).mean()

    trades = []
    for date, day in frame.groupby(frame.index.date):
        if not start.date() <= date <= end.date():
            continue
        position = None
        last_exit_5m = None
        last_exit_15m = None
        daily_stops = 0

        for timestamp, row in day.iterrows():
            minute = timestamp.hour * 60 + timestamp.minute
            entry_now = False
            allowed = account is None or (
                account['cash'] > 0 and daily_stops < account['daily_stop_limit'])

            # ================================================================
            # ENTRY LOGIC
            # ================================================================
            if position is None and allowed and minute < 920:
                # Build candidate signals for this minute-bar.
                # Sell signals always come from 5-min; buy signals from
                # 15-min (dual_tf) or 5-min (legacy).
                block_5m = timestamp.floor('5min')
                alert_5m = block_5m - pd.Timedelta(minutes=5)
                candidates = []
                if last_exit_5m != block_5m and alert_5m.date() == date:
                    candidates.append(('sell', alert_5m, bars_5m, '5m'))
                    if not dual_tf:
                        candidates.append(('buy', alert_5m, bars_5m, '5m'))
                if dual_tf:
                    block_15m = timestamp.floor('15min')
                    alert_15m = block_15m - pd.Timedelta(minutes=15)
                    if last_exit_15m != block_15m and alert_15m.date() == date:
                        candidates.append(('buy', alert_15m, bars_15m, '15m'))

                for direction, alert_time, bars, tf in candidates:
                    if position is not None:
                        break
                    if alert_time not in bars.index:
                        continue
                    alert = bars.loc[alert_time]
                    if pd.isna(alert.ema):
                        continue

                    # -- validate alert candle ---------------------------------
                    if direction == 'sell' and alert.low > alert.ema:
                        side = -1
                        trigger, raw_stop = alert.low, alert.high
                    elif direction == 'buy' and alert.high < alert.ema:
                        side = 1
                        trigger, raw_stop = alert.high, alert.low
                    else:
                        continue

                    sl_dist = abs(raw_stop - trigger)
                    crossed = (row.high > trigger) if side == 1 else (row.low < trigger)
                    if not crossed or sl_dist < min_sl_points:
                        continue

                    # -- apply stop-loss cap (video: bring 100-200pt SL to 40-50)
                    stop = raw_stop
                    if max_sl_points and sl_dist > max_sl_points:
                        stop = trigger - side * max_sl_points

                    entry = (max(row.open, trigger) if side == 1
                             else min(row.open, trigger))
                    entry *= 1 + side * slippage / 10000
                    risk = side * (entry - stop)
                    if risk <= 0:
                        continue

                    # -- account position sizing (unchanged logic) -------------
                    quantity = lot
                    if account is not None:
                        stop_fill = stop * (1 - side * slippage / 10000)
                        unit_loss = side * (entry - stop_fill) * lot
                        budget = account['cash'] * account['risk_fraction']
                        margin_lots = int(account['cash'] * .8
                                          / (entry * lot * account['margin_fraction']))
                        lots = min(margin_lots,
                                   int(budget / max(unit_loss, .01)))
                        while lots > 0 and (unit_loss * lots
                                + charges(entry, stop_fill, lot * lots, side)
                                > budget):
                            lots -= 1
                        if lots == 0:
                            account['rejected_signals'] += 1
                            continue
                        quantity = lots * lot

                    target_price = (entry + side * reward * risk
                                    if not trail else None)
                    position = dict(
                        entry_time=timestamp, entry=entry, stop=stop,
                        target=target_price, side=side, tf=tf,
                        alert_time=alert_time, alert_ema=alert.ema,
                        risk_points=risk, quantity=quantity,
                        max_r=0, effective_stop=stop)
                    entry_now = True

            if position is None:
                continue

            # ================================================================
            # EXIT / TRAIL LOGIC
            # ================================================================
            p = position
            side = p['side']

            # -- R-step trailing update ----------------------------------------
            if trail:
                # Favorable extreme within this bar
                favorable = row.high if side == 1 else row.low
                current_r = side * (favorable - p['entry']) / p['risk_points']
                if current_r >= 1:
                    p['max_r'] = max(p['max_r'], int(current_r))
                if p['max_r'] >= 1:
                    trail_level = (p['entry']
                                   + side * (p['max_r'] - 1) * p['risk_points'])
                    if side == 1:
                        p['effective_stop'] = max(p['effective_stop'],
                                                  trail_level)
                    else:
                        p['effective_stop'] = min(p['effective_stop'],
                                                  trail_level)

            effective_stop = p['effective_stop']
            stop_hit = (row.low <= effective_stop if side == 1
                        else row.high >= effective_stop)
            target_hit = ((not trail) and p['target'] is not None
                          and (row.high >= p['target'] if side == 1
                               else row.low <= p['target']))
            ambiguous = ((stop_hit and target_hit)
                         or (entry_now and (stop_hit or target_hit)))

            if stop_hit:
                price = (effective_stop if entry_now
                         else (min(row.open, effective_stop) if side == 1
                               else max(row.open, effective_stop)))
                reason = 'trail' if p['max_r'] >= 1 else 'stop'
            elif target_hit and not entry_now:
                price, reason = p['target'], 'target'
            elif minute >= 920 or timestamp == day.index[-1]:
                price = row.open if minute >= 920 else row.close
                reason = 'square_off'
            else:
                continue

            price *= 1 - side * slippage / 10000
            gross = side * (price - p['entry']) * p['quantity']
            fees = charges(p['entry'], price, p['quantity'], side)
            if account is not None:
                account['cash'] += gross - fees
                if reason == 'stop':
                    daily_stops += 1

            blk5 = timestamp.floor('5min')
            blk15 = timestamp.floor('15min') if dual_tf else blk5
            trades.append(dict(
                symbol=symbol,
                reward_r=reward if not trail else 'trail',
                entry_time=p['entry_time'], entry=p['entry'],
                stop=p['stop'], target=p['target'],
                side=p['side'], tf=p['tf'],
                alert_time=p['alert_time'], alert_ema=p['alert_ema'],
                risk_points=p['risk_points'], quantity=p['quantity'],
                max_r_achieved=p['max_r'],
                exit_time=timestamp, exit=price, reason=reason,
                ambiguous_minute=ambiguous,
                gross_pnl=gross, charges=fees, net_pnl=gross - fees,
                account_equity=(account['cash']
                                if account is not None else None)))
            position = None
            last_exit_5m = blk5
            last_exit_15m = blk15
    return trades


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--cache', default='data/fyers/ema5-expired-futures')
    parser.add_argument('--out', default='reports/ema5-futures-reworked')
    parser.add_argument('--slippage-bps', type=float, default=1)
    parser.add_argument('--capital', type=float, default=0,
                        help='0 retains fixed one-lot baseline; positive value enables independent accounts')
    parser.add_argument('--risk-fraction', type=float, default=.005)
    parser.add_argument('--margin-fraction', type=float, default=.20,
                        help='Proxy, NOT historical SPAN margin')
    parser.add_argument('--daily-stop-limit', type=int, default=3)
    # ---- new flags from the video rules ------------------------------------
    parser.add_argument('--dual-tf', action=argparse.BooleanOptionalAction,
                        default=True,
                        help='Sell on 5-min, buy on 15-min (video default)')
    parser.add_argument('--trail', action=argparse.BooleanOptionalAction,
                        default=True,
                        help='R-step trailing instead of fixed target')
    parser.add_argument('--min-sl-points', type=float, default=0,
                        help='Min stop distance in index points')
    parser.add_argument('--max-sl-points', type=float, default=0,
                        help='Max stop distance in index points (0 = no cap)')
    args = parser.parse_args()
    if args.slippage_bps < 0:
        parser.error('Slippage must be nonnegative')
    if (args.capital < 0 or not 0 < args.risk_fraction <= 1
            or not 0 < args.margin_fraction <= 1 or args.daily_stop_limit < 1):
        parser.error('Invalid capital, risk, margin or daily stop limit')
    root, out = Path(args.cache), Path(args.out)
    root.mkdir(parents=True, exist_ok=True)
    out.mkdir(parents=True, exist_ok=True)
    contracts = load_contracts(root)
    max_sl = args.max_sl_points if args.max_sl_points > 0 else None

    rows = []
    accounts = {}
    # Trail mode: single run per index.  Fixed mode: compare 2R vs 3R.
    reward_labels = ['trail'] if args.trail else [2, 3]
    for reward_label in reward_labels:
        reward = 3 if args.trail else reward_label
        for name, symbol, lot, start, end, frame in contracts:
            account = None
            if args.capital:
                account = accounts.setdefault(
                    (name, reward_label),
                    dict(cash=args.capital, risk_fraction=args.risk_fraction,
                         margin_fraction=args.margin_fraction,
                         daily_stop_limit=args.daily_stop_limit,
                         rejected_signals=0))
            rows.extend(simulate(
                frame, symbol, lot, start, end, reward, args.slippage_bps,
                account, dual_tf=args.dual_tf, min_sl_points=args.min_sl_points,
                max_sl_points=max_sl, trail=args.trail))

    trades = pd.DataFrame(rows)
    if trades.empty:
        raise RuntimeError('No trades generated')
    trades.to_csv(out / 'trades.csv', index=False)

    # ---- summary -----------------------------------------------------------
    summary = []
    trades['index'] = trades.symbol.str.extract(r'NSE:(BANKNIFTY|NIFTY)')[0]
    for (name, rr), group in trades.groupby(['index', 'reward_r']):
        pnl = group.net_pnl
        daily = (group.groupby(pd.to_datetime(group.exit_time).dt.date)
                 .net_pnl.sum().sort_index())
        equity = pd.concat([pd.Series([0.0]),
                            daily.reset_index(drop=True).cumsum()],
                           ignore_index=True)
        s = dict(
            index=name, reward_r=rr, trades=len(group),
            initial_cash=args.capital or None,
            final_cash=args.capital + pnl.sum() if args.capital else None,
            total_return=pnl.sum() / args.capital if args.capital else None,
            rejected_signals=(accounts[(name, rr)]['rejected_signals']
                              if args.capital else 0),
            gross_pnl=group.gross_pnl.sum(),
            charges=group.charges.sum(), net_pnl=pnl.sum(),
            win_rate=pnl.gt(0).mean(), expectancy=pnl.mean(),
            profit_factor=(pnl[pnl > 0].sum() / abs(pnl[pnl < 0].sum())
                           if pnl.lt(0).any() else None),
            closed_daily_drawdown_rupees=(equity - equity.cummax()).min(),
            worst_trade=pnl.min(),
            ambiguous_trades=int(group.ambiguous_minute.sum()))
        if args.trail and 'max_r_achieved' in group.columns:
            s['avg_r_peak'] = group.max_r_achieved.mean()
            s['max_r_peak'] = int(group.max_r_achieved.max())
            s['median_r_peak'] = group.max_r_achieved.median()
            tr = group[group.reason == 'trail']
            s['trail_exits'] = len(tr)
            s['trail_exit_avg_r'] = (tr.max_r_achieved.mean()
                                     if len(tr) else 0)
        summary.append(s)

    comparison = pd.DataFrame(summary)
    comparison.to_csv(out / 'comparison.csv', index=False)
    (out / 'assumptions.json').write_text(json.dumps(dict(
        timeframe_sell='5min',
        timeframe_buy='15min' if args.dual_tf else '5min',
        start='2026-04-01', end='2026-06-30',
        lots_per_trade='risk-sized' if args.capital else 1,
        slippage_bps=args.slippage_bps,
        dual_tf=args.dual_tf, trail=args.trail,
        trailing_method=('R-step: at NR profit, SL moves to (N-1)R'
                         if args.trail else f'Fixed target'),
        min_sl_points=args.min_sl_points,
        max_sl_points=max_sl,
        initial_cash_per_independent_index=args.capital or None,
        risk_fraction=args.risk_fraction if args.capital else None,
        proxy_margin_fraction=args.margin_fraction if args.capital else None,
        daily_stop_limit=args.daily_stop_limit if args.capital else None,
        free_cash_reserve_fraction=.2 if args.capital else None,
        signal_prices='actual front-month futures; no spot-index signals',
        rollover='next contract from session after expiry; positions flattened daily',
        square_off='15:20 IST', stt_sell=.0005, estimated_brokerage_per_order=20,
        estimated_exchange_rate=.0000173, sebi_rate=.000001, stamp_buy=.00002,
        caveats=[
            'Independent accounts per index/target; do not sum returns as a shared portfolio',
            'Margin is an illustrative notional fraction, not historical SPAN; intraday margin calls not modelled',
            'Drawdown is closed daily P&L, not intraday mark-to-market',
            'One-minute sequencing uncertain; entry-minute targets deferred and stops prioritized',
            'No discretionary context filters; daily stop limit applies only in account mode',
            'Observed 375-bar sessions do not prove exchange-calendar completeness',
            'OHLC execution does not prove executable depth or fills',
            'This tests supplied written rules, not discretionary trader performance']), indent=2))
    print(comparison.to_string(index=False))
    print(f'Results: {(out / "comparison.csv").resolve()}')


if __name__ == '__main__':
    main()
