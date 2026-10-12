# Independent swing and ETF sleeves: leveraged research run

Period: 2023-05-02 through 2026-08-31, the common available data period.

## Capital and rules

- Total real initial capital: INR 500,000, isolated INR 250,000 accounts.
- Total virtual reference: INR 5,000,000, INR 2,500,000 per sleeve.
- Maximum leverage: 4x own equity per sleeve. Interest: 14% annually,
  accrued daily on modeled negative cash, including weekends.
- No transfers, shared collateral, or periodic capital rebalancing.
- Swing: existing support-only quality-reversion fundamental-veto strategy,
  virtual risk 2.4%, virtual position limit 40%, aggregate planned stop-risk
  limited to 10% of actual own equity. Prepared cache reused from reports/full.
- ETF: selected C54 monthly strategy, 49 retained ETFs, new position allocation
  4x actual own NAV / 6. Virtual reference is recorded, not an alternative
  source of purchasing power. Monthly exits unchanged. Daily open/close
  margin checks can force liquidation; no swing-style hard aggregate risk cap.
- Original unleveraged ETF baseline remains final strategy 2 in
  config/final-strategy-2-etf.json and docs/final-strategy-2-etf.md.

## Results

| Metric | Combined | Swing | ETF |
| --- | ---: | ---: | ---: |
| Initial real equity | 500,000 | 250,000 | 250,000 |
| Final real equity | 2,238,806.75 | 629,589.45 | 1,609,217.30 |
| Total return | 347.76% | 151.84% | 543.69% |
| CAGR | 56.82% | 31.94% | 74.86% |
| Closed trades | 212 | 155 | 57 |
| Interest | 884,072.64 | 29,162.06 | 854,910.58 |
| Margin liquidations | 3 | 0 | 3 |

Combined common-day drawdown: -49.82%. ETF daily drawdown: -56.46%.
Swing minute drawdown: -34.89%; these are not identical marking frequencies.

Net profit: 1,738,806.75, including 453,375.45 unrealized ETF P&L.
Reconciliation: closed trade P&L 2,169,503.94 + open P&L 453,375.45
- interest 884,072.64 = equity gain 1,738,806.75.
Trading costs are already included in trade/open P&L; do not subtract twice.

## Interpretation and limitations

High return accompanies a near-50% combined drawdown and forced exits.
This is not a live-ready portfolio. Uniform 4x eligibility for all selected ETFs
is an assumption, not verified broker availability. Daily ETF margin marks miss
intraday breaches; forced fills assume executability and immediate sales credit.
Monthly ETF stops do not cap daily losses. Data adjustments and corporate actions,
historical fundamental availability, current-universe selection, gaps, liquidity,
and approximate charges remain research limitations.

Combined marks use only common observed sessions, not forward-filled equity.
ETF-only marks 2023-11-12 and 2024-11-01 are omitted from combined drawdown;
their individual ETF ledger and marks remain intact. Intermediate risk can be
understated by this alignment and by daily rather than intraday marking.

## Artifacts

- reports/combined-50-50-5l-virtual50l-4x-rate14/summary.json
- reports/combined-50-50-5l-virtual50l-4x-rate14/equity.csv
- reports/combined-50-50-5l-virtual50l-4x-rate14/trades.csv
- reports/combined-50-50-5l-virtual50l-4x-rate14/comparison.csv
- Individual reports: etf/ and swing/quality_reversion/support_only/.
- Runner: scripts/research_sr_exits.py, scripts/backtest_etf_rotation.py.
- Aggregation: scripts/combine_strategy_reports.py.

Verification: 17 focused tests passed. ETF daily leverage bound and daily
calendar interest independently reconciled. Combined ledger reconciled.
