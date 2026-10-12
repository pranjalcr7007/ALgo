"""Strict support-bounce research using the preceding daily pullback feature cache."""
import argparse
from pathlib import Path
import sys

import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from scripts.backtest_qa_stretch import dump, fingerprint, START, END
from nifty_strategy.daily_pullback import simulate
from nifty_strategy.support_pullback import decisions
from nifty_strategy.rupeezy_costs import RupeezyCosts


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--source', type=Path, default=Path('reports/daily-pullback-cash-484stocks-2023-2026-v2'))
    parser.add_argument('--out', type=Path, required=True)
    parser.add_argument('--confirmation', choices=['strict', 'support_bounce'], default='strict')
    args = parser.parse_args()
    args.out.mkdir(parents=True, exist_ok=False)
    (args.out/'daily').mkdir()
    session_file = Path('reports/qa-stretch-2atr-rupeezy-trader-exclude-four-etfs-2023-2026-v1/etf-NIFTYBEES.csv')
    sessions = pd.DatetimeIndex(pd.to_datetime(pd.read_csv(session_file).date))
    sessions = sessions[(sessions>=START.tz_localize(None).normalize()) & (sessions<END.tz_localize(None))]
    metadata = dict(status='running', strategy='strict_support_pullback_cash_only',
        source=str(args.source.resolve()), start=str(START), end=str(END),
        config=dict(initial_cash=500000, risk_real_nav=.01, position_cap_real_nav=.1,
            max_entry_stop_distance=.08, min_entry_net_reward_risk=2, monthly_entry_limit=2,
            min_support_reactions=3, reaction_bounce_atr=1.5, reaction_window_sessions=10,
            reaction_separation_sessions=10, pivot_confirmation_bars=3, support_lookback_sessions=252,
            last_reaction_max_age_sessions=60, cluster_full_diameter_atr=.5, zone_half_width_atr=.25,
            support_proximity_atr=.1, setup_expiry_sessions=3 if args.confirmation == 'strict' else 5,
            min_confirmation_volume_ratio=1.5 if args.confirmation == 'strict' else 1.2,
            min_confirmation_close_location=.75 if args.confirmation == 'strict' else .65,
            confirmation=args.confirmation, max_hold_sessions=60),
        caveats=['Independent research; does not modify the preferred combined strategy.',
            'Cash only and daily OHLC execution proxy with conservative stop-first ambiguity.',
            'At most two successful purchases per calendar month, not a guarantee of one or two natural signals.',
            'Monthly quota and all scoring use current/past information, not the best future trade of each month.',
            'Existing cached complete daily bars and quarterly veto reused; earlier pre-run candles absent from this cache.',
            'Current universe, incomplete-session filtering, unverified corporate actions and modeled quarterly availability remain limitations.',
            'Daily-mark drawdown may understate intraday loss; gaps can exceed the 8% entry-distance limit.',
            'Repeatedly studied development period, not unseen out-of-sample validation.'],
        code_hashes=fingerprint([Path(__file__), Path('nifty_strategy/support_pullback.py'),
            Path('nifty_strategy/daily_pullback.py'), Path('nifty_strategy/support_resistance.py'),
            Path('nifty_strategy/rupeezy_costs.py'), Path('nifty_strategy/zerodha_costs.py'),
            Path('nifty_strategy/mstock_costs.py'), session_file, args.source/'metadata.json']))
    dump(args.out/'metadata.json', metadata)
    frames, coverage, hashes = {}, [], {}
    paths = sorted((args.source/'daily').glob('*.parquet'))
    if len(paths) != 484:
        raise ValueError('Expected full 484-stock daily cache')
    for i, path in enumerate(paths, 1):
        daily = pd.read_parquet(path)
        features = decisions(daily, args.confirmation)
        raw = features.buy.copy()
        features['buy'] &= features.entry_fundamental_ok
        coverage.append(dict(symbol=path.stem, support_setups=int(features.setup.sum()),
            raw_confirmations=int(raw.sum()), pre_quota_candidates=int(features.buy.sum()),
            vetoed_signals=int((raw & ~features.buy).sum()),
            skipped_checks=int((raw & features.entry_fundamental_status.eq('skipped_missing')).sum()),
            **features.attrs['gate_funnel']))
        frames[path.stem] = features
        features.to_parquet(args.out/'daily'/path.name, compression='zstd')
        hashes[path.stem] = fingerprint([path])
        if i % 50 == 0:
            print(f'{i}/{len(paths)} cached stocks analyzed', flush=True)
    pd.DataFrame(coverage).to_csv(args.out/'signal-coverage.csv', index=False)
    dump(args.out/'source-hashes.json', hashes)
    all_signals = pd.concat([f.loc[f.buy].assign(symbol=s) for s,f in frames.items()])
    all_signals.to_csv(args.out/'candidate-signals.csv', index_label='signal_date')
    broker = RupeezyCosts(set(), {}, 'trader')
    summary, trades, equity, audit = simulate(frames, sessions, broker, monthly_entry_limit=2,
        min_reward_risk=2, strategy_name='strict_support_pullback')
    trades.to_csv(args.out/'trades.csv', index=False)
    equity.to_csv(args.out/'equity.csv', index=False)
    audit.to_csv(args.out/'decisions.csv', index=False)
    pd.DataFrame(broker.items).to_csv(args.out/'charges.csv', index=False)
    if len(trades):
        months = pd.to_datetime(trades.entry_time, utc=True).dt.tz_convert('Asia/Kolkata').dt.strftime('%Y-%m')
        counts = months.value_counts()
        if counts.max() > 2:
            raise ValueError('Monthly quota violated')
    dump(args.out/'summary.json', summary)
    pd.DataFrame([summary]).to_csv(args.out/'comparison.csv', index=False)
    metadata['status'] = 'complete'
    dump(args.out/'metadata.json', metadata)
    print(f"Final equity {summary['final_equity']:,.2f}; return {summary['total_return']:.2%}; trades {summary['trades']}")


if __name__ == '__main__':
    main()
