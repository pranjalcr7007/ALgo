"""Run the production ETF rotation rules alone, on NSE's official daily files, with and without margin.

The trading rules are the project's own SharedETF class. This script only supplies prices, cash and interest.
"""
import argparse
import json
from pathlib import Path
import sys

import numpy as np
import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from nifty_strategy.etf_rotation import UNIVERSE, rank_at
from nifty_strategy.rupeezy_costs import RupeezyCosts
from nifty_strategy.shared_etf import SharedETF, review_dates

IST = 'Asia/Kolkata'
COLUMNS = ['open', 'high', 'low', 'close', 'volume']
SPLITS = (2, 5, 10, 20, 50, 100)
MUHURAT = ['2018-11-07', '2021-11-04', '2022-10-24', '2024-11-01', '2025-10-21']


def history(table, symbol):
    """Follow an ETF back through renames (same ISIN) and face-value changes (same symbol, new ISIN)."""
    rows = table.loc[table.symbol.eq(symbol) & table['isin'].str.startswith('INF')]
    isins, names = set(rows['isin']), {symbol}
    while True:
        rows = table.loc[table['isin'].isin(isins) | (table.symbol.isin(names) & table['isin'].str.startswith('INF'))]
        found = isins | set(rows['isin']), names | set(rows.symbol)
        if found == (isins, names):
            break
        isins, names = found
    rows = rows.sort_values(['date', 'volume']).drop_duplicates('date', keep='last').set_index('date')
    return rows[COLUMNS].astype(float), sorted(names)


def adjust_splits(frame):
    """Rescale prices before each daily move that matches a whole split ratio; report any other large move."""
    f, splits, unexplained = frame.copy(), [], []
    ratio = (f.close.shift()/f.close).to_numpy()
    for i in np.flatnonzero(np.abs(np.nan_to_num(1/ratio, nan=1.)-1) > .25):
        r = ratio[i]
        factor = min([*SPLITS, *(1/k for k in SPLITS)], key=lambda k: abs(np.log(r/k)))
        if abs(r/factor-1) > .15:
            unexplained.append(str(f.index[i].date()))
            continue
        before = f.index < f.index[i]
        f.loc[before, COLUMNS[:4]] /= factor
        f.loc[before, 'volume'] *= factor
        splits.append((str(f.index[i].date()), factor))
    return f, splits, unexplained


def load(path, end):
    table = pd.read_parquet(path)
    table = table.loc[(table.date <= end) & ~table.date.isin(pd.to_datetime(MUHURAT)) & (table.date.dt.weekday < 5)]
    sessions = pd.DatetimeIndex(sorted(table.date.unique()))
    excluded = json.loads(Path('config/rupeezy-production.json').read_text())['etf_excluded_symbols']
    frames, quality = {}, []
    for symbol in UNIVERSE:
        if symbol in excluded:
            continue
        raw, names = history(table, symbol)
        f, splits, unexplained = adjust_splits(raw)
        expected = sessions[sessions >= f.index[0]]
        gaps = expected.difference(f.index)
        # No trade that day: carry the last close as a mark, with zero volume.
        f = f.reindex(expected)
        f['close'] = f.close.ffill()
        f['volume'] = f.volume.fillna(0)
        for name in COLUMNS[:3]:
            f[name] = f[name].fillna(f.close)
        quality.append(dict(symbol=symbol, names=' '.join(names), first=str(f.index[0].date()), no_trade_days=len(gaps),
                            splits=splits, unexplained_jumps=unexplained))
        frames[symbol] = f
    return frames, sessions, pd.DataFrame(quality)


def scores_for(frames, sessions, start, frequency='weekly'):
    rows = []
    for day in review_dates(sessions, frequency):
        if day >= pd.Timestamp(start):
            rows += [dict(signal_date=str(day.date()), **r) for r in rank_at(frames, day, sessions, universe=list(frames))[0]]
    return pd.DataFrame(rows)


class SameDayProceeds(RupeezyCosts):
    """Sensitivity: sale proceeds can pay for purchases at the same open."""
    def reserved_margin(self):
        return 0.


