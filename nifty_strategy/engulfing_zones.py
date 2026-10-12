"""Causal first-retest engulfing zones, with explicit mechanical approximations."""
from bisect import bisect_left

import numpy as np
import pandas as pd


def candles(minutes, interval):
    bars = minutes.resample(f'{interval}min', origin='start_day', offset='9h15min').agg(
        {'open': 'first', 'high': 'max', 'low': 'min', 'close': 'last', 'volume': 'sum'})
    counts = minutes.close.resample(f'{interval}min', origin='start_day', offset='9h15min').count()
    bars = bars.loc[counts.eq(interval)].dropna()
    bars.index = bars.index + pd.Timedelta(minutes=interval)
    return bars


def zones(minutes, impulse=2.0):
    bars = candles(minutes, 120)
    result = []
    rows = list(bars.itertuples(name=None))
    for previous, current in zip(rows, rows[1:]):
        ts, o, h, l, c, _ = previous
        stamp, no, nh, nl, nc, _ = current
        if (stamp-ts).total_seconds() != 7200:
            continue
        side = 1 if c < o and nc > no and nc > h else -1 if c > o and nc < no and nc < l else 0
        if side and abs(nc-no) >= impulse * abs(c-o):
            result.append(dict(available=stamp, low=l, high=h, side=side, origin=ts))
    return result


def reversal(rows, index, side, interval):
    """One to three consecutive opposite-color closes beyond the origin wick."""
    current = rows[index]
    for length in (1, 2, 3):
        origin = index-length
        if origin < 0:
            continue
        base = rows[origin]
        seq = rows[origin+1:index+1]
        if any(r[0].date() != current[0].date() for r in [base, *seq]):
            continue
        if any((seq[k][0]-([base, *seq][k][0])).total_seconds() != interval*60 for k in range(len(seq))):
            continue
        valid = (base[4] < base[1] and all(r[4] > r[1] for r in seq) and current[4] > base[2]) if side == 1 else (
            base[4] > base[1] and all(r[4] < r[1] for r in seq) and current[4] < base[3])
        if valid:
            return max(r[2] for r in [base, *seq]), min(r[3] for r in [base, *seq])
    return None


def path_outcome(values, times, entry_index, entry, stop, side, reward, slippage):
    """Return partial/final fill events; no credit for uncertain entry-minute targets."""
    risk = side * (entry-stop)
    first_target, final_target = entry+side*risk, entry+side*reward*risk
    partial, ambiguity = None, False
    for j in range(entry_index, len(values)):
        o, h, l, c, _ = values[j]
        timestamp = times[j]
        if timestamp.date() != times[entry_index].date():
            break
        stop_hit = l <= stop if side == 1 else h >= stop
        t1_hit = h >= first_target if side == 1 else l <= first_target
        target_hit = h >= final_target if side == 1 else l <= final_target
        if stop_hit:
            ambiguity |= t1_hit or target_hit or j == entry_index
            price = stop if j == entry_index else min(o, stop) if side == 1 else max(o, stop)
            return partial, (timestamp, price*(1-side*slippage/10000), 'stop'), ambiguity
        if j > entry_index and partial is None and t1_hit:
            partial = (timestamp, first_target*(1-side*slippage/10000))
            stop = entry
            # Newly activated breakeven stop can also be reached in this minute.
            if (l <= stop if side == 1 else h >= stop):
                return partial, (timestamp, stop*(1-side*slippage/10000), 'breakeven'), True
        if j > entry_index and partial is not None and target_hit:
            return partial, (timestamp, final_target*(1-side*slippage/10000), 'target'), ambiguity
        if timestamp.hour*60+timestamp.minute >= 920 or j == len(values)-1 or times[j+1].date() != timestamp.date():
            return partial, (timestamp, (o if timestamp.hour*60+timestamp.minute >= 920 else c)*(1-side*slippage/10000), 'square_off'), ambiguity
    raise ValueError('Incomplete trade path')


