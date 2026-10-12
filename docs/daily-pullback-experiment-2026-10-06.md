# Cash-Funded Daily Pullback Experiment

This is an independent research candidate, not a change to the preferred swing-plus-ETF portfolio. A discount relative to a moving average does not establish fundamental undervaluation. Parameters were specified before this run; the repeatedly studied date range is not a fresh holdout.

## Rules

- Universe: the same 484 stocks accepted by the prior FYERS-plus-repairs QA. No ETFs, shorts, leverage, or averaging down.
- Range: 2 May 2023 through 31 August 2026, with earlier cached candles used for indicator warmup.
- Bars: complete 375-minute regular-session daily candles. Incomplete daily bars are omitted, not fabricated. Indicators count complete observed sessions.
- Setup: daily close is at least two Wilder ATR14 below SMA50, and SMA200 is above its value 20 observed sessions earlier.
- Freeze the setup candle low minus 0.1 ATR as the structural stop, and its SMA50 as the target.
- Wait for a later completed daily close above the preceding completed daily candle high, within ten observed sessions. No same-candle confirmation.
- Invalidate a setup before confirmation if its stop has been touched, its target already recovered, or its ten-session window expired. A new qualifying setup may replace an invalidated setup; valid active setups are not continuously moved.
- Apply the existing quarterly quality-reversion veto at confirmation: four positive-profit quarters plus latest revenue and profit above the corresponding prior-year quarter, and a 15%-40% discount from the prior 52-week high when financial records are evaluable. Missing, incomplete, or stale quarterly records skip the veto. Maximum record age is 180 calendar days.
- Enter at the next exchange-proxy session open with 5 bps adverse slippage. Cancel if that stock lacks a complete bar for that session rather than delay the order.
- Reject if the slipped entry is outside the frozen stop/target interval or its stop distance exceeds 8% of entry price. This is an entry filter, not a guarantee against larger gap losses.
- Starting cash: INR 500,000. Risk budget: 1% of current real NAV per entry; position notional cap: 10% of real NAV; maximum ten positions. No virtual sizing reference.
- Size integer quantities using stop distance plus a conservative 0.5% estimated cost allowance, cash including actual modeled entry charges, and 1% of the prior completed twenty-session median daily volume. Alphabetical processing resolves simultaneous entry competition; it is not a fitted ranking.
- Exit on the frozen stop, frozen target, or after sixty completed observed holding sessions, at the next available open for the holding limit.
- Stops gapping through fill at the observed open with adverse slippage. For daily bars touching both stop and target, stop wins. Target gap fills conservatively use the target rather than assume price improvement.
- Same-day exits are possible after next-open entry. Daily intrabar exit timestamps are reported at session close because their true minute is unknown.
- At the test end, all holdings are closed at the latest available closing mark. Missing held-stock bars produce explicit stale-mark audit records.

## Costs And Accounting

Reuse the repository's frozen Rupeezy Trader cash-delivery charge model: stock STT, brokerage, exchange charges, SEBI, IPFT, stamp duty, GST and applicable DP charges. Same-day tax treatment follows the existing model. No MTF pledging or interest. This is not a claim that current tariffs were historically identical.

Cash sale proceeds cannot fund purchases until the next observed session. Daily exits at session close cannot finance earlier same-day entries. The ledger is checked against total closed trade P&L, and cash must remain nonnegative.

## Limitations

Daily OHLC is an execution proxy, not a minute-level simulation. Full-day bar availability is a retrospectively known data-quality constraint; missing-day cancellations are operational approximations. Missing held-stock bars can hide intraday stops and distort holding clocks. Current membership, unverified corporate-action adjustments, modeled fundamental availability and revisions remain limitations. No bid/ask, circuit-limit or exit-volume model is present. Costs and the frozen universe are carried over for comparability, not independently certified here.

These rules differ materially from the failed hourly crypto-derived Bollinger experiment: daily time frame, long-term trend requirement, recovery confirmation, frozen mean target, finite holding horizon and cash funding. Changes are bundled, so results cannot attribute improvement to any single component.

