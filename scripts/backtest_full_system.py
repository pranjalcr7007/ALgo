"""Run the full production system (swing stocks and ETFs sharing one account) on the rebuilt minute archive.

`prepare` caches swing entries per stock. `run` replays the account with the project's own simulate_sr and SharedETF.
Differences from scripts/backtest_qa_stretch.py, whose canonical inputs were lost: ETF prices come from NSE's daily
files, Rupeezy margins from the October 2026 list in research/, the quarterly-results veto is off unless
`--quarters` is given, and a stock may miss up to 3 sessions (or 0.5% of them) and 2% of its minutes. A stock whose
data ends early is tested until then. `prepare` keeps only the minutes a run can use, so its folder is small enough to move.
`prepare --october-rules` follows the 5-6 October 2026 research runs instead: buy size is limited by the previous
minute's volume, and signals do not expire. Add `--quarters` to restore those runs' quarterly-results veto.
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
from nifty_strategy import support_resistance
from nifty_strategy.backtest import execution_frame
from nifty_strategy.config import load_config
from nifty_strategy.entry_stretch import entry_features, gated_rows, hourly_stretch
from nifty_strategy.fundamental_screen import apply_screen, load_quarters
from nifty_strategy.rupeezy_costs import RupeezyCosts
from nifty_strategy.etf_rotation import momentum_exit_flags, rank_at
from nifty_strategy.shared_etf import SharedETF, review_dates
from nifty_strategy.sr_backtest import SR_COLUMNS, ExitPolicy, simulate_sr
from nifty_strategy.tweaked_etf import TweakedETF, review_features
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
WRONG_DAYS = {'BERGEPAINT': ['2023-09-21']}  # Wrong price scale in the 2026-12-28 build of canonical-2021-2026-v2.
SHORT_DAY_MINUTES = 300
ETF_DATA_END = '2026-12-28'  # some ETFs were renamed or listed after the run ends; signals still see only past prices


def signal_config(production, capital):
    # The lost quarterly file would mark every stock as missing, which the policy treats as no veto.
    return replace(load_config(production['signal_config']), fundamental_screen='none', initial_cash=capital,
        risk_per_trade=production['swing_risk_fraction_virtual'], max_position_fraction=production['swing_position_fraction_virtual'])


def counted_days(frame):
    groups = frame.groupby(frame.index.normalize()+pd.Timedelta(hours=15, minutes=30))
    days = groups.agg(dict(open='first', high='max', low='min', close='last', volume='sum'))
    return days[groups.size() >= SHORT_DAY_MINUTES]


def short_day_levels(minutes, settings):
    """Support levels that also count days without the 15:15-15:29 bars, common since the August 2026 closing auction."""
    original = support_resistance.resample_closed

    def tolerant(frame, interval, *args, **kwargs):
        if interval != 375:
            return original(frame, interval, *args, **kwargs)
        return counted_days(frame)

    support_resistance.resample_closed = tolerant
    try:
        return build_level_book(minutes, settings)
    finally:
        support_resistance.resample_closed = original


def prepare_symbol(job):
    root, symbol, out, start, end, sessions, cfg, october, quarters, count_short_days = job
    record = dict(symbol=symbol, status='excluded', signals=0)
    warmup = (start-pd.Timedelta(days=550)).strftime('%Y-%m')
    frame = load_minutes(root, symbol, end, warmup)
    if frame.empty:
        return record
    dates = frame.index.normalize().tz_localize(None)
    frame = frame.loc[dates.isin(sessions) & ~dates.isin(pd.to_datetime(WRONG_DAYS.get(symbol, [])))]
    counts = frame.loc[start:].groupby(frame.loc[start:].index.normalize().tz_localize(None)).size()
    if counts.empty:
        return record
    expected = sessions[(sessions >= counts.index[0]) & (sessions <= counts.index[-1])]
    record.update(first=str(counts.index[0].date()), last=str(counts.index[-1].date()), missing_sessions=len(expected.difference(counts.index)),
        minute_coverage=float(counts.sum()/(375*len(expected))), invalid=invalid_count(frame), price_jumps=len(price_flags(frame)))
    if record['invalid'] or record['price_jumps'] or record['missing_sessions'] > max(3, .005*len(expected)) or record['minute_coverage'] < .98:
        return record
    frame = validate_minutes(frame)
    decisions = signals(frame, cfg)
    if quarters is not None:
        decisions = apply_screen(decisions, frame, quarters.loc[quarters.symbol.eq(symbol)], 'quality_reversion', max_age_days=cfg.fundamental_max_age_days,
                                 resampler=(lambda _: counted_days(frame)) if count_short_days else None)
    execution = add_hourly_features(execution_frame(frame, decisions) if october else production_execution_frame(frame, decisions, sessions), frame)
    execution = execution.loc[execution.timestamp.ge(start)].reset_index(drop=True)
    record.update(status='accepted', signals=int(execution.buy.sum()))
    if record['signals']:
        for name, build in (('levels', build_level_book), ('shortday', short_day_levels)):
            pd.DataFrame(build(frame, SRSettings()).records()).to_csv(out/f'{name}-{symbol}.csv', index=False)
        entry_features(execution.loc[execution.buy.astype(bool), ['timestamp']], hourly_stretch(frame)).to_csv(out/f'stretch-{symbol}.csv', index=False)
        execution.loc[execution.index[-1], 'last'] = True
        keep = retained_rows(execution[['timestamp', 'buy']], cfg.max_holding_sessions)
        execution.iloc[keep][SR_COLUMNS].to_parquet(out/f'{symbol}.parquet', index=False, row_group_size=2048)
    return record


def prepare(args):
    cache = args.out/'prepared'
    cache.mkdir(parents=True, exist_ok=True)
    if args.sessions:
        sessions = pd.DatetimeIndex(pd.read_csv(args.sessions).date)
    else:
        _, sessions, _ = load_etfs(args.etf_prices, ETF_DATA_END)
    production = production_parameters(CONFIG)
    cfg = signal_config(production, production['initial_real_capital'])
    symbols = args.symbols or sorted(p.name for p in (args.data/'stocks/minute').iterdir())
    quarters = load_quarters(args.quarters) if args.quarters else None
    records = []
    with get_context('fork').Pool(args.workers) as pool:
        jobs = [(args.data, s, cache, pd.Timestamp(args.start, tz=IST), args.end, sessions, cfg, args.october_rules, quarters, args.veto_counts_short_days) for s in symbols]
        for i, record in enumerate(pool.imap_unordered(prepare_symbol, jobs), 1):
            records.append(record)
            if i % 25 == 0:
                print(i, len(symbols), flush=True)
    pd.DataFrame(records).sort_values('symbol').to_csv(args.out/'stock-quality.csv', index=False)


def swing_streams(cache, symbols, start, end, cfg, stretch_limit, names, levels='levels'):
    streams, books = {}, {}
    for symbol in symbols:
        path, features = cache/f'{symbol}.parquet', pd.read_csv(cache/f'stretch-{symbol}.csv')
        times = pd.to_datetime(features.timestamp, utc=True).dt.tz_convert(IST)
        keep = retained_rows(pd.read_parquet(path, columns=['timestamp', 'buy']), cfg.max_holding_sessions)
        streams[names[symbol]] = gated_rows(parquet_rows(path, start, end, 8, keep), dict(zip(times, features.stretch)), stretch_limit)
        books[names[symbol]] = load_level_book(cache/f'{levels}-{symbol}.csv')
    return streams, books


ODD_WICK = .03
OPENING_MINUTES = 45


def opens_from_minutes(frame, minutes, first=OPENING_MINUTES):
    """Replace each daily open with the average traded price of the first minutes, where minute prices exist.

    `minutes` has timestamp, open, high, low, close and volume. Its prices may be on another split scale, so each day is
    scaled by the two sources' closes. Lows and highs come from the minutes' closes, which leaves out single odd prints.
    Days without minute prices keep the row they came with."""
    m = session_minutes(minutes)
    early = m[m.minute.lt(first)]
    value = (early[['high', 'low', 'close']].mean(axis=1)*early.volume).groupby(early.day).sum()
    days = m.groupby('day').agg(low=('close', 'min'), high=('close', 'max'), close=('close', 'last'))
    days['open'] = value/early.groupby('day').volume.sum()
    days = days.dropna()
    days = days[days.index.isin(frame.index)]
    scale = frame.close.reindex(days.index)/days.close
    out = frame.copy()
    for column in ('open', 'low', 'high'):
        out.loc[days.index, column] = days[column]*scale
    return out


FILL_MINUTES = 15


def session_minutes(minutes):
    """Traded minutes with their day and their minute of the session, 0 for 9:15."""
    stamps = pd.DatetimeIndex(minutes.timestamp)
    stamps = (stamps.tz_localize('UTC') if stamps.tz is None else stamps).tz_convert(IST)
    m = minutes.assign(day=stamps.normalize().tz_localize(None), minute=stamps.hour*60+stamps.minute-555)
    return m[m.minute.between(0, 374) & m.volume.gt(0)].sort_values(['day', 'minute'])


def prices_during_day(frame, minutes, at, window=FILL_MINUTES):
    """Per day: `known`, the last price before minute `at` of the session, and `fill`, the average traded price of the next
    `window` minutes, or the first later price if nothing traded in them. Both are on the daily price scale.

    `known` uses the scale of the day before, so nothing after `at` leaks into a ranking. Only a split between the two days,
    seen as a jump in scale, uses the day's own."""
    m = session_minutes(minutes)
    m = m[m.day.isin(frame.index)]
    last = m.groupby('day').close.last()
    scale = frame.close.reindex(last.index)/last
    before = scale.shift().fillna(scale)
    before = before.where((scale/before).between(.8, 1.25), scale)
    after = m[m.minute.ge(at)]
    now = after[after.minute.lt(at+window)]
    value = (now[['high', 'low', 'close']].mean(axis=1)*now.volume).groupby(now.day).sum()
    fill = (value/now.groupby('day').volume.sum()).reindex(last.index).fillna(after.groupby('day').open.first())
    return pd.DataFrame(dict(known=m[m.minute.lt(at)].groupby('day').close.last()*before, fill=fill*scale)).reindex(last.index)


