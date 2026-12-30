"""Compare the Velotrade setups with the current swing-stock strategy on the same minute bars and cash rules.

`prepare` resolves every signal of every strategy to an exit on 1-minute bars. `report` runs the portfolios.
The current strategy runs without margin, ETFs or the quarterly-results veto (that file was lost).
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
from nifty_strategy.article_swing import RISK, STRATEGIES, decisions, features
from nifty_strategy.config import load_config
from nifty_strategy.entry_stretch import entry_features, hourly_stretch
from nifty_strategy.minute_portfolio import MINUTE, SLIP, portfolio, walk_exit
from nifty_strategy.strategy import signals, validate_minutes
from nifty_strategy.support_resistance import SRSettings, add_hourly_features, build_level_book
from scripts.backtest_qa_stretch import production_execution_frame
from scripts.qa_stretch_inputs import invalid_count, price_flags

IST = 'Asia/Kolkata'
WARMUP = '2021-10'
MUHURAT = ['2021-11-04', '2022-10-24', '2023-11-12', '2024-11-01', '2025-10-21']
CALENDAR_STOCKS = ['RELIANCE', 'HDFCBANK', 'INFY', 'TCS', 'ICICIBANK', 'SBIN', 'ITC', 'LT', 'AXISBANK', 'KOTAKBANK']
CHARGES = .0053     # Rupeezy delivery charges per round trip on about INR 50,000, excluding slippage


def load(root, symbol, end, warmup=WARMUP):
    paths = [p for p in sorted((root/'stocks/minute'/symbol).glob('*.parquet')) if warmup <= p.stem <= end[:7]]
    if not paths:
        return pd.DataFrame()
    frame = pd.concat([pd.read_parquet(p, columns=['open', 'high', 'low', 'close', 'volume']) for p in paths]).sort_index()
    return frame.loc[:end]


def calendar(root, end):
    days = pd.concat([pd.Series(1, index=load(root, s, end).index.normalize().unique()) for s in CALENDAR_STOCKS])
    votes = days.groupby(level=0).sum()
    days = votes.index[votes >= 5].tz_localize(None)
    return days[(days.day_of_week < 5) & ~days.strftime('%Y-%m-%d').isin(MUHURAT)]


def bars_of(frame):
    bars = {name: frame[name].to_numpy(float) for name in ('open', 'high', 'low', 'close')}
    bars['session'] = pd.factorize(frame.index.normalize())[0]
    return bars


def candidate(frame, bars, k, strategy, signal_time, volume_limit, **rule):
    j, price, reason, at_open, half = walk_exit(bars, k, **rule)
    partial = rule.get('partial', np.nan)
    return dict(strategy=strategy, signal_time=signal_time, entry_time=frame.index[k], entry_open=bars['open'][k],
        stop=rule['stop'], target=rule['target'], volume_limit=volume_limit, exit_price=price, exit_reason=reason,
        exit_time=frame.index[j]+(pd.Timedelta(0) if at_open else MINUTE), sessions=int(bars['session'][j]-bars['session'][k]),
        partial_time=frame.index[half]+MINUTE if half is not None else pd.NaT, partial_price=partial)


def current_swing(frame, sessions, start, cfg):
    settings = SRSettings()
    execution = add_hourly_features(production_execution_frame(frame, signals(frame, cfg), sessions), frame)
    entries = execution.loc[execution.buy.astype(bool) & (execution.timestamp >= start)]
    if entries.empty:
        return []
    stretch = entry_features(entries[['timestamp']], hourly_stretch(frame)).stretch.to_numpy()
    book, bars = build_level_book(frame, settings), bars_of(frame)
    bars['hour_close'] = execution.hour_close.to_numpy(float)
    rows = []
    for k, value in zip(entries.index, stretch):
        if not np.isfinite(value) or value > 2:
            continue
        price = bars['open'][k]*(1+SLIP)
        zone = book.nearest(frame.index[k], price, 'support')
        rows.append(candidate(frame, bars, k, 'current_swing', frame.index[k], execution.prior_volume.iloc[k]*cfg.max_volume_participation,
            stop=price*(1-cfg.stop_loss_pct), target=price*(1+cfg.target_pct), max_hold=cfg.max_holding_sessions,
            support=zone.lower-settings.break_buffer*zone.atr if zone else None))
    return rows


def article(frame, daily, start):
    bars, prepared, rows = bars_of(frame), features(daily), []
    first = np.r_[0, np.flatnonzero(np.diff(bars['session']))+1]
    for name in STRATEGIES:
        for mode in ('article', 'two_r'):
            d = decisions(None, name, mode, prepared=prepared)
            for i in np.flatnonzero(d.buy):
                if i+1 >= len(first) or d.index[i] < start.tz_localize(None):
                    continue
                k, s = first[i+1], d.iloc[i]
                price = bars['open'][k]*(1+SLIP)
                if not 0 < s.stop_reference < price < s.target_reference:
                    continue
                partial = s.partial_reference if s.partial_reference > price else np.nan
                rows.append(candidate(frame, bars, k, f'{name}:{mode}', d.index[i], s.volume_reference*.01, stop=s.stop_reference,
                    target=s.target_reference, max_hold=60, partial=partial, hold_exit='open'))
    return rows


def prepare_symbol(job):
    root, symbol, start, end, sessions, cfg = job
    frame = load(root, symbol, end)
    record = dict(symbol=symbol, status='excluded')
    if frame.empty:
        return record, None, None
    frame = frame.loc[frame.index.normalize().tz_localize(None).isin(sessions)]
    tested = frame.loc[start:]
    if tested.empty:
        return record, None, None
    counts = tested.groupby(tested.index.normalize().tz_localize(None)).size()
    expected = sessions[sessions >= counts.index[0]]
    record.update(first=str(counts.index[0].date()), missing_sessions=len(expected.difference(counts.index)),
        minute_coverage=float(counts.sum()/(375*len(expected))), invalid=invalid_count(frame), price_jumps=len(price_flags(frame)))
    if record['invalid'] or record['price_jumps'] or record['missing_sessions'] > 3 or record['minute_coverage'] < .98:
        return record, None, None
    record['status'] = 'accepted'
    frame = validate_minutes(frame)
    days = frame.groupby(frame.index.normalize().tz_localize(None))
    daily = days.agg(dict(open='first', high='max', low='min', close='last', volume='sum'))
    rows = current_swing(frame, sessions, start, cfg)+article(frame, daily, start)
    return record, pd.DataFrame(rows).assign(symbol=symbol) if rows else None, daily.close.rename(symbol)


def prepare(args):
    args.out.mkdir(parents=True, exist_ok=True)
    start = pd.Timestamp(args.start, tz=IST)
    sessions = calendar(args.data, args.end)
    cfg = replace(load_config('config/support-only-quality-reversion.json'), fundamental_screen='none')
    symbols = args.symbols or sorted(p.name for p in (args.data/'stocks/minute').iterdir())
    records, rows, closes = [], [], []
    with get_context('fork').Pool(4) as pool:
        jobs = [(args.data, s, start, args.end, sessions, cfg) for s in symbols]
        for i, (record, found, close) in enumerate(pool.imap_unordered(prepare_symbol, jobs), 1):
            records.append(record)
            if found is not None:
                rows.append(found)
            if close is not None:
                closes.append(close)
            if i % 25 == 0:
                print(i, len(symbols), flush=True)
    pd.DataFrame(records).sort_values('symbol').to_csv(args.out/'quality.csv', index=False)
    pd.concat(rows).sort_values(['strategy', 'entry_time', 'symbol']).to_parquet(args.out/'candidates.parquet', index=False)
    table = pd.concat(closes, axis=1).reindex(sessions).ffill()
    table.loc[args.start:].to_parquet(args.out/'closes.parquet')


def run_one(job):
    label, candidates, closes, risk, cap, seeds = job
    summary, trades, curve = portfolio(candidates, closes, risk, cap)
    gross = candidates.exit_price.where(candidates.partial_time.isna(), (candidates.exit_price+candidates.partial_price)/2)
    net = gross*(1-SLIP)/(candidates.entry_open*(1+SLIP))-1-CHARGES
    monthly = net.groupby(candidates.entry_time.dt.strftime('%Y-%m')).mean()
    summary.update(signals=len(net), signal_mean_net=float(net.mean()), signal_win_rate=float((net > 0).mean()),
                   signal_monthly_t=float(monthly.mean()/monthly.std(ddof=1)*len(monthly)**.5))
    spread = [portfolio(candidates, closes, risk, cap, seed=s)[0]['total_return'] for s in range(seeds)]
    if spread:
        summary.update(random_median=float(np.median(spread)), random_min=min(spread), random_max=max(spread))
    return label, summary, trades, curve


def report(args):
    candidates, closes = pd.read_parquet(args.out/'candidates.parquet'), pd.read_parquet(args.out/'closes.parquet')
    jobs = []
    for name, group in candidates.groupby('strategy'):
        if name == 'current_swing':
            jobs += [('current_swing:same_sizing', group, closes, .01, .1, args.seeds),
                     ('current_swing:own_sizing', group, closes, .024, .4, args.seeds)]
        else:
            jobs.append((name, group, closes, RISK[name.split(':')[0]], .1, args.seeds))
    rows = []
    with get_context('fork').Pool(4) as pool:
        for label, summary, trades, curve in pool.imap_unordered(run_one, jobs):
            rows.append(dict(strategy=label, **summary))
            stem = label.replace(':', '-')
            trades.to_csv(args.out/f'{stem}-trades.csv', index=False)
            curve.to_csv(args.out/f'{stem}-equity.csv')
    average = (1+closes.pct_change(fill_method=None).mean(axis=1).fillna(0)).cumprod()
    lines = {'equal_weight_hold': average}
    if args.index:
        lines['nifty500_price_index'] = pd.read_parquet(args.index).close.reindex(closes.index).ffill().bfill()
    years = (closes.index[-1]-closes.index[0]).days/365.25
    for label, line in lines.items():
        growth = line.iloc[-1]/line.iloc[0]
        rows.append(dict(strategy=label, total_return=growth-1, cagr=growth**(1/years)-1,
                         max_drawdown_daily=float((line/line.cummax()-1).min())))
    pd.DataFrame(rows).sort_values('strategy').to_csv(args.out/'comparison.csv', index=False)
    (args.out/'metadata.json').write_text(json.dumps(dict(first=str(closes.index[0].date()), last=str(closes.index[-1].date()),
        sessions=len(closes), stocks=closes.shape[1], seeds=args.seeds), indent=2)+'\n')


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('step', choices=['prepare', 'report'])
    parser.add_argument('--data', type=Path, default=Path('data/canonical-indianmarkets'))
    parser.add_argument('--out', type=Path, required=True)
    parser.add_argument('--start', default='2023-05-02')
    parser.add_argument('--end', default='2025-12-31')
    parser.add_argument('--symbols', nargs='*')
    parser.add_argument('--index', type=Path, help='daily parquet with a close column')
    parser.add_argument('--seeds', type=int, default=15)
    args = parser.parse_args()
    prepare(args) if args.step == 'prepare' else report(args)


if __name__ == '__main__':
    main()
