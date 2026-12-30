"""Backtest the six velotrade.com swing setups on NSE daily bars with Rupeezy cash-delivery costs.

Reads either one daily parquet per symbol (--daily) or the canonical minute archive (default).
"""
import argparse
import json
import multiprocessing
from pathlib import Path
import sys

import numpy as np
import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from nifty_strategy.article_swing import RISK, STRATEGIES, decisions, features
from nifty_strategy.daily_pullback import simulate
from nifty_strategy.rupeezy_costs import RupeezyCosts

COLUMNS = ['open', 'high', 'low', 'close', 'volume']


def canonical_daily(symbol):
    from nifty_strategy.canonical import STOCK_MINUTES, validate_canonical_files
    paths = sorted((STOCK_MINUTES/symbol).glob('*.parquet'))
    if not paths:
        return pd.DataFrame(columns=COLUMNS)
    validate_canonical_files(STOCK_MINUTES, symbol, paths)
    m = pd.concat([pd.read_parquet(p)[COLUMNS] for p in paths]).sort_index()
    days = m.groupby(m.index.normalize().tz_localize(None))
    return days.agg(dict(open='first', high='max', low='min', close='last', volume='sum'))


def clean(frame, max_jump=.35):
    """Drop unusable bars; keep only history after the last implausible overnight price jump."""
    f = frame[COLUMNS].astype(float)
    ok = (f[COLUMNS[:4]].gt(0).all(axis=1) & f.volume.gt(0) & f.high.ge(f[['open', 'close', 'low']].max(axis=1)*.9999)
          & f.low.le(f[['open', 'close']].min(axis=1)*1.0001))
    f = f[ok & (f.index.map(pd.Timestamp.weekday) < 5)].sort_index()
    f['high'], f['low'] = f[COLUMNS[:4]].max(axis=1), f[COLUMNS[:4]].min(axis=1)
    jumps = np.flatnonzero((f.open/f.close.shift()-1).abs() > max_jump)
    return (f.iloc[jumps[-1]:] if len(jumps) else f), int((~ok).sum()), len(jumps)


class _Row:
    """The parts of a pandas row that `simulate` reads, without its per-lookup cost."""
    def __init__(self, values):
        self.__dict__.update(values)

    def get(self, key, default=None):
        return self.__dict__.get(key, default)


class _Table:
    COLUMNS = ['open', 'high', 'low', 'close', 'buy', 'stop_reference', 'target_reference', 'partial_reference',
               'volume_reference', 'setup_time']

    def __init__(self, frame):
        names = self.COLUMNS
        self.loc = {day: _Row(zip(names, row)) for day, *row in frame[names].itertuples(name=None)}
        self.index = self.loc


def priority_runs(tables, sessions, name, max_hold, seeds):
    """Portfolio return when simultaneous signals are ranked at random instead of alphabetically."""
    returns = []
    for seed in range(seeds):
        rng = np.random.default_rng(seed)
        for table in tables.values():
            for row in table.loc.values():
                if row.buy:
                    row.selection_score = rng.random()
        returns.append(simulate(tables, sessions, RupeezyCosts(set(), {}, 'trader'), risk=RISK[name], max_loss=1.,
                                max_hold=max_hold, strategy_name=name)[0]['total_return'])
    return returns


def per_signal(frames, benchmark, max_hold, costs=.0063):
    """Every signal taken alone, ignoring portfolio limits. Net of round-trip costs and slippage.

    0.63% is what the Rupeezy cash-delivery model charges on a position of about INR 50,000 (0.53%) plus slippage."""
    rows = []
    for symbol, f in frames.items():
        o, h, l, c = (f[k].to_numpy() for k in COLUMNS[:4])
        for i in np.flatnonzero(f.buy):
            if i+1 >= len(f):
                continue
            stop, target, partial = f.stop_reference.iloc[i], f.target_reference.iloc[i], f.partial_reference.iloc[i]
            entry = o[i+1]
            if not stop < entry < target:
                continue
            left, got = 1., 0.
            for j in range(i+1, min(i+1+max_hold, len(f))):
                if l[j] <= stop:
                    got, left = got+left*(min(o[j], stop) if j > i+1 else stop), 0.
                elif h[j] >= target:
                    if left == 1. and partial > entry:
                        got, left = got+.5*partial, .5
                    got, left = got+left*target, 0.
                elif left == 1. and partial > entry and h[j] >= partial:
                    got, left = .5*partial, .5
                if not left:
                    break
            got += left*c[j]
            net = got/entry-1-costs
            market = benchmark.asof(f.index[j])/benchmark.asof(f.index[i])-1
            rows.append(dict(symbol=symbol, signal=f.index[i], exit=f.index[j], bars=j-i, net_return=net,
                             r=net*entry/(entry-stop), market_return=market, excess=net-market))
    return pd.DataFrame(rows, columns=['symbol', 'signal', 'exit', 'bars', 'net_return', 'r', 'market_return', 'excess'])


def monthly_t(values, dates):
    """t statistic on calendar-month means, since signals in one month share the same market."""
    m = values.groupby(dates.dt.to_period('M')).mean()
    return float(m.mean()/m.std(ddof=1)*len(m)**.5) if len(m) > 2 else None


