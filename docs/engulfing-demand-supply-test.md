# Fresh engulfing demand/supply zones: mechanical stock experiment

Source: Hindi transcript supplied by the user in this chat. No video URL or
rule-slide screenshots were supplied. Some rules shown on slides were not
read aloud. The linked market-structure and candle-pattern lessons are also
absent. Consequently this implements the explicit core plus disclosed
approximations, not an exact recreation of the presenter's discretion.

## Transcript rules retained

- Form demand/supply zones on the two-hour chart.
- Demand is the complete high/low of the last red candle before a strong
  green move that closes above it; supply is the mirrored green-before-red setup.
- Zone becomes known only after the departure move closes, never retroactively.
- Trade only fresh zones on their first return. Even a visit with no valid
  entry consumes the zone. Never trade a second return.
- Find a bullish/bearish reversal pattern on five- or fifteen-minute charts.
- Entry beyond the reversal pattern extreme; stop beyond its opposite extreme.
- Buffer at least 0.03%.
- Exit approximately half the shares at 1R. Move the remaining stop to entry,
  and pursue 2R or 3R on the remainder.

## Numerical approximations

Two-hour bars are aligned at 09:15 IST, becoming available at 11:15, 13:15,
and 15:15. The trailing fifteen minutes do not make a full two-hour bar.
The origin candle and departure candle must be consecutive within a session.
Departure body must be at least twice the origin body, and its close must
exceed the origin's full wick extreme. This is the chosen definition of
"strong move", NOT an asserted threshold from the transcript. Multi-candle
high-timeframe departures and discretionary narrow-zone swing extensions
are not implemented in the initial baseline.

Five-minute and fifteen-minute entry charts are separate experiments. The
reversal consists of one opposite-color origin candle followed by one to
three consecutive directional candles, ending with a close beyond the
origin's wick extreme. Pattern boundaries include all of their wicks. Hammer,
doji, consolidation breakouts and "perfect" pattern judgments are omitted
because their numerical rules were not supplied.

First retest is any lower-timeframe range overlapping the zone. A wick
through the far side invalidates the zone. A reversal can confirm during
the touch candle or the next two lower-timeframe candles, within the same
session. Only the next lower-timeframe candle can activate its buffered
breakout. These visit, wick-invalidation and trigger-expiry rules are
explicit approximations. No arbitrary market-structure indicator is added.

Entries and exits execute on the cached one-minute prices. Gap fills are
adverse where applicable. Stops take priority over targets if both appear
in the same minute. Entry-minute targets are deferred. If a 1R partial fill
and the new breakeven stop are both feasible in the same minute, the
remainder exits at breakeven conservatively. Intraday positions close at
15:20 IST, or the final regular-session minute when necessary. Overnight
cash-equity shorts are not allowed.

## Capital and costs

Each of the four experiments starts an independent shared-stock account
with Rs1,000,000. Sizing risks at most 0.5% of current realized balance at
the planned stop, including estimated transaction costs. Integer quantities
must be at least two shares to permit a partial exit. Position notional is
capped at 10% of realized equity, and free cash is checked with a reserve.
No leverage, MTF interest, virtual capital or fundamental filter is applied.
Both long and intraday short positions reserve their full entry notional.
This is a conservative short allocation proxy, not a verified broker margin
or historical short-eligibility model. Gaps can exceed planned risk.

Entry/exit slippage is 3bp adverse. Brokerage uses the lower of Rs20 or
0.03% per executed order, including the partial-exit order. Intraday STT is
0.025% on sells; stamp duty 0.003% on buys; SEBI fee 0.0001% of turnover;
GST 18% on brokerage and exchange/SEBI charges. NSE transaction fee uses
dated approximate rates: 0.00325% before April 2023, 0.00322% until October
2024, and 0.00297% thereafter. Notional taxes are applied to actual prices
and quantities. Broker contract notes and exact historical schedules still
need reconciliation.

Sources:
https://www.zerodha.com/charges
https://zerodha.com/marketintel/bulletin/391488/revision-in-transactions-charges-from-1st-october-2024