## Files

- Signal and execution module: `nifty_strategy/daily_pullback.py`
- Runner: `scripts/research_daily_pullback.py`
- Tests: `tests/test_daily_pullback.py`
- Results: `reports/daily-pullback-cash-484stocks-2023-2026-v2/`
- Prior stock QA: `reports/qa-stretch-2atr-rupeezy-trader-exclude-four-etfs-2023-2026-v1/stock-qa.csv`
- Stock inputs: `data/fyers/candles` plus the existing validated repair selection in `scripts/backtest_qa_stretch.py`.
- Quarterly inputs: `data/screener_historical_quarters.csv`

The runner saves source hashes, daily feature caches, fundamental skipped/veto counts, trades, equity, decisions, charges, summary and comparison. An incomplete v1 output contains only the initial failed timestamp-dtype attempt; it is not a completed economic result.

## Repeat

```sh
.venv/bin/python scripts/research_daily_pullback.py \
  --out reports/daily-pullback-cash-484stocks-2023-2026-v3
```

Use a new output directory. The runner will not overwrite existing reports.

## Completed Results

| Metric | Result |
|---|---:|
| Initial cash | INR 500,000 |
| Final equity | INR 287,354.24 |
| Total return after modeled charges | -42.53% |
| CAGR across requested period | -15.32% |
| Maximum daily closing-mark drawdown | -45.21% |
| Closed trades | 544 |
| Win rate | 34.38% |
| Profit factor after transaction charges | 0.684 |
| Transaction charges | INR 107,370.75 |
| MTF interest | INR 0 |
| Mean holding length | 8.03 observed sessions |
| Average closing-mark capital utilization | 50.96% of real NAV |
| Ledger reconciliation error | INR 0.000000000175 |

There were 4,372 raw recovery confirmations; the quarterly veto rejected 2,184, leaving 2,188 entry candidates. Of raw confirmations, 483 had skipped fundamental checks. Candidate counts are not executed trade counts: existing positions, portfolio capacity, entry gaps, risk constraints and cash/liquidity rules prevent some entries.

The strategy traded 250 different stocks. The five largest profitable trades contributed only 9.10% of gross positive trade P&L, so a small set of extreme winners is not masking a profitable aggregate here.

| Exit | Trades | Net trade P&L |
|---|---:|---:|
| Structural stop | 329 | INR -620,534.43 |
| Gap through stop | 21 | INR -49,030.25 |
| Frozen SMA50 target | 180 | INR 438,611.15 |
| Holding limit | 7 | INR 18,026.23 |
| End of data | 7 | INR 281.53 |

Total trade P&L was INR -212,645.76. Adding back transaction fees arithmetically still leaves INR -105,275.02; this remains inclusive of modeled slippage and is not a zero-cost portfolio rerun. Thus costs worsen the result but do not fully explain the loss.

Most positions did not become long-duration recovery holdings: 350 of 544 trades stopped out, and mean holding time was approximately eight sessions despite a sixty-session limit. This shows the specific setup-low stop and entry rules did not deliver a positive aggregate result. It does not prove that broader stops or averaging down would improve outcomes; those would change risk and need independent testing.

The first closed trades occur in March 2024 because of the long indicator warmup and eligibility requirements; requested-period CAGR includes the preceding idle-cash interval. There was one missing-session stale-mark audit event. Daily drawdown is not intraday worst-case drawdown.

Recommendation: do not deploy or merge this candidate. Retain the established swing-plus-ETF strategy unchanged. Do not widen stops solely to rescue these historical trades or turn them into indefinite holdings.

Verification: all 286 repository tests passed after implementation, including five focused daily-pullback tests covering future-prefix invariance, setup invalidation/frozen target, next-open execution and stop-first ambiguity, excessive-stop rejection, missing-session entry cancellation, and cash reconciliation.
