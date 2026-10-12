# Maximum 2 ATR stretch: Zerodha funding sensitivity

Completed 2026-10-05. Period: 2023-05-02 through 2026-08-31 inclusive.
Initial real capital INR 500,000; shared virtual sizing reference INR 5,000,000.
Same technical signals, quarterly veto, support-only exits, stretch threshold,
slippage, QA universe and daily ETF scores as the prior QA-filtered replay.
ETF scores were compared and are identical across runs.

## Results

| Metric | Uniform 4x / 14% legacy model | Zerodha current-schedule model |
| --- | ---: | ---: |
| Final equity | INR 4,865,577.13 | INR 1,468,062.30 |
| Net return | 873.12% | 193.61% |
| CAGR | 97.96% | 38.16% |
| Maximum daily-mark drawdown | 35.88% | 30.44% |
| Closed trades | 291 | 279 |
| Swing / ETF trades | 188 / 103 | 182 / 97 |
| Win rate | 57.73% | 53.05% |
| Profit factor | 2.9575 | 1.9348 |
| Interest paid | INR 753,294.98 | INR 458,311.29 |
| Transaction fees | INR 403,721.35 | INR 152,493.46 |
| Margin liquidations | 10 | 34 |

Zerodha closed trading P&L after transaction fees, before financing:
INR 1,421,833.57 (swing INR 517,289.45; ETF INR 904,544.11).
Open unrealized P&L: INR 4,540.03. Subtract financing to reconcile final NAV.
Accounting error is below INR 0.000001; itemized charge totals exactly match
the transaction fees in the summary.

## Broker assumptions

Approval source supplied by user:
`/Users/pranjal007/Downloads/Zerodha - Approved Securities for MTF.csv`.
File checksum and mapped allowances are saved with the report.

- Margin is taken from each symbol's `margin / 100`; leverage is its reciprocal,
  not the rounded leverage label. The highest allowance is 5x. No artificial
  uniform 4x ceiling is retained; individual margin requirements are enforced.
- Among 484 QA-qualified stocks, 479 are approved and five are cash-only.
  Among 43 qualified ETFs, 29 are approved and 14 are cash-only.
- ETF target gross allocation uses the existing rotation sizing algorithm with
  the broker's maximum leverage reference: `5 * shared NAV / 6` per candidate,
  then reduces quantity for that instrument's actual contribution requirement
  and available shared margin. This differs from the legacy `4 * NAV / 6`.
- Swing retains 2.4% virtual risk, 40% virtual position cap, 10% aggregate real
  NAV planned stop-risk cap and the existing volume participation restriction.
- Interest is 0.04% per calendar day on purchase-funded principal, from the
  day after purchase through sale day. Positive account cash does not silently
  extinguish the funding attached to an open MTF lot.
- The modeled released sale margin is unavailable for same-day reuse and
  becomes available next day. This is a simplified settlement approximation.
- MTF brokerage is min(INR 20, 0.3% of executed-order value). Cash delivery
  has zero brokerage. Pledge/unpledge: INR 15 plus GST each; delivery DP:
  INR 13 plus GST. Auto-squareoff adds INR 50 plus GST.
- Model includes NSE turnover charges, SEBI charges, stamp duty, STT, IPFT,
  GST and same-day provisional-tax refunds. ETF STT treatment distinguishes
  domestic equity from the model's non-equity ETF list.
- AMC, data subscription, income tax, broker-specific rounding and cash-debit
  penalties are not modeled. One simulated fill is treated as an order;
  real order fragmentation could increase charges.

Sources verified on 2026-10-05:
https://zerodha.com/charges/
https://support.zerodha.com/category/trading-and-markets/margins/margin-trading-facility/articles/interest-calculation-for-mtf

## Important limits

This applies today's approval snapshot and charge schedule retrospectively,
not historical Zerodha eligibility or contract notes. The full period includes
dates before Zerodha's MTF product was available. It is a hypothetical current
broker-policy sensitivity on historical prices, not a claim these trades were
historically executable through Zerodha.

Lower fees/interest totals do not show that the broker caused the return
reduction solely through costs: quantities, capital reuse, cash-only holdings,
liquidations and subsequent opportunities changed. No causal attribution or
winner selection is made without controlled ablation runs.

All original QA caveats remain: current universe, retrospective exclusions,
unverified historical corporate-action consistency, modeled quarterly
availability, stale daily ETF marks, absent bid/ask/circuit/exit-liquidity
modeling and possible missing held minutes. See the exact trade-gap report.
The margin-liquidation rule is our simplified maintenance simulation, not a
certified replication of Zerodha's historical RMS process.

## Reproduce and inspect

```sh
.venv/bin/python scripts/backtest_qa_stretch.py \
  --reuse-prepared \
  --prepared-source reports/qa-stretch-2atr-4x-rate14-2023-2026-v1 \
  --zerodha-approvals '/Users/pranjal007/Downloads/Zerodha - Approved Securities for MTF.csv' \
  --out reports/qa-stretch-2atr-zerodha-2023-2026-v1
```

Output includes `comparison.csv`, `summary.json`, `metadata.json`, `trades.csv`,
`fills.csv`, `charges.csv`, `equity.csv`, decision ledgers, `zerodha-model.json`,
`zerodha-eligibility.csv`, source fingerprints and QA reports. The execution
folder links to the prior preparation; do not delete that source cache while
this report needs it. Indicators/support zones were reused, not rebuilt.

Verification: 248 automated tests passed, including existing tariff, funded
principal, sale-day interest and settlement tests. Both fee and NAV accounting
were reconciled after this run.
