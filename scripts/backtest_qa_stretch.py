"""Rebuild the supplied shared-4x/14% 2 ATR strategy from the validated canonical archive."""
import argparse
from dataclasses import asdict, replace
import hashlib
import json
import math
from pathlib import Path
import shutil
import sys

import numpy as np
import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from nifty_strategy.backtest import execution_frame
from nifty_strategy.config import load_config
from nifty_strategy.entry_stretch import entry_features, gated_rows, hourly_stretch
from nifty_strategy.etf_rotation import rank_at, validate_daily
from nifty_strategy.fundamental_screen import apply_screen, load_quarters
from nifty_strategy.shared_etf import SharedETF, review_dates
from nifty_strategy.zerodha_costs import ZerodhaCosts, approval_snapshot
from nifty_strategy.rupeezy_costs import RupeezyCosts
from nifty_strategy.sr_backtest import SR_COLUMNS, ExitPolicy, simulate_sr
from nifty_strategy.strategy import signals, validate_minutes
from nifty_strategy.support_resistance import SRSettings, add_hourly_features, build_level_book
from scripts.compact_sr_streams import retained_rows, add_timeline, clock_rows
from scripts.qa_stretch_inputs import invalid_count, price_flags
from scripts.research_sr_exits import parquet_rows, load_level_book
from nifty_strategy.canonical import DATA as CANONICAL, require_dataset, dataset_id, validate_canonical_files

START = pd.Timestamp('2023-05-02', tz='Asia/Kolkata')
END = pd.Timestamp('2026-09-01', tz='Asia/Kolkata')
RAW = CANONICAL/'stocks/minute'
REPAIR = Path('data/fyers/stretch-repair-2026-10-05')
ETF = CANONICAL/'etfs/daily'


def dump(path, value):
    path.write_text(json.dumps(value, indent=2, default=str, allow_nan=False)+'\n')


def fingerprint(paths):
    return {str(p): hashlib.sha256(p.read_bytes()).hexdigest() for p in paths}


def etf_repair_evidence(symbol, provider):
    # Explicit hybrid snapshots already encode provenance; do not replace them.
    return list((REPAIR/'etf-evidence'/symbol).glob('*.csv')) if provider == 'FYERS' else []


def production_parameters(path):
    """Refuse unsupported production policies rather than approximate their rules."""
    config = json.loads(Path(path).read_text())
    supported = dict(broker_plan='trader', funding='current_per_symbol_broker_allowance',
        fundamental_mode='veto_skip_missing_incomplete_or_stale', etf_slots=6,
        etf_exit_confirmations=2,
        etf_review_timing='first_open_session_of_week_close_then_next_session_open',
        etf_percentage_stop_review='monthly', etf_stop_loss_pct=.15,
        etf_trailing_stop_pct=.20, etf_cash_only_allocation_reference=1,
        etf_cash_only_transition='permanent_new_entries_only_grandfather_existing_mtf',
        swing_risk_fraction_virtual=.024, swing_position_fraction_virtual=.4,
        swing_aggregate_stop_risk_fraction_nav=.1, annual_interest_before_gst=.1499,
        financing_gst=.18)
    for key, expected in supported.items():
        if config.get(key) != expected:
            raise ValueError(f'Unsupported production backtest setting: {key}')
    for key in ('initial_real_capital', 'virtual_capital', 'swing_entry_stretch_atr',
                'etf_allocation_reference', 'etf_cash_only_nav_threshold'):
        value = config[key]
        if isinstance(value, bool) or not math.isfinite(value) or value <= 0:
            raise ValueError(f'Invalid production backtest setting: {key}')
    if config['etf_review_frequency'] != 'weekly' or config['etf_exit_sma'] != 40:
        raise ValueError('This production replay requires weekly reviews and SMA40')
    return config


def production_execution_frame(frame, decisions, sessions):
    execution = execution_frame(frame, decisions)
    # The live signal uses the last 20 completed minute volumes, not one bar.
    execution['prior_volume'] = frame.volume.rolling(20).median().shift().fillna(0).to_numpy()
    for available in decisions.index[decisions.buy]:
        index = frame.index.searchsorted(available)
        if index >= len(frame):
            continue
        executable = available
        if available.strftime('%H:%M') >= '15:30':
            later = sessions[sessions > available.tz_localize(None).normalize()]
            if not len(later):
                execution.loc[index, 'buy'] = False
                continue
            executable = later[0].tz_localize('Asia/Kolkata')+pd.Timedelta(hours=9, minutes=15)
        if frame.index[index] > executable+pd.Timedelta(seconds=30):
            execution.loc[index, 'buy'] = False
    return execution


