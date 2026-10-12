"""Reduced-universe 2 ATR swing + SMA40 ETF current-Zerodha-terms research."""
from dataclasses import replace
import argparse
import hashlib
import json
from pathlib import Path
import sys

import numpy as np
import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from nifty_strategy.backtest import execution_frame
from nifty_strategy.config import Config
from nifty_strategy.entry_stretch import entry_features, gated_rows, hourly_stretch
from nifty_strategy.etf_rotation import rank_at, validate_daily
from nifty_strategy.fundamental_screen import apply_screen, load_quarters
from nifty_strategy.shared_etf import SharedETF
from nifty_strategy.sr_backtest import SR_COLUMNS, ExitPolicy, simulate_sr
from nifty_strategy.strategy import signals, validate_minutes
from nifty_strategy.support_resistance import SRSettings, add_hourly_features, build_level_book
from nifty_strategy.zerodha_costs import ZerodhaCosts, approval_snapshot
from scripts.research_sr_exits import parquet_rows, load_level_book
from scripts.select_complete_history import combined, START, END
from scripts.compact_sr_streams import retained_rows, add_timeline, clock_rows
from nifty_strategy.canonical import ETF_DAILY, QUARTERS, dataset_id

OUT = Path('reports/zerodha-2atr-90pct-2021-aug2026-v1')
DATA = ETF_DAILY
APPROVAL = Path('/Users/pranjal007/Downloads/Zerodha - Approved Securities for MTF.csv')
SPECIAL = pd.to_datetime(['2021-11-04', '2022-10-24', '2024-11-01', '2025-10-21'])


class ResearchRateZerodhaCosts(ZerodhaCosts):
    """Retain broker principal/settlement accounting with an explicit hypothetical rate."""
    def __init__(self, approved, margins, annual_rate):
        super().__init__(approved, margins)
        self.annual_rate = annual_rate

    def daily_rate(self, debit):
        super().daily_rate(debit)
        return self.annual_rate / 365


def dump(path, value):
    path.write_text(json.dumps(value, indent=2, default=str, allow_nan=False)+'\n')


def preparation_signature(cfg, settings, universe, sessions):
    return dict(config=cfg.__dict__, settings=settings.__dict__, symbols=universe.symbol.tolist(),
                start=str(START), end=str(END),
                calendar_sha256=hashlib.sha256(sessions.asi8.tobytes()).hexdigest(),
                quarters_sha256=hashlib.sha256(QUARTERS.read_bytes()).hexdigest(),
                canonical_dataset_id=dataset_id(),
                quarantine_invalid_candles=True, maximum_stretch=2.)


def resume_symbols(out, universe, signature):
    """Only reuse committed preparations with matching configuration and universe."""
    manifest = out/'preparation-manifest.json'
    if manifest.exists():
        if json.loads(manifest.read_text()) != signature:
            raise ValueError('Preparation manifest changed; use a new output directory')
    else:
        raise ValueError('Legacy preparation has no canonical dataset signature; rebuild in a new output directory')
    saved = pd.read_csv(out/'universe.csv')
    if saved.symbol.tolist() != universe.symbol.tolist():
        raise ValueError('Interrupted preparation universe does not match')
    preparation = pd.read_csv(out/'preparation.csv')
    if preparation.symbol.duplicated().any() or not set(preparation.symbol).issubset(set(universe.symbol)):
        raise ValueError('Invalid preparation completion ledger')
    for symbol in preparation.symbol:
        files = [out/'execution'/f'{symbol}.parquet', out/f'levels-{symbol}.csv',
                 out/f'stretch-{symbol}.csv', out/f'invalid-{symbol}.parquet']
        if not all(p.exists() for p in files):
            raise ValueError(f'Incomplete committed preparation: {symbol}')
    return preparation.to_dict('records')


