"""Published-current-schedule m.Stock cost sensitivity, not contract-note replication."""
import math

import numpy as np
import pandas as pd

NON_EQUITY_ETFS = {'GOLDBEES', 'SILVERBEES', 'LTGILTBEES', 'EBBETF0430', 'MON100', 'MAFANG', 'MONQ50'}


def mstock_snapshot(path, symbols, ceiling=4.):
    source = pd.read_csv(path)
    source = source.rename(columns={
        'Symbol': 'symbol', '% Funding provided under Pay Later (MTF)': 'funding_percent',
        'Maximum Exposure Allowed (₹)': 'maximum_exposure'})
    if not {'symbol', 'funding_percent', 'maximum_exposure'} <= set(source):
        raise ValueError('Missing m.Stock funding columns')
    if source[['symbol', 'funding_percent', 'maximum_exposure']].isna().any().any() or source.symbol.duplicated().any():
        raise ValueError('Missing or duplicate m.Stock records')
    for name in ('funding_percent', 'maximum_exposure'):
        source[name] = pd.to_numeric(source[name], errors='raise')
    if (not np.isfinite(source[['funding_percent', 'maximum_exposure']]).all().all() or
            not source.funding_percent.between(0, 100, inclusive='left').all() or
            not source.maximum_exposure.gt(0).all()):
        raise ValueError('Invalid m.Stock funding or exposure limit')
    mapped = pd.DataFrame({'symbol': list(symbols)}).merge(source, on='symbol', how='left', validate='one_to_one')
    mapped['approved'] = mapped.funding_percent.notna()
    mapped['margin_fraction'] = (1-mapped.funding_percent.fillna(0)/100).clip(lower=1/ceiling)
    mapped['effective_leverage'] = 1/mapped.margin_fraction
    mapped['maximum_exposure'] = mapped.maximum_exposure.fillna(float('inf'))
    return (dict(zip(mapped.symbol, mapped.margin_fraction)),
            dict(zip(mapped.symbol, mapped.maximum_exposure)), mapped)


def daily_mstock_rate(debit):
    if debit < 0 or not math.isfinite(debit):
        raise ValueError('Invalid modeled funded debit')
    return .000411 if debit <= 2500000 else .000274 if debit <= 50000000 else .000246


def limit_quantity(maximum, acceptable):
    low, high = 0, int(maximum)
    while low < high:
        middle = (low+high+1)//2
        if acceptable(middle):
            low = middle
        else:
            high = middle-1
    return low


class MStockCosts:
    def __init__(self, approved):
        self.approved = set(approved)
        self.items = []

    def quote(self, symbol, strategy, side, quantity, price, stamp, entry=None):
        notional = quantity*price
        same_day = entry is not None and pd.Timestamp(entry['entry_time']).date() == stamp.date()
        equity = strategy == 'swing'
        domestic_etf = not equity and symbol not in NON_EQUITY_ETFS
        stt = notional*(.001 if equity else 0.) if side == 'buy' else notional*(.00025 if same_day and (equity or domestic_etf) else .001 if equity else .00001 if domestic_etf else 0.)
        # Delivery buys become non-delivery if closed the same day: refund provisional buy taxes.
        rebate = 0.
        if side == 'sell' and same_day:
            entry_notional = entry['entry_price']*quantity
            rebate = entry_notional*((.001 if equity else 0.)+.00012)
        brokerage = 10.
        exchange = notional*.0000307
        sebi = notional*.000001
        stamp_duty = notional*.00015 if side == 'buy' else 0.
        dp = 18. if side == 'sell' and not same_day else 0.
        pledge = 32. if symbol in self.approved else 0.
        ipft = notional*.000000001
        gst = .18*(brokerage+exchange+sebi+dp+pledge+ipft)
        return dict(brokerage=brokerage, exchange=exchange, sebi=sebi, stamp_duty=stamp_duty,
            stt=stt, provisional_buy_tax_refund=-rebate, dp=dp, pledge=pledge, ipft=ipft, gst=gst)

    def fee(self, *args, record=False, **kwargs):
        parts = self.quote(*args, **kwargs)
        total = sum(parts.values())
        if record:
            self.items.append(dict(symbol=args[0], strategy=args[1], side=args[2], quantity=args[3],
                price=args[4], timestamp=args[5], total=total, **parts))
        return total