Signals are prepared without selecting on their eventual P&L. The allocator
processes exits chronologically and sizes using only already-realized cash.
It cannot hold two positions in the same stock; simultaneous candidates
are ordered by symbol, then latest known zone. Partial exits release the
corresponding reserved notional. The cash ledger includes all order fees.

## Data and cache

Requested dates: January 1, 2023 through December 31, 2025. Local minute
source: `data/fyers/candles`. Many stocks start in May 2023 or after listing,
so this is NOT automatically a complete three-calendar-year backtest.
The supplied universe contains 501 unique symbols. Current constituents
introduce survivorship bias. Corporate-action consistency is not externally
validated, and apparently clean adjusted candles can still create false zones.

Duplicate timestamps exclude a symbol. Invalid OHLCV sessions and observed
sessions that do not contain 375 regular minutes are excluded. The report
contains per-symbol first/last dates and excluded-session information.
Any candidate whose zone spans a known discarded session is rejected:
freshness cannot be established through a period that was not observed.
An exchange calendar is still required to distinguish wholly absent
sessions from genuine holidays. Liquidity, bid/ask depth, trading circuits,
and historical broker short eligibility remain unverified. Short-session
and special-session results are intentionally not simulated.

Original raw candles are reused, not duplicated. New compact candidate
parquets are saved under `data/engulfing-zone-candidates`, keyed by source
file names, sizes, modification times, requested dates, impulse threshold,
and implementation hash. Changed inputs invalidate that symbol's cache.
Existing support-only prepared signals cannot be reused, because their
entry indicators and daily zones describe a different strategy.

Drawdown reported by this script is at closed-trade cash events, not full
minute mark-to-market drawdown. Preliminary results should not be deployed
or treated as evidence that the discretionary video strategy works/fails.
Compare all four outputs; do not pick a winner and claim it is independently
validated. A fresh holdout period and sensitivity checks are subsequent work.

## Completed results

Actual available source range: May 2, 2023 through December 31, 2025.
498 symbols prepared; DUMMYHEG, HEGAM and JSWDULUX had no matching candles.
Newly listed stocks contribute only their observed history. Initial zone
preparation took about 7.5 minutes using two workers; cached rerun took
seconds. Candidate cache is about 7.6MB, without duplicating raw minutes.
334 candidate records across the four variants were removed because their
zone spanned a known discarded session. Do not interpret this count as 334
distinct trades: entry candidates are repeated across target variants.

| Entry chart | Remainder target | Trades | Final equity | Net return | Win rate |
| --- | --- | --- | --- | --- | --- |
| 5 minutes | 2R | 2,404 | 721,572 | -27.84% | 44.63% |
| 5 minutes | 3R | 2,404 | 718,644 | -28.14% | 44.59% |
| 15 minutes | 2R | 2,244 | 775,455 | -22.45% | 43.49% |
| 15 minutes | 3R | 2,242 | 782,131 | -21.79% | 43.44% |

Each row is a separate Rs1,000,000 account, not a combined portfolio.
All four gross P&L totals after slippage and before charges are negative.
All three calendar-year realized net P&L slices are negative in each run;
the 2023 slice contains only available May-December history. No variant was
selected for deployment. The 15-minute/3R row is merely least negative in
this sample, not evidence of a profitable or validated strategy.
Seven focused tests passed, including no second retest and rejection of
zones spanning a discarded session. All trade-ledger net P&L sums
reconcile to final equity minus initial capital.

## Files and command

- Logic: `nifty_strategy/engulfing_zones.py`.
- Runner: `scripts/backtest_engulfing_zones.py`.
- Tests: `tests/test_engulfing_zones.py`.
- Reports: `reports/engulfing-zones-2023-2025-v1`.
- Outputs: comparison.csv, per-variant trades, coverage.json, assumptions.json.

```bash
.venv/bin/python scripts/backtest_engulfing_zones.py
```

Repeated runs reuse the candidate cache. Changing only starting capital
reuses it too:

```bash
.venv/bin/python scripts/backtest_engulfing_zones.py --capital 200000
```
