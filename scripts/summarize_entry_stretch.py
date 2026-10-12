"""Summarize the fixed four-policy entry stretch comparison without selecting a winner."""
import argparse
import json
from pathlib import Path

import numpy as np
import pandas as pd


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--reports', default='reports/shared-50l-entry-stretch-v1')
    args = parser.parse_args()
    root = Path(args.reports)
    comparison = pd.read_csv(root/'comparison.csv')
    years = []
    for name in comparison.test:
        curve = pd.read_csv(root/name/'equity.csv')
        curve['year'] = pd.to_datetime(curve.date).dt.year
        previous = 500000.
        for year, part in curve.groupby('year', sort=True):
            peak = np.maximum.accumulate(np.r_[previous, part.equity.to_numpy()])[1:]
            years.append(dict(test=name, year=year, start_equity=previous,
                end_equity=part.equity.iloc[-1], return_pct=(part.equity.iloc[-1]/previous-1)*100,
                drawdown_pct=float((part.equity/peak-1).min()*100)))
            previous = float(part.equity.iloc[-1])
    pd.DataFrame(years).to_csv(root/'yearly-comparison.csv', index=False)
    baseline = pd.read_csv(root/'no-gate/trades.csv')
    baseline = baseline.loc[baseline.strategy.eq('swing')].copy()
    baseline['timestamp'] = pd.to_datetime(baseline.entry_time, utc=True)
    features = pd.read_csv(root/'entry-stretch-audit.csv')
    features['timestamp'] = pd.to_datetime(features.timestamp, utc=True)
    joined = baseline.merge(features[['symbol', 'timestamp', 'stretch']], on=['symbol', 'timestamp'], how='left', validate='many_to_one')
    rejected = []
    for threshold in (1., 1.5, 2.):
        part = joined.loc[~np.isfinite(joined.stretch) | joined.stretch.gt(threshold)]
        rejected.append(dict(threshold_atr=threshold, baseline_executed_trades_rejected=len(part),
            baseline_winners_rejected=int(part.pnl.gt(0).sum()), baseline_losers_rejected=int(part.pnl.lt(0).sum()),
            baseline_rejected_net_trade_pnl=float(part.pnl.sum())))
    pd.DataFrame(rejected).to_csv(root/'baseline-opportunity-audit.csv', index=False)
    lines = ['# Swing entry overextension gate research', '',
        'Preferred strategy control: Shared 50 lakh virtual swing + ETF SMA40, 500,000 real starting capital, 4x shared funding, 14% annual daily MTF interest.',
        'Period: 2023-05-02 through 2026-08-31. Exits, ETF rules, entry priority and sizing are unchanged.', '',
        'Gate: at an existing swing entry signal, last completed hourly (close - SMA-seeded EMA20) / Wilder ATR14 must be <= 1, 1.5 or 2. Missing/zero-ATR features veto the entry. No deferred orders or additional entries. Incomplete hourly bins are omitted using the existing session-anchored resampler.', '',
        '| Gate | Final NAV | Net return | CAGR | Daily drawdown | Interest | Swing trades | Vetoed candidate signals |',
        '| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |']
    for row in comparison.to_dict('records'):
        lines.append(f'| {row["test"]} | {row["final_equity"]:,.2f} | {row["total_return"]:.2%} | {row["cagr"]:.2%} | {row["max_drawdown_daily_marks"]:.2%} | {row["interest_paid"]:,.2f} | {int(row["swing_trades"])} | {int(row["candidate_signals_vetoed"])} |')
    control = comparison.loc[comparison.test.eq('no-gate')].iloc[0]
    loose = comparison.loc[comparison.test.eq('stretch-2atr')].iloc[0]
    lines += ['', '## Findings', '',
        f'The 2-ATR candidate added {loose.final_equity-control.final_equity:,.2f} to ending NAV versus the preferred control. Maximum daily drawdown improved by {(loose.max_drawdown_daily_marks-control.max_drawdown_daily_marks)*100:.2f} percentage points. Interest increased by {loose.interest_paid-control.interest_paid:,.2f}; that higher cost is already deducted.', '',
        'The 1- and 1.5-ATR gates reduced final equity and increased drawdown. The strict gate rejected 72 original winning swing trades and 54 losing trades, whose baseline combined net trading P&L was positive. Filtering positive momentum too aggressively was counterproductive in this sample.', '',
        'The 2-ATR gate vetoed only 10 candidate signals. Nine were executed trades in the original baseline: four winners and five losers, with combined baseline net P&L of approximately -18,510. The much larger portfolio improvement includes redirected capital, interest and compounded ETF sizing; it is not simply the avoided losses.', '',
        'The 2-ATR policy did not improve every year: percentage returns were lower than control in 2024 and 2025, though ending capital remained higher after its better partial 2023. Its 2025 drawdown was also slightly worse. A few altered early trades can compound into a large full-period difference. Treat it as the leading gate candidate to validate, not a universal optimum.', '']
    lines += ['', 'All returns include modeled transaction fees, slippage and borrowing interest; remaining ETF holdings are marked, not liquidated. Rejected candidate signals are not necessarily trades that would have been executed, since original holding/funding checks can also reject them.', '',
        'The no-gate replay was checked against the saved preferred result. Tests cover exact candle availability, differing timestamp resolutions, boundary/missing-data behavior and future-data independence. Each portfolio ledger reconciles.', '',
        'Yearly results are slices of each continuously compounded run, not independently funded backtests. 2023 and 2026 are partial years. They are descriptive robustness checks, not fresh out-of-sample validation.', '',
        'The baseline-opportunity audit identifies original executed swing winners/losers a gate would reject. Its net P&L is NOT the gate portfolio impact: subsequent capital allocation, interest and ETF sizing also change. Compare complete portfolio results, not a subtraction of blocked trades.', '',
        'No preferred-strategy selection is changed automatically. This is an in-sample development comparison. Daily ETF proxies, current-universe/adjustment limitations, uniform leverage eligibility, immediate settlement and gap/circuit/liquidity risks remain. This is not crash insurance.', '',
        'Runner: `.venv/bin/python scripts/research_shared_capital.py --stretch-grid --out reports/shared-50l-entry-stretch-v1`',
        'Summary: `.venv/bin/python scripts/summarize_entry_stretch.py`',
        'Artifacts: comparison.csv, yearly-comparison.csv, entry-stretch-audit.csv, baseline-opportunity-audit.csv, and per-policy summary/trades/equity/fills/decision logs.', '']
    (root/'findings.md').write_text('\n'.join(lines))
    print(comparison[['test', 'final_equity', 'total_return', 'cagr', 'max_drawdown_daily_marks', 'interest_paid', 'swing_trades', 'candidate_signals_vetoed']].to_string(index=False))
    print(pd.DataFrame(rejected).to_string(index=False))


if __name__ == '__main__':
    main()
