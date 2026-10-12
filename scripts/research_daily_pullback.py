"""Cash-only daily recovery research using QA-qualified FYERS candles and repairs."""
import argparse
from pathlib import Path
import sys

import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from scripts.backtest_qa_stretch import START, END, minutes, dump, fingerprint
from nifty_strategy.daily_pullback import decisions, simulate
from nifty_strategy.fundamental_screen import apply_screen, load_quarters
from nifty_strategy.rupeezy_costs import RupeezyCosts
from nifty_strategy.strategy import resample_closed, validate_minutes


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--out', type=Path, required=True)
    parser.add_argument('--symbols', nargs='*')
    args = parser.parse_args()
    out = args.out
    out.mkdir(parents=True, exist_ok=False)
    (out/'daily').mkdir()
    source = Path('reports/qa-stretch-2atr-rupeezy-trader-exclude-four-etfs-2023-2026-v1')
    qa = pd.read_csv(source/'stock-qa.csv')
    symbols = qa.loc[qa.status.eq('accepted'), 'symbol'].tolist()
    if args.symbols:
        if not set(args.symbols) <= set(symbols):
            raise ValueError('Requested symbol outside qualified universe')
        symbols = args.symbols
    sessions = pd.DatetimeIndex(pd.to_datetime(pd.read_csv(source/'etf-NIFTYBEES.csv').date))
    run_sessions = sessions[(sessions>=START.tz_localize(None).normalize()) & (sessions<END.tz_localize(None))]
    original = pd.read_csv('reports/qa-original-2atr-2023-2026-v1/stocks.csv')
    flagged = set(original.loc[original.raw_large_gap_flags.gt(0)|original.raw_invalid.gt(0)|original.raw_duplicates.gt(0), 'symbol'])
    quarters_path = Path('data/screener_historical_quarters.csv')
    quarters = load_quarters(quarters_path)
    metadata = dict(status='running', strategy='daily_pullback_cash_only', start=str(START), end=str(END),
        config=dict(initial_cash=500000, risk_per_trade_real_nav=.01, position_cap_real_nav=.1,
            max_positions=10, maximum_entry_stop_distance=.08, maximum_holding_sessions=60,
            setup_expiry_sessions=10, sma_mean=50, sma_trend=200, trend_slope_sessions=20,
            atr_period=14, discount_atr=2, stop_buffer_atr=.1, slippage_bps_per_side=5,
            volume_participation=.01, fundamental_screen='quality_reversion', max_age_days=180),
        caveats=['Below a historical mean is not proof of fundamental undervaluation.',
            'Independent research; preferred swing and ETF rules are unchanged. No leverage or averaging down.',
            'Daily OHLC execution proxy, not minute execution: next-session open, stop first if both barriers touched.',
            'Intraday exits are reported at session close; actual fill time is unknown.',
            'Only complete 375-minute daily bars used. Missing next-session bar cancels pending entry; existing marks may be stale.',
            'Holding clock and rolling indicators count complete observed sessions, not certified exchange sessions.',
            'Current universe and current frozen Rupeezy cash-delivery costs; unverified corporate actions.',
            'Existing quarterly veto skips missing/stale/incomplete records; historical ROE/ROCE/PE unavailable.',
            'Quarter availability is modeled and financial revisions are not proven point-in-time.',
            'Stop losses can gap beyond 8%; no circuit limits, bid/ask or exit-volume fill model.',
            'Sale proceeds reserved until next observed session; not settlement-certified.',
            'This period has been repeatedly researched, so it is not an unseen holdout.'],
        hashes=fingerprint([quarters_path, Path('nifty_strategy/daily_pullback.py'), Path(__file__),
            Path('nifty_strategy/rupeezy_costs.py'), Path('nifty_strategy/zerodha_costs.py'),
            Path('nifty_strategy/mstock_costs.py')]))
    dump(out/'metadata.json', metadata)
    frames, coverage, hashes = {}, [], {}
    for i, symbol in enumerate(symbols, 1):
        print(f'{i}/{len(symbols)} {symbol}: daily features', flush=True)
        frame, paths = minutes(symbol, symbol in flagged)
        clock = frame.index.hour*60+frame.index.minute
        frame = frame.loc[(clock>=555)&(clock<=929)&frame.index.normalize().tz_localize(None).isin(sessions)]
        frame = validate_minutes(frame)
        daily = resample_closed(frame, 375)
        features = decisions(daily)
        candidates = features.buy.copy()
        features = apply_screen(features, frame, quarters.loc[quarters.symbol.eq(symbol)],
                                'quality_reversion', max_age_days=180)
        selected = features.loc[(features.index>=START)&(features.index<END)].copy()
        candidates = candidates.loc[selected.index]
        coverage.append(dict(symbol=symbol, complete_daily_sessions=len(selected),
            expected_sessions=len(run_sessions), raw_confirmations=int(candidates.sum()),
            approved_signals=int(selected.buy.sum()),
            vetoed_signals=int((candidates & ~selected.buy).sum()),
            skipped_checks=int((candidates & selected.entry_fundamental_status.eq('skipped_missing')).sum())))
        hashes[symbol] = fingerprint(paths)
        selected.index = selected.index.normalize().tz_localize(None)
        selected.to_parquet(out/'daily'/f'{symbol}.parquet', compression='zstd')
        frames[symbol] = selected
    pd.DataFrame(coverage).to_csv(out/'signal-coverage.csv', index=False)
    dump(out/'source-hashes.json', hashes)
    broker = RupeezyCosts(set(), {}, 'trader')
    summary, trades, equity, audit = simulate(frames, run_sessions, broker)
    summary.update(universe_size=len(symbols), execution_model='daily_ohlc_cash_only')
    trades.to_csv(out/'trades.csv', index=False)
    equity.to_csv(out/'equity.csv', index=False)
    audit.to_csv(out/'decisions.csv', index=False)
    pd.DataFrame(broker.items).to_csv(out/'charges.csv', index=False)
    dump(out/'summary.json', summary)
    pd.DataFrame([summary]).to_csv(out/'comparison.csv', index=False)
    metadata['status'] = 'complete'
    dump(out/'metadata.json', metadata)
    print(f"Final equity {summary['final_equity']:,.2f}; return {summary['total_return']:.2%}", flush=True)


if __name__ == '__main__':
    main()
