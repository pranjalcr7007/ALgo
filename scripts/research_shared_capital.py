"""Shared real funding for the finalized swing and SMA40 ETF research policies."""
import argparse
from dataclasses import replace
import json
import hashlib
import shutil
from pathlib import Path
import sys

import numpy as np
import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from nifty_strategy.config import Config
from nifty_strategy.etf_rotation import validate_daily
from nifty_strategy.shared_etf import SharedETF
from nifty_strategy.sr_backtest import SR_COLUMNS, ExitPolicy, simulate_sr
from nifty_strategy.support_resistance import SRSettings
from scripts.research_sr_exits import load_level_book, parquet_rows
from nifty_strategy.canonical import require_current_cache

BASE = Path('reports/risk-balance-research-v1/etf-l4-sma40')
SWING = Path('reports/combined-50-50-5l-virtual50l-4x-rate14/swing')
SOURCE = Path('reports/full')
START = pd.Timestamp('2023-05-02', tz='Asia/Kolkata')
END = pd.Timestamp('2026-09-01', tz='Asia/Kolkata')


def prepare(out, cfg):
    cache = out/'prepared'
    cache.mkdir(parents=True, exist_ok=True)
    coverage = pd.read_csv(SOURCE/'coverage.csv')
    symbols = coverage.loc[coverage.entry_signals_quality_reversion.gt(0), 'symbol']
    paths, books = {}, {}
    for symbol in symbols:
        path = cache/f'{symbol}.parquet'
        if not path.exists():
            frame = pd.read_parquet(SOURCE/'execution/quality_reversion'/f'{symbol}.parquet', columns=SR_COLUMNS)
            frame = frame.loc[frame.timestamp.ge(START) & frame.timestamp.lt(END)].reset_index(drop=True)
            if not frame.buy.any():
                continue
            _, sessions = np.unique(frame.timestamp.dt.date, return_inverse=True)
            keep = np.zeros(len(frame), dtype=bool)
            first = np.r_[0, np.flatnonzero(np.diff(sessions))+1]
            last = np.r_[first[1:]-1, len(frame)-1]
            keep[first] = True
            keep[last] = True
            for index in np.flatnonzero(frame.buy.to_numpy()):
                stop = np.searchsorted(sessions, sessions[index]+cfg.max_holding_sessions, side='right')
                keep[index:stop] = True
            frame.loc[keep].to_parquet(path, index=False)
            print(f'Cached {symbol}: {keep.sum():,}/{len(frame):,} bars', flush=True)
        paths[symbol] = path
        books[symbol] = load_level_book(SOURCE/f'levels-{symbol}.csv')
    return paths, books


def streams(paths):
    return {s: iter(parquet_rows(p, START, END)) for s, p in paths.items()}


def clock(sessions):
    for date in sessions[(sessions >= START.tz_localize(None)) & (sessions < END.tz_localize(None))]:
        for minute in ('09:15', '15:29'):
            stamp = pd.Timestamp(f'{date.date()} {minute}', tz='Asia/Kolkata')
            yield (stamp, 0., 0., 0., 0., 0., False, False, np.nan, 0., False, np.nan, np.nan)


