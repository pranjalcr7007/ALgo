"""Standalone long-only stock research; cached FYERS plus repairs, no ETFs."""
import argparse
from dataclasses import replace
import hashlib
from pathlib import Path
import sys

import numpy as np
import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from scripts.backtest_qa_stretch import START, END, minutes, dump, fingerprint
from nifty_strategy.backtest import execution_frame
from nifty_strategy.config import load_config
from nifty_strategy.mean_reversion import decisions, potential_trade_rows
from nifty_strategy.strategy import validate_minutes
from nifty_strategy.rupeezy_costs import RupeezyCosts
from nifty_strategy.zerodha_costs import approval_snapshot
from nifty_strategy.sr_backtest import SR_COLUMNS, ExitPolicy, simulate_sr
from nifty_strategy.support_resistance import LevelBook, SRSettings
from scripts.research_sr_exits import parquet_rows


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--out', type=Path, required=True)
    parser.add_argument('--symbols', nargs='*')
    args = parser.parse_args()
    out = args.out
    out.mkdir(parents=True, exist_ok=False)
    (out/'execution').mkdir()
    source = Path('reports/qa-stretch-2atr-rupeezy-trader-exclude-four-etfs-2023-2026-v1')
    qa = pd.read_csv(source/'stock-qa.csv')
    included = qa.loc[qa.status.eq('accepted'), 'symbol'].tolist()
    if args.symbols:
        if not set(args.symbols) <= set(included):
            raise ValueError('Requested stock is outside the QA-qualified universe')
        included = args.symbols
    snapshot = Path('data/external/rupeezy-2026-10-05/approved.csv')
    approval = approval_snapshot(snapshot, included)
    margins = dict(zip(approval.symbol, approval.margin_fraction))
    broker = RupeezyCosts(set(approval.loc[approval.approved, 'symbol']), margins, 'trader')
    leverage = float(approval.effective_leverage.max())
    cfg = replace(load_config('config/support-only-quality-reversion.json'), initial_cash=500000.,
                  risk_per_trade=.024, max_position_fraction=.4, max_holding_sessions=1000000)
    metadata = dict(status='running', strategy='hourly_bollinger_long_only', start=str(START), end=str(END),
        universe=included, funding=dict(initial_cash=500000, virtual_capital=5000000, aggregate_stop_risk=.1),
        assumptions=['Long only: cash equities do not replicate crypto perpetual shorts.',
          'BB20 uses population standard deviation, multiplier 2; Wilder RSI/ADX/ATR periods 14.',
          'Full session-anchored 60-minute and 240-minute bars only; shortened final bars excluded.',
          'RSI4h >55, ADX1h >20, ADX4h >25, close1h below lower BB; next observed minute open.',
          'Entry-frozen stop: signal close minus 4.5 ATR; gap fills at observed open.',
          'Exit after completed hourly close above upper BB, next observed minute open; no fixed target or holding cap.',
          'No legacy fundamental gate, EMA stretch gate or support zones; this is a separate strategy.',
          'Current universe, current Rupeezy tariff and unverified corporate actions; not fresh holdout.',
          'No bid/ask, circuit limits or exit participation model; source QA does not prove market executability.'],
        source_strategy='/Users/pranjal007/.gemini/antigravity/brain/c8339600-5392-4b89-a0bf-7cd2f26e4ab9/MeanReversionStrategy.md',
        source_sha256={str(p): hashlib.sha256(p.read_bytes()).hexdigest() for p in [Path('nifty_strategy/mean_reversion.py'), Path('nifty_strategy/sr_backtest.py'), snapshot]})
    dump(out/'metadata.json', metadata)
    initial_qa = pd.read_csv('reports/qa-original-2atr-2023-2026-v1/stocks.csv')
    flagged = set(initial_qa.loc[initial_qa.raw_large_gap_flags.gt(0)|initial_qa.raw_invalid.gt(0)|initial_qa.raw_duplicates.gt(0), 'symbol'])
    session_frames = pd.read_csv(source/'etf-NIFTYBEES.csv')
    sessions = pd.DatetimeIndex(pd.to_datetime(session_frames.date))
    streams, books, records, hashes = {}, {}, [], {}
    for i, symbol in enumerate(included, 1):
        print(f'{i}/{len(included)} {symbol}', flush=True)
        frame, paths = minutes(symbol, symbol in flagged)
        clock = frame.index.hour*60+frame.index.minute
        frame = frame.loc[(clock>=555)&(clock<=929)&frame.index.normalize().tz_localize(None).isin(sessions)]
        frame = validate_minutes(frame)
        features = decisions(frame)
        hashes[symbol] = fingerprint(paths)
        run_features = features.loc[(features.index>=START)&(features.index<END)]
        records.append(dict(symbol=symbol, candidate_signals=int(run_features.buy.sum())))
        if not run_features.buy.any():
            continue
        execution = execution_frame(frame, features)
        # Map the frozen signal stop with the same causal availability as buy flags.
        positions = frame.index.searchsorted(features.index)
        valid = positions<len(frame)
        stop = features.loc[valid, 'stop_reference'].copy()
        stop.index = frame.index[positions[valid]]
        stop = stop.loc[~stop.index.duplicated(keep='last')]
        execution['hour_close'], execution['hour_low_pivot'] = np.nan, np.nan
        execution['stop_reference'] = execution.timestamp.map(stop)
        execution = execution.loc[(execution.timestamp>=START)&(execution.timestamp<END)]
        execution = execution.iloc[potential_trade_rows(execution)]
        path = out/'execution'/f'{symbol}.parquet'
        execution.to_parquet(path, index=False, compression='zstd', row_group_size=4096)
        streams[symbol] = parquet_rows(path, START, END, columns=SR_COLUMNS+['stop_reference'])
        books[symbol] = LevelBook()
    pd.DataFrame(records).to_csv(out/'signal-coverage.csv', index=False)
    dump(out/'source-hashes.json', hashes)
    if not streams:
        metadata.update(status='complete', no_signals=True)
        dump(out/'metadata.json', metadata)
        print('No entry signals')
        return
    # Keep accounting dates represented even when every stock is flat.
    def clock_rows():
        days = sessions[(sessions>=START.tz_localize(None))&(sessions<END.tz_localize(None))]
        for day in days:
            for offset in (555, 929):
                stamp = day.tz_localize('Asia/Kolkata')+pd.Timedelta(minutes=offset)
                yield (stamp, 1., 1., 1., 1., 0., False, False, np.nan, 0., False, np.nan, np.nan, np.nan)
    streams['__CLOCK__'] = clock_rows()
    books['__CLOCK__'] = LevelBook()
    summary, trades, equity, fills, audit = simulate_sr(streams, books, cfg, SRSettings(), ExitPolicy('mean_reversion'),
        mtf=dict(virtual_capital=5000000., leverage=leverage, annual_rate=broker.annual_rate*1.18, risk_fraction=.1),
        broker=broker, swing_margins=margins, mean_reversion=True,
        progress=lambda value: print(value, flush=True))
    trades.to_csv(out/'trades.csv', index=False)
    equity.to_csv(out/'equity.csv', index=False)
    fills.to_csv(out/'fills.csv', index=False)
    audit.to_csv(out/'decisions.csv', index=False)
    pd.DataFrame(broker.items).to_csv(out/'charges.csv', index=False)
    error = float(trades.pnl.sum()-summary['interest_paid']-(summary['final_equity']-cfg.initial_cash))
    if abs(error)>.001:
        raise ValueError(f'Accounting mismatch {error}')
    summary.update(ledger_reconciliation_error=error, live_ready=False, universe_size=len(included))
    dump(out/'summary.json', summary)
    pd.DataFrame([summary]).to_csv(out/'comparison.csv', index=False)
    metadata.update(status='complete')
    dump(out/'metadata.json', metadata)
    print(f"Final equity {summary['final_equity']:,.2f}, return {summary['total_return']:.2%}")


if __name__ == '__main__':
    main()
