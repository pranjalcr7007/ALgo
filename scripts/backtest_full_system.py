"""Run the full production system (swing stocks and ETFs sharing one account) on the rebuilt minute archive.

`prepare` caches swing entries per stock. `run` replays the account with the project's own simulate_sr and SharedETF.
Differences from scripts/backtest_qa_stretch.py, whose canonical inputs were lost: ETF prices come from NSE's daily
files, Rupeezy margins from the October 2026 list in research/, the quarterly-results veto is off (as in paper
trading), and a stock may miss up to 3 sessions and 2% of its minutes.
"""
import argparse
from dataclasses import replace
import json
from multiprocessing import get_context
from pathlib import Path
import sys

import numpy as np
import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from nifty_strategy.config import load_config
from nifty_strategy.entry_stretch import entry_features, gated_rows, hourly_stretch
from nifty_strategy.rupeezy_costs import RupeezyCosts
from nifty_strategy.shared_etf import SharedETF
from nifty_strategy.sr_backtest import SR_COLUMNS, ExitPolicy, simulate_sr
from nifty_strategy.strategy import signals, validate_minutes
from nifty_strategy.support_resistance import SRSettings, add_hourly_features, build_level_book
from scripts.backtest_etf_only import hold, load as load_etfs, scores_for
from scripts.backtest_qa_stretch import production_execution_frame, production_parameters
from scripts.compact_sr_streams import add_timeline, clock_rows, retained_rows
from scripts.compare_swing_minute import load as load_minutes
from scripts.qa_stretch_inputs import invalid_count, price_flags
from scripts.research_sr_exits import load_level_book, parquet_rows

IST = 'Asia/Kolkata'
CONFIG = Path('config/rupeezy-production.json')
LEVERAGE = Path('research/mtf_leverage_2026-10-05/symbol_leverage.json')
MINUTE = pd.Timedelta(minutes=1)
ETF_DATA_END = '2026-12-24'  # some ETFs were renamed or listed after the run ends; signals still see only past prices


def signal_config(production, capital):
    # The lost quarterly file would mark every stock as missing, which the policy treats as no veto.
    return replace(load_config(production['signal_config']), fundamental_screen='none', initial_cash=capital,
        risk_per_trade=production['swing_risk_fraction_virtual'], max_position_fraction=production['swing_position_fraction_virtual'])


def prepare_symbol(job):
    root, symbol, out, start, end, sessions, cfg = job
    record = dict(symbol=symbol, status='excluded', signals=0)
    frame = load_minutes(root, symbol, end)
    if frame.empty:
        return record
    frame = frame.loc[frame.index.normalize().tz_localize(None).isin(sessions)]
    counts = frame.loc[start:].groupby(frame.loc[start:].index.normalize().tz_localize(None)).size()
    if counts.empty:
        return record
    expected = sessions[(sessions >= counts.index[0]) & (sessions <= pd.Timestamp(end))]
    record.update(first=str(counts.index[0].date()), missing_sessions=len(expected.difference(counts.index)),
        minute_coverage=float(counts.sum()/(375*len(expected))), invalid=invalid_count(frame), price_jumps=len(price_flags(frame)))
    if record['invalid'] or record['price_jumps'] or record['missing_sessions'] > 3 or record['minute_coverage'] < .98:
        return record
    frame = validate_minutes(frame)
    execution = add_hourly_features(production_execution_frame(frame, signals(frame, cfg), sessions), frame)
    execution = execution.loc[execution.timestamp.ge(start)].reset_index(drop=True)
    record.update(status='accepted', signals=int(execution.buy.sum()))
    if record['signals']:
        pd.DataFrame(build_level_book(frame, SRSettings()).records()).to_csv(out/f'levels-{symbol}.csv', index=False)
        entry_features(execution.loc[execution.buy.astype(bool), ['timestamp']], hourly_stretch(frame)).to_csv(out/f'stretch-{symbol}.csv', index=False)
        execution.loc[execution.index[-1], 'last'] = True
        execution[SR_COLUMNS].to_parquet(out/f'{symbol}.parquet', index=False, row_group_size=2048)
    return record


def prepare(args):
    cache = args.out/'prepared'
    cache.mkdir(parents=True, exist_ok=True)
    _, sessions, _ = load_etfs(args.etf_prices, ETF_DATA_END)
    production = production_parameters(CONFIG)
    cfg = signal_config(production, production['initial_real_capital'])
    symbols = args.symbols or sorted(p.name for p in (args.data/'stocks/minute').iterdir())
    records = []
    with get_context('fork').Pool(4) as pool:
        jobs = [(args.data, s, cache, pd.Timestamp(args.start, tz=IST), args.end, sessions, cfg) for s in symbols]
        for i, record in enumerate(pool.imap_unordered(prepare_symbol, jobs), 1):
            records.append(record)
            if i % 25 == 0:
                print(i, len(symbols), flush=True)
    pd.DataFrame(records).sort_values('symbol').to_csv(args.out/'stock-quality.csv', index=False)