def save_json(path, value):
    path.write_text(json.dumps(value, indent=2, default=str, allow_nan=False)+'\n')


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--out', default='reports/shared-capital-sma40-v1')
    parser.add_argument('--allow-legacy-data', action='store_true', help='Explicitly reproduce archived non-canonical cached experiments; never the default')
    parser.add_argument('--stretch-grid', action='store_true', help='Swing-only hourly EMA20/ATR14 veto research')
    parser.add_argument('--etf-mtf-approved', help='Current CSV ETF margin sensitivity, not historical Zerodha simulation')
    parser.add_argument('--mstock-approved', help='Current m.Stock funding/exposure CSV and published-current cost schedule')
    parser.add_argument('--mstock-no-strategy-ceiling', action='store_true', help='Use broker funding limits without the strategy 4x ceiling')
    parser.add_argument('--mstock-virtual-capital', type=float, default=5000000., help='Shared virtual sizing reference for m.Stock research')
    args = parser.parse_args()
    if not args.allow_legacy_data:
        require_current_cache(SOURCE)
    if not np.isfinite(args.mstock_virtual_capital) or args.mstock_virtual_capital <= 0:
        parser.error('--mstock-virtual-capital must be finite and positive')
    if args.mstock_no_strategy_ceiling and not args.mstock_approved:
        parser.error('--mstock-no-strategy-ceiling requires --mstock-approved')
    if args.mstock_approved and (args.etf_mtf_approved or args.stretch_grid):
        parser.error('Run m.Stock separately from the Zerodha snapshot and stretch grid')
    out = Path(args.out)
    out.mkdir(parents=True, exist_ok=True)
    metadata = json.loads((SWING/'metadata.json').read_text())
    cfg, settings = Config(**metadata['config']), SRSettings(**metadata['settings'])
    policy = ExitPolicy('support_only', support_exit=True)
    paths, books = prepare(Path('reports/shared-capital-sma40-v1') if args.stretch_grid or args.etf_mtf_approved or args.mstock_approved else out, cfg)
    mtf = dict(virtual_capital=2500000., leverage=4., annual_rate=.14, risk_fraction=.1)
    print('Checking isolated swing replay...', flush=True)
    control, trades, curve, _, _ = simulate_sr(streams(paths), books, cfg, settings, policy, mtf=mtf)
    original = SWING/'quality_reversion/support_only'
    expected = json.loads((original/'summary.json').read_text())
    for key in ('final_equity', 'interest_paid', 'trades'):
        if not np.isclose(control[key], expected[key], rtol=1e-9, atol=1e-5):
            raise ValueError(f'Control mismatch {key}: {control[key]} != {expected[key]}')
    prior = pd.read_csv(original/'trades.csv')
    for key in ('symbol', 'quantity', 'entry_time', 'exit_time'):
        if trades[key].astype(str).tolist() != prior[key].astype(str).tolist():
            raise ValueError(f'Control trade mismatch: {key}')
    save_json(out/'cache-validation.json', dict(status='matched', control=control, candidate_symbols=len(paths)))
    print('Control matched original trades, equity and interest.', flush=True)
    em = json.loads((BASE/'etf/metadata.json').read_text())
    data = Path(em['config']['data'])
    frames = {s: validate_daily(pd.read_csv(data/s/'daily.csv')) for s in em['hashes'] if s != 'NIFTY500'}
    sessions = validate_daily(pd.read_csv(data/'NIFTY500/daily.csv')).index.union(pd.DatetimeIndex(['2020-08-10'])).sort_values()
    scores = pd.read_csv(BASE/'etf/scores.csv')
    etf_control = SharedETF(frames, scores, sessions)
    check, _, check_curve, _, _ = simulate_sr({'__ETF_CLOCK__': iter(clock(sessions))}, {}, cfg,
        settings, policy, mtf=mtf, shared=etf_control)
    prior_etf = json.loads((BASE/'etf/summary.json').read_text())
    end_charge = max(0., -float(check_curve.cash.iloc[-1]))*.14/(365+.14)
    if (len(etf_control.trades) != prior_etf['trades'] or
            not np.isclose(sum(t['pnl'] for t in etf_control.trades), prior_etf['trading_pnl_before_interest'], atol=.001) or
            not np.isclose(float(check_curve.equity.iloc[-1])+end_charge, prior_etf['final_equity'], atol=.001)):
        raise ValueError('Isolated ETF control mismatch')
    save_json(out/'etf-cache-validation.json', dict(status='matched', trades=len(etf_control.trades),
        final_equity=float(check_curve.equity.iloc[-1]), additional_final_day_interest=end_charge,
        note='Shared simulator charges interest through the final calendar day; old ETF report stops at its start.'))
    rows = [dict(test='isolated_baseline', **json.loads((BASE/'summary.json').read_text()))]
    variants = [(5000000., 'shared-50l', None), (10000000., 'shared-1cr', None)]
    margins, approval_metadata = None, None
    mstock_margins, mstock_limits, mstock_approved = None, None, set()
    if args.etf_mtf_approved:
        from nifty_strategy.mtf_eligibility import etf_margin_snapshot
        margins, approval = etf_margin_snapshot(args.etf_mtf_approved, frames)
        approval.to_csv(out/'etf-mtf-mapping.csv', index=False)
        shutil.copyfile(args.etf_mtf_approved, out/'approved-securities-source.csv')
        approval_metadata = dict(source=str(Path(args.etf_mtf_approved).resolve()),
            sha256=hashlib.sha256(Path(args.etf_mtf_approved).read_bytes()).hexdigest(),
            approved_etfs=int(approval.approved_in_supplied_snapshot.sum()),
            cash_only_etfs=int((~approval.approved_in_supplied_snapshot).sum()),
            historical_schedule=False, scope='ETF-only static margin sensitivity',
            missing_policy='cash-only, keep ranking unchanged',
            margin_model='sum(swing marked value / 4 + ETF marked value * effective contribution) <= real NAV',
            interest_and_settlement='Original 14% interest and immediate sale-credit model unchanged; NOT actual Zerodha accounting')
        save_json(out/'approval-source.json', approval_metadata)
        variants = [(5000000., 'shared-50l-etf-approved', None)]
        rows = [dict(test='preferred-blanket4x', **json.loads(Path('reports/shared-capital-sma40-v1/shared-50l/summary.json').read_text()))]
    if args.mstock_approved:
        from nifty_strategy.mstock_costs import mstock_snapshot, MStockCosts
        symbols = list(dict.fromkeys(metadata['included_symbols']+list(frames)))
        mstock_margins, mstock_limits, mapping = mstock_snapshot(args.mstock_approved, symbols,
            ceiling=float('inf') if args.mstock_no_strategy_ceiling else 4.)
        mstock_approved = set(mapping.loc[mapping.approved, 'symbol'])
        mapping.to_csv(out/'mstock-security-mapping.csv', index=False)
        mapping[mapping.symbol.isin(frames)].to_csv(out/'etf-mtf-mapping.csv', index=False)
        margins = {s: mstock_margins[s] for s in frames}
        shutil.copyfile(args.mstock_approved, out/'approved-securities-source.csv')
        approval_metadata = dict(source=str(Path(args.mstock_approved).resolve()),
            sha256=hashlib.sha256(Path(args.mstock_approved).read_bytes()).hexdigest(),
            historical_schedule=False, broker='m.Stock', scope='ETF-only and all-securities current-snapshot sensitivities',
            approved_etfs=int(mapping.loc[mapping.symbol.isin(frames), 'approved'].sum()),
            cash_only_etfs=int((~mapping.loc[mapping.symbol.isin(frames), 'approved']).sum()),
            missing_policy='cash-only, no guessed aliases', exposure_interpretation='CSV cap applied to gross position value',
            interest='Daily whole-account modeled funded debit: <=25l 0.0411%, <=5cr 0.0274%, >5cr 0.0246%',
            costs='Published-current fee schedule, itemized; legacy 12bps remains sizing cushion only, not charged',
            limitations='Net-debit funding proxy; not verified per-lot funded principal, PSNs, settlements, historical eligibility or historical tariff')
        save_json(out/'approval-source.json', approval_metadata)
        variants = [(args.mstock_virtual_capital, 'mstock-etf-scope', None), (args.mstock_virtual_capital, 'mstock-all-securities', None)]
        if args.mstock_no_strategy_ceiling:
            mtf['leverage'] = max(1./fraction for fraction in mstock_margins.values())
            variants = [(args.mstock_virtual_capital, 'mstock-all-securities-no-strategy-ceiling', None)]
            approval_metadata.update(strategy_leverage_ceiling=None,
                accounting_leverage_basis=mtf['leverage'], scope='All securities, broker funding limits only')
            save_json(out/'approval-source.json', approval_metadata)
        rows = [dict(test='preferred-blanket4x', **json.loads(Path('reports/shared-capital-sma40-v1/shared-50l/summary.json').read_text())),
            dict(test='zerodha-etf-margin-only', **json.loads(Path('reports/shared-50l-zerodha-etf-margin-v1/shared-50l-etf-approved/summary.json').read_text()))]
    stretches, stretch_audit = {}, pd.DataFrame()
    if args.stretch_grid:
        from scripts.research_entry_stretch import prepare_stretches
        from nifty_strategy.entry_stretch import gated_rows
        stretches, stretch_audit = prepare_stretches(paths, out)
        variants = [(5000000., 'no-gate', None)]+[(5000000., f'stretch-{n:g}atr', n) for n in (1., 1.5, 2.)]
        rows = []
    for virtual, name, threshold in variants:
        run = out/name
        run.mkdir(exist_ok=True)
        broker = MStockCosts(mstock_approved) if args.mstock_approved else None
        strict = args.mstock_approved and name.startswith('mstock-all-securities')
        swing_margins = {s: mstock_margins[s] for s in paths} if strict else None
        swing_limits = {s: mstock_limits[s] for s in paths} if strict else None
        limits = {s: mstock_limits[s] for s in frames} if args.mstock_approved else None
        etf = SharedETF(frames, scores, sessions, leverage=mtf['leverage'], margin_fractions=margins, exposure_limits=limits, broker=broker)
        execution = streams(paths)
        if threshold is not None:
            execution = {s: gated_rows(iterator, stretches[s], threshold) for s, iterator in execution.items()}
        execution['__ETF_CLOCK__'] = iter(clock(sessions))
        print(f'Running {name}...', flush=True)
        summary, swing, curve, fills, audit = simulate_sr(execution, books, replace(cfg, initial_cash=500000.),
            settings, policy, mtf=dict(mtf, virtual_capital=virtual, annual_rate=None if broker else .14), shared=etf,
            broker=broker, swing_margins=swing_margins, swing_limits=swing_limits,
            progress=lambda message: print(message, flush=True))
        swing['strategy'] = 'swing'
        fills['strategy'] = 'swing'
        trades = pd.concat([swing, pd.DataFrame(etf.trades)], ignore_index=True)
        fills = pd.concat([fills, pd.DataFrame(etf.fills)], ignore_index=True)
        final = float(curve.equity.iloc[-1])
        if args.stretch_grid and threshold is None:
            preferred = json.loads(Path('reports/shared-capital-sma40-v1/shared-50l/summary.json').read_text())
            if not np.isclose(final, preferred['final_equity'], atol=.001, rtol=1e-10):
                raise ValueError('Preferred shared baseline replay mismatch')
        open_pnl = sum(etf.value(s)-p['cost'] for s, p in etf.positions.items())
        reconciliation = float(trades.pnl.sum()+open_pnl-summary['interest_paid']-(final-500000.))
        if abs(reconciliation) > .001:
            raise ValueError(f'Ledger failed reconciliation: {reconciliation}')
        dd = curve.equity/pd.concat([pd.Series([500000.]), curve.equity], ignore_index=True).cummax().iloc[1:].to_numpy()-1
        gains, losses = trades.loc[trades.pnl.gt(0), 'pnl'].sum(), -trades.loc[trades.pnl.lt(0), 'pnl'].sum()
        tail_count = max(1, int(np.ceil(len(trades)*.05)))
        summary.update(policy=name, initial_cash=500000., final_equity=final, total_return=final/500000.-1,
            cagr=(final/500000.)**(365.25/(pd.Timestamp('2026-08-31')-pd.Timestamp('2023-05-02')).days)-1,
            max_drawdown_daily=float(dd.min()), trades=len(trades), win_rate=float(trades.pnl.gt(0).mean()),
            profit_factor=float(gains/losses) if losses else None, total_transaction_fees=float(fills.fees.sum()),
            trading_pnl_before_interest=float(trades.pnl.sum()), open_unrealized_pnl=float(open_pnl),
            ledger_reconciliation_error=reconciliation, virtual_capital=virtual,
            swing_trades=len(swing), etf_trades=len(etf.trades),
            average_daily_gross_exposure=float(((curve.equity-curve.cash)/curve.equity).mean()),
            peak_borrowing=float((-curve.cash).clip(lower=0).max()),
            positive_cash_days=int(curve.cash.gt(0).sum()), shared_cash=True,
            expectancy_pnl=float(trades.pnl.mean()), worst_trade_pnl=float(trades.pnl.min()),
            tail_5pct_count=tail_count, tail_5pct_mean_pnl=float(trades.pnl.nsmallest(tail_count).mean()),
            mean_net_bps=float(trades.return_bps.mean()),
            mean_holding_calendar_days=float(trades.holding_calendar_days.mean()),
            execution_model='mixed_minute_swing_daily_etf_proxy', live_ready=False,
            max_drawdown_daily_marks=float(dd.min()))
        if approval_metadata:
            summary.update(etf_approval_snapshot=approval_metadata,
                research_status='current_snapshot_broker_sensitivity_not_historical_broker_replication')
        if broker:
            charges = pd.DataFrame(broker.items)
            if not np.isclose(charges.total.sum(), fills.fees.sum(), rtol=1e-10, atol=.001):
                raise ValueError('Itemized fees do not reconcile to fills')
            charges.to_csv(run/'charge-breakdown.csv', index=False)
            summary.update(charge_totals={k: float(charges[k].sum()) for k in (
                'brokerage', 'exchange', 'sebi', 'stamp_duty', 'stt', 'provisional_buy_tax_refund', 'dp', 'pledge', 'ipft', 'gst')},
                funding_scope='all securities' if strict else 'ETF-only; swing funding remains assumed 4x',
                interest_daily_rates=[.000411, .000274, .000246])
        if args.stretch_grid:
            blocked = (~np.isfinite(stretch_audit.stretch) | stretch_audit.stretch.gt(threshold)) if threshold is not None else pd.Series(False, index=stretch_audit.index)
            summary.update(entry_stretch_threshold_atr=threshold,
                candidate_signals=len(stretch_audit), candidate_signals_vetoed=int(blocked.sum()),
                missing_stretch_signals=int(stretch_audit.stretch.isna().sum()),
                entry_stretch_rule='last completed hourly (close - EMA20) / Wilder ATR14 <= threshold')
        summary['swing_mean_return_initial_risk'] = summary.pop('mean_return_initial_risk')
        summary['swing_mean_holding_sessions'] = summary.pop('mean_holding_sessions')
        summary['average_sampled_gross_exposure'] = summary.pop('average_gross_exposure')
        summary.pop('capital_session_days')
        save_json(run/'summary.json', summary)
        save_json(run/'metadata.json', dict(status='complete', research_status='daily_etf_proxy',
            config=dict(initial_cash=500000., virtual_capital=virtual, leverage=mtf['leverage'], annual_rate=None if broker else .14,
                strategy_leverage_ceiling=None if args.mstock_no_strategy_ceiling else 4.,
                swing_risk_per_trade=.024, swing_position_fraction=.4, swing_aggregate_real_risk=.1,
                etf_sizing=f'{mtf["leverage"]:g} * shared real NAV / 6', priority='all exits, ETF entries, swing entries',
                swing_entry_stretch_threshold_atr=threshold),
            etf_approval_snapshot=approval_metadata,
            broker_costs=summary.get('charge_totals'), funding_scope=summary.get('funding_scope'),
            caveats=metadata['caveats']+['ETF daily open/close proxy; intraday ETF marks are stale until close.',
                ('Static current ETF margin snapshot; not historical approval, actual broker MTM, settled-cash or funded-principal accounting.'
                 if approval_metadata else 'Uniform ETF MTF eligibility assumed; no broker haircuts or settlement holds.'),
                'Virtual capital is a sizing reference, not available cash; one shared real ledger.',
                'Swing aggregate stop risk capped at 10% of shared NAV; ETF monthly stops not subject to this cap.'],
            reused_swing=str(SOURCE.resolve()), reused_etf_scores=str((BASE/'etf/scores.csv').resolve())))
        trades.to_csv(run/'trades.csv', index=False)
        curve.to_csv(run/'equity.csv', index=False)
        fills.to_csv(run/'fills.csv', index=False)
        audit.to_csv(run/'swing-decisions.csv', index=False)
        pd.DataFrame(etf.decisions).to_csv(run/'etf-decisions.csv', index=False)
        pd.DataFrame([dict(symbol=s, **p, mark=etf.marks[s]) for s, p in etf.positions.items()]).to_csv(run/'open-holdings.csv', index=False)
        rows.append(dict(test=name, **summary))
        print(f'{name}: equity {final:,.2f}, return {summary["total_return"]:.2%}, daily DD {dd.min():.2%}', flush=True)
    pd.DataFrame(rows).to_csv(out/'comparison.csv', index=False)
    print(f'Results: {out.resolve()}/comparison.csv', flush=True)


if __name__ == '__main__':
    main()