def minutes(symbol, full_repair):
    if RAW.parent.name == 'stocks' and RAW.name == 'minute':
        require_dataset(RAW.parent.parent)
        files = [p for p in sorted((RAW/symbol).glob('*.parquet')) if '2021-10' <= p.stem < '2026-09']
        if not files:
            return pd.DataFrame(), []
        validate_canonical_files(RAW, symbol, files)
        frame = pd.concat([pd.read_parquet(p) for p in files]).sort_index()
        return frame.loc[(frame.index >= START-pd.Timedelta(days=550)) & (frame.index < END)], files
    paths, frames = [], []
    for root in (RAW, REPAIR):
        files = [p for p in sorted((root/symbol).glob('*.parquet')) if p.stem >= '2021-10' and p.stem < '2026-09']
        paths.extend(files)
        if files:
            frame = pd.concat([pd.read_parquet(p) for p in files]).sort_index()
            frames.append(frame)
        else:
            frames.append(pd.DataFrame())
    old, fresh = frames
    if full_repair:
        # Do not fall back to suspect originals when a whole-history refresh failed.
        old = old.loc[old.index < START]
    elif len(fresh) and len(old):
        common = old.index.intersection(fresh.index)
        if len(common):
            ratios = fresh.loc[common, ['open','high','low','close']].to_numpy()/old.loc[common, ['open','high','low','close']].to_numpy()
            if np.nanmedian(np.abs(ratios-1)) > .01:
                raise ValueError('Repair overlap has incompatible price scales; whole-history reconciliation required')
    merged = pd.concat([old, fresh]).sort_index()
    merged = merged.loc[~merged.index.duplicated(keep='last')]
    merged = merged.loc[(merged.index >= START-pd.Timedelta(days=550)) & (merged.index < END)]
    return merged, paths


