"""Research variants of the ETF rotation. Paper trading and the production rules do not use this module."""
import math

import numpy as np
import pandas as pd

from .shared_etf import SharedETF

BASE_WEIGHTS = (.15, .40, .30, .15)    # 21, 63, 126 and 252 sessions, as in etf_rotation.rank_at
TWEAKS = dict(
    slots=6,            # most ETFs held at once
    keep=None,          # a held ETF stays until its rank falls below this; None sells it when it leaves the top `slots`
    weights=BASE_WEIGHTS,
    risk_adjusted=False,    # rank by return divided by 60-session volatility
    max_corr=None,      # leave out an ETF whose 60-session returns correlate more than this with a better-ranked pick
    min_value=0.,       # smallest median daily traded value, in rupees
    target_vol=None,    # each ETF gets at most target_vol / its own yearly 20-session volatility of its usual size
    regime=None,        # (sessions, factor): size times factor while the index is below its average over that many sessions
    brake=None,         # (fall, factor): size times factor while the account is this far below its peak
    gross_cap=False,    # buys never lift all ETFs together above the borrowing level, even when winners have grown past their size
    trim=None,          # at each review, sell an ETF back to its target size when it is this share above it
    cash_first=False,   # pay in full with idle cash where enough stays free to fund the other places with margin
)


def review_features(past, index_close, day, periods=(20, 60)):
    """What a review knows besides the scores. `past` holds each ETF's closes up to the review, with the price known then as the
    last one. The index is taken up to the session before."""
    closes = pd.DataFrame({s: f.close.iloc[-61:] for s, f in past.items()}).sort_index().iloc[-61:]
    returns = closes.pct_change(fill_method=None)
    vol = {n: (returns.iloc[-n:].std()*math.sqrt(252)).to_dict() for n in periods}
    return dict(vol=vol, corr=returns.corr(min_periods=40), index=index_close[index_close.index < day].iloc[-201:])


class TweakedETF(SharedETF):
    def __init__(self, *args, tweaks=None, features=None, **kwargs):
        super().__init__(*args, **kwargs)
        unknown = set(tweaks or {})-set(TWEAKS)
        if unknown:
            raise ValueError(f'Unknown ETF tweaks {unknown}')
        self.tweak, self.features = {**TWEAKS, **(tweaks or {})}, features
        self.max_positions = self.tweak['slots']
        self.nav_peak, self.nav_now, self.factor, self.vol = 0., 0., 1., {}

    def observe_nav(self, stamp, nav):
        super().observe_nav(stamp, nav)
        self.nav_peak, self.nav_now = max(self.nav_peak, nav), nav

    def ranked(self, rows, features):
        t = self.tweak
        rows = rows[rows['rank'].notna()].copy()
        periods = (21, 63, 126, 252)
        score = sum(w*rows[f'return_{k}'] for w, k in zip(t['weights'], periods))
        if t['risk_adjusted']:
            score = score/rows.symbol.map(features['vol'][60]).clip(lower=.02)
        rows['score'] = score
        rows = rows[rows.close*rows.median_volume >= t['min_value']]
        rows = rows.sort_values(['score', 'order'], ascending=[False, True])
        rows['rank'] = range(1, len(rows)+1)
        return rows

    def targets(self, rows, flagged):
        t, date = self.tweak, pd.Timestamp(self.reviewing)
        f = self.features[date]
        rows = self.ranked(rows, f)
        self.vol = f['vol'][20]
        self.factor = 1.
        if t['regime']:
            line = f['index'].iloc[-t['regime'][0]:]
            if line.iloc[-1] < line.mean():
                self.factor *= t['regime'][1]
        if t['brake'] and self.nav_now < self.nav_peak*(1-t['brake'][0]):
            self.factor *= t['brake'][1]
        picks = []
        for row in rows.to_dict('records'):
            if len(picks) == t['slots']:
                break
            if t['max_corr'] is not None and any(f['corr'].at[row['symbol'], p['symbol']] > t['max_corr'] for p in picks):
                continue
            picks.append(row)
        names = {r['symbol'] for r in picks}
        if t['keep']:
            names |= set(rows[rows['rank'] <= t['keep']].symbol)
        exiting = set(flagged) if self.entry_sma else set()
        return [r for r in picks if r['symbol'] not in exiting], names

    def signals(self, stamp):
        self.reviewing = stamp.tz_localize(None).normalize()
        super().signals(stamp)

    def size(self, symbol, nav):
        """Target value of one ETF as a share of its usual size, times the usual size."""
        vol = self.vol.get(symbol, math.nan)
        share = min(1., self.tweak['target_vol']/vol) if self.tweak['target_vol'] and vol > 0 else 1.
        return self.allocation_leverage*self.factor*share*nav/self.max_positions

    def allocation(self, row, nav, cash_only):
        usual = self.size(row['symbol'], nav)
        size = min(usual, nav/self.max_positions) if cash_only else usual
        if self.tweak['gross_cap']:
            room = self.allocation_leverage*self.factor*nav-self.gross()
            size = min(size, room) if room >= .2*usual else 0.    # not worth the fixed charges below that
        return size

    def pays_cash(self, row, allocation, headroom, nav):
        if not self.tweak['cash_first']:
            return False
        free = self.max_positions-len(self.positions)-1
        margin = max(self.margin_fractions.values()) if self.margin_fractions else 1.
        typical = float(np.median(list(self.margin_fractions.values()))) if self.margin_fractions else margin
        # The other free places need about their margin, and a tenth of the account stays as a cushion for losses.
        return headroom-allocation*1.002 >= free*self.allocation_leverage*self.factor*nav/self.max_positions*typical+.1*nav

    def intraday_review(self, stamp):
        self.reviewing = stamp.tz_localize(None).normalize()
        proceeds = super().intraday_review(stamp)
        if self.tweak['trim'] is not None:
            nav = self.nav_now
            for symbol in sorted(self.positions):
                goal, p = self.size(symbol, nav), self.positions[symbol]
                if symbol in self.intraday[self.reviewing]['fills'] and self.value(symbol) > goal*(1+self.tweak['trim']):
                    proceeds += self.trim(symbol, stamp, p['quantity']-math.floor(goal/self.marks[symbol]))
        return proceeds

    def trim(self, symbol, stamp, quantity):
        p = self.positions[symbol]
        if quantity <= 0 or quantity >= p['quantity']:
            return 0.
        share = quantity/p['quantity']
        part = dict(p, quantity=quantity, cost=p['cost']*share, buy_fee=p['buy_fee']*share)
        rest = dict(p, quantity=p['quantity']-quantity, cost=p['cost']-part['cost'], buy_fee=p['buy_fee']-part['buy_fee'])
        self.positions[symbol] = part
        proceeds = self.sell(symbol, stamp, 'Trim')
        self.positions[symbol] = rest
        return proceeds