def swing_streams(cache, symbols, start, end, cfg, stretch_limit, names):
    streams, books = {}, {}
    for symbol in symbols:
        path, features = cache/f'{symbol}.parquet', pd.read_csv(cache/f'stretch-{symbol}.csv')
        times = pd.to_datetime(features.timestamp, utc=True).dt.tz_convert(IST)
        keep = retained_rows(pd.read_parquet(path, columns=['timestamp', 'buy']), cfg.max_holding_sessions)
        streams[names[symbol]] = gated_rows(parquet_rows(path, start, end, 8, keep), dict(zip(times, features.stretch)), stretch_limit)
        books[names[symbol]] = load_level_book(cache/f'levels-{symbol}.csv')
    return streams, books


def run_one(job):
    label, args, capital, swing_on, etf_on, margin_on, seed, forced = job
    production = production_parameters(CONFIG)
    start, end = pd.Timestamp(args.start, tz=IST), pd.Timestamp(args.end, tz=IST)+pd.Timedelta(days=1)
    frames, sessions, _ = load_etfs(args.etf_prices, ETF_DATA_END)
    quality = pd.read_csv(args.out/'stock-quality.csv')
    symbols = list(quality.loc[quality.status.eq('accepted') & quality.signals.gt(0), 'symbol'])
    # Same-minute signals are taken in name order. A seed replaces that order with a random one.
    order = np.random.default_rng(seed).permutation(len(symbols)) if seed is not None else None
    names = {s: s if order is None else f'{order[i]:04d}:{s}' for i, s in enumerate(symbols)}
    cfg = signal_config(production, capital)
    streams, books = swing_streams(args.out/'prepared', symbols if swing_on else [], start, end, cfg,
                                   production['swing_entry_stretch_atr'], names)
    timeline = np.zeros(int((end-start)/MINUTE), dtype=bool)
    days = sessions[(sessions >= start.tz_localize(None)) & (sessions < end.tz_localize(None))]
    for day in days:
        opening = day.tz_localize(IST)+pd.Timedelta(hours=9, minutes=15)
        add_timeline(timeline, pd.date_range(opening, periods=375, freq='min'), start)
    streams['__ETF_CLOCK__'] = clock_rows(timeline, start)
    listed = {r['symbol']: r['lev'] for r in json.loads(LEVERAGE.read_text())['Rupeezy']}
    if margin_on:
        margins = {names.get(s, s): 1/listed.get(s, 1.) for s in [*symbols, *frames]}
        approved = {s for s, m in margins.items() if m < 1}
        leverage = max(1/m for m in margins.values())
    else:
        margins, approved, leverage = {names.get(s, s): 1. for s in [*symbols, *frames]}, set(), 1.
    broker = RupeezyCosts(approved, margins if margin_on else {}, 'trader')
    scores = scores_for(frames, sessions, start.tz_localize(None))
    etf = SharedETF(frames, scores, sessions, leverage=leverage, broker=broker, review_frequency='weekly',
        margin_fractions={s: margins[s] for s in frames} if margin_on else None,
        allocation_leverage=production['etf_allocation_reference'] if margin_on else None,
        cash_only_nav_threshold=production['etf_cash_only_nav_threshold'] if margin_on else 1.,
        mtf_eligible_only=margin_on) if etf_on else None
    summary, swing, curve, fills, audit = simulate_sr(streams, books, cfg, SRSettings(), ExitPolicy('support_only', support_exit=True),
        mtf=dict(virtual_capital=production['virtual_capital'], leverage=leverage, annual_rate=broker.annual_rate*1.18,
                 risk_fraction=production['swing_aggregate_stop_risk_fraction_nav'], sizing_model='production_planned_stop',
                 mtf_eligible_only=margin_on, forced_sale_level=forced),
        shared=etf, broker=broker, swing_margins=margins if margin_on else None)
    swing, fills = swing.assign(strategy='swing'), fills.assign(strategy='swing')
    trades = pd.concat([swing, pd.DataFrame(etf.trades if etf_on else [])], ignore_index=True)
    fills = pd.concat([fills, pd.DataFrame(etf.fills if etf_on else [])], ignore_index=True)
    for table in (trades, fills):
        if 'symbol' in table:
            table['symbol'] = table.symbol.str.split(':').str[-1]
    open_pnl = sum(etf.value(s)-p['cost'] for s, p in etf.positions.items()) if etf_on else 0.
    swing_pnl = float(swing.pnl.sum()) if len(swing) else 0.
    etf_pnl = float(sum(t['pnl'] for t in etf.trades)+open_pnl) if etf_on else 0.
    if abs(swing_pnl+etf_pnl-summary['interest_paid']-(summary['final_equity']-capital)) > .01:
        raise ValueError('Ledger mismatch')
    return label, summary, trades, fills, curve, dict(swing_pnl=swing_pnl, etf_pnl=etf_pnl, swing_trades=len(swing),
        etf_trades=len(etf.trades) if etf_on else 0, swing_win_rate=float((swing.pnl > 0).mean()) if len(swing) else None,
        fees=float(fills.fees.sum()) if len(fills) else 0.,
        cash_only_since=str(etf.cash_only_since) if etf_on and etf.cash_only_since is not None else None)


