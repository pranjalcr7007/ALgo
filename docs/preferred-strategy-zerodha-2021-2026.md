# Preferred strategy with current Zerodha terms

## Result compromised: investigation on 2026-10-05

Do not interpret the figures below as validated strategy performance. A source-boundary price-scale discontinuity in HDFCBANK caused a modeled Rs 402,218.19 loss: entry 2023-04-28 at Rs 1,687.493325, liquidation 2023-05-02 at Rs 843.927825. Cached candles close April 28 at Rs 1,687.15 and open May 2 at Rs 844.35. The combined loader switches from IndianMarkets history to locally available FYERS candles at this boundary. Mixed corporate-action adjustment scales are strongly suspected; source reconciliation is required before rebuilding indicators and replaying. A nearly identical halving must not be treated as an ordinary market loss without validation.

By 2023-05-02 this run's NAV was Rs 166,783.79, whereas the earlier selected run began that day with fresh Rs 500,000. Periods, data sources, eligible instruments, settlement, funding and maintenance assumptions differ. Current loss and drawdown cannot establish that the preferred strategy failed under Zerodha or that fees caused the discrepancy. The older profitable result also remains unvalidated for corporate-action consistency.

Completed 2026-10-05. January 2021 through August 2026 inclusive.

## Rules

Source: docs/preferred-strategy.md and config/preferred-strategy.json. Initial real capital Rs 500,000; shared virtual sizing reference Rs 5,000,000. One real funding ledger, not isolated allocations. Swing risk 2.4% and position ceiling 40% of the virtual reference, with aggregate planned swing stop risk capped at 10% of real NAV on entry.

Existing technical entries and fundamental veto retained. Missing/stale fundamentals skip the veto. Swing support-only exit framework, 6% stop, 6% target and 10-session cap retained. ETF monthly rotation, six-position limit and two completed daily closes below SMA40 triggering next-session-open exit retained. No hedge and no optional 2 ATR stretch entry veto.

As requested, broker funding assumptions replace the document's old uniform 4x and 14% annual financing: current Zerodha security-specific margins, cash-only for unapproved symbols, snapshot maximum 5x, daily interest 0.04% on funded principal from T+1 through sale. ETF allocation uses the broker maximum times shared NAV divided by six, subject to actual security margins and shared buying power. Current settlement, itemized fees and approximate maintenance/margin liquidation model apply. This is not an unchanged 4x variant.

## Results

| Metric | Result |
|---|---:|
| Initial real equity | Rs 500,000 |
| Final marked equity | Rs 394,001.07 |
| Net P&L | -Rs 105,998.93 |
| Total return | -21.20% |
| CAGR | -4.12% |
| Maximum daily drawdown | -84.46% |
| Maximum minute-mark drawdown | -84.84% |
| Closed trades | 496: 314 swing, 182 ETF |
| Win rate | 45.16% |
| Transaction fees | Rs 197,598.10 |
| Interest | Rs 372,284.46 |
| Closed trading P&L after fees, before interest | Rs 266,285.14 |
| Open unrealized P&L | Rs 0.39 |
| Modeled margin liquidations | 76 |

Accounting reconciles within Rs 0.000000002. Transaction fees are already included in trading P&L and must not be subtracted twice. Inherited expectancy/tail/holding diagnostics in summary.json are swing-specific; they are not combined-portfolio measures.

## Confidence limits

496 stocks and 46 ETFs passed the existing data screen. Stock eligibility requires at least 90% coverage after first observed history, not full history for every stock from January 2021. Invalid candles were quarantined, not fabricated. Reused full-minute cache remains on the external drive; the optional stretch gate is applied at replay, so cached signals are valid without it. Compaction retains all prospective held minutes and the full observed portfolio clock. Tests: 244 passed.

The exact audit flags 10 of 314 swing trades with missing minute observations while held. Read exact-trade-gap-flags.csv. Such gaps can hide stop execution and may also represent halts or no-trade minutes. No losing trades were removed.

Current Zerodha terms and approval lists are applied retrospectively, including before its MTF launch; this is hypothetical research, not historically executable broker performance. ETF daily execution proxies and stale intraday marks, unverified corporate-action consistency, survivorship and retrospective selection, modeled fundamental availability, and simplified RMS/maintenance remain important limitations. Large drawdown makes this unsuitable for deployment based on this run. The preferred selection file is unchanged.

Current published rates: https://zerodha.com/charges and https://support.zerodha.com/category/trading-and-markets/margins/margin-trading-facility/articles/margin-trading-facility-mtf-faqs .

## Artifacts

Output: `/Volumes/Stuff/Movies/sockdata/reports/zerodha-preferred-50l-2021-aug2026-v1`.

summary.json, metadata.json, comparison.csv, trades.csv, fills.csv, equity.csv, charge-breakdown.csv, exact-trade-gap-flags.csv, swing-decisions.csv, etf-decisions.csv, funding-mapping.csv and open-holdings.csv. execution/ links to the prior full candle cache to avoid duplicating disk space.

```sh
.venv/bin/python scripts/backtest_zerodha_2021_2026.py \
  --reuse-prepared \
  --prepared-source /Volumes/Stuff/Movies/sockdata/reports/zerodha-2atr-496-2021-aug2026-v1 \
  --compact-streams --virtual-capital 5000000 --maximum-stretch 0 \
  --universe reports/history-496-2021-2026/universe.csv \
  --out /Volumes/Stuff/Movies/sockdata/reports/zerodha-preferred-50l-2021-aug2026-v1 \
  --read-batch-groups 8
```

Runner: scripts/backtest_zerodha_2021_2026.py. Broker: nifty_strategy/zerodha_costs.py. Gap audit: scripts/audit_zerodha_trade_gaps.py.
