"""Daily-proxy ETF events drawing from a single external portfolio cash ledger."""
import math
import random

import pandas as pd

from .etf_rotation import exit_reason, momentum_exit_flags


def review_dates(sessions, frequency):
    """Calendar anchored; holidays move reviews within, never across, a week."""
    if frequency == 'monthly':
        return sessions.to_series().groupby(sessions.to_period('M')).first()
    if frequency not in ('weekly', 'alternate_weekly'):
        raise ValueError('Invalid ETF review frequency')
    dates = sessions.to_series().groupby(sessions.to_period('W-SUN')).first()
    if frequency == 'alternate_weekly':
        weeks = dates.dt.to_period('W-SUN').dt.start_time
        dates = dates[((weeks-pd.Timestamp('2023-05-01')).dt.days//7) % 2 == 0]
    return dates


class SharedETF:
    max_positions = 6

    def __init__(self, frames, scores, sessions, leverage=4., fee=.0012, slippage=.001, margin_fractions=None,
                 exposure_limits=None, broker=None, allocation_leverage=None, momentum_exit_enabled=True,
                 review_frequency='monthly', momentum_exit_period=40, cash_only_nav_threshold=None,
                 mtf_eligible_only=False, entry_slippage=None, entry_order=None, stop_check='monthly',
                 live_stop=None, live_trail=None, entry_sma=None, intraday=None):
        self.frames, self.scores, self.sessions = frames, scores, sessions
        self.leverage, self.fee, self.slip = leverage, fee, slippage
        self.entry_slip = slippage if entry_slippage is None else entry_slippage
        # The first production queue ordered simultaneous ETF buys by symbol; paper trading uses rank since 29 Dec 2026.
        self.entry_order = entry_order or ('symbol' if mtf_eligible_only else 'rank')
        if self.entry_order not in ('symbol', 'rank') and not isinstance(self.entry_order, int):
            raise ValueError('Invalid ETF entry order')
        # A whole number shuffles each week's buys, to show how much of a result is the luck of the order.
        self.order_rng = random.Random(self.entry_order) if isinstance(self.entry_order, int) else None
        self.momentum_exit_enabled = momentum_exit_enabled
        if not isinstance(momentum_exit_period, int) or momentum_exit_period < 2:
            raise ValueError('Invalid ETF exit SMA period')
        self.momentum_exit_period = momentum_exit_period
        if cash_only_nav_threshold is not None and (not math.isfinite(cash_only_nav_threshold) or cash_only_nav_threshold <= 0):
            raise ValueError('Invalid ETF cash-only NAV threshold')
        self.cash_only_nav_threshold = cash_only_nav_threshold
        self.cash_only_since = None
        self.mtf_eligible_only = mtf_eligible_only
        if review_frequency not in ('monthly', 'weekly', 'alternate_weekly'):
            raise ValueError('Invalid ETF review frequency')
        self.review_frequency = review_frequency
        self.allocation_leverage = leverage if allocation_leverage is None else allocation_leverage
        if not math.isfinite(self.allocation_leverage) or self.allocation_leverage < 1:
            raise ValueError('Invalid ETF allocation leverage reference')
        self.margin_fractions = margin_fractions
        self.exposure_limits, self.broker = exposure_limits, broker
        if margin_fractions is not None and (set(frames)-set(margin_fractions) or
                any(not 1/leverage <= m <= 1 for m in margin_fractions.values())):
            raise ValueError('Missing or invalid ETF contribution fractions')
        self.positions, self.marks = {}, {}
        self.pending, self.momentum_pending = None, {}
        self.momentum_blocked = {}
        self.flags = {s: momentum_exit_flags(f.close, sessions, momentum_exit_period) for s, f in frames.items()}
        self.trades, self.fills, self.decisions = [], [], []
        # Closes at which the 15% stop and 20% trailing stop are checked and the trailing peak moves. Live trading uses monthly.
        if stop_check not in ('monthly', 'weekly', 'daily'):
            raise ValueError('Invalid ETF stop check')
        # Research only: a stop order resting from the moment of entry, a fixed share below the entry price or below the highest price.
        if any(x is not None and not 0 < x < 1 for x in (live_stop, live_trail)):
            raise ValueError('Invalid ETF live stop')
        self.live_stop, self.live_trail = live_stop, live_trail
        # Research only: an ETF whose SMA exit is already on at the review close is not bought. 'skip' leaves its place empty,
        # 'next' ranks without it, so the next ETF moves up.
        if entry_sma not in (None, 'skip', 'next'):
            raise ValueError('Invalid ETF entry SMA rule')
        self.entry_sma = entry_sma
        self.stop_checks = set(sessions if stop_check == 'daily' else review_dates(sessions, stop_check))
        self.reviews = set(review_dates(sessions, review_frequency))
        # Research only: reviews done and traded during the day. Maps a review date to its time, the scores and SMA exits as known
        # at that time, and the fill prices right after it. Other review dates keep the closing review and next-open orders.
        self.intraday = {d: r for d, r in (intraday or {}).items() if d in self.reviews}

    def is_open(self, stamp):
        return stamp.strftime('%H:%M') == '09:15' and stamp.tz_localize(None).normalize() in self.sessions

    def is_close(self, stamp):
        return stamp.strftime('%H:%M') == '15:29' and stamp.tz_localize(None).normalize() in self.sessions

    def is_intraday_review(self, stamp):
        review = self.intraday.get(stamp.tz_localize(None).normalize())
        return review is not None and stamp.strftime('%H:%M') == review['time']

    def intraday_review(self, stamp):
        """Rank on prices known now, sell what left the top six and queue the buys for this same minute. Stops and the SMA exit
        still wait for the close, and sell at the next open."""
        date, proceeds = stamp.tz_localize(None).normalize(), 0.
        review = self.intraday[date]
        targets, names = self.targets(review['scores'], review['flagged'])
        for symbol in sorted(self.positions):
            if symbol in review['fills']:
                self.marks[symbol] = review['fills'][symbol]
            if symbol not in names:
                proceeds += self.sell(symbol, stamp, 'Rotation')
            self.decisions.append(dict(date=str(date.date()), symbol=symbol, reason='RETAIN' if symbol in names else 'Rotation'))
        self.pending = dict(targets=targets, exits=[], signal=date, fills=review['fills'])
        return proceeds

    def targets(self, rows, flagged):
        """Rows to buy and names to keep, under the entry SMA rule."""
        exiting = set(rows.symbol) & set(flagged) if self.entry_sma else set()
        if self.entry_sma == 'next':
            rows = rows[rows['rank'].notna() & ~rows.symbol.isin(exiting)].sort_values('rank').head(6)
        else:
            rows = rows[rows.target.eq(True)].sort_values('rank')
        rows = rows.to_dict('records')
        return [r for r in rows if r['symbol'] not in exiting], {r['symbol'] for r in rows}

    def mark(self, stamp, column):
        date = stamp.tz_localize(None).normalize()
        for symbol in self.positions:
            if date not in self.frames[symbol].index:
                raise ValueError(f'Missing held ETF {symbol} on {date}')
            self.marks[symbol] = float(self.frames[symbol].loc[date, column])

    def value(self, symbol):
        return self.positions[symbol]['quantity']*self.marks[symbol]

    def gross(self):
        return sum(self.value(s) for s in self.positions)

    def extra_margin(self):
        """Additional contribution beyond the existing common leverage ceiling."""
        if self.margin_fractions is None and self.cash_only_nav_threshold is None:
            return 0.
        return sum(self.value(s)*(p.get('margin_fraction', self.margin_fractions[s] if self.margin_fractions is not None else 1/self.leverage)-1/self.leverage)
                   for s, p in self.positions.items())

    def observe_nav(self, stamp, nav):
        if self.cash_only_nav_threshold is not None and self.cash_only_since is None and nav >= self.cash_only_nav_threshold:
            self.cash_only_since = stamp
            self.decisions.append(dict(date=str(stamp), symbol=None, reason='cash_only_threshold_reached', nav=nav))

    def sell(self, symbol, stamp, reason):
        p = self.positions.pop(symbol)
        price = self.marks[symbol]*(1-self.slip)
        fees = (self.broker.fee(symbol, 'etf', 'sell', p['quantity'], price, stamp, entry=p, record=True)
                if self.broker else price*p['quantity']*self.fee)
        if self.broker and hasattr(self.broker, 'liquidation_fee') and 'margin_liquidation' in reason:
            fees += self.broker.liquidation_fee(symbol, 'etf', stamp)
        proceeds = price*p['quantity']-fees
        self.trades.append(dict(symbol=symbol, strategy='etf', entry_time=p['entry_time'], exit_time=stamp,
            entry_price=p['entry_price'], exit_price=price, quantity=p['quantity'],
            pnl=proceeds-p['cost'], fees=p['buy_fee']+fees, exit_reason=reason,
            cash_funded=p.get('cash_funded', False),
            return_bps=(proceeds/p['cost']-1)*10000,
            holding_calendar_days=(stamp-p['entry_time']).total_seconds()/86400))
        self.fills.append(dict(timestamp=stamp, symbol=symbol, strategy='etf', side='sell', quantity=p['quantity'], price=price, fees=fees))
        return proceeds

    def live_stop_price(self, symbol):
        p, levels = self.positions[symbol], []
        if self.live_stop is not None:
            levels.append((p['entry_price']*(1-self.live_stop), 'live_stop'))
        if self.live_trail is not None:
            levels.append((p.get('highest', p['entry_price'])*(1-self.live_trail), 'live_trailing_stop'))
        return max(levels, default=(0., None))

    def intraday_stops(self, stamp):
        """Fill resting stops from the day's low, before the close. The day's high moves a trailing stop only from the next day,
        because daily prices do not show whether the high or the low came first."""
        proceeds, date = 0., stamp.tz_localize(None).normalize()
        if self.live_stop is None and self.live_trail is None:
            return proceeds
        for symbol in sorted(self.positions):
            level, reason = self.live_stop_price(symbol)
            day = self.frames[symbol].loc[date]
            if day.low <= level:
                self.marks[symbol] = level
                proceeds += self.sell(symbol, stamp, reason)
            else:
                p = self.positions[symbol]
                p['highest'] = max(p.get('highest', p['entry_price']), float(day.high))
        return proceeds

    def exits(self, stamp):
        proceeds = 0.
        for symbol in sorted(self.positions):    # an open below a resting stop fills at the open
            level, reason = self.live_stop_price(symbol)
            if self.marks[symbol] <= level:
                proceeds += self.sell(symbol, stamp, reason)
        for symbol, signal in sorted(self.momentum_pending.items()):
            if symbol in self.positions:
                proceeds += self.sell(symbol, stamp, f'daily_momentum_sma{self.momentum_exit_period}')
                self.momentum_blocked[symbol] = signal
        if self.pending:
            for symbol, reason in self.pending['exits']:
                if symbol in self.positions:
                    proceeds += self.sell(symbol, stamp, reason)
        self.momentum_pending.clear()
        return proceeds

    def allocation(self, row, nav, cash_only):
        return (1. if cash_only else self.allocation_leverage)*nav/self.max_positions

    def pays_cash(self, row, allocation, headroom, nav):
        """Research hook: buy this one with own cash although borrowing is allowed."""
        return False

    def entries(self, stamp, nav, combined_gross, swing_extra_margin=0.):
        self.observe_nav(stamp, nav)
        if not self.pending:
            return 0.
        date = stamp.tz_localize(None).normalize()
        cash_only = self.cash_only_since is not None
        opening_nav, all_cash = nav, cash_only
        reserve = max(500., nav*.001)
        if self.broker and hasattr(self.broker, 'reserved_margin'):
            reserve += self.leverage*self.broker.reserved_margin()
        cash_change = 0.
        targets = self.pending['targets']
        if self.entry_order == 'symbol':
            targets = sorted(targets, key=lambda row: row['symbol'])
        elif self.order_rng:
            targets = self.order_rng.sample(targets, len(targets))
        for row in targets:
            symbol = row['symbol']
            if symbol in self.positions or not row['entry_gate']:
                continue
            if self.mtf_eligible_only and not cash_only and (self.margin_fractions is None or self.margin_fractions[symbol] >= 1):
                self.decisions.append(dict(date=str(date.date()), symbol=symbol, reason='MTF_unavailable_no_delivery_substitution'))
                continue
            if symbol in self.momentum_blocked and self.pending['signal'] <= self.momentum_blocked[symbol]:
                continue
            fills = self.pending.get('fills')
            if (symbol not in fills if fills is not None else date not in self.frames[symbol].index) or row['median_volume'] <= 0:
                self.decisions.append(dict(date=str(date.date()), symbol=symbol, reason='missing_entry_quote'))
                continue
            raw = fills[symbol] if fills is not None else float(self.frames[symbol].loc[date, 'open'])
            price = raw*(1+self.entry_slip)
            if price > row['close']*1.02:
                self.decisions.append(dict(date=str(date.date()), symbol=symbol, reason='entry_gap_collar'))
                continue
            allocation = self.allocation(row, max(0., opening_nav), all_cash)
            headroom = nav-combined_gross/self.leverage-self.extra_margin()-swing_extra_margin-reserve/self.leverage
            cash_only = all_cash or self.pays_cash(row, allocation, headroom, opening_nav)
            fee_kwargs = {'cash_funded': True} if cash_only else {}
            capacity = max(0., (self.leverage*nav-combined_gross-reserve)/
                (raw+self.leverage*(price-raw+price*self.fee)))
            fraction = 1. if cash_only else self.margin_fractions[symbol] if self.margin_fractions is not None else 1/self.leverage
            if self.margin_fractions is not None or cash_only:
                capacity = min(capacity, max(0., headroom/(raw*fraction+price-raw+price*self.fee)))
            quantity = math.floor(min(capacity, allocation/(price*(1+self.fee)), row['median_volume']*.01))
            if self.exposure_limits is not None:
                quantity = min(quantity, math.floor(self.exposure_limits[symbol]/price)) if math.isfinite(self.exposure_limits[symbol]) else quantity
            if self.broker and quantity > 0:
                from .mstock_costs import limit_quantity
                def admissible(q):
                    fees = self.broker.fee(symbol, 'etf', 'buy', q, price, stamp, **fee_kwargs)
                    return q*(raw*fraction+price-raw)+fees <= headroom and q*price+fees <= allocation
                quantity = limit_quantity(quantity, admissible)
            if quantity < 1 or len(self.positions) >= self.max_positions:
                self.decisions.append(dict(date=str(date.date()), symbol=symbol, reason='shared_funding_capacity'))
                continue
            fees = (self.broker.fee(symbol, 'etf', 'buy', quantity, price, stamp, record=True, **fee_kwargs)
                    if self.broker else quantity*price*self.fee)
            cost = quantity*price+fees
            self.positions[symbol] = dict(quantity=quantity, entry_time=stamp, entry_price=price,
                peak=price, cost=cost, buy_fee=fees)
            if cash_only:
                self.positions[symbol].update(cash_funded=True, margin_fraction=1.)
            self.marks[symbol] = raw
            self.fills.append(dict(timestamp=stamp, symbol=symbol, strategy='etf', side='buy', quantity=quantity, price=price, fees=fees,
                                   cash_funded=cash_only))
            cash_change -= cost
            nav -= cost-raw*quantity
            combined_gross += raw*quantity
        self.pending = None
        return cash_change

    def signals(self, stamp):
        date = stamp.tz_localize(None).normalize()
        self.momentum_pending = ({s: date for s in self.positions if bool(self.flags[s].loc[date])}
                                 if self.momentum_exit_enabled else {})
        review = date in self.reviews and date not in self.intraday
        if not review and date not in self.stop_checks:
            return
        targets, names = [], set(self.positions)
        if review:
            rows = self.scores[self.scores.signal_date.eq(str(date.date()))]
            if rows.empty:
                raise ValueError(f'Missing causal ETF scores {date}')
            targets, names = self.targets(rows, {s for s in rows.symbol if bool(self.flags[s].loc[date])})
        exits = []
        for symbol, p in self.positions.items():
            if date in self.stop_checks:
                peak, reason, _ = exit_reason(p['entry_price'], p['peak'], self.marks[symbol], symbol in names)
                p['peak'] = peak
            else:
                reason = 'Rotation' if symbol not in names else None
            if reason:
                exits.append((symbol, reason))
            self.decisions.append(dict(date=str(date.date()), symbol=symbol, reason=reason or 'RETAIN'))
        # As in live trading, an ETF sold by a review is not bought back at the same open.
        sold = {symbol for symbol, _ in exits}
        self.pending = dict(targets=[r for r in targets if r['symbol'] not in sold], exits=exits, signal=date)
