# Original Maximum 2 ATR strategy: May-August 2023, Zerodha terms

Completed 2026-10-05. Fresh portfolio from 2023-05-02 through 2023-08-31 inclusive, not a slice of the older portfolio. Real initial capital Rs 500,000; shared virtual sizing reference Rs 5,000,000.

Existing swing RSI/Supertrend/turnover entries, fundamental veto (missing/stale skipped), maximum completed-hour EMA20 stretch of 2 Wilder ATR14, support-only exits, 6% stop/target and 10-session cap retained. Swing virtual risk 2.4%, virtual position ceiling 40%, aggregate planned swing stop risk at entry 10% of shared real NAV. ETF monthly rotation, six-position maximum and SMA40 two-completed-close early exit retained. No put hedge.

Current Zerodha approval CSV provides security-specific margins; unapproved instruments are cash-only. No uniform 4x allowance is assumed. Snapshot maximum is 5x, used for the ETF NAV/6 sizing reference subject to actual security margins and shared funding capacity. Daily funded-principal interest 0.04%, T+1 through sale, and itemized brokerage/taxes/DP/pledge fees apply. Sale settlement restrictions and approximate maintenance/RMS liquidation apply. Current terms before Zerodha MTF launch are hypothetical, not historically executable in 2023.

## Results

| Metric | Result |
|---|---:|
| Final marked equity | Rs 527,264.66 |
| Net profit | Rs 27,264.66 |
| Net return | 5.45% |
| Maximum daily and minute-mark drawdown | 13.05% |
| Closed trades | 24: 17 swing, 7 ETF |
| Win rate, closed trades after fees before interest | 29.17% |
| Transaction fees | Rs 8,495.72 |
| MTF interest | Rs 12,423.45 |
| Closed trading P&L after fees before interest | Rs 26,300.11 |
| Open ETF unrealized P&L | Rs 13,387.99 |
| Modeled margin liquidations | 8 |

Reconciliation: 26,300.11 + 13,387.99 - 12,423.45 = 27,264.66, subject to rounding. Transaction fees are already included in trading P&L; do not subtract twice. Final equity includes marked open ETF holdings, not forced final-day sales. Inherited expectancy and tail statistics in summary.json are swing-specific.

## Sources and confidence

Stock execution and zones: reports/full/execution/quality_reversion/ and reports/full/levels-*.csv, originally prepared from data/fyers/candles. Frozen entry stretches: reports/shared-50l-entry-stretch-v1/entry-stretch-audit.csv. No IndianMarkets history or mixed-provider pre-May price boundary used. Existing signals include the original Screener quarterly fundamental veto. ETF daily snapshot: data/fyers/etf_momentum_snapshots/2026-10-03-repair-network; monthly scores recalculated causally for this window. Universe: 500 stock symbols in the source snapshot and 46 accepted ETFs; not every symbol had history or trades during these dates.

Exact held-minute gap audit: 0 of 17 swing trades had missing regular-minute slots. This checks completeness, not corporate-action accuracy or executable liquidity. Price adjustments remain unverified; ETF execution is a daily proxy with stale intraday marks. Current approval lists, universe survivorship, modeled fundamental publication dates, retrospective selection and approximate maintenance remain limitations. Eight modeled margin liquidations warrant attention even though the run was profitable. Four months and 24 closed trades cannot establish robustness or validate the older +867% result.

All 244 tests passed before execution. Run outputs and original strategy selection are kept separate. All inputs/outputs for this short test are local; the external drive is not required.

## Artifacts and command

Output: reports/zerodha-original-2atr-may-aug2023-v1/. Includes summary.json, comparison.csv, metadata.json, trades.csv, fills.csv, equity.csv, charge-breakdown.csv, funding-mapping.csv, decisions and exact-trade-gap-flags.csv. execution/ links to the original FYERS cache without duplicating candles.

```sh
.venv/bin/python scripts/backtest_zerodha_2021_2026.py \
  --original-fyers-cache --compact-streams \
  --virtual-capital 5000000 --maximum-stretch 2 \
  --start 2023-05-02 --end 2023-08-31 \
  --universe data/fyers/universe.csv \
  --out reports/zerodha-original-2atr-may-aug2023-v1 \
  --read-batch-groups 8
```

Broker accounting: nifty_strategy/zerodha_costs.py. Gap audit: scripts/audit_zerodha_trade_gaps.py.
