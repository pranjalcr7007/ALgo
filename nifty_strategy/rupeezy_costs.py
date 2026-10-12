"""Current Rupeezy tariff sensitivity with explicitly modeled settlement assumptions."""
import pandas as pd

from .zerodha_costs import ZerodhaCosts


class RupeezyCosts(ZerodhaCosts):
    def __init__(self, approved, margin_fractions, plan='investor'):
        super().__init__(approved, margin_fractions)
        if plan not in {'investor', 'trader'}:
            raise ValueError('Unknown Rupeezy plan')
        self.plan = plan
        self.annual_rate = .1099 if plan == 'investor' else .1499

    def daily_rate(self, debit):
        super().daily_rate(debit)
        return self.annual_rate/365*1.18

    def quote(self, symbol, strategy, side, quantity, price, stamp, entry=None, cash_funded=False):
        parts = super().quote(symbol, strategy, side, quantity, price, stamp, entry, cash_funded=cash_funded)
        value = quantity*price
        mtf = symbol in self.approved and not (cash_funded or entry and entry.get('cash_funded', False))
        same_day = entry is not None and pd.Timestamp(entry['entry_time']).date() == stamp.date()
        if mtf:
            parts['brokerage'] = value*.002 if self.plan == 'investor' else 20. if quantity else 0.
        else:
            parts['brokerage'] = min(20., value*.001) if same_day else value*.001
        parts['exchange'] = value*306.99/10000000
        parts['pledge'] = 25. if parts['pledge'] else 0.
        parts['dp'] = 29. if parts['dp'] else 0.
        parts['gst'] = .18*sum(parts[k] for k in ('brokerage', 'exchange', 'sebi', 'dp', 'pledge', 'ipft'))
        return parts

    def liquidation_fee(self, symbol, strategy, stamp):
        parts = {k: 0. for k in self.quote(symbol, strategy, 'sell', 0, 0., stamp)}
        parts.update(brokerage=25., gst=4.5)
        self.items.append(dict(symbol=symbol, strategy=strategy, side='auto_squareoff', quantity=0,
            price=0., timestamp=stamp, total=29.5, **parts))
        return 29.5