def run(args):
    capital = production_parameters(CONFIG)['initial_real_capital']
    # Last field: 1 sells when initial margin runs short; 0 never does, which is how paper trading behaves now.
    jobs = [('full', capital, 1, 1, 1, None, 1.), ('etf_only', capital, 0, 1, 1, None, 1.), ('swing_only', capital, 1, 0, 1, None, 1.),
            ('full_no_margin', capital, 1, 1, 0, None, 1.), ('etf_only_no_margin', capital, 0, 1, 0, None, 1.),
            ('full_5lakh', 500000., 1, 1, 1, None, 1.), ('etf_only_5lakh', 500000., 0, 1, 1, None, 1.),
            ('full_paper', capital, 1, 1, 1, None, 0.), ('etf_only_paper', capital, 0, 1, 1, None, 0.)]
    jobs += [(f'{name}_order{seed}', capital, 1, 1, 1, seed, level) for seed in range(args.seeds)
             for name, level in (('full', 1.), ('full_paper', 0.))]
    if args.only:
        jobs = [j for j in jobs if j[0] in args.only]
    rows = []
    with get_context('fork').Pool(4) as pool:
        work = [(label, args, cash, bool(s), bool(e), bool(m), seed, level) for label, cash, s, e, m, seed, level in jobs]
        for label, summary, trades, fills, curve, extra in pool.imap_unordered(run_one, work, chunksize=1):
            capital = next(j[1] for j in jobs if j[0] == label)
            nav = pd.concat([pd.Series([capital]), curve.equity], ignore_index=True)
            rows.append(dict(run=label, capital=capital, final_equity=summary['final_equity'], total_return=summary['total_return'],
                max_drawdown_daily=float((nav/nav.cummax()-1).min()), worst_day=float(nav.pct_change().min()),
                margin_liquidations=summary['margin_liquidations'], interest=summary['interest_paid'], **extra))
            print({k: rows[-1][k] for k in ('run', 'total_return', 'max_drawdown_daily', 'swing_pnl', 'etf_pnl')}, flush=True)
            for name, table in (('trades', trades), ('fills', fills), ('equity', curve)):
                table.to_csv(args.out/f'{label}-{name}.csv', index=False)
    if args.index:
        line = pd.read_parquet(args.index).close.loc[args.start:args.end]
        rows.append(dict(run='nifty500_index', **{k: v for k, v in hold(line).items() if k != 'cagr'}))
    table = pd.DataFrame(rows)
    if (args.out/'comparison.csv').exists():
        old = pd.read_csv(args.out/'comparison.csv')
        table = pd.concat([old.loc[~old.run.isin(table.run)], table])
    table.sort_values('run').to_csv(args.out/'comparison.csv', index=False)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('step', choices=['prepare', 'run'])
    parser.add_argument('--data', type=Path, default=Path('data/canonical-indianmarkets'))
    parser.add_argument('--etf-prices', type=Path, default=Path('data/nse_bhavcopy/all.parquet'))
    parser.add_argument('--index', type=Path, help='daily parquet of the Nifty 500 with a close column')
    parser.add_argument('--out', type=Path, required=True)
    parser.add_argument('--start', default='2023-05-02')
    parser.add_argument('--end', default='2025-12-31')
    parser.add_argument('--symbols', nargs='*')
    parser.add_argument('--seeds', type=int, default=0)
    parser.add_argument('--only', nargs='*')
    args = parser.parse_args()
    prepare(args) if args.step == 'prepare' else run(args)


if __name__ == '__main__':
    main()
