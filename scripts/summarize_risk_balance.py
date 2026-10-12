"""Compare research candidates and disclose daily-mark stress limitations."""
import json
import sys
from pathlib import Path

import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from scripts.combine_strategy_reports import combine
from scripts.research_etf_sma_exits import interval_metrics

OUT = ROOT/'reports/risk-balance-research-v1'
ORIGINAL = ROOT/'reports/combined-50-50-5l-virtual50l-4x-rate14'
SWING = OUT/'swing-risk5-leverage2/quality_reversion/support_only'


def describe(name, path):
    summary = json.loads((path/'summary.json').read_text())
    equity = pd.read_csv(path/'equity.csv', index_col='date')
    equity.index = pd.to_datetime(equity.index)
    returns = equity.equity.pct_change().dropna()
    tail = returns.nsmallest(max(1, int(len(returns)*.05)))
    leverage = (equity.equity-equity.cash)/equity.equity
    later = interval_metrics(equity, pd.Timestamp('2026-01-01'), pd.Timestamp('2026-08-31'))
    ledgers = pd.read_csv(path/'trades.csv')
    fees = sum(s.get('total_transaction_fees', 0) for s in summary.get('sleeves', {}).values())
    # Swing summary fees are not currently aggregated; every swing position is closed.
    if 'strategy' in ledgers:
        fees += float(ledgers.loc[ledgers.strategy == 'swing', 'fees'].sum())
    return dict(policy=name, initial=summary['initial_cash'], final=summary['final_equity'],
                cagr=summary['cagr'], drawdown=summary['max_drawdown_daily_marks'],
                worst_day=float(returns.min()), daily_tail5_mean=float(tail.mean()),
                interest=summary['interest_paid'], fees=fees, trades=summary['trades'],
                worst_trade=float(ledgers.pnl.min()), funding_limit_exits=summary['margin_liquidations'],
                average_gross_equity=float(leverage.mean()), max_gross_equity=float(leverage.max()),
                stress_10pct_loss_fraction=float(leverage.max()*.10),
                stress_20pct_loss_fraction=float(leverage.max()*.20),
                later_2026_return=later['net_return'], later_2026_drawdown=later['drawdown'])


def main():
    paths = {'original_4x': ORIGINAL}
    for variant in ('etf-l1-monthly', 'etf-l1-sma30', 'etf-l1-sma40', 'etf-l2-sma40', 'etf-l4-sma40'):
        paths[f'original_swing_{variant}'] = OUT/variant
    if not (SWING/'summary.json').exists():
        raise ValueError('Conservative swing replay has not completed')
    for variant in ('etf-l1-monthly', 'etf-l1-sma30', 'etf-l1-sma40', 'etf-l2-sma40'):
        name = f'swing-risk5-{variant}'
        destination = OUT/name
        combine(dict(swing=SWING, etf=OUT/variant/'etf'), destination, common_marks=True)
        paths[name] = destination
    table = pd.DataFrame([describe(name, path) for name, path in paths.items()])
    table.to_csv(OUT/'balance-comparison.csv', index=False)
    yearly = []
    for name, path in paths.items():
        curve = pd.read_csv(path/'equity.csv', index_col='date')
        curve.index = pd.to_datetime(curve.index)
        initial = json.loads((path/'summary.json').read_text())['initial_cash']
        for year in sorted(curve.index.year.unique()):
            period = interval_metrics(curve, pd.Timestamp(f'{year}-01-01'), pd.Timestamp(f'{year}-12-31'),
                                      initial if year == curve.index[0].year else None)
            yearly.append(dict(policy=name, year=int(year), partial_year=year in (2023, 2026), **period))
    pd.DataFrame(yearly).to_csv(OUT/'annual-comparison.csv', index=False)
    print(table.to_string(index=False), flush=True)
    (OUT/'risk-audit.json').write_text(json.dumps(dict(
        research_only=True, fresh_out_of_sample=False, fixed_initial_real_capital=500000,
        virtual_reference_per_sleeve=2500000, annual_mtf_rate=.14,
        caveats=[
            'Daily-mark combined drawdowns omit intraday excursions; swing standalone also has minute marks.',
            'Funding-limit exits in lower leverage runs are modeled policy-cap exits, not verified broker margin calls.',
            'Worst trade excludes financing allocation; net portfolio equity includes all modeled interest.',
            '10/20% stress is simultaneous adverse repricing at maximum OBSERVED gross/equity, not a historical replay or guarantee.',
            'No stop fills, liquidation, option protection or correlation benefit assumed in the instantaneous stress.',
            'Daily proxy liquidity and 4x ETF eligibility remain unverified; statutory costs are approximations.',
            'Selection across previously inspected data; 2026 reporting is not pristine out-of-sample.',
            'Same entry rules, not identical realized trades: risk caps and exits change capital availability.',
        ]), indent=2))


if __name__ == '__main__':
    main()