def main():
    global ETF, RAW
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--out', type=Path, default=Path('reports/qa-stretch-2atr-4x-rate14-2023-2026-v1'))
    parser.add_argument('--data-root', type=Path, default=CANONICAL, help='Complete canonical archive; no provider fallback')
    parser.add_argument('--reuse-prepared', action='store_true')
    parser.add_argument('--prepared-source', type=Path)
    parser.add_argument('--zerodha-approvals', type=Path)
    parser.add_argument('--rupeezy-approvals', type=Path)
    parser.add_argument('--rupeezy-plan', choices=['investor','trader'], default='investor')
    parser.add_argument('--etf-allocation-leverage', type=float)
    parser.add_argument('--etf-data', type=Path, help='Explicit legacy snapshot for reproduction; default is canonical daily data')
    parser.add_argument('--exclude-etfs', nargs='*', default=[], help='ETF symbols to exclude from portfolio ranking')
    parser.add_argument('--disable-etf-sma40-exit', action='store_true', help='Experiment: retain monthly ETF exits but disable daily SMA40 exits')
    parser.add_argument('--etf-review-frequency', choices=['monthly', 'weekly', 'alternate_weekly'], default='monthly')
    parser.add_argument('--etf-exit-sma', type=int, default=40)
    parser.add_argument('--etf-cash-only-nav-threshold', type=float)
    parser.add_argument('--production-config', type=Path, help='Freeze financial and strategy settings from the production configuration; no broker trading')
    args = parser.parse_args()
    production = production_parameters(args.production_config) if args.production_config else None
    if production:
        if not args.rupeezy_approvals or args.zerodha_approvals or args.disable_etf_sma40_exit or args.etf_data:
            parser.error('Production replay requires Rupeezy approvals, canonical data and enabled SMA40 exits')
        args.rupeezy_plan = production['broker_plan']
        args.etf_allocation_leverage = production['etf_allocation_reference']
        args.etf_review_frequency = production['etf_review_frequency']
        args.etf_exit_sma = production['etf_exit_sma']
        args.etf_cash_only_nav_threshold = production['etf_cash_only_nav_threshold']
        args.exclude_etfs = production['etf_excluded_symbols']
    require_dataset(args.data_root)
    RAW = args.data_root/'stocks/minute'
    ETF = args.etf_data or args.data_root/'etfs/daily'
    universe_path = args.data_root/'reference/universe.csv'
    quarter_path = args.data_root/'fundamentals/screener_historical_quarters.csv'
    if args.zerodha_approvals and args.rupeezy_approvals:
        parser.error('Choose one broker')
    out = args.out
    if (out/'summary.json').exists():
        parser.error('Completed output exists; choose a new report directory')
    if args.prepared_source and not args.reuse_prepared:
        parser.error('prepared-source requires reuse-prepared')
    prepared = args.prepared_source or out
    out.mkdir(parents=True, exist_ok=True)
    if args.prepared_source:
        if not (out/'execution').exists():
            (out/'execution').symlink_to((prepared/'execution').resolve(), target_is_directory=True)
    else:
        (out/'execution').mkdir(exist_ok=True)
    cfg = replace(load_config(production['signal_config'] if production else 'config/support-only-quality-reversion.json'),
        initial_cash=production['initial_real_capital'] if production else 500000., risk_per_trade=.024, max_position_fraction=.4)
    settings = SRSettings()
    quarters = load_quarters(quarter_path)
    inputs = {'quarters': hashlib.sha256(quarter_path.read_bytes()).hexdigest(),
              'canonical_dataset_id': dataset_id(args.data_root),
              'config': asdict(cfg), 'settings': asdict(settings), 'start': str(START), 'end': str(END)}
    if production:
        inputs['execution_preparation'] = 'production_median20_expiry30s_v1'
    if args.reuse_prepared and json.loads((prepared/'preparation-config.json').read_text()) != inputs:
        raise ValueError('Prepared configuration, fundamentals or canonical dataset changed; rebuild old execution caches')
    dump(out/'preparation-config.json', inputs)
    if production:
        dump(out/'production-config.json', production)
    benchmark = validate_daily(pd.read_csv(ETF/'NIFTY500/daily.csv'))
    sessions = benchmark.index.union(pd.DatetimeIndex(['2020-08-10'])).sort_values()
    sessions = sessions[(sessions.dayofweek < 5) & ~sessions.strftime('%Y-%m-%d').isin(['2024-11-01','2025-10-21'])]
    run_sessions = sessions[(sessions >= START.tz_localize(None)) & (sessions < END.tz_localize(None))]
    daily_frames, etf_qa = {}, []
    excluded_original = {'MOVALUE','HNGSNGBEES','GILT5YBEES','FMCGIETF','DIVOPPBEES'}
    manifest = json.loads((ETF/'manifest.json').read_text())
    for symbol in manifest['hashes']:
        if symbol == 'NIFTY500' or symbol in excluded_original:
            continue
        if symbol in args.exclude_etfs:
            etf_qa.append(dict(symbol=symbol, status='excluded', reason='Explicit user-requested universe exclusion'))
            continue
        try:
            if manifest.get('qa', {}).get(symbol, {}).get('status') == 'blocked':
                raise ValueError('Snapshot QA blocked: ' + '; '.join(manifest['qa'][symbol]['errors']))
            if hashlib.sha256((ETF/symbol/'daily.csv').read_bytes()).hexdigest() != manifest['hashes'][symbol]:
                raise ValueError('ETF snapshot hash mismatch')
            frame = pd.read_csv(ETF/symbol/'daily.csv')
            provider = manifest.get('providers', {}).get(symbol, 'FYERS')
            evidence = [] if manifest.get('canonical') else etf_repair_evidence(symbol, provider)
            if evidence:
                fresh = pd.concat([pd.read_csv(p) for p in sorted(evidence)])
                # Do not splice an unverifiable earlier ticker history into refreshed prices.
                frame = fresh
                frame = frame.drop_duplicates('date', keep='last').sort_values('date')
            frame = validate_daily(frame)
            frame = frame.loc[frame.index.isin(sessions) & (frame.index < END.tz_localize(None))]
            expected = sessions[(sessions >= frame.index.min()) & (sessions < END.tz_localize(None))]
            gaps = len(expected.difference(frame.index))
            jumps = len(price_flags(frame.loc[frame.index >= START.tz_localize(None)-pd.Timedelta(days=550)]))
            yahoo = Path('data/external/stretch-yahoo-evidence-2026-10-05')/f'{symbol}.csv'
            if (gaps or jumps) and yahoo.exists() and not manifest.get('canonical'):
                alternative = validate_daily(pd.read_csv(yahoo))
                alternative = alternative.loc[alternative.index.isin(sessions) & (alternative.index < END.tz_localize(None))]
                common = frame.index.intersection(alternative.index)
                recent = common[common >= pd.Timestamp('2025-09-01')]
                if len(recent) < 100 or np.quantile(abs(alternative.loc[recent, 'close']/frame.loc[recent, 'close']-1), .95) > .02:
                    raise ValueError('Yahoo/FYERS recent overlap does not validate matching price scale')
                expected = sessions[(sessions >= alternative.index.min()) & (sessions < END.tz_localize(None))]
                alt_gaps = len(expected.difference(alternative.index))
                alt_jumps = len(price_flags(alternative.loc[alternative.index >= START.tz_localize(None)-pd.Timedelta(days=550)]))
                if not alt_gaps and not alt_jumps:
                    frame, gaps, jumps, provider = alternative, 0, 0, 'Yahoo: complete daily replacement, verified recent FYERS overlap'
            if gaps or jumps:
                raise ValueError(f'{gaps} missing daily sessions, {jumps} unresolved large gaps')
            daily_frames[symbol] = frame
            frame.rename_axis('date').reset_index().to_csv(out/f'etf-{symbol}.csv', index=False)
            etf_qa.append(dict(symbol=symbol, status='accepted', rows=len(frame), fresh_evidence=bool(evidence), provider=provider))
        except (ValueError, FileNotFoundError) as exc:
            etf_qa.append(dict(symbol=symbol, status='excluded', reason=str(exc)))
    pd.DataFrame(etf_qa).to_csv(out/'etf-qa.csv', index=False)
    if production:
        from nifty_strategy.etf_rotation import UNIVERSE
        frozen = set(UNIVERSE)-set(production['etf_excluded_symbols'])
        if set(daily_frames) != frozen:
            raise ValueError(f'Production ETF universe cannot be reproduced: missing={sorted(frozen-set(daily_frames))}, extra={sorted(set(daily_frames)-frozen)}')
        daily_frames = {symbol: daily_frames[symbol] for symbol in UNIVERSE if symbol in frozen}
    scores = []
    # Select reviews on the complete calendar, not the truncated evaluation range.
    monthly = review_dates(sessions, args.etf_review_frequency)
    monthly = monthly[monthly.isin(run_sessions)]
    for stamp in monthly:
        ranked, _ = rank_at(daily_frames, stamp, sessions, universe=list(daily_frames))
        scores.extend(dict(signal_date=str(stamp.date()), **r) for r in ranked)
    scores = pd.DataFrame(scores)
    scores.to_csv(out/'scores.csv', index=False)
    broker, margins, approval = None, None, None
    leverage = 4.
    approval_path = args.zerodha_approvals or args.rupeezy_approvals
    broker_name = 'rupeezy' if args.rupeezy_approvals else 'zerodha'
    if approval_path:
        all_symbols = list(pd.read_csv(universe_path).symbol)
        all_symbols = sorted(set(all_symbols) | set(daily_frames))
        approval = approval_snapshot(approval_path, all_symbols)
        if args.rupeezy_approvals:
            approval['approved'] &= approval.margin_fraction.lt(1)
        margins = dict(zip(approval.symbol, approval.margin_fraction))
        leverage = float(approval.effective_leverage.max())
        approved = set(approval.loc[approval.approved, 'symbol'])
        broker = RupeezyCosts(approved, margins, args.rupeezy_plan) if args.rupeezy_approvals else ZerodhaCosts(approved, margins)
        approval.to_csv(out/f'{broker_name}-eligibility.csv', index=False)
    etf = SharedETF(daily_frames, scores, sessions, leverage=leverage,
        margin_fractions={s: margins[s] for s in daily_frames} if margins is not None else None, broker=broker,
        allocation_leverage=args.etf_allocation_leverage,
        momentum_exit_enabled=not args.disable_etf_sma40_exit,
        review_frequency=args.etf_review_frequency, momentum_exit_period=args.etf_exit_sma,
        cash_only_nav_threshold=args.etf_cash_only_nav_threshold,
        mtf_eligible_only=bool(production))
    flagged = set()  # Source selection/refetch provenance is already frozen in the canonical archive.
    universe = pd.read_csv(universe_path)
    universe = universe.loc[universe.symbol.ne('DUMMYHEG')]
    timeline = np.zeros(int((END-START)/pd.Timedelta(minutes=1)), dtype=bool)
    streams, books, qa, provenance = {}, {}, [], {}
    cached_qa = pd.read_csv(prepared/'stock-qa.csv') if args.reuse_prepared else None
    if args.reuse_prepared:
        provenance = json.loads((prepared/'source-hashes.json').read_text())
        for hashes in provenance.values():
            if fingerprint([Path(p) for p in hashes]) != hashes:
                raise ValueError('Prepared price source changed; rebuild preparation')
        if (prepared/'timeline.npy').exists():
            timeline = np.load(prepared/'timeline.npy')
        else:
            # Older preparation caches did not persist the observed-session clock.
            for row in cached_qa.loc[cached_qa.status.eq('accepted')].itertuples():
                observed, _ = minutes(row.symbol, row.symbol in flagged)
                clock = observed.index.hour*60+observed.index.minute
                observed = observed.loc[(observed.index >= START) & (observed.index < END)
                    & (clock >= 555) & (clock <= 929) & (observed.index.second == 0)
                    & observed.index.normalize().tz_localize(None).isin(sessions)]
                add_timeline(timeline, observed.index, START)
    for i, symbol in enumerate(universe.symbol, 1):
        print(f'Prepare {i}/{len(universe)} {symbol}', flush=True)
        try:
            if args.reuse_prepared:
                record = cached_qa.loc[cached_qa.symbol.eq(symbol)].iloc[0].to_dict()
                qa.append(record)
                if record['status'] != 'accepted' or not record['candidate_signals']:
                    continue
                frame = pd.read_parquet(prepared/'execution'/f'{symbol}.parquet', columns=['timestamp','buy'])
                books[symbol] = load_level_book(prepared/f'levels-{symbol}.csv')
                features = pd.read_csv(prepared/f'stretch-{symbol}.csv')
            else:
                frame, source_paths = minutes(symbol, symbol in flagged)
                clock = frame.index.hour*60+frame.index.minute
                frame = frame.loc[(clock >= 555) & (clock <= 929) & (frame.index.second == 0)
                                  & frame.index.normalize().tz_localize(None).isin(sessions)]
                tested = frame.loc[frame.index >= START]
                counts = tested.groupby(tested.index.normalize()).size()
                expected = run_sessions[run_sessions >= tested.index.min().tz_localize(None).normalize()] if len(tested) else run_sessions
                counts = counts.reindex(expected.tz_localize('Asia/Kolkata'), fill_value=0)
                invalid, jumps = invalid_count(frame), len(price_flags(frame))
                missing = int(counts.eq(0).sum())
                coverage = float(counts.clip(upper=375).sum()/(375*len(expected))) if len(expected) else 0.
                record = dict(symbol=symbol, status='excluded', rows=len(tested), invalid=invalid, large_gap_flags=jumps,
                              missing_sessions=missing, minute_coverage=coverage, short_sessions=int((counts.gt(0) & counts.lt(375)).sum()),
                              source_first=str(tested.index.min()), source_last=str(tested.index.max()), full_refetch=symbol in flagged)
                if tested.empty or invalid or jumps or missing or coverage < .99:
                    record['reason'] = 'Unresolved price/coverage quality; no fabricated replacement'
                    qa.append(record)
                    continue
                frame = validate_minutes(frame)
                decisions = signals(frame, replace(cfg, fundamental_screen='none'))
                decisions = apply_screen(decisions, frame, quarters.loc[quarters.symbol.eq(symbol)], cfg.fundamental_screen, max_age_days=cfg.fundamental_max_age_days)
                execution = add_hourly_features(production_execution_frame(frame, decisions, sessions)
                    if production else execution_frame(frame, decisions), frame)
                execution = execution.loc[execution.timestamp.ge(START) & execution.timestamp.lt(END)].reset_index(drop=True)
                record.update(status='accepted', candidate_signals=int(execution.buy.sum()), reason='')
                qa.append(record)
                provenance[symbol] = fingerprint(source_paths)
                if not execution.buy.any():
                    add_timeline(timeline, execution.timestamp, START)
                    continue
                book = build_level_book(frame, settings)
                pd.DataFrame(book.records()).to_csv(out/f'levels-{symbol}.csv', index=False)
                books[symbol] = book
                features = entry_features(execution.loc[execution.buy, ['timestamp']], hourly_stretch(frame))
                features.to_csv(out/f'stretch-{symbol}.csv', index=False)
                execution.loc[execution.index[-1], 'last'] = True
                execution[SR_COLUMNS].to_parquet(out/'execution'/f'{symbol}.parquet', index=False, row_group_size=2048)
                frame = execution[['timestamp','buy']]
            add_timeline(timeline, frame.timestamp, START)
            features['timestamp'] = pd.to_datetime(features.timestamp, utc=True).dt.tz_convert('Asia/Kolkata')
            stretches = dict(zip(features.timestamp, features.stretch))
            keep = retained_rows(frame, cfg.max_holding_sessions)
            streams[symbol] = gated_rows(parquet_rows(out/'execution'/f'{symbol}.parquet', START, END, 8, keep), stretches,
                production['swing_entry_stretch_atr'] if production else 2.)
        except (ValueError, FileNotFoundError, KeyError) as exc:
            qa.append(dict(symbol=symbol, status='excluded', reason=str(exc)))
        if i % 20 == 0:
            pd.DataFrame(qa).to_csv(out/'stock-qa.csv', index=False)
            if shutil.disk_usage(out).free < 2*1024**3:
                raise ValueError('Less than 2 GiB free; stopped preparation without deleting any data')
    pd.DataFrame(qa).to_csv(out/'stock-qa.csv', index=False)
    dump(out/'source-hashes.json', provenance)
    np.save(out/'timeline.npy', timeline)
    boundaries = [pd.Timestamp(f'{day.date()} {time}', tz='Asia/Kolkata') for day in run_sessions for time in ('09:15','15:29')]
    add_timeline(timeline, boundaries, START)
    streams['__ETF_CLOCK__'] = clock_rows(timeline, START)
    summary, swing, curve, fills, audit = simulate_sr(streams, books, cfg, settings, ExitPolicy('support_only', support_exit=True),
        mtf=dict(virtual_capital=production['virtual_capital'] if production else 5000000., leverage=leverage,
                 annual_rate=broker.annual_rate*1.18 if args.rupeezy_approvals else .146 if broker else .14,
                 risk_fraction=.1, sizing_model='production_planned_stop' if production else 'research_cost_buffered',
                 mtf_eligible_only=bool(production)), shared=etf,
        broker=broker, swing_margins=margins,
        progress=lambda value: print(value, flush=True))
    swing['strategy'] = 'swing'
    trades = pd.concat([swing, pd.DataFrame(etf.trades)], ignore_index=True)
    fills['strategy'] = 'swing'
    fills = pd.concat([fills, pd.DataFrame(etf.fills)], ignore_index=True)
    open_pnl = sum(etf.value(s)-p['cost'] for s, p in etf.positions.items())
    error = float(trades.pnl.sum()+open_pnl-summary['interest_paid']-(summary['final_equity']-cfg.initial_cash))
    if abs(error) > .001:
        raise ValueError(f'Accounting reconciliation failed: {error}')
    losses = -trades.loc[trades.pnl.lt(0), 'pnl'].sum()
    wins = trades.loc[trades.pnl.gt(0), 'pnl'].sum()
    nav = pd.concat([pd.Series([cfg.initial_cash]), curve.equity], ignore_index=True)
    summary.update(policy=f'qa-rebuilt-stretch-2atr-{broker_name}' if broker else 'qa-rebuilt-stretch-2atr', trades=len(trades), swing_trades=len(swing), etf_trades=len(etf.trades),
                   win_rate=float(trades.pnl.gt(0).mean()) if len(trades) else None,
                   profit_factor=float(wins/losses) if losses else None,
                   max_drawdown_daily=float((nav/nav.cummax()-1).min()), total_transaction_fees=float(fills.fees.sum()),
                   trading_pnl_before_interest=float(trades.pnl.sum()), open_unrealized_pnl=float(open_pnl),
                   ledger_reconciliation_error=error, live_ready=False)
    if args.rupeezy_approvals:
        summary.update(rupeezy_plan=args.rupeezy_plan, financing_interest_before_gst=summary['interest_paid']/1.18,
                       financing_gst=summary['interest_paid']*18/118, etf_allocation_leverage=etf.allocation_leverage)
    summary.update(etf_cash_only_nav_threshold=etf.cash_only_nav_threshold,
                   etf_cash_only_since=str(etf.cash_only_since) if etf.cash_only_since is not None else None)
    dump(out/'summary.json', summary)
    if broker:
        charges = pd.DataFrame(broker.items)
        charges.to_csv(out/'charges.csv', index=False)
        dump(out/f'{broker_name}-model.json', dict(approval_source=str(approval_path),
            approval_sha256=hashlib.sha256(approval_path.read_bytes()).hexdigest(),
            daily_interest_rate=broker.daily_rate(0), plan=args.rupeezy_plan if args.rupeezy_approvals else None,
            etf_allocation_leverage=etf.allocation_leverage,
            unapproved='cash-only', historical_snapshot=False,
            leverage_ceiling='maximum approved leverage; individual symbol margins enforced',
            prepared_source=str(prepared), charge_totals=charges.select_dtypes(include='number').drop(columns=['quantity','price','total'], errors='ignore').sum().to_dict()))
    dump(out/'metadata.json', dict(status='complete', config=inputs, mtf=summary['mtf'],
        production_config=production, production_config_path=str(args.production_config) if production else None,
        etf_sma40_exit_enabled=etf.momentum_exit_enabled and etf.momentum_exit_period == 40, excluded_etfs=args.exclude_etfs,
        etf_momentum_exit_enabled=etf.momentum_exit_enabled, etf_exit_sma=etf.momentum_exit_period,
        etf_cash_only_nav_threshold=etf.cash_only_nav_threshold,
        etf_cash_only_policy='permanent; new purchases only; existing funded positions exit normally',
        etf_review_frequency=etf.review_frequency, etf_percentage_stop_review='monthly',
        etf_alternate_week_anchor='2023-05-01' if etf.review_frequency == 'alternate_weekly' else None,
        research_status='QA-filtered-rebuilt-daily-ETF-proxy', original_frozen_cache_missing=True,
        stock_data=str(RAW), repair_data=str(REPAIR), etf_data=str(ETF), prepared_source=str(prepared),
        broker=f'{broker_name} current-schedule retrospective sensitivity' if broker else 'uniform legacy funding',
        caveats=['Same strategy rules, changed data and QA universe; not an exact replay of deleted old caches.',
                 ('Current per-symbol margins and funded-lot interest; modeled next-day sale-margin release and immediate maintenance liquidation are not broker-certified. See broker model JSON for the effective rate and allocation reference.' if broker else 'Uniform 4x eligibility, 14% annual net-debit daily interest and immediate sale credit retained as requested; not actual broker execution.'),
                 'Unresolved missing sessions, price discontinuities and invalid data excluded before trade results; historical selection/survivorship bias remains.',
                 'Corporate-action ledger and point-in-time fundamentals are not fully verified. Fresh provider candles may be retrospectively adjusted.',
                 'Daily ETF proxy and stale intraday marks; no bid/ask or exit-liquidity model; planned stops can be breached.',
                 'Production-config replay matches modeled strategy and financial parameters, not live depth, 30-second signal expiry, verified API margin responses, partial fills, native GTT protection or broker failure handling.',
                 'Sessions come from observed benchmark days; not a certified historical exchange calendar. Current tariffs and eligibility are applied retrospectively.',
                 'Some inherited expectancy/tail statistics describe swing trades only.']))
    trades.to_csv(out/'trades.csv', index=False)
    fills.to_csv(out/'fills.csv', index=False)
    curve.to_csv(out/'equity.csv', index=False)
    audit.to_csv(out/'swing-decisions.csv', index=False)
    pd.DataFrame(etf.decisions).to_csv(out/'etf-decisions.csv', index=False)
    pd.DataFrame([summary]).to_csv(out/'comparison.csv', index=False)
    print(f'Final equity {summary["final_equity"]:,.2f}; return {summary["total_return"]:.2%}; daily drawdown {summary["max_drawdown_daily"]:.2%}', flush=True)


if __name__ == '__main__':
    main()