def intraday_reviews(frames, sessions, start, frequency, at, prices, period=40, past=None):
    """Reviews done at minute `at`: scores and SMA exits with the price known then in place of the close. A date on which under
    half of the ETFs have such a price is left out, so it keeps the closing review."""
    out, time = {}, f'{(555+at)//60:02d}:{(555+at)%60:02d}'
    for day in review_dates(sessions, frequency):
        listed = [s for s, f in frames.items() if day in f.index]
        known = {s: prices[s].known.get(day, np.nan) for s in listed}
        known = {s: v for s, v in known.items() if v > 0}
        if day < start or len(known) < len(listed)/2:
            continue
        seen, flagged = {}, set()
        for s, f in frames.items():
            f = f.loc[:day, ['close', 'volume']].copy()
            if day in f.index and len(f) > 1:    # without a price by then, the previous close; the day's volume is not known yet
                f.loc[day, 'close'] = known.get(s, f.close.iloc[-2])
                f.loc[day, 'volume'] = f.volume.iloc[-2]
            seen[s] = f
            days = sessions[sessions <= day][-period-2:]
            if bool(momentum_exit_flags(f.close, days, period).iloc[-1]):
                flagged.add(s)
        fills = {s: float(prices[s].fill[day]) for s in known if prices[s].fill.get(day, np.nan) > 0}
        out[day] = dict(time=time, scores=pd.DataFrame(rank_at(seen, day, sessions, universe=list(frames))[0]), flagged=flagged, fills=fills)
        if past is not None:
            past[day] = seen
    return out


