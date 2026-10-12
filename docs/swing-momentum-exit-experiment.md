# Swing strategy with a momentum-fade exit

## User intent

Do not replace the working swing system with a new momentum-entry system. Preserve its entries and 2.4% risk / 40% position sizing; use weakening momentum as an additional early exit, potentially freeing capital and reducing borrowing interest. This supersedes the interpretation behind `docs/momentum-trading-experiment.md`, whose separate breakout strategy is not used here.

## Frozen baseline

Baseline report: `reports/mtf-20l-virtual-2l-own-4x-aug2025-aug2026-risk10`.

- Window: August 1, 2025 through August 31, 2026; 500 cached symbols.
- Preserve the cached 15-minute RSI / hourly bullish Supertrend / turnover entry flags and quality-reversion fundamental veto. Missing or incomplete fundamental checks continue to pass according to the cached baseline logic.
- Preserve the original support-only exit policy, initial 6% stop, 6% profit target and 10-session holding cap. The previous 2% stop was a separate experiment and is not the baseline of this run.
- Preserve INR 200,000 real initial equity, INR 2,000,000 virtual sizing reference, 4x maximum gross leverage and 10% annual interest on net end-of-day borrowing, accruing daily including weekends.
- Preserve 2.4% desired trade-risk / 40% position ceiling relative to virtual sizing NAV, ten-position limit, 10% real-equity aggregate planned-risk limit and 1% previous-minute entry-volume cap. Actual orders can be much smaller than the virtual ceiling.
- Preserve 5 bps slippage and 12 bps fees on each side, gap-stop handling and margin maintenance/liquidation rules.

## Only new decision rule

After at least 60 elapsed minutes in a position, exit all shares at the next observed minute open when the most recently completed session-anchored hourly bar satisfies all three conditions:

1. Close < EMA10 of hourly closes.
2. MACD(12,26,9) histogram < 0.
3. Histogram[t] < histogram[t-1] < histogram[t-2].

The hourly close becomes available at its close timestamp, never earlier. The established session convention includes the final complete 15-minute session bin at 15:30; its signal is tradable only at the next available minute, normally the following session open. Incomplete bins are excluded. EMAs use the repository's SMA-seeded recursion; the MACD signal EMA is seeded using valid MACD values rather than leading NaNs.

An hourly EMA breakdown provides the price-structure evidence described in the user's report; the negative and falling histogram supplies a separate measure of fading thrust. These settings are a predeclared operational interpretation, not empirically established best thresholds, a divergence detector, or an exact named-trader system. This first variant intentionally avoids adding volume, relative-strength ranking, new breakout entries, partial targets, longer holding periods or new fundamental criteria.

Existing margin checks, gap stops, profit targets and support-break exits take priority. Hard stops remain intrabar and are never relaxed. No hindsight detection of a future top is used. Exiting does not automatically enter a replacement stock; it frees resources for the next eligible original entry signal. Original candidate-entry flags stay identical, but accepted trades and sizes can change because available cash, positions and account equity change.

## Implementation and reproduction

- `nifty_strategy/momentum_exit.py`: completed-hour EMA/MACD features and a flag appended to the original cached stream. Original entry and support-feature columns are untouched.
- `nifty_strategy/sr_backtest.py`: optional additional momentum-fade exit; disabled by default for all existing runners.
- `scripts/research_swing_momentum_exit.py`: copies the completed baseline configuration and account assumptions, reuses its referenced prepared cache and support zones, then runs a real shared-capital replay.
- `tests/test_momentum_exit.py`: baseline parity when the overlay is false, unchanged entry columns, completed-bar availability, EMA/MACD causality, minimum holding period and stop/target priority.

```sh
.venv/bin/python scripts/research_swing_momentum_exit.py \
  --baseline reports/mtf-20l-virtual-2l-own-4x-aug2025-aug2026-risk10 \
  --out reports/swing-momentum-exit-mtf-aug2025-aug2026-v1
```

Use a new output folder for every run. The output includes baseline and overlay rows in `comparison.csv`, plus `summary.json`, closed `trades.csv`, actual `fills.csv`, daily `equity.csv`, `decisions.csv`, `hourly_momentum.parquet` and source-hashed `metadata.json`. Raw minute candles are neither downloaded nor copied.

