"""Daily momentum experiment using existing raw minute execution caches."""
import argparse
from dataclasses import asdict
import hashlib
import json
from pathlib import Path
import sys
import time

import pandas as pd
import pyarrow.parquet as pq

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from nifty_strategy.config import Config
from nifty_strategy.momentum import MomentumSettings, daily_features, momentum_rows, rank_candidates
from nifty_strategy.sr_backtest import ExitPolicy, simulate_sr
from nifty_strategy.strategy import OHLCV, TZ, resample_closed
from nifty_strategy.support_resistance import LevelBook, SRSettings
from nifty_strategy.transcript_momentum import transcript_features, transcript_rows
from nifty_strategy.ema5_reversal import ema5_features, ema5_rows


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--config', default='config/momentum-daily-v1.json')
    parser.add_argument('--prepared-from', default='reports/full')
    parser.add_argument('--start', default='2025-08-01')
    parser.add_argument('--end', default='2026-08-31')
    parser.add_argument('--warmup-days', type=int, default=550)
    parser.add_argument('--symbols', help='Workflow smoke test only; changes the ranking universe')
    parser.add_argument('--own-capital', type=float, default=200000)
    parser.add_argument('--virtual-capital', type=float, default=2000000)
    parser.add_argument('--leverage', type=float, default=4)
    parser.add_argument('--annual-rate', type=float, default=.10)
    parser.add_argument('--portfolio-risk', type=float, default=.10)
    parser.add_argument('--risk-per-trade', type=float, default=.024)
    parser.add_argument('--max-position-fraction', type=float, default=.40)
    parser.add_argument('--unleveraged', action='store_true')
    parser.add_argument('--out', required=True)
    parser.add_argument('--transcript', action='store_true', help='Daily Porwal transcript approximation, not the earlier momentum system')
    parser.add_argument('--ema5', action='store_true', help='Long-only 15-minute 5 EMA alert-candle breakout')
    args = parser.parse_args()
    if args.ema5 and args.transcript:
        parser.error('Select only one experiment')
    strategy = MomentumSettings(**json.loads(Path(args.config).read_text()))
    start = pd.Timestamp(args.start, tz=TZ)
    end = pd.Timestamp(args.end, tz=TZ)+pd.Timedelta(days=1)
    warmup = start-pd.Timedelta(days=args.warmup_days)
    if start >= end or args.warmup_days < 400:
        parser.error('Invalid dates or insufficient warmup; use at least 400 calendar days')
    if (not 0 < args.virtual_capital < float('inf') or not 1 <= args.leverage < float('inf')
            or not 0 <= args.annual_rate < float('inf') or not 0 < args.portfolio_risk <= 1):
        parser.error('Invalid funding or risk parameters')
    source = Path(args.prepared_from)
    prior = json.loads((source/'metadata.json').read_text())
    if prior.get('status') != 'complete':
        parser.error('Source preparation must be complete')
    prior_args = prior['arguments']
    if (pd.Timestamp(prior_args['start'], tz=TZ) > warmup
            or pd.Timestamp(prior_args['end'], tz=TZ)+pd.Timedelta(days=1) < end):
        parser.error('Prepared source must cover the warmup and entire requested window')
    screens = prior.get('fundamental_screens', ['none'])
    raw_dir = source/'execution'
    if len(screens) > 1 or screens[0] != 'none':
        raw_dir /= screens[0]
    symbols = prior['included_symbols']
    if args.symbols:
        chosen = {s.strip() for s in args.symbols.split(',')}
        if not chosen.issubset(symbols):
            parser.error('Unknown selected symbols')
        symbols = sorted(chosen)
    cfg = Config(fundamentals_enabled=False, fundamental_screen='none',
                 initial_cash=args.own_capital, risk_per_trade=args.risk_per_trade,
                 max_position_fraction=args.max_position_fraction, max_positions=10,
                 stop_loss_pct=.02 if args.transcript else strategy.stop_loss_pct, target_pct=strategy.partial_target_pct,
                 trailing_stop_enabled=False, trend_exit=False,
                 max_holding_sessions=strategy.max_holding_sessions)
    mtf = None if args.unleveraged else dict(virtual_capital=args.virtual_capital,
               leverage=args.leverage, annual_rate=args.annual_rate, risk_fraction=args.portfolio_risk)
    out = Path(args.out)
    out.mkdir(parents=True, exist_ok=False)
    root = Path(__file__).resolve().parents[1]
    files = [Path(__file__).resolve(), root/'nifty_strategy/momentum.py', root/'nifty_strategy/transcript_momentum.py', root/'nifty_strategy/ema5_reversal.py',
             root/'nifty_strategy/sr_backtest.py', root/'scripts/research_sr_exits.py',
             root/'nifty_strategy/strategy.py', root/'nifty_strategy/indicators.py', root/'nifty_strategy/config.py']
    metadata = dict(status='running', strategy='porwal_transcript_daily_v1' if args.transcript else 'momentum_daily_v1', settings=asdict(strategy),
                    execution_config=asdict(cfg), mtf=mtf, arguments=vars(args),
                    raw_preparation=str(source.resolve()), included_symbols=symbols,
                    raw_source_metadata_sha256=hashlib.sha256((source/'metadata.json').read_bytes()).hexdigest(),
                    source_sha256={str(p.relative_to(root)): hashlib.sha256(p.read_bytes()).hexdigest() for p in files},
                    caveats=[
                        'Current universe and unverified corporate actions; development evidence, not fresh holdout.',
                        'Uses raw OHLCV only; cached swing buy flags, quarterly veto and support zones are ignored.',
                        'Relative strength is a cross-sectional 63-session return rank, not index-relative strength.',
                        'Qualitative report translated into predeclared rules; no claim of an exact named-trader system.',
                        'Only complete 375-minute regular sessions supply daily indicators.',
                        'No ADX/MACD/divergence/VCP/exhaustion filters or forced relative-strength rotation in v1.',
                        'Configured friction approximations; MTF eligibility, stock haircuts, circuit and exit liquidity omitted.',
                        'EOD net borrowing accrues daily interest including weekends; same-day funding charges omitted.',
                        'Maintenance checks at observed opens; marked leverage can cross the limit before liquidation.',
                        'No minimum entry-size floor; previous-minute entry volume cap may yield small positions.',
                    ])
    (out/'metadata.json').write_text(json.dumps(metadata, indent=2))
    if args.transcript:
        metadata['settings'] = dict(sma_exit=10, sma_fast=50, sma_slow=200,
                                   slope_sessions=20, breakout_sessions=252,
                                   average_turnover_sessions=10, minimum_average_turnover=1e9,
                                   hard_stop=.02, failed_follow_through='First completed entry session closes below entry and prior close',
                                   fixed_target=None, partial_profit=None, breakeven_stop=None,
                                   imposed_holding_cap=strategy.max_holding_sessions)
        metadata['caveats'] = [c for c in metadata['caveats'] if 'Relative strength is' not in c]
        metadata['caveats'] += [
            'Approximation of user-supplied transcript, not verified complete personal trading system.',
            'No benchmark-relative strength, sector rotation, F&O exclusion, VCP recognition or market-breadth gate.',
            'Simple 50/200-day template and fresh 252-session-high close; 20-session SMA200 slope is an explicit assumption.',
            'Average daily close*volume over ten sessions is turnover proxy; no RVOL2 or top-percentile gate.',
            'No fixed target, partial profit, or automatic breakeven; execution_config target is an unused engine compatibility field.',
            'SMA10 chosen instead of subjective angle-dependent SMA5/10; first-entry-session failure is an explicit interpretation.',
            'A 60-session administrative holding cap remains; transcript specifies no numerical cap.',
            'Account sizing/leverage follow the user comparison profile, not the speaker personal allocation rules.',
        ]
        (out/'metadata.json').write_text(json.dumps(metadata, indent=2))
    if args.ema5:
        metadata['strategy'] = 'ema5_long_intraday_v1'
        metadata['settings'] = dict(timeframe_minutes=15, ema_period=5, detached='high < EMA5',
                                   trigger_buffer_bps=1, stop='alert candle low', target_R=3,
                                   alert_valid_minutes=15, last_entry='before 15:00', square_off='15:20',
                                   max_account_entries_per_day=4)
        metadata['caveats'] = [
            'Long-only mirrored 15-minute interpretation; the transcript short 5-minute leg is not simulated.',
            'No options/index derivatives; tests the setup on the same 500 cash-stock universe.',
            'Completed alert candle must have its entire high below EMA5; buy on subsequent trigger break.',
            'Latest completed candle replaces or cancels the alert; alerts expire after one next bar and never carry overnight.',
            'Target fixed at 3R and one-basis-point trigger buffer are explicit assumptions; no adaptive trailing.',
            'Gap/range discretionary size boosts omitted; same user sizing and real-account caps apply.',
            'Intraminute trigger time is unknown; entries are labelled by minute start, size uses pre-minute marks/volume.',
            'Stop-first entry-bar ambiguity is conservative; a low before the entry trigger may be counted as a stop.',
            'Simultaneous candidate priority uses completed alert turnover; no look-ahead to full trigger-minute volume.',
            'Source current-universe snapshot and corporate-action consistency remain unverified.',
            'Approximate friction retained; spreads, intraday margin eligibility, circuits and exit liquidity omitted.',
            'Funding profile retained for comparison; end-of-day interest model omits actual broker intraday charges.',
            'Execution config percentage stop/target and daily momentum settings are unused compatibility fields in this mode.',
        ]
        (out/'metadata.json').write_text(json.dumps(metadata, indent=2))
    began = time.monotonic()
    frames, coverage = [], []
    for number, symbol in enumerate(symbols, 1):
        path = raw_dir/f'{symbol}.parquet'
        minutes = pq.read_table(path, columns=['timestamp', *OHLCV],
                               filters=[('timestamp', '>=', warmup.to_pydatetime()),
                                        ('timestamp', '<', end.to_pydatetime())]).to_pandas()
        minutes = minutes.set_index('timestamp').sort_index()
        daily = resample_closed(minutes, 15 if args.ema5 else 375)
        features = (ema5_features(daily) if args.ema5 else transcript_features(daily) if args.transcript else daily_features(daily, strategy)).reset_index()
        if args.ema5:
            features = features.loc[features.timestamp.ge(start-pd.Timedelta(days=1))]
        features['symbol'] = symbol
        frames.append(features)
        coverage.append(dict(symbol=symbol, minute_rows=len(minutes), complete_sessions=len(daily),
                             first=str(minutes.index.min()), last=str(minutes.index.max())))
        if number % 25 == 0 or number == len(symbols):
            print(f'Daily features {number}/{len(symbols)}; {(time.monotonic()-began)/60:.1f} minutes', flush=True)
    ledger = pd.concat(frames, ignore_index=True)
    if not args.transcript and not args.ema5:
        ledger = rank_candidates(ledger, strategy)
    if args.ema5:
        ledger['buy'] = ledger.alert
    ledger.to_parquet(out/'daily_features.parquet', index=False)
    pd.DataFrame(coverage).to_csv(out/'coverage.csv', index=False)
    candidates = ledger.loc[ledger.buy & ledger.timestamp.ge(start-pd.Timedelta(days=10)) & ledger.timestamp.lt(end)]
    candidates.to_csv(out/'candidate_signals.csv', index=False)
    groups = {s: part for s, part in ledger.groupby('symbol', sort=False)}
    for symbol in symbols:
        groups.setdefault(symbol, ledger.iloc[:0])
    streams = {s: (ema5_rows(raw_dir/f'{s}.parquet', groups[s].set_index('timestamp'), start, end) if args.ema5 else transcript_rows(raw_dir/f'{s}.parquet', groups[s].set_index('timestamp'), start, end)
                   if args.transcript else momentum_rows(raw_dir/f'{s}.parquet', groups[s], start, end)) for s in symbols}
    print(f'Portfolio replay; {len(candidates)} candidate signals (includes pre-start boundary signals)', flush=True)
    summary, trades, curve, fills, audit = simulate_sr(
        streams, {s: LevelBook() for s in symbols}, cfg, SRSettings(), ExitPolicy('ema5_long_intraday' if args.ema5 else 'porwal_transcript_daily' if args.transcript else 'momentum_daily'),
        mtf=mtf, momentum=dict(partial_fraction=strategy.partial_fraction, breakeven_gain=strategy.breakeven_gain, transcript=args.transcript, ema5=args.ema5),
        progress=lambda message: print(message, flush=True))
    (out/'summary.json').write_text(json.dumps(summary, indent=2, allow_nan=False))
    for name, data in [('trades', trades), ('equity', curve), ('fills', fills), ('decisions', audit)]:
        data.to_csv(out/f'{name}.csv', index=False)
    pd.DataFrame([summary]).to_csv(out/'comparison.csv', index=False)
    metadata.update(status='complete', elapsed_seconds=time.monotonic()-began)
    (out/'metadata.json').write_text(json.dumps(metadata, indent=2))
    print(f"Return {summary['total_return']:.2%}; drawdown {summary['max_drawdown_minute_marks']:.2%}; trades {summary['trades']}", flush=True)
    print(f'Results: {out.resolve()}/comparison.csv', flush=True)


if __name__ == '__main__':
    main()
