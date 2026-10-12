"""Published-current Zerodha charge sensitivity; not historical contract-note accounting."""
import math

import pandas as pd

from .mstock_costs import MStockCosts


def approval_snapshot(path, symbols):
    data = pd.read_csv(path)
    if not {'tradingsymbol', 'margin', 'leverage'} <= set(data) or data.tradingsymbol.duplicated().any():
        raise ValueError('Invalid approval schema or duplicate symbols')
    if 'symbol' in data:
        if not data.symbol.eq(data.tradingsymbol).all():
            raise ValueError('Conflicting symbol aliases in approval snapshot')
        data = data.drop(columns='symbol')
    data['margin'] = pd.to_numeric(data.margin, errors='raise')
    if not data.margin.between(0, 100, inclusive='right').all():
        raise ValueError('Invalid contribution percentages')
    result = pd.DataFrame({'symbol': list(symbols)}).merge(data, left_on='symbol', right_on='tradingsymbol', how='left')
    result['approved'] = result.margin.notna()
    result['margin_fraction'] = result.margin.fillna(100)/100
    result['effective_leverage'] = 1/result.margin_fraction
    return result


class ZerodhaCosts(MStockCosts):
    def __init__(self, approved, margin_fractions=None):
        super().__init__(approved)
        self.margins = margin_fractions or {s: .2 for s in approved}
        self.lots, self.locks = [], []
        self.current_date = None
        self.pledged, self.unpledged = set(), set()

    def advance(self, stamp):
        self.current_date = stamp.date()
        self.locks = [(day, amount) for day, amount in self.locks if day >= self.current_date]

    def reserved_margin(self):
        return sum(amount for day, amount in self.locks if day == self.current_date)

    def funded_debit(self, stamp):
        day = stamp.date()
        return sum(lot['quantity']*lot['per_share'] for lot in self.lots
                   if lot['entry'] < day and (lot['exit'] is None or day <= lot['exit']))

    @staticmethod
    def daily_rate(debit):
        if not math.isfinite(debit) or debit < 0:
            raise ValueError('Invalid funded debit')
        return .0004

    def quote(self, symbol, strategy, side, quantity, price, stamp, entry=None, cash_funded=False):
        parts = super().quote(symbol, strategy, side, quantity, price, stamp, entry)
        same_day = entry is not None and pd.Timestamp(entry['entry_time']).date() == stamp.date()
        mtf = symbol in self.approved and not (cash_funded or entry and entry.get('cash_funded', False))
        parts['brokerage'] = min(20., quantity*price*(.003 if mtf else .0003)) if mtf or same_day else 0.
        purchase_day = pd.Timestamp(entry['entry_time']).date() if entry is not None else stamp.date()
        key = (symbol, stamp.date()) if side == 'buy' else (symbol, stamp.date(), purchase_day)
        seen = self.pledged if side == 'buy' else self.unpledged
        parts['pledge'] = 15. if mtf and key not in seen else 0.
        parts['dp'] = 13. if side == 'sell' and not same_day else 0.
        parts['gst'] = .18*sum(parts[k] for k in ('brokerage', 'exchange', 'sebi', 'dp', 'pledge', 'ipft'))
        return parts

    def fee(self, *args, record=False, **kwargs):
        total = super().fee(*args, record=record, **kwargs)
        cash_funded = kwargs.get('cash_funded', False) or (kwargs.get('entry') or {}).get('cash_funded', False)
        if record and cash_funded:
            if args[2] == 'sell':
                self.locks.append((args[5].date(), max(0., args[3]*args[4]-total)))
            return total
        if not record or args[0] not in self.approved:
            return total
        symbol, strategy, side, quantity, price, stamp = args[:6]
        if side == 'buy':
            self.pledged.add((symbol, stamp.date()))
            self.lots.append(dict(symbol=symbol, strategy=strategy, quantity=quantity,
                entry=stamp.date(), exit=None, per_share=price*(1-self.margins[symbol])))
        else:
            purchase_day = pd.Timestamp(kwargs['entry']['entry_time']).date()
            self.unpledged.add((symbol, stamp.date(), purchase_day))
            remaining, repaid, closed = quantity, 0., []
            for lot in self.lots:
                if lot['symbol'] == symbol and lot['strategy'] == strategy and lot['exit'] is None and remaining:
                    count = min(remaining, lot['quantity'])
                    closed.append(dict(lot, quantity=count, exit=stamp.date()))
                    lot['quantity'] -= count
                    remaining -= count
                    repaid += count*lot['per_share']
            if remaining:
                raise ValueError('Sale exceeds broker funded-lot inventory')
            self.lots.extend(closed)
            self.locks.append((stamp.date(), max(0., quantity*price-total-repaid)))
        return total

    def liquidation_fee(self, symbol, strategy, stamp):
        parts = {k: 0. for k in self.quote(symbol, strategy, 'sell', 0, 0., stamp)}
        parts.update(brokerage=50., gst=9.)
        self.items.append(dict(symbol=symbol, strategy=strategy, side='auto_squareoff', quantity=0,
            price=0., timestamp=stamp, total=59., **parts))
        return 59.
