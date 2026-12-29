"""Try variants of the ETF part alone, with weekly reviews at 2 PM, on a small table of prices.

The table has symbol, date, open, high, low, close, volume (open: average traded price of 9:15 to 9:59), known (last price before
2 PM) and fill (average traded price of 14:00 to 14:14), as made by scripts/backtest_full_system.py. Versions are chosen on an
early period and checked once on a later one."""
import json
from pathlib import Path
import sys

import numpy as np
import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from nifty_strategy.etf_rotation import UNIVERSE, momentum_exit_flags
from nifty_strategy.rupeezy_costs import RupeezyCosts
from nifty_strategy.tweaked_etf import TweakedETF, review_features
from scripts.backtest_full_system import DAILY, LEVERAGE, intraday_reviews

IST = 'Asia/Kolkata'
TUNE, CHECK, ALL = ('2022-01-03', '2024-06-28'), ('2024-07-01', '2026-11-13'), ('2022-01-03', '2026-11-13')
SMA_PERIODS = (20, 30, 40, 60, 80, 100, 120, 150, 200)
COSTS, ORDERS = (.001, .005), ('rank', 0, 1, 2)
DATA = {}


def prepare(tables, index, start):
    table = pd.concat([pd.read_csv(t, parse_dates=['date']) for t in tables])
    sessions = pd.DatetimeIndex(sorted(table.date.unique()))
    groups = {s: g.set_index('date').sort_index() for s, g in table.groupby('symbol') if s not in DAILY.get('without_etfs', ())}
    order = [s for s in UNIVERSE if s in groups]
    frames = {s: groups[s][['open', 'high', 'low', 'close', 'volume']] for s in order}
    during = {s: groups[s][['known', 'fill']].dropna(how='all') for s in order}
    line = pd.read_parquet(index).close
    line.index = pd.DatetimeIndex(line.index).tz_localize(None).normalize()
    past = {}
    reviews = intraday_reviews(frames, sessions, pd.Timestamp(start), 'weekly', 285, during, past=past)
    for day, p in past.items():
        reviews[day]['flags'] = {n: {s for s, f in p.items() if bool(momentum_exit_flags(f.close, sessions[sessions <= day][-n-2:], n).iloc[-1])}
                                 for n in SMA_PERIODS}
    features = {day: review_features(p, line, day) for day, p in past.items()}
    return dict(frames=frames, sessions=sessions, reviews=reviews, features=features, index=line)


def simulate(tweaks, start, end, slip, order, capital=100_000., leverage=4., borrow=True, sma='skip', sma_period=40):
    """One run. Matches the full backtest with swing trades off; `borrow=False` pays for everything with own cash."""
    frames, sessions = DATA['frames'], DATA['sessions']
    listed = {r['symbol']: r['lev'] for r in json.loads(LEVERAGE.read_text())['Rupeezy']}
    margins = {s: 1/listed.get(s, 1.) for s in frames} if borrow else {s: 1. for s in frames}
    top = max(1/m for m in margins.values())
    broker = RupeezyCosts({s for s, m in margins.items() if m < 1}, margins if borrow else {}, 'trader')
    book = TweakedETF(frames, None, sessions, leverage=top, broker=broker, review_frequency='weekly', margin_fractions=margins if borrow else None,
        allocation_leverage=leverage if borrow else 1., cash_only_nav_threshold=2_000_000. if borrow else 1., mtf_eligible_only=borrow,
        entry_slippage=slip, entry_order=order, stop_check='daily', entry_sma=sma, momentum_exit_period=sma_period,
        intraday={d: dict(r, flagged=r['flags'][sma_period]) for d, r in DATA['reviews'].items()}, tweaks=tweaks, features=DATA['features'])
    cash, interest, curve, previous = capital, 0., [], None
    nav = lambda: cash+book.gross()
    book.observe_nav(pd.Timestamp(start, tz=IST), capital)
    for day in sessions[(sessions >= start) & (sessions <= end)]:
        at = lambda clock: pd.Timestamp(f'{day.date()} {clock}', tz=IST)
        for past in pd.date_range(previous, day-pd.Timedelta(days=1)) if previous is not None else []:
            debit = broker.funded_debit(past)
            charge = debit*broker.daily_rate(debit)
            cash, interest = cash-charge, interest+charge
        previous = day
        broker.advance(at('09:15'))
        book.mark(at('09:15'), 'open')
        cash += book.exits(at('09:15'))
        cash += book.entries(at('09:15'), nav(), book.gross())
        if book.is_intraday_review(at('14:00')):
            cash += book.intraday_review(at('14:00'))
            cash += book.entries(at('14:00'), nav(), book.gross())
        book.mark(at('15:29'), 'close')
        while book.positions and nav() <= 0:
            cash += book.sell(max(book.positions, key=book.value), at('15:29'), 'margin_liquidation')
        book.signals(at('15:29'))
        book.observe_nav(at('15:29'), nav())
        curve.append((day, nav(), book.gross()/nav() if nav() > 0 else np.nan))
    line = pd.DataFrame(curve, columns=['date', 'equity', 'exposure']).set_index('date')
    trades = pd.DataFrame(book.trades, columns=['symbol', 'pnl', 'entry_time', 'exit_reason'])
    held = pd.DataFrame([(s, book.value(s)-p['cost'], p['entry_time']) for s, p in book.positions.items()], columns=['symbol', 'pnl', 'entry_time'])
    if abs(trades.pnl.sum()+held.pnl.sum()-interest-(nav()-capital)) > .01:
        raise ValueError('Ledger mismatch')
    each = pd.concat([trades, held]).groupby(['symbol', 'entry_time']).pnl.sum()    # a trimmed position is one trade
    final, years = nav(), (line.index[-1]-line.index[0]).days/365.25
    peak = line.equity.cummax().clip(lower=capital)
    return dict(final=final, cagr=(max(final, 1.)/capital)**(1/years)-1, fall=float((line.equity/peak-1).min()),
        without_best=final-each.max() if len(each) else final, interest=interest, fees=float(sum(f['fees'] for f in book.fills)),
        trades=len(each), exposure=float(line.exposure.mean())), line, trades, each


def task(job):
    name, settings, period, slip, order = job
    settings = dict(settings)
    result = simulate(settings.pop('tweaks', {}), *period, slip, order, **settings)[0]
    return dict(version=name, start=period[0], cost=slip, order=order, **result)


def table(versions, period, pool, costs=COSTS, orders=ORDERS):
    jobs = [(n, v, period, c, o) for n, v in versions.items() for c in costs for o in orders]
    return pd.DataFrame(pool.map(task, jobs, chunksize=2))


def summary(rows):
    """Median over buying orders and costs. `score` is the yearly return over the worst fall."""
    rows = rows.assign(score=rows.cagr/rows.fall.abs())
    out = rows.groupby('version', sort=False).agg(score=('score', 'median'), cagr=('cagr', 'median'), fall=('fall', 'median'), worst_fall=('fall', 'min'),
        final=('final', 'median'), low=('final', 'min'), high=('final', 'max'), without_best=('without_best', 'median'), trades=('trades', 'median'), exposure=('exposure', 'median'))
    for c in COSTS:
        out[f'final_{c:.1%}'] = rows[rows.cost.eq(c)].groupby('version').final.median()
    return out
