"""Independent intraday short-strangle pilot; no broker order placement."""
import numpy as np
import pandas as pd


def option_fee(price, quantity, sell, index):
    value = price*quantity
    brokerage = 20.
    exchange = value*(.000355299 if index == 'NIFTY' else .000325)
    sebi = value*.000001
    # NSE/FA/73061, effective March 2026: INR 0.01 per crore, not INR 5.
    ipft = value*.000000001 if index == 'NIFTY' else 0.
    gst = .18*(brokerage+exchange+sebi+ipft)
    return dict(brokerage=brokerage, exchange=exchange, sebi=sebi, ipft=ipft,
                gst=gst, stt=value*.0015 if sell else 0., stamp=value*.00003 if not sell else 0.)


def simulate_pair(call, put, entry, index, quantity, slippage=.008, mode='next_bar', tick=None):
    if mode not in {'next_bar', 'same_bar_conservative'}:
        raise ValueError('Invalid stop-adjustment mode')
    end = entry.normalize()+pd.Timedelta(hours=15, minutes=15)
    times = pd.date_range(entry, end, freq='min')
    for f in (call, put):
        if not times.isin(f.index).all():
            raise ValueError('Selected leg has missing execution minutes; no forward-fill allowed')
        values = f.loc[times, ['open','high','low','close','volume']]
        if (not np.isfinite(values.to_numpy()).all() or (values.iloc[:,:4]<=0).any().any()
                or (values.volume<0).any() or (values.high<values[['open','low','close']].max(axis=1)).any()
                or (values.low>values[['open','high','close']].min(axis=1)).any()):
            raise ValueError('Invalid selected option candles')
    legs = {}
    trades, charges, curve = [], [], []
    realized, cost = 0., 0.
    def round_price(value, buy):
        if tick is None:
            return value
        return (np.ceil(value/tick-1e-10) if buy else np.floor(value/tick+1e-10))*tick
    for side, f in [('CE',call),('PE',put)]:
        price = round_price(float(f.loc[entry,'open'])*(1-slippage),False)
        parts = option_fee(price,quantity,True,index)
        entry_fee = sum(parts.values())
        cost += entry_fee
        charges.append(dict(timestamp=entry, side='sell', option_type=side, total=entry_fee, **parts))
        legs[side] = dict(frame=f, entry_price=price, stop=round_price(price*1.5,True), entry_fee=entry_fee)
    def close(side, stamp, price, reason):
        nonlocal realized, cost
        p = legs.pop(side)
        fill = round_price(price*(1+slippage),True)
        parts = option_fee(fill,quantity,False,index)
        charge = sum(parts.values())
        cost += charge
        pnl = (p['entry_price']-fill)*quantity-p['entry_fee']-charge
        realized += pnl
        trades.append(dict(index=index, option_type=side, entry_time=entry, exit_time=stamp,
            quantity=quantity, entry_price=p['entry_price'], exit_price=fill,
            pnl=pnl, fees=p['entry_fee']+charge, exit_reason=reason))
        charges.append(dict(timestamp=stamp, side='buy', option_type=side, total=charge, **parts))
    ambiguities = 0
    for stamp in times:
        for p in legs.values():
            p['stop'] = p.pop('pending_stop',p['stop'])
        if stamp == end:
            for side in list(legs):
                close(side, stamp, float(legs[side]['frame'].loc[stamp,'open']), 'time_exit')
        else:
            hit = []
            for side, p in legs.items():
                row = p['frame'].loc[stamp]
                if row.open >= p['stop']:
                    hit.append((side,float(row.open),'gap_stop'))
                elif row.high >= p['stop']:
                    hit.append((side,p['stop'],'stop'))
            for side, price, reason in hit:
                close(side,stamp,price,reason)
            if hit and legs:
                survivor = next(iter(legs))
                p = legs[survivor]
                if mode == 'same_bar_conservative' and p['frame'].loc[stamp,'high'] >= p['entry_price']:
                    ambiguities += 1
                    close(survivor,stamp,max(p['entry_price'],float(p['frame'].loc[stamp,'open'])), 'ambiguous_same_bar_cost_stop')
                else:
                    p['pending_stop'] = p['entry_price']
        unrealized = sum((p['entry_price']-float(p['frame'].loc[stamp,'close']))*quantity-p['entry_fee'] for p in legs.values())
        curve.append(dict(timestamp=stamp, pnl=realized+unrealized))
    return trades, charges, pd.DataFrame(curve).set_index('timestamp'), ambiguities