## Evaluation

The existing baseline earned INR 11,868.71 after INR 4,211.99 interest: +5.93% return, 27 trades, 55.56% win rate and 39.43% minute-mark drawdown. This is the comparison reference, not a fresh benchmark run.

Compare net account profit, interest, trading expectancy, drawdown, tail losses, capital usage and holding periods. Match common symbol/entry timestamps to inspect whether early exits cut losses or prematurely truncate winners. Actual portfolios can have unmatched entries after earlier exits; do not mistake those differences for changed entry logic. Reduced interest is useful only in conjunction with risk and net returns, not as an independent success criterion.

This period is previously studied development data. Current-universe survivorship bias, unverified corporate-action consistency, incomplete coverage and assumed MTF eligibility/execution remain. Do not select or deploy the overlay solely because this one retrospective comparison looks better. Preserve the result, then validate any chosen rule on an untouched chronological period.

## Completed result: do not adopt this version

Run: `reports/swing-momentum-exit-mtf-aug2025-aug2026-v1`. Full tests: 114 passed. This is the exit-only overlay requested by the user, not the separate momentum-entry strategy.

| Metric | Original support-only | With momentum-fade exit |
| --- | ---: | ---: |
| Final real equity | INR 211,868.71 | INR 161,608.61 |
| Net return after interest | +5.93% | -19.20% |
| Trading P&L before interest | INR +16,080.71 | INR -37,051.99 |
| Borrowing interest | INR 4,211.99 | INR 1,339.39 |
| Minute-mark maximum drawdown | -39.43% | -36.22% |
| Closed trades | 27 | 32 |
| Win rate before financing allocation | 55.56% | 40.63% |
| Profit factor before financing allocation | 1.110 | 0.688 |
| Average holding sessions | 5.52 | 2.00 |
| Average calendar holding days | 8.46 | 3.01 |
| Average gross exposure / real equity | 0.524x | 0.236x |
| Peak gross exposure / real equity | 2.541x | 1.657x |
| Margin liquidations | 0 | 0 |

Interest decreased INR 2,872.60 (68.20%), but account profit deteriorated INR 50,260.10. Lower interest and slightly lower drawdown did not compensate for worse trading outcomes.

There were 23 momentum-fade exits with aggregate trade P&L INR -69,485.38, seven targets with INR +67,389.06, and two stops with INR -34,955.67. These are whole-trade outcomes including trading costs, excluding financing allocation. An early exit may crystallize an existing loss rather than cause it; exit-group P&L alone does not establish causality.

### Matched-entry diagnosis

Generated inspection reports: `matched_entries.csv` and `additional_entries.csv` in the result folder. These are post-run analysis outputs, not simulation inputs.

- 26 entries matched by symbol and entry timestamp. Eleven had improved net return in basis points, nine worsened and six were unchanged; the mean change was -37.83 bps. This normalized comparison does not hold actual share quantities constant.
- Six original target winners instead exited on momentum fade: two BSE trades, ETERNAL, INFY, M&M and SBIN. One BSE trade changed from roughly +5.69% after trading costs to -3.12%; ETERNAL changed from +5.69% to -0.76%. Some other early exits preserved a small gain but lost the subsequent target gain.
- Some exits helped: a HAL stop loss became a near-flat momentum exit, while GROWW, HINDZINC and IREDA incurred smaller losses than their original stops. The rule is therefore not uniformly harmful, but this portfolio outcome is worse.
- Six additional accepted entries contributed INR -10,285.58 in aggregate. These opportunities existed in the old signal stream but were accepted after cash, margin or position availability changed. One original MUTHOOTFIN trade was not accepted in the changed account path.

Buy/sell quantities reconciled exactly, end-of-window positions were zero, and final equity equaled initial equity plus closed-trade P&L minus interest within floating-point tolerance.

Conclusion: retain the original working strategy for now. This hourly EMA10 plus negative/falling MACD rule exits too many positions before recoveries in this studied sample. That is evidence against this particular overlay, not against every possible momentum exit. A next predeclared experiment could use a slower timeframe or more persistent price-break confirmation, then test it on chronological validation; do not search unlimited variants on this same period or relax the hard stop.