def _share(*values):
    global SHARED
    SHARED = values


def run_strategy(name):
    prepared, sessions, benchmark, args = SHARED
    frames = {}
    for symbol, f in prepared.items():
        d = decisions(None, name, args.target, prepared=f)
        frames[symbol] = d[(d.index >= sessions[0]) & (d.index <= sessions[-1])]
    tables = {symbol: _Table(d) for symbol, d in frames.items()}
    summary, trades, equity, audit = simulate(tables, sessions, RupeezyCosts(set(), {}, 'trader'),
        risk=RISK[name], max_loss=1., max_hold=args.max_hold, strategy_name=name)
    alone = per_signal(frames, benchmark, args.max_hold)
    row = dict(strategy=name, **{k: v for k, v in summary.items() if k != 'live_ready'},
               positions=int(audit.event.eq('entry_selected').sum()), signals=len(alone))
    if len(alone):
        row.update(signal_win_rate=float((alone.net_return > 0).mean()), signal_mean_return=float(alone.net_return.mean()),
                   signal_mean_r=float(alone.r.mean()), signal_mean_excess=float(alone.excess.mean()),
                   signal_excess_monthly_t=monthly_t(alone.excess, alone.signal))
    if args.priority_seeds:
        spread = priority_runs(tables, sessions, name, args.max_hold, args.priority_seeds)
        row.update(random_priority_median=float(np.median(spread)), random_priority_min=min(spread),
                   random_priority_max=max(spread), random_priority_profitable=float(np.mean(np.array(spread) > 0)))
    for label, table in (('trades', trades), ('equity', equity), ('signals', alone), ('decisions', audit)):
        table.to_csv(args.out/f'{name}-{label}.csv', index=False)
    print(name, f"return {summary['total_return']:.1%}, positions {row['positions']}, signals {len(alone)}", flush=True)
    return row


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--out', type=Path, required=True)
    parser.add_argument('--daily', type=Path)
    parser.add_argument('--universe', type=Path, default=Path('config/nifty500.csv'))
    parser.add_argument('--start', default='2023-05-02')
    parser.add_argument('--end', default='2026-08-31', help='inclusive')
    parser.add_argument('--target', choices=['article', 'two_r'], default='article')
    parser.add_argument('--strategies', nargs='*', default=list(STRATEGIES))
    parser.add_argument('--max-hold', type=int, default=60)
    parser.add_argument('--priority-seeds', type=int, default=0)
    parser.add_argument('--symbols', nargs='*')
    args = parser.parse_args()
    args.out.mkdir(parents=True, exist_ok=False)
    prepared, quality = {}, []
    for symbol in args.symbols or pd.read_csv(args.universe).symbol.tolist():
        path = args.daily/f'{symbol}.parquet' if args.daily else None
        raw = (pd.read_parquet(path) if path.exists() else pd.DataFrame(columns=COLUMNS)) if args.daily else canonical_daily(symbol)
        frame, bad, jumps = clean(raw) if len(raw) else (raw, 0, 0)
        frame = frame[frame.index <= args.end] if len(frame) else frame
        used = len(frame) >= 250
        quality.append(dict(symbol=symbol, used=used, bars=len(frame), dropped_bars=bad, price_jumps=jumps,
                            first=frame.index[0] if len(frame) else None, last=frame.index[-1] if len(frame) else None))
        if used:
            prepared[symbol] = features(frame)
    pd.DataFrame(quality).to_csv(args.out/'data-quality.csv', index=False)
    closes = pd.DataFrame({s: f.close for s, f in prepared.items()}).sort_index()
    window = closes.index[(closes.index >= args.start) & (closes.index <= args.end)]
    sessions = window[closes.loc[window].notna().sum(axis=1) >= .5*closes.loc[window].notna().sum(axis=1).max()]
    # Equal-weight average of the same stocks: shares any survivorship bias with the strategies.
    benchmark = (1+closes.loc[:args.end].ffill(limit=5).pct_change(fill_method=None).mean(axis=1).fillna(0)).cumprod()
    in_window = benchmark.loc[sessions]
    years = (sessions[-1]-sessions[0]).days/365.25
    growth = in_window.iloc[-1]/in_window.iloc[0]
    rows = [dict(strategy='equal_weight_hold', total_return=growth-1, cagr=growth**(1/years)-1,
                 max_drawdown_daily=float((in_window/in_window.cummax()-1).min()))]
    with multiprocessing.get_context('fork').Pool(min(4, len(args.strategies)), _share, (prepared, sessions, benchmark, args)) as pool:
        rows += pool.map(run_strategy, args.strategies, chunksize=1)
    pd.DataFrame(rows).to_csv(args.out/'comparison.csv', index=False)
    (args.out/'metadata.json').write_text(json.dumps(dict(source=str(args.daily or 'canonical'), start=str(sessions[0].date()),
        end=str(sessions[-1].date()), sessions=len(sessions), symbols_used=len(prepared), target=args.target,
        max_hold=args.max_hold, risk=RISK), indent=2))


if __name__ == '__main__':
    main()