def main():
    global OUT, START, END
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--out', type=Path, default=OUT)
    parser.add_argument('--universe', type=Path, default=Path('reports/history-90pct-2021-2026/universe.csv'))
    parser.add_argument('--reuse-prepared', action='store_true', help='Reuse this run\'s frozen bars, zones and stretch features')
    parser.add_argument('--resume-prepared', action='store_true', help='Resume a matching interrupted preparation ledger')
    parser.add_argument('--read-batch-groups', type=int, default=8, help='Parquet read batching; does not change events or fills')
    parser.add_argument('--compact-streams', action='store_true', help='Skip inactive stock interiors, retaining every possible held minute and the full observed portfolio clock')
    parser.add_argument('--virtual-capital', type=float, default=50000000.)
    parser.add_argument('--maximum-stretch', type=float, default=2., help='Zero disables the optional ATR entry gate')
    parser.add_argument('--prepared-source', type=Path, help='Read matching completed preparation from another run without duplicating candles')
    parser.add_argument('--start', default=str(START.date()))
    parser.add_argument('--end', default=str((END-pd.Timedelta(days=1)).date()), help='Inclusive last trading date')
    parser.add_argument('--original-fyers-cache', action='store_true', help='Use original FYERS signals/zones and frozen stretch audit, not combined-provider preparation')
    parser.add_argument('--leverage-ceiling', type=float, help='Additional research ceiling; never raises security-specific allowances')
    parser.add_argument('--annual-interest', type=float, help='Hypothetical annual fraction, daily rate annual/365; broker default if omitted')
    args = parser.parse_args()
    if args.original_fyers_cache:
        parser.error('Original provider-only caches are archived research, not canonical prices; rebuild from the canonical dataset')
    START = pd.Timestamp(args.start, tz='Asia/Kolkata')
    END = pd.Timestamp(args.end, tz='Asia/Kolkata')+pd.Timedelta(days=1)
    if END <= START:
        parser.error('End must not precede start')
    if args.leverage_ceiling is not None and (not np.isfinite(args.leverage_ceiling) or args.leverage_ceiling < 1):
        parser.error('Leverage ceiling must be finite and at least one')
    if args.annual_interest is not None and (not np.isfinite(args.annual_interest) or args.annual_interest < 0):
        parser.error('Annual interest must be finite and nonnegative')
    if args.original_fyers_cache and (args.prepared_source or args.resume_prepared or args.reuse_prepared):
        parser.error('Original FYERS cache cannot be combined with preparation flags')
    if args.read_batch_groups < 1:
        parser.error('read-batch-groups must be positive')
    if args.virtual_capital <= 0 or not np.isfinite(args.virtual_capital) or args.maximum_stretch < 0 or not np.isfinite(args.maximum_stretch):
        parser.error('Virtual capital must be positive and maximum stretch nonnegative and finite')
    if args.prepared_source and (not args.reuse_prepared or args.resume_prepared):
        parser.error('prepared-source requires reuse-prepared without resume-prepared')
    OUT = args.out
    OUT.mkdir(parents=True, exist_ok=True)
    prepared = Path('reports/full') if args.original_fyers_cache else args.prepared_source or OUT
    execution_source = prepared/'execution/quality_reversion' if args.original_fyers_cache else prepared/'execution'
    if (args.prepared_source or args.original_fyers_cache) and not (OUT/'execution').exists():
        (OUT/'execution').symlink_to(execution_source.resolve(), target_is_directory=True)
    else:
        (OUT/'execution').mkdir(exist_ok=True)
    meta = json.loads(Path('reports/combined-50-50-5l-virtual50l-4x-rate14/swing/metadata.json').read_text())
    cfg = replace(Config(**meta['config']), initial_cash=500000., risk_per_trade=.024, max_position_fraction=.4)
    settings = SRSettings(**meta['settings'])
    universe = pd.read_csv(args.universe)
    original_features = None
    if args.original_fyers_cache:
        source_meta = json.loads((prepared/'metadata.json').read_text())
        excluded = {'initial_cash', 'risk_per_trade', 'max_position_fraction'}
        if any(source_meta['config'].get(k) != v for k, v in cfg.__dict__.items() if k not in excluded):
            raise ValueError('Original FYERS technical configuration differs')
        if source_meta['settings'] != settings.__dict__:
            raise ValueError('Original FYERS zone settings differ')
        universe = universe.loc[universe.symbol.isin(source_meta['included_symbols'])].copy()
        original_features = pd.read_csv('reports/shared-50l-entry-stretch-v1/entry-stretch-audit.csv')
    if args.reuse_prepared and args.resume_prepared:
        parser.error('Choose reuse or resume, not both')
    if args.reuse_prepared:
        old = json.loads((prepared/'metadata.json').read_text())
        if old['config'] != cfg.__dict__ or old['settings'] != settings.__dict__:
            raise ValueError('Prepared config/settings do not match')
        if pd.read_csv(prepared/'universe.csv').symbol.tolist() != universe.symbol.tolist():
            raise ValueError('Prepared universe does not match')
    benchmark = validate_daily(pd.read_csv(DATA/'NIFTY500/daily.csv'))
    sessions = benchmark.index.union(pd.DatetimeIndex(['2020-08-10'])).sort_values()
    sessions = sessions[(sessions.dayofweek < 5) & ~sessions.isin(SPECIAL)]
    signature = preparation_signature(cfg, settings, universe, sessions)
    preparation = resume_symbols(OUT, universe, signature) if args.resume_prepared else []
    completed = {r['symbol'] for r in preparation}
    universe.to_csv(OUT/'universe.csv', index=False)
    dump(OUT/'preparation-manifest.json', signature)
    prior = json.loads(Path('reports/risk-balance-research-v1/etf-l4-sma40/etf/metadata.json').read_text())
    frames, exclusions = {}, []
    for symbol in prior['hashes']:
        if symbol == 'NIFTY500':
            continue
        try:
            frame = validate_daily(pd.read_csv(DATA/symbol/'daily.csv'))
            frame = frame.loc[frame.index.isin(sessions)]
            expected = sessions[(sessions >= frame.index.min()) & (sessions < END.tz_localize(None))]
            missing = expected.difference(frame.index)
            if len(missing) or len(frame) < 262:
                raise ValueError(f'{len(missing)} unexplained daily gaps or insufficient history')
            frames[symbol] = frame
        except ValueError as exc:
            exclusions.append(dict(symbol=symbol, reason=str(exc)))
    pd.DataFrame(exclusions, columns=['symbol', 'reason']).to_csv(OUT/'etf-exclusions.csv', index=False)
    mapping = approval_snapshot(APPROVAL, list(dict.fromkeys(list(universe.symbol)+list(frames))))
    if args.leverage_ceiling is not None:
        mapping['margin_fraction'] = mapping.margin_fraction.clip(lower=1 / args.leverage_ceiling)
        mapping['effective_leverage'] = 1 / mapping.margin_fraction
    mapping.to_csv(OUT/'funding-mapping.csv', index=False)
    margins = dict(zip(mapping.symbol, mapping.margin_fraction))
    leverage = float(mapping.effective_leverage.max())
    approved = set(mapping.loc[mapping.approved, 'symbol'])
    broker = ZerodhaCosts(approved, margins) if args.annual_interest is None else ResearchRateZerodhaCosts(approved, margins, args.annual_interest)
    # Conservative gross limits also remain below the published funded-value caps.
    limits = {s: 120000000. if s in set(universe.symbol) else 30000000. for s in margins}
    run_sessions = sessions[(sessions >= START.tz_localize(None)) & (sessions < END.tz_localize(None))]
    monthly = run_sessions.to_series().groupby(run_sessions.to_period('M')).first()
    scores = []
    for stamp in monthly:
        rows, _ = rank_at(frames, stamp, sessions, universe=list(frames))
        scores.extend(dict(signal_date=str(stamp.date()), **r) for r in rows)
    scores = pd.DataFrame(scores)
    scores.to_csv(OUT/'scores.csv', index=False)
    etf = SharedETF(frames, scores, sessions, leverage=leverage,
                    margin_fractions={s: margins[s] for s in frames},
                    exposure_limits=limits, broker=broker)
    quarters = load_quarters(QUARTERS)
    books, streams, counts = {}, {}, {}
    timeline = np.zeros(int((END-START)/pd.Timedelta(minutes=1)), dtype=bool) if args.compact_streams else None
    for i, symbol in enumerate(universe.symbol, 1):
        print(f'Preparing {i}/{len(universe)} {symbol}', flush=True)
        if args.reuse_prepared or args.original_fyers_cache or symbol in completed:
            print(f'  {symbol}: reusing completed preparation', flush=True)
            path = execution_source/f'{symbol}.parquet'
            entries = pd.read_parquet(path, columns=['timestamp', 'buy'])
            features = original_features.loc[original_features.symbol.eq(symbol)].copy() if args.original_fyers_cache else pd.read_csv(prepared/f'stretch-{symbol}.csv')
            features['timestamp'] = pd.to_datetime(features.timestamp, utc=True).dt.tz_convert('Asia/Kolkata')
            stretch = dict(zip(features.timestamp, features.stretch))
            counts[symbol] = entries.groupby(entries.timestamp.dt.normalize()).size()
            keep = retained_rows(entries, cfg.max_holding_sessions) if args.compact_streams else None
            if args.compact_streams:
                add_timeline(timeline, entries.loc[entries.timestamp.ge(START) & entries.timestamp.lt(END), 'timestamp'], START)
            books[symbol] = load_level_book(prepared/f'levels-{symbol}.csv')
            rows = parquet_rows(path, START, END, args.read_batch_groups, keep)
            streams[symbol] = gated_rows(rows, stretch, args.maximum_stretch) if args.maximum_stretch else rows
            continue
        minutes = combined(symbol, START-pd.Timedelta(days=550))
        regular = (minutes.index.hour*60+minutes.index.minute).to_numpy()
        minutes = minutes.loc[(regular >= 555) & (regular <= 929) & (minutes.index.second == 0)
                              & minutes.index.normalize().tz_localize(None).isin(sessions)]
        # Quarantine individual invalid candles; never fabricate replacements.
        valid = np.isfinite(minutes.to_numpy()).all(axis=1) & minutes[['open', 'high', 'low', 'close']].gt(0).all(axis=1)
        valid &= minutes.high.ge(minutes[['open', 'low', 'close']].max(axis=1))
        valid &= minutes.low.le(minutes[['open', 'high', 'close']].min(axis=1)) & minutes.volume.ge(0)
        invalid = minutes.loc[~valid].copy()
        invalid.to_parquet(OUT/f'invalid-{symbol}.parquet')
        minutes = validate_minutes(minutes.loc[valid])
        decisions = signals(minutes, replace(cfg, fundamental_screen='none'))
        filtered = apply_screen(decisions, minutes, quarters.loc[quarters.symbol.eq(symbol)],
                                'quality_reversion', max_age_days=cfg.fundamental_max_age_days)
        book = build_level_book(minutes, settings)
        frame = add_hourly_features(execution_frame(minutes, filtered), minutes)
        frame = frame.loc[(frame.timestamp >= START) & (frame.timestamp < END)].reset_index(drop=True)
        features = entry_features(frame.loc[frame.buy, ['timestamp']], hourly_stretch(minutes))
        stretch = dict(zip(features.timestamp, features.stretch))
        candidate = int(frame.buy.sum())
        rejected = int((~np.isfinite(features.stretch) | features.stretch.gt(args.maximum_stretch)).sum()) if args.maximum_stretch else 0
        counts[symbol] = minutes.groupby(minutes.index.normalize()).size()
        books[symbol] = book
        pd.DataFrame(book.records()).to_csv(OUT/f'levels-{symbol}.csv', index=False)
        features.to_csv(OUT/f'stretch-{symbol}.csv', index=False)
        # Retain every observed minute, including gaps, rather than fabricate fills.
        frame.loc[frame.index[-1], 'last'] = True
        path = OUT/'execution'/f'{symbol}.parquet'
        frame[SR_COLUMNS].to_parquet(path, index=False, row_group_size=2048)
        keep = retained_rows(frame[['timestamp', 'buy']], cfg.max_holding_sessions) if args.compact_streams else None
        if args.compact_streams:
            add_timeline(timeline, frame.timestamp, START)
        rows = parquet_rows(path, START, END, args.read_batch_groups, keep)
        streams[symbol] = gated_rows(rows, stretch, args.maximum_stretch) if args.maximum_stretch else rows
        preparation.append(dict(symbol=symbol, candidate_signals=candidate, stretch_rejected=rejected,
                                invalid_candles_quarantined=len(invalid)))
        pd.DataFrame(preparation).to_csv(OUT/'preparation.csv', index=False)

    def clock():
        for date in run_sessions:
            for time in ('09:15', '15:29'):
                stamp = pd.Timestamp(f'{date.date()} {time}', tz='Asia/Kolkata')
                yield (stamp, 0., 0., 0., 0., 0., False, False, np.nan, 0., False, np.nan, np.nan)

    if args.compact_streams:
        bounds = [pd.Timestamp(f'{date.date()} {time}', tz='Asia/Kolkata')
                  for date in run_sessions for time in ('09:15', '15:29')]
        add_timeline(timeline, bounds, START)
    streams['__ETF_CLOCK__'] = clock_rows(timeline, START) if args.compact_streams else clock()
    summary, swing, curve, fills, audit = simulate_sr(streams, books, cfg, settings,
        ExitPolicy('support_only', support_exit=True),
        mtf=dict(virtual_capital=args.virtual_capital, leverage=leverage, annual_rate=args.annual_interest, risk_fraction=.1),
        shared=etf, broker=broker, swing_margins={s: margins[s] for s in universe.symbol},
        swing_limits=limits, progress=lambda s: print(s, flush=True))
    swing['strategy'] = 'swing'
    trades = pd.concat([swing, pd.DataFrame(etf.trades)], ignore_index=True)
    fills['strategy'] = 'swing'
    fills = pd.concat([fills, pd.DataFrame(etf.fills)], ignore_index=True)
    exposure_flags = []
    for t in swing.itertuples():
        expected = run_sessions[(run_sessions >= pd.Timestamp(t.entry_time).tz_localize(None).normalize())
                                & (run_sessions <= pd.Timestamp(t.exit_time).tz_localize(None).normalize())]
        observed = counts[t.symbol].reindex(expected.tz_localize('Asia/Kolkata'), fill_value=0)
        exposure_flags.append(dict(symbol=t.symbol, entry_time=t.entry_time, exit_time=t.exit_time,
                                   incomplete_sessions_while_held=int(observed.ne(375).sum())))
    pd.DataFrame(exposure_flags).to_csv(OUT/'trade-gap-flags.csv', index=False)
    open_pnl = sum(etf.value(s)-p['cost'] for s, p in etf.positions.items())
    final = float(curve.equity.iloc[-1])
    error = float(trades.pnl.sum()+open_pnl-summary['interest_paid']-(final-cfg.initial_cash))
    if abs(error) > .001:
        raise ValueError(f'Portfolio ledger failed: {error}')
    charges = pd.DataFrame(broker.items)
    if not np.isclose(charges.total.sum(), fills.fees.sum(), atol=.001):
        raise ValueError('Itemized charges failed reconciliation')
    dd = curve.equity/pd.concat([pd.Series([cfg.initial_cash]), curve.equity], ignore_index=True).cummax().iloc[1:].to_numpy()-1
    wins, losses = trades.loc[trades.pnl.gt(0), 'pnl'].sum(), -trades.loc[trades.pnl.lt(0), 'pnl'].sum()
    summary.update(policy='zerodha-preferred' if not args.maximum_stretch else 'zerodha-2atr', final_equity=final,
        total_return=final/cfg.initial_cash-1, cagr=(final/cfg.initial_cash)**(365.25/(run_sessions[-1]-run_sessions[0]).days)-1,
        max_drawdown_daily=float(dd.min()), trades=len(trades), swing_trades=len(swing), etf_trades=len(etf.trades),
        win_rate=float(trades.pnl.gt(0).mean()) if len(trades) else None,
        profit_factor=float(wins/losses) if losses else None,
        total_transaction_fees=float(fills.fees.sum()), trading_pnl_before_interest=float(trades.pnl.sum()),
        open_unrealized_pnl=float(open_pnl), ledger_reconciliation_error=error,
        virtual_capital=args.virtual_capital, maximum_stretch=args.maximum_stretch, eligible_swing_symbols=len(universe), eligible_etfs=len(frames),
        trades_with_incomplete_sessions=sum(r['incomplete_sessions_while_held'] > 0 for r in exposure_flags),
        live_ready=False, research_status='current_terms_retrospective_reduced_universe_with_data_gaps')
    summary['charge_totals'] = {k: float(charges[k].sum()) for k in ('brokerage', 'exchange', 'sebi', 'stamp_duty',
        'stt', 'provisional_buy_tax_refund', 'dp', 'pledge', 'ipft', 'gst')}
    caveats = [
        'Current Zerodha terms and approval list applied before broker MTF launch; not historically executable.',
        'Full-period data selection and current membership cause survivorship/selection bias.',
        '90% minute coverage is after first observed date, not verified IPO availability.',
        'Missing minute bars are not filled; gaps can hide stops and invalidate trade outcomes.',
        'Individual invalid candles quarantined before indicators and execution; admission coverage is measured before quarantine.',
        'Legacy interrupted preparations resumed by matching saved baseline and universe; original per-file source hashes were not recorded.',
        'Compact replay, when enabled, retains daily boundaries and every possible held minute under the fixed holding cap; its clock is the exact union of observed timestamps and ETF boundary events, not invented prices.',
        'ETF daily proxy and stale intraday marks; no verified bid/ask, circuit or exit-liquidity fills.',
        'Funding principal tracked per entry lot, calendar T+1 interest through sale day; MTF sale own-equity credit locked until next observed session.',
        'Broker margin calls use simplified weighted maintenance, not historical VAR/ELM or discretionary RMS.',
        'Unsettled MTF sale proceeds restrict new entries, not the approximate maintenance calculation; capacity-blocked entries are skipped, not retried.',
        'Margin-funded lots assumed for approved symbols; unapproved symbols cash-only.',
        'Provider adjustment consistency and corporate actions remain externally unverified.',
        'Per-order/ISIN charge grouping approximated; no account AMC, API subscription, personal taxes or extraordinary penalties.',
        'Fundamental missing/stale data skips veto; before historical quarters coverage this is technical-only.',
        '12bps legacy sizing cushion retained, not charged in addition to itemized fees.',
    ]
    if args.original_fyers_cache:
        caveats = [c for c in caveats if not c.startswith(('90% minute coverage', 'Individual invalid candles', 'Legacy interrupted preparations'))]
        caveats.append('Original FYERS-only prepared signals/zones and frozen stretch audit reused; no combined IndianMarkets/FYERS source boundary. Current source adjustment consistency remains unverified.')
    if args.annual_interest is not None:
        caveats.append(f'Hypothetical annual interest override {args.annual_interest}; daily rate annual/365, not Zerodha published pricing.')
    dump(OUT/'metadata.json', dict(status='complete', config=cfg.__dict__, settings=settings.__dict__,
        initial_real_capital=500000., virtual_capital=args.virtual_capital, maximum_stretch=args.maximum_stretch,
        prepared_source=str(prepared.resolve()), maximum_broker_leverage=leverage,
        original_fyers_cache=args.original_fyers_cache, start=str(START), end_exclusive=str(END),
        daily_interest=.0004 if args.annual_interest is None else args.annual_interest/365,
        annual_interest_override=args.annual_interest, leverage_ceiling=args.leverage_ceiling,
        read_batch_groups=args.read_batch_groups, compact_streams=args.compact_streams, caveats=caveats,
        broker_approval_sha256=hashlib.sha256(APPROVAL.read_bytes()).hexdigest()))
    dump(OUT/'summary.json', summary)
    pd.DataFrame([summary]).to_csv(OUT/'comparison.csv', index=False)
    trades.to_csv(OUT/'trades.csv', index=False)
    fills.to_csv(OUT/'fills.csv', index=False)
    curve.to_csv(OUT/'equity.csv', index=False)
    audit.to_csv(OUT/'swing-decisions.csv', index=False)
    charges.to_csv(OUT/'charge-breakdown.csv', index=False)
    pd.DataFrame(etf.decisions).to_csv(OUT/'etf-decisions.csv', index=False)
    pd.DataFrame([dict(symbol=s, **p, mark=etf.marks[s]) for s, p in etf.positions.items()]).to_csv(OUT/'open-holdings.csv', index=False)
    print(f'Final equity {final:,.2f}; daily drawdown {dd.min():.2%}; {len(trades)} closed trades', flush=True)


if __name__ == '__main__':
    main()