def run(frames, sessions, scores, start, end, mode, capital=500000., same_day=False):
    """mode: 'cash', 'margin' (kept throughout) or 'production' (new buys go cash-only after NAV 20 lakh)."""
    kind = SameDayProceeds if same_day else RupeezyCosts
    if mode == 'cash':
        broker = kind(set(), {}, 'trader')
        etf = SharedETF(frames, scores, sessions, leverage=1., broker=broker, review_frequency='weekly', cash_only_nav_threshold=1.)
        leverage = 1.
    else:
        listed = json.loads(Path('research/mtf_leverage_2026-10-05/symbol_leverage.json').read_text())['Rupeezy']
        listed = {r['symbol']: r['lev'] for r in listed}
        margins = {s: 1/listed[s] for s in frames}
        leverage = max(1/m for m in margins.values())
        broker = kind(set(frames), margins, 'trader')
        etf = SharedETF(frames, scores, sessions, leverage=leverage, broker=broker, margin_fractions=margins, allocation_leverage=4.,
            review_frequency='weekly', cash_only_nav_threshold=2000000. if mode == 'production' else None, mtf_eligible_only=True)
    cash, interest, liquidations, curve = capital, 0., 0, []
    days = sessions[(sessions >= start) & (sessions <= end)]
    previous = None

    def nav():
        return cash+etf.gross()

    def rescue(stamp):
        nonlocal cash, liquidations
        while etf.positions and (nav() <= 0 or etf.gross()/leverage+etf.extra_margin() > nav()):
            cash += etf.sell(max(etf.positions, key=etf.value), stamp, 'margin_liquidation')
            liquidations += 1

    for day in days:
        opening, closing = (pd.Timestamp(f'{day.date()} {t}', tz=IST) for t in ('09:15', '15:29'))
        for past in pd.date_range(previous, day-pd.Timedelta(days=1)) if previous is not None else []:
            debit = broker.funded_debit(past)
            cash, interest = cash-debit*broker.daily_rate(debit), interest+debit*broker.daily_rate(debit)
        previous = day
        broker.advance(opening)
        etf.mark(opening, 'open')
        cash += etf.exits(opening)
        rescue(opening)
        cash += etf.entries(opening, nav(), etf.gross())
        etf.mark(closing, 'close')
        rescue(closing)
        etf.signals(closing)
        etf.observe_nav(closing, nav())
        curve.append((day, nav(), etf.gross()/nav() if nav() > 0 else np.nan))
    curve = pd.DataFrame(curve, columns=['date', 'equity', 'exposure']).set_index('date')
    trades = pd.DataFrame(etf.trades)
    held = {s: etf.value(s)-p['cost'] for s, p in etf.positions.items()}
    pnl = trades.pnl if len(trades) else pd.Series(dtype=float)
    final = curve.equity.iloc[-1]
    if abs(pnl.sum()+sum(held.values())-interest-(final-capital)) > .01:
        raise ValueError('Ledger mismatch')
    years = (days[-1]-days[0]).days/365.25
    by_symbol = trades.groupby('symbol').pnl.sum().add(pd.Series(held, dtype=float), fill_value=0.) if len(trades) else pd.Series(held)
    summary = dict(total_return=final/capital-1, cagr=(final/capital)**(1/years)-1 if final > 0 else -1.,
        max_drawdown_daily=float((curve.equity/curve.equity.cummax().clip(lower=capital)-1).min()), closed_trades=len(trades),
        win_rate=float((pnl > 0).mean()) if len(pnl) else None, average_exposure=float(curve.exposure.mean()),
        interest=interest, fees=float(sum(f['fees'] for f in etf.fills)), margin_liquidations=liquidations)
    return summary, trades, curve, by_symbol.sort_values(ascending=False)


def hold(line):
    line = line.dropna()
    growth, years = line.iloc[-1]/line.iloc[0], (line.index[-1]-line.index[0]).days/365.25
    return dict(total_return=growth-1, cagr=growth**(1/years)-1, max_drawdown_daily=float((line/line.cummax()-1).min()))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--prices', type=Path, default=Path('data/nse_bhavcopy/all.parquet'))
    parser.add_argument('--index', type=Path, help='daily parquet of the Nifty 500 with a close column')
    parser.add_argument('--out', type=Path, required=True)
    parser.add_argument('--exclude', nargs='*', default=[], help='leave these ETFs out as a sensitivity check')
    parser.add_argument('--periods', nargs='+', required=True, help='name:first:last')
    args = parser.parse_args()
    args.out.mkdir(parents=True, exist_ok=True)
    periods = [p.split(':') for p in args.periods]
    frames, sessions, quality = load(args.prices, max(p[2] for p in periods))
    frames = {s: f for s, f in frames.items() if s not in args.exclude}
    quality.to_csv(args.out/'etf-quality.csv', index=False)
    scores = scores_for(frames, sessions, min(p[1] for p in periods))
    closes = pd.DataFrame({s: f.close for s, f in frames.items()})
    everything = (1+closes.pct_change(fill_method=None).mean(axis=1).fillna(0)).cumprod()
    rows = []
    for name, first, last in periods:
        for mode, same_day in (('cash', False), ('cash', True), ('margin', False), ('production', False)):
            label = mode+('_same_day_proceeds' if same_day else '')
            summary, trades, curve, by_symbol = run(frames, sessions, scores, pd.Timestamp(first), pd.Timestamp(last), mode, same_day=same_day)
            rows.append(dict(period=name, strategy=label, **summary))
            for kind, table in (('trades', trades), ('equity', curve), ('by-symbol', by_symbol.rename('pnl'))):
                table.to_csv(args.out/f'{name}-{label}-{kind}.csv', index=kind != 'trades')
        lines = dict(equal_weight_etfs=everything, **{s: closes[s] for s in ('NIFTYBEES', 'GOLDBEES') if s in closes})
        if args.index:
            lines['nifty500_index'] = pd.read_parquet(args.index).close
        rows += [dict(period=name, strategy=k, **hold(v.loc[first:last])) for k, v in lines.items()]
    pd.DataFrame(rows).to_csv(args.out/'comparison.csv', index=False)


if __name__ == '__main__':
    main()