def candidates(minutes, symbol, interval, reward, impulse=2.0, slippage=3.0):
    levels = zones(minutes, impulse)
    lower = candles(minutes, interval)
    rows = list(lower.itertuples(name=None))
    times = list(minutes.index)
    values = minutes[['open', 'high', 'low', 'close', 'volume']].to_numpy()
    fresh, visits, output, cursor = [], [], [], 0
    for i, row in enumerate(rows):
        stamp, o, h, l, c, _ = row
        bar_start = stamp-pd.Timedelta(minutes=interval)
        while cursor < len(levels) and levels[cursor]['available'] <= bar_start:
            fresh.append(levels[cursor])
            cursor += 1
        remaining = []
        for zone in fresh:
            broken = l < zone['low'] if zone['side'] == 1 else h > zone['high']
            touch = l <= zone['high'] and h >= zone['low']
            if touch:
                if not broken:
                    visits.append((zone, i))
            elif not broken:
                remaining.append(zone)
        fresh = remaining
        pending = []
        for zone, touched in visits:
            if i-touched > 2 or rows[touched][0].date() != stamp.date():
                continue
            side = zone['side']
            if (l < zone['low'] if side == 1 else h > zone['high']):
                continue
            pattern = reversal(rows, i, side, interval)
            if pattern is None:
                pending.append((zone, touched))
                continue
            high, low = pattern
            trigger = high*1.0003 if side == 1 else low*.9997
            stop = low*.9997 if side == 1 else high*1.0003
            j = bisect_left(times, stamp)
            end = stamp+pd.Timedelta(minutes=interval)
            while j < len(times) and times[j] < end and times[j].date() == stamp.date() and times[j].hour*60+times[j].minute < 920:
                mo, mh, ml, _, _ = values[j]
                if (mh >= trigger if side == 1 else ml <= trigger):
                    entry = (max(mo, trigger) if side == 1 else min(mo, trigger))*(1+side*slippage/10000)
                    if side*(entry-stop) > 0:
                        partial, final, ambiguous = path_outcome(values, times, j, entry, stop, side, reward, slippage)
                        output.append(dict(symbol=symbol, interval=interval, reward_r=reward,
                            entry_time=times[j], entry=entry, stop=stop, side=side,
                            zone_created=zone['available'], zone_low=zone['low'], zone_high=zone['high'],
                            partial_time=partial[0] if partial else None,
                            partial_price=partial[1] if partial else None,
                            exit_time=final[0], exit=final[1], reason=final[2], ambiguous=ambiguous))
                    break
                j += 1
            # A first visit is consumed even when the trigger fails or allocation rejects it.
        visits = pending
    return output


def fee(price, qty, buy, timestamp):
    value = price*qty
    brokerage = min(20, .0003*value)
    rate = .0000325 if timestamp < pd.Timestamp('2023-04-01', tz='Asia/Kolkata') else .0000322 if timestamp < pd.Timestamp('2024-10-01', tz='Asia/Kolkata') else .0000297
    exchange = value*(rate+.000001)
    return (brokerage+exchange)*1.18+value*(.00003 if buy else .00025)


def allocate(frame, capital=1000000., risk_fraction=.005):
    """Shared cash account, no leverage, whole shares, entry-known sizing."""
    import heapq
    balance, reserved = capital, 0.
    events, open_symbols, completed, rejected = [], set(), [], 0
    serial = 0
    for candidate in frame.sort_values(['entry_time', 'symbol', 'zone_created'], ascending=[True, True, False]).to_dict('records'):
        ts = candidate['entry_time']
        while events and events[0][0] < ts:
            _, _, kind, trade = heapq.heappop(events)
            if kind == 'partial':
                balance += trade['partial_net']
                reserved -= trade['entry']*trade['partial_qty']
            else:
                balance += trade['final_net']
                reserved -= trade['entry']*trade['remaining_qty']
                open_symbols.remove(trade['symbol'])
                trade['equity_at_close'] = balance
                completed.append(trade)
        if candidate['symbol'] in open_symbols or balance <= 0:
            rejected += 1
            continue
        entry, stop, side = candidate['entry'], candidate['stop'], candidate['side']
        budget = balance*risk_fraction
        stop_fill = stop*(1-side*3/10000)
        loss = side*(entry-stop_fill)
        qty = int(min(budget/max(loss, .0001), max(0, balance-reserved)*.95/entry, balance*.1/entry))
        while qty >= 2 and loss*qty + fee(entry, qty, side==1, ts)+fee(stop_fill, qty, side==-1, ts) > budget:
            qty -= 1
        if qty < 2:
            rejected += 1
            continue
        partial = pd.notna(candidate['partial_time'])
        pqty = qty//2 if partial else 0
        rqty = qty-pqty
        entry_fee = fee(entry, qty, side==1, ts)
        balance -= entry_fee
        pnet = side*(candidate['partial_price']-entry)*pqty-fee(candidate['partial_price'], pqty, side==-1, candidate['partial_time']) if partial else 0.
        fnet = side*(candidate['exit']-entry)*rqty-fee(candidate['exit'], rqty, side==-1, candidate['exit_time'])
        gross = side*((candidate['partial_price']-entry)*pqty if partial else 0)+side*(candidate['exit']-entry)*rqty
        trade = dict(**candidate, quantity=qty, partial_qty=pqty, remaining_qty=rqty,
            partial_net=pnet, final_net=fnet, gross_pnl=gross, net_pnl=pnet+fnet-entry_fee,
            charges=gross-(pnet+fnet-entry_fee))
        reserved += entry*qty
        open_symbols.add(candidate['symbol'])
        if partial:
            heapq.heappush(events, (candidate['partial_time'], serial, 'partial', trade))
            serial += 1
        heapq.heappush(events, (candidate['exit_time'], serial, 'final', trade))
        serial += 1
    while events:
        _, _, kind, trade = heapq.heappop(events)
        if kind == 'partial':
            balance += trade['partial_net']
        else:
            balance += trade['final_net']
            trade['equity_at_close'] = balance
            completed.append(trade)
    return pd.DataFrame(completed), balance, rejected