def without_freak_opens(frame, margin):
    """Keep each open within `margin` of the range between the previous close and that day's close.

    Many ETF opens are single odd prints that no real order could fill at, such as NIFTYBEES at 132.00 on 20 April 2021
    between closes of 154.09 and 153.29. Only fill prices use the open, so this does not leak into signals."""
    ends = pd.concat([frame.close.shift().fillna(frame.close), frame.close], axis=1)
    cleaned = frame.assign(open=frame.open.clip(ends.min(axis=1)*(1-margin), ends.max(axis=1)*(1+margin)))
    if 'low' in frame:    # resting stops look at the low and high, which have the same odd prints
        body = cleaned[['open', 'close']]
        cleaned['low'] = frame.low.clip(lower=body.min(axis=1)*(1-ODD_WICK)).clip(upper=body.min(axis=1))
        cleaned['high'] = frame.high.clip(upper=body.max(axis=1)*(1+ODD_WICK)).clip(lower=body.max(axis=1))
    return cleaned


def run_one(job):
    label, args, options = job
    production = production_parameters(CONFIG)
    o = {**DEFAULTS, 'capital': production['initial_real_capital'], 'virtual': production['virtual_capital'],
         'cash_only_threshold': production['etf_cash_only_nav_threshold'], **options}
    capital, swing_on, etf_on, margin_on, seed = (o[k] for k in ('capital', 'swing', 'etf', 'margin', 'seed'))
    start, end = pd.Timestamp(args.start, tz=IST), pd.Timestamp(args.end, tz=IST)+pd.Timedelta(days=1)
    frames, sessions, _ = load_etfs(args.etf_prices, ETF_DATA_END)
    frames = {s: f for s, f in frames.items() if s not in o['without_etfs']}
    if o['etf_open_margin'] is not None:
        frames = {s: without_freak_opens(f, o['etf_open_margin']) for s, f in frames.items()}
    reviews, past, kind, extra = None, {}, SharedETF, {}
    if o['etf_minute_opens']:
        minutes = {s: pd.read_parquet(args.etf_minutes/f'{s}.parquet') for s in frames}
        if o['etf_review_minute'] is not None:
            during = {s: prices_during_day(f, minutes[s], o['etf_review_minute']) for s, f in frames.items()}
            reviews = intraday_reviews(frames, sessions, start.tz_localize(None), o['review'], o['etf_review_minute'], during, o['etf_exit_sma'], past)
        frames = {s: opens_from_minutes(f, minutes[s]) for s, f in frames.items()}
        del minutes
    quality = pd.read_csv(args.out/'stock-quality.csv')
    symbols = list(quality.loc[quality.status.eq('accepted') & quality.signals.gt(0), 'symbol'])
    # Same-minute signals are taken in name order. A seed replaces that order with a random one.
    order = np.random.default_rng(seed).permutation(len(symbols)) if seed is not None else None
    names = {s: s if order is None else f'{order[i]:04d}:{s}' for i, s in enumerate(symbols)}
    cfg = signal_config(production, capital)
    streams, books = swing_streams(args.out/'prepared', symbols if swing_on else [], start, end, cfg,
                                   production['swing_entry_stretch_atr'], names, o['levels'])
    timeline = np.zeros(int((end-start)/MINUTE), dtype=bool)
    days = sessions[(sessions >= start.tz_localize(None)) & (sessions < end.tz_localize(None))]
    for day in days:
        opening = day.tz_localize(IST)+pd.Timedelta(hours=9, minutes=15)
        add_timeline(timeline, pd.date_range(opening, periods=375, freq='min'), start)
    streams['__ETF_CLOCK__'] = clock_rows(timeline, start)
    listed = {r['symbol']: r['lev'] for r in json.loads(LEVERAGE.read_text())['Rupeezy']}
    if o['uniform']:  # 4x on everything, 14% interest and flat 0.12% fees: the October research model before broker costs
        margins, leverage, broker = None, 4., None
    elif margin_on:
        margins = {names.get(s, s): 1/listed.get(s, 1.) for s in [*symbols, *frames]}
        approved = {s for s, m in margins.items() if m < 1}
        leverage = max(1/m for m in margins.values())
    else:
        margins, approved, leverage = {names.get(s, s): 1. for s in [*symbols, *frames]}, set(), 1.
    if not o['uniform']:
        broker = RupeezyCosts(approved, margins if margin_on else {}, 'trader')
    scores = scores_for(frames, sessions, start.tz_localize(None), o['review'])
    if o['etf_tweaks'] is not None:    # needs same-day reviews for every week of the run
        index = pd.read_parquet(args.index).close
        index.index = pd.DatetimeIndex(index.index).tz_localize(None).normalize()
        kind, extra = TweakedETF, dict(tweaks=o['etf_tweaks'], features={day: review_features(p, index, day) for day, p in past.items()})
    etf = kind(frames, scores, sessions, leverage=leverage, broker=broker, review_frequency=o['review'],
        margin_fractions={s: margins[s] for s in frames} if margin_on and margins else None,
        allocation_leverage=(o['etf_leverage'] or production['etf_allocation_reference']) if margin_on else None,
        cash_only_nav_threshold=o['cash_only_threshold'] if margin_on else 1.,
        mtf_eligible_only=margin_on and o['eligible_only'], entry_slippage=o['etf_entry_slippage'], entry_order=o['etf_order'], stop_check=o['etf_stop_check'],
        live_stop=o['etf_live_stop'], live_trail=o['etf_live_trail'],
        entry_sma=o['etf_entry_sma'], intraday=reviews, momentum_exit_period=o['etf_exit_sma'], **extra) if etf_on else None
    summary, swing, curve, fills, audit = simulate_sr(streams, books, cfg, SRSettings(), ExitPolicy('support_only', support_exit=True),
        mtf=dict(virtual_capital=o['virtual'], leverage=leverage, annual_rate=broker.annual_rate*1.18 if broker else .14,
                 risk_fraction=production['swing_aggregate_stop_risk_fraction_nav'], sizing_model=o['sizing'],
                 mtf_eligible_only=margin_on and o['eligible_only'], forced_sale_level=o['forced_sale_level']),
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
    fees = float(fills.fees.sum())
    charges, costs = pd.DataFrame(), {}
    if broker:
        charges = pd.DataFrame(broker.items).assign(symbol=lambda t: t.symbol.str.split(':').str[-1])
        costs = {k: float(charges[k].sum()) for k in charges.select_dtypes('number') if k not in ('quantity', 'price', 'total')}
        # A forced sale's extra broker fee is inside the fill's fee and is also its own row in the charge list.
        if abs(charges.total.sum()-fees) > .01 or abs(sum(costs.values())-fees) > .01:
            raise ValueError('Itemised charges do not match the fees on the trades')
    nav = pd.concat([pd.Series([capital]), curve.equity], ignore_index=True)
    wins, losses = trades.pnl[trades.pnl > 0].sum(), -trades.pnl[trades.pnl < 0].sum()
    summary.update(policy=label, trades=len(trades), win_rate=float((trades.pnl > 0).mean()), profit_factor=float(wins/losses),
        max_drawdown_daily=float((nav/nav.cummax()-1).min()), worst_day=float(nav.pct_change().min()),
        total_transaction_fees=fees, open_position_pnl=float(open_pnl), trading_pnl_before_interest=float(trades.pnl.sum()),
        charge_items=costs, swing_pnl=swing_pnl, etf_pnl=etf_pnl, swing_trades=len(swing),
        etf_trades=len(etf.trades) if etf_on else 0, swing_win_rate=float((swing.pnl > 0).mean()) if len(swing) else None,
        etf_cash_only_since=str(etf.cash_only_since) if etf_on and etf.cash_only_since is not None else None)
    metadata = dict(config=dict(options=o, production=production), first=args.start, last=args.end,
                    stocks=len(symbols) if swing_on else 0, etfs=len(frames) if etf_on else 0)
    # The layout scripts/backtest_dashboard.py reads.
    folder = args.out/label
    folder.mkdir(parents=True, exist_ok=True)
    for name, value in (('summary', summary), ('metadata', metadata)):
        (folder/f'{name}.json').write_text(json.dumps(value, indent=2, default=str)+'\n')
    for name, table in (('trades', trades), ('fills', fills), ('equity', curve), ('charges', charges)):
        table.to_csv(folder/f'{name}.csv', index=False)
    return label, summary


DEFAULTS = dict(levels='levels', swing=True, etf=True, margin=True, seed=None, sizing='production_planned_stop', eligible_only=True,
                uniform=False, review='weekly', etf_order=None, etf_entry_slippage=None, etf_stop_check='monthly',
                etf_live_stop=None, etf_live_trail=None, etf_entry_sma=None, etf_open_margin=None, etf_minute_opens=False, etf_review_minute=None, etf_tweaks=None, etf_leverage=None, etf_exit_sma=40, without_etfs=(),
                forced_sale_level=1.)    # 1 sells when initial margin runs short; 0 never does, as in paper trading today
RUNS = dict(full={}, etf_only=dict(swing=False), swing_only=dict(etf=False), full_no_margin=dict(margin=False),
    etf_only_no_margin=dict(swing=False, margin=False), full_5lakh=dict(capital=500000.),
    etf_only_5lakh=dict(capital=500000., swing=False), full_paper=dict(forced_sale_level=0.),
    etf_only_paper=dict(swing=False, forced_sale_level=0.),
    full_short_days=dict(levels='shortday'), full_paper_short_days=dict(levels='shortday', forced_sale_level=0.),
    # The settings behind the last saved result, +751% in docs/weekly-etf-exit-sma-comparison-2026-10-06.md.
    october_settings=dict(capital=500000., virtual=5000000., cash_only_threshold=None, sizing='research_cost_buffered',
                          eligible_only=False))
# The October research runs, for a folder made by `prepare --october-rules`. Saved results are in docs/, named in the comments.
OCTOBER = {k: {**RUNS['october_settings'], **v} for k, v in dict(
    october_uniform=dict(uniform=True, review='monthly'),        # +873.12%, qa-stretch-2atr-2023-2026.md
    october_monthly=dict(review='monthly'),                      # +624.77%, rupeezy-mtf-research.md
    october_weekly={},                                           # +750.99%, weekly-etf-exit-sma-comparison-2026-10-06.md
    october_weekly_cash20l=dict(cash_only_threshold=2000000.),   # +744.33%, weekly-etf-cash-after20l-2026-10-06.md
).items()}
# Paper trading as changed on 29 December 2026 (PR 5): ETF buys go in rank order and work until 10:00, at up to 0.5% above the first quote.
# It has no price source for MOM100 and MOM50. Use a folder made by `prepare --quarters FILE --veto-counts-short-days`.
NOW = dict(forced_sale_level=0., etf_order='rank', without_etfs=('MOM100', 'MOM50'))
PAPER = dict(paper_now=NOW, paper_now_all_etfs={**NOW, 'without_etfs': ()}, paper_now_dearest_buys={**NOW, 'etf_entry_slippage': .005},
    paper_now_forced_sales={**NOW, 'forced_sale_level': 1.}, paper_now_etf_only={**NOW, 'swing': False},
    paper_now_no_cash_rule={**NOW, 'cash_only_threshold': 1e12},
    **{f'paper_now_order{seed}': {**NOW, 'seed': seed, 'etf_order': seed} for seed in range(12)})
# ETF stop loss research, at both buying costs: rank order plus random orders. The 20% trailing stop and SMA40 exit stay on throughout.
# 'live' rests a stop from the moment of entry, a fixed share below the entry price; 'trail' follows the highest price instead.
STOP_RULES = dict(monthly={}, weekly=dict(etf_stop_check='weekly'), daily=dict(etf_stop_check='daily'),
    **{f'live{x}': dict(etf_live_stop=x/100) for x in (15, 10, 5)}, **{f'trail{x}': dict(etf_live_trail=x/100) for x in (15, 10, 5)})
STOPS = {f'stop_{rule}_{cost}_{order}': {**NOW, **o, 'etf_entry_slippage': slip, 'etf_order': order, 'seed': None if order == 'rank' else order}
    for rule, o in STOP_RULES.items() for cost, slip in (('open', .001), ('dear', .005)) for order in ('rank', 0, 1, 2)}
# ETFs already due to be sold by the SMA40 rule at the weekly review: bought as now, skipped, or replaced by the next-ranked one.
# Stops are checked daily, as in paper trading since the evening of 29 December 2026.
DAILY = {**NOW, 'etf_stop_check': 'daily'}
ENTRY = {f'entry_{rule}_{cost}_{order}': {**DAILY, 'etf_entry_sma': sma, 'etf_entry_slippage': slip, 'etf_order': order, 'seed': None if order == 'rank' else order}
    for rule, sma in (('buy', None), ('skip', 'skip'), ('next', 'next')) for cost, slip in (('open', .001), ('dear', .005)) for order in ('rank', 0, 1, 2)}
# The same with freak ETF opening prices held within 1% of the nearby closes. 'now' is the monthly stop check used until 29 December 2026.
CLEAN = {**{name.replace('stop', 'cleanstop', 1): {**o, 'etf_open_margin': .01} for name, o in STOPS.items()},
    **{name.replace('entry', 'clean', 1): {**o, 'etf_open_margin': .01} for name, o in ENTRY.items()},
    **{name.replace('stop_monthly', 'clean_now', 1): {**o, 'etf_open_margin': .01} for name, o in STOPS.items() if name.startswith('stop_monthly')}}
# The same with real minute prices for ETF fills (`--etf-minutes`); days without them keep the corrected daily opens.
MINUTE_RUNS = {name.replace('clean', 'minute', 1): {**o, 'etf_minute_opens': True} for name, o in CLEAN.items()}
# Weekly review during the review day itself, on the prices known at that time, with sales and buys in the 15 minutes after it.
SAMEDAY = {name.replace('minute', f'at{hour}', 1): {**o, 'etf_review_minute': at} for name, o in MINUTE_RUNS.items()
    if name.startswith(('minute_buy', 'minute_skip')) for hour, at in ((14, 285), (15, 345))}
# Chosen with scripts/tune_etf.py: a slower SMA exit, less borrowing with idle cash used first, and grown winners cut back weekly.
TUNED = {name.replace('at14_skip', f'tuned_{label}', 1): {**o, 'etf_exit_sma': 100, **extra} for name, o in SAMEDAY.items() if name.startswith('at14_skip')
    for label, extra in [(f'{x}x', dict(etf_leverage=x, etf_tweaks=dict(cash_first=True, trim=.25))) for x in (2, 3, 4)]+[('cash', dict(margin=False))]}
COLUMNS = ['final_equity', 'total_return', 'cagr', 'max_drawdown_daily', 'worst_day', 'margin_liquidations', 'interest_paid',
           'total_transaction_fees', 'swing_pnl', 'etf_pnl', 'swing_trades', 'etf_trades', 'swing_win_rate', 'etf_cash_only_since']


def run(args):
    jobs = {**RUNS, **{f'{name}_order{seed}': {**RUNS[name], 'seed': seed} for seed in range(args.seeds) for name in ('full', 'full_paper')}}
    jobs = {k: v for k, v in {**jobs, **OCTOBER, **PAPER, **STOPS, **ENTRY, **CLEAN, **MINUTE_RUNS, **SAMEDAY, **TUNED}.items() if (k in args.only if args.only else k in jobs)}
    rows = []
    with get_context('fork').Pool(args.workers) as pool:
        for label, summary in pool.imap_unordered(run_one, [(k, args, v) for k, v in jobs.items()], chunksize=1):
            rows.append(dict(run=label, capital=summary['initial_cash'], **{k: summary[k] for k in COLUMNS}))
            print({k: rows[-1][k] for k in ('run', 'total_return', 'max_drawdown_daily', 'swing_pnl', 'etf_pnl')}, flush=True)
    if args.index:
        rows.append(dict(run='nifty500_index', **hold(pd.read_parquet(args.index).close.loc[args.start:args.end])))
    table = pd.DataFrame(rows)
    if (args.out/'comparison.csv').exists():
        old = pd.read_csv(args.out/'comparison.csv')
        table = pd.concat([old.loc[~old.run.isin(table.run)], table])
    table.sort_values('run').to_csv(args.out/'comparison.csv', index=False)


def rank_times(args):
    """How the weekly top six at 2 PM and 3 PM differ from the closing one, and how prices move from then to the next morning."""
    start, end = pd.Timestamp(args.start), pd.Timestamp(args.end)
    frames, sessions, _ = load_etfs(args.etf_prices, ETF_DATA_END)
    frames = {s: without_freak_opens(f, .01) for s, f in frames.items() if s not in DAILY.get('without_etfs', ())}
    minutes = {s: pd.read_parquet(args.etf_minutes/f'{s}.parquet') for s in frames}
    mornings = {s: opens_from_minutes(f, minutes[s]).open for s, f in frames.items()}
    closing = scores_for(frames, sessions, start, 'weekly')
    rows = []
    for hour, at in ((14, 285), (15, 345)):
        during = {s: prices_during_day(f, minutes[s], at) for s, f in frames.items()}
        for day, review in intraday_reviews(frames, sessions, start, 'weekly', at, during).items():
            following = sessions[sessions > day]
            if day > end or not len(following):
                continue
            pick = lambda scores: set(scores.loc[scores.target.eq(True), 'symbol'])
            then, late = pick(review['scores']), pick(closing[closing.signal_date.eq(str(day.date()))])
            flags = {s for s in late if bool(momentum_exit_flags(frames[s].close.loc[:day], sessions[sessions <= day][-42:], 40).iloc[-1])}
            moves = [mornings[s].get(following[0], np.nan)/review['fills'][s]-1 for s in then & set(review['fills'])]
            rows.append(dict(date=day.date(), hour=hour, top_six=' '.join(sorted(then)), closing_top_six=' '.join(sorted(late)),
                changed=len(then-late), exit_on_then=len(then & review['flagged']), exit_on_at_close=len(flags),
                next_morning_vs_fill=float(np.nanmean(moves)) if len(moves) else np.nan))
    table = pd.DataFrame(rows)
    table.to_csv(args.out/'rank-times.csv', index=False)
    print(table.groupby('hour').agg(reviews=('date', 'size'), any_change=('changed', lambda x: (x > 0).mean()), mean_changed=('changed', 'mean'),
        exit_on_then=('exit_on_then', 'mean'), exit_on_at_close=('exit_on_at_close', 'mean'), next_morning_mean=('next_morning_vs_fill', 'mean'),
        next_morning_median=('next_morning_vs_fill', 'median'), next_morning_sd=('next_morning_vs_fill', 'std')).to_string())


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('step', choices=['prepare', 'run', 'ranks'])
    parser.add_argument('--data', type=Path, default=Path('data/canonical-indianmarkets'))
    parser.add_argument('--etf-prices', type=Path, default=Path('data/nse_bhavcopy/all.parquet'))
    parser.add_argument('--etf-minutes', type=Path, help='run: folder of one-minute parquet files, one per ETF')
    parser.add_argument('--index', type=Path, help='daily parquet of the Nifty 500 with a close column')
    parser.add_argument('--out', type=Path, required=True)
    parser.add_argument('--start', default='2023-05-02')
    parser.add_argument('--end', default='2025-12-31')
    parser.add_argument('--symbols', nargs='*')
    parser.add_argument('--sessions', type=Path, help='prepare: CSV of trading dates, in place of the ETF price file')
    parser.add_argument('--october-rules', action='store_true', help='prepare: entries as in the October 2026 research runs')
    parser.add_argument('--quarters', type=Path, help='prepare: quarterly results from scripts/fetch_screener_quarters.py')
    parser.add_argument('--veto-counts-short-days', action='store_true', help='prepare: days with 300+ minutes count towards the one-year high')
    parser.add_argument('--workers', type=int, default=4)
    parser.add_argument('--seeds', type=int, default=0)
    parser.add_argument('--only', nargs='*')
    args = parser.parse_args()
    dict(prepare=prepare, run=run, ranks=rank_times)[args.step](args)


if __name__ == '__main__':
    main()
