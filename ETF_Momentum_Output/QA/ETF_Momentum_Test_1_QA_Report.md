# ETF Momentum Test 1 — Complete Trading and QA Audit

Audit date: 2 October 2026, Asia/Kolkata. This is a retrospective audit of the completed simulation, not a new strategy run or a claim that orders were executable. No broker orders were placed. The original Excel, HTML, and coverage outputs have been preserved unchanged.

## 1. What this document establishes

The purpose is to let a reviewer reproduce every purchase, sale, hold, skipped slot, cash movement, price mark, score and performance calculation, and identify assumptions that could change the result.

The saved result is reproducible from the downloaded daily CSVs using a separate replay. That establishes arithmetic and implementation consistency with those inputs. It does not establish that the vendor's history is complete or correctly adjusted, that the closing-price fills were feasible, or that the strategy would produce the same performance with executable orders and costs.

**Key audit findings:** all saved calculations reproduced, but 12 simulated fills had zero reported volume and one purchase was 151.52% of reported full-day volume. Three positions breached the 15% level between monthly checks. The actual daily drawdown was 26.57%, compared with the monthly KPI's 12.71%. Forty-nine of 107 entries were smaller than the one-sixth target because available cash constrained them. These are specific QA cases, not a declaration that vendor data or executable performance has been validated.

The audit distinguishes four things throughout:

- **Specified rule:** behavior requested in the original prompt, even when it is an optimistic trading assumption.
- **Approved change:** behavior expressly accepted during the conversation.
- **Implementation convention:** a choice made where the prompt was ambiguous or incomplete; it is documented rather than presented as explicit approval.
- **Unresolved QA question:** a data, execution, reproducibility or interpretation issue that has not been independently validated.

The independent replay is frozen-input analysis. It makes no API calls and does not refresh or repair history. Counterfactual risk figures in this report are arithmetic comparisons, not completed alternative-strategy backtests.

## 2. The specification and how it evolved

The original request was for `ETF_Momentum_Test_1.py`, a C54 ETF momentum rotation backtest with Excel and offline HTML outputs. It specified Yahoo/yfinance daily prices, a 400-calendar-day warmup, monthly closing-price decisions, six target holdings, integer sizing, a 200-day entry gate, stop/rotation exits and a liquid-cash proxy.

Before implementation, two conflicts were raised and the user explicitly approved:

1. Use prices exactly 21/63/126/252 observations before the current close. With today's price at `iloc[-1]`, the older price is `iloc[-1-k]`, not literal `iloc[-k]`.
2. Limit purchases to available cash when drifting existing holdings leave less than a full one-sixth allocation.
3. Use the monthly excess-return numerator in Sortino, multiplied by the square root of 12, rather than an annualized numerator multiplied by the square root of 12 again.

The user paused work, pointed to `docs/sr-exit-research.md`, and said cached Nifty 500 candles already existed. That note described constituent-stock minute candles, not candles for the 54 ETFs or the Nifty 500 index itself. The user then instructed that all original strategy rules remain, with data changed to cached Fyers candles plus downloads of missing history from Fyers. The ETF universe was therefore not replaced with 500 stocks, and the support/resistance research strategy was not used.

No cached minute folders existed for the requested 54 ETFs or Nifty 500 index at the initial check. The completed strategy's price inputs were newly downloaded Fyers daily candles, with successfully completed downloads reused after interrupted attempts. The existing constituent-stock caches were not changed.

During the first live attempts, the initial HTTP connection method received a non-API rejection and mislabeled it as a credential problem. A request through the project's existing `requests` connection method confirmed that the user's saved login worked. The connection code was corrected. A subsequent response for early MIDSELIETF history had status `no_data` with an empty candle list; support for that explicit response was added. These two fixes affected ingestion/error handling, not the momentum, exit or sizing rules. Dedicated regression tests cover both cases.

The completed run checked all 54 ETFs, loaded 52, processed 68 rebalances and created the two reports. The browser-open call returned success. The run did not involve real orders, live monitoring, a parameter search, transaction-cost modeling or an out-of-sample selection procedure.

## 3. Run identity, artifacts and preservation

Requested start: **2021-01-01**. Requested inclusive end: **2026-08-31**. Initial capital: **₹1,000,000**. Requested download start after subtracting 400 calendar days: **2019-11-28**. The first rebalance was 2021-01-01 and the last was 2026-08-03. Final valuation used 2026-08-31. There were **1,404 benchmark-observed daily dates** in the valuation window.

Original artifacts:

- `ETF_Momentum_Test_1.py`: current implementation.
- `ETF_Momentum_Output/ETF_Momentum_Test_1_Results.xlsx`: saved five-sheet workbook.
- `ETF_Momentum_Output/ETF_Momentum_Test_1_Report.html`: saved offline chart/table report.
- `ETF_Momentum_Output/data_coverage.json`: original loaded/excluded-symbol coverage.
- `data/fyers/etf_momentum_daily/SYMBOL/daily.csv`: vendor daily OHLCV cache.
- `data/fyers/etf_momentum_daily/SYMBOL/requests.json`: successfully requested windows and returned row counts.
- `data/fyers/etf_momentum_daily/NSE_CM.csv`: cached Fyers symbol master.

All QA evidence is in the separate `ETF_Momentum_Output/QA` directory. `audit_manifest.json` fingerprints the current script, tests, documentation, original outputs, symbol master, and daily/requests input files using SHA-256. It also records the audit environment's library versions. Authentication files, tokens and secrets are not included.

**Reproducibility limitation:** the original script did not save a source hash, complete environment version manifest or original-run timestamp manifest at execution. The audit captures them now. That is not a retroactive guarantee of the exact original executable bytes or installed versions. The separate replay nevertheless reproduces the saved results with the current documented calculation logic and frozen input files.

## 4. Exact parameters and what they mean

| Parameter | Value | Operational meaning |
| --- | --- | --- |
| N_HOLD | 6 | At most six positions; six target ranks; target sizing denominator stays six even when slots are empty |
| LB | 21, 63, 126, 252 | Positional lookbacks in each ETF's available daily observations |
| WEIGHTS | 0.15, 0.40, 0.30, 0.15 | Weighted percentage-return score |
| DMA_PERIOD | 200 | Arithmetic mean of last 200 available closes, including current close |
| MIN_HISTORY | 262 | Total valid observations required both for global inclusion and for scoring on a date |
| SL_PCT | 0.15 | Exit when rebalance close is at or below 85% of entry price |
| TRAIL_PCT | 0.20 | Exit when rebalance close is at or below 80% of stored monthly-observed peak |
| LIQUID_RATE | 0.05 | Simple actual-calendar-days/365 interest credited at rebalances |
| RF | 0.06 | Monthly risk-free deduction is fixed at 0.005 |
| Units | Integer | Whole shares/units only; no fractional positions |
| Currency | INR | All cash, entry/exit costs, proceeds and values are in rupees |
| Fees / taxes / slippage | Zero | None were requested or applied |
| Execution price | Current available Close | Same close used for signal, ranking, gate, sizing and fill |
| Rebalance | First index-observed date each month | Not a weekday-only rule; special weekend sessions are retained when present in index history |
| Final liquidation | None | Open positions marked to final available close, not sold |

No minimum positive momentum score is imposed. Negative-scoring ETFs could be bought if they ranked in the top six and passed the DMA gate. No such purchase occurred in this run. No category quotas, category caps, correlation filter, volatility targeting, profit target, holding-time limit or benchmark trend gate exists.

There is no 6% stop/target from the support/resistance project. The rules for this run are the 15% hard stop and 20% monthly-peak trail described here.

## 5. Universe, symbol identity and eligibility

The universe and category strings were copied from the original prompt. Yahoo identifiers remain as reference strings (`SYMBOL.NS`, index `^CRSLDX`) but no Yahoo prices were used. ETFs are requested from Fyers as `NSE:SYMBOL-EQ`; the benchmark is `NSE:NIFTY500-INDEX`.

The symbol-master parser checks column index 9 for exact provider symbols. A symbol absent from today's master is still attempted using its exact historical EQ mapping, so current-master membership alone does not exclude it. There is no historical alias search, ISIN-based stitching or automatic renaming. A provider invalid-symbol error can exclude the ETF. Generic authentication/network/server failures stop the run instead of being converted into exclusions.

An ETF with fewer than 262 valid observations in the entire requested window is excluded permanently. An included ETF is still unscored until it has 262 observations at the particular rebalance date. This point-in-time gate prevents a recently available ETF from being scored using future observations merely because its final-window history is sufficient.

The first rebalance had **15 scored ETFs**, not 52. Two ETFs were globally excluded: **CHEMICAL, 194 observations**, and **GROWWHOSPI, 121 observations**. GROWWPOWER had 263 observations in the full download window, so it was included globally, but its 262nd observation occurred after the last rebalance; it never became eligible at a rebalance in this run. The full eligibility table appears in the appendix.

**Important distinction:** a file's first observed date is not a verified listing date. A `no_data` response may reflect pre-listing, a renamed symbol, provider coverage limits or another absence. Several ICICI ticker histories begin on the same date, 2023-12-20. QA must investigate whether older same-fund history exists under previous symbols. The loader did not resolve that question. If older history exists, both the early eligible universe and subsequent scores/trades could change.

**Category identity issue:** the prescribed labels are retained, but the saved Fyers master describes MOM50 as “MOTILAL OSWAL NIFTY 50 ETF” and MONQ50 as “MOTILAL OSWAL NASDAQ Q 50 ETF”; the prompt labels both `Factor`. These labels should be checked before interpreting factor/international exposure or category attribution. Categories do not affect ranking or trading, so correcting only a category label would change category reporting, not these trades.

## 6. Data pipeline in full

### 6.1 Credentials and provider calls

Credentials are read from Fyers environment variables, an optional token file, or saved local `data/fyers/auth.json`. No credentials were pasted into the audit. The saved JSON fallback is used when both app and token environment values are absent. Partially specified environment credentials are not silently completed from saved JSON.

The History request uses the Fyers data/history endpoint with:

- `symbol`: ETF EQ symbol or Nifty 500 index symbol;
- `resolution`: `D`;
- `date_format`: `1`;
- `range_from` and `range_to`: inclusive date strings;
- `cont_flag`: `1`.

The request chunk construction limits the endpoint difference to less than 365 days, giving at most 365 inclusive calendar dates. Missing dates are grouped across weekends/holidays when no already-covered required date intervenes. Downloads are sequential with a 0.35-second pause after a successful window. This is not a parallel downloader.

HTTP 429, server failures and selected provider rate-limit responses retry with exponential waits, up to five attempts. Network exceptions also retry. API rejection, malformed response, duplicate downloaded daily dates or invalid downloaded Close values stop processing. `s=no_data` plus an empty candle list, or a successful empty candle list, is accepted as a completed empty window. It is not proof that the historical instrument did not exist.

### 6.2 Timestamp conversion and daily prices

Daily timestamps are parsed as Unix seconds in UTC, converted to Asia/Kolkata, made timezone-naive and normalized to local dates. Rows are sorted and sliced to the requested inclusive range. Close must be finite and positive. Downloaded candles contain open, high, low, close and volume; only Close enters the strategy.

There is no use of open, intraday high, intraday low, volume, NAV, bid/ask, or the benchmark in entry/exit decisions. No independent dividend or split adjustment is performed. Fyers may already apply adjustments, but this run does not establish the exact provider adjustment policy or parity with yfinance auto-adjusted Close. `cont_flag=1` alone is not an independent corporate-action reconciliation.

### 6.3 Existing minute-cache reuse

The loader searches these specific roots:

- `data/fyers/candles/SYMBOL/*.parquet`;
- `data/fyers/ema5-indices/SYMBOL/*.parquet`.

It does not recursively search all data folders or infer ETF data from constituent stocks. Cached minute timestamps are interpreted via UTC then converted to IST. Only 09:15 through 15:29 is retained. Duplicate timestamps retain the last row. Each date is aggregated with first open, maximum high, minimum low, last close and summed volume. A date is reusable only when it contains 375 unique retained timestamps.

The code counts retained timestamps; it does not independently confirm that every timestamp is an exact minute start or enforce OHLC consistency in this branch. A malformed session containing sub-minute timestamps could satisfy the count incorrectly. Naive cached IST timestamps would also be interpreted incorrectly by the UTC conversion. These are untested reuse-branch concerns, not observed price-source issues in this run, because the requested minute-cache folders did not exist.

Special short or evening sessions do not satisfy the regular 375-count reuse rule. They must be obtained from the daily API rather than reconstructed from the minute cache. A last-minute close can differ from the vendor's official daily closing value. That mixed-source convention would matter in a future run with actual cached minute sessions.

### 6.4 Cache precedence and gap requests

Existing daily CSV rows take precedence over aggregated minute-cache rows on a duplicate date. Newly downloaded rows take precedence over prior rows on duplicate dates. Prices and request ledgers are written through temporary files and individual atomic replacements. The pair of files is not a single transaction.

The benchmark is loaded first. Before its sessions are known, benchmark missing dates are derived from all requested calendar dates. Once loaded, the benchmark's observed dates are the expected sessions for each ETF. Pre-first-price and post-last-price absences are not treated as proof of listing/delisting.

A request ledger records provider symbol, start, end and returned row count. A previously successful requested window suppresses future requests over its entire date span, even when the returned data were empty or internally incomplete. Therefore **“zero missing ranges on rerun” means “already requested,” not “independently complete.”** Repaired vendor data would not automatically be revisited. Original ledgers lack per-response raw payloads, HTTP headers, request timestamps, adjustment metadata and hashes.

The final Close series coerces values to numeric and drops null, nonfinite and nonpositive values. The downloaded branch rejects invalid Close earlier, but existing malformed cached values can be dropped without a separate exclusion ledger. The original script does not validate all OHLCV bounds or volume integrity at run time.

### 6.5 Observed data QA results

The retrospective raw OHLCV scan found no duplicate daily dates, nonfinite OHLCV rows, nonpositive price/negative-volume rows or inconsistent high/low bounds in the downloaded files. It found **2,872 zero-volume rows across ETFs and benchmark combined**. Index volume is not comparable to ETF turnover, so this combined count must not be interpreted as 2,872 illiquid ETF sessions. Fill-level checks are reported separately below.

Calendar comparison found:

- The index cache lacks **2020-08-10**, while 17 ETF histories contain that date. This is in warmup, not the live valuation window. It establishes a vendor-calendar discrepancy; it does not identify which source is correct without an exchange reference.
- MOVALUE lacks **2023-03-21, 2023-04-06, 2023-07-05 and 2023-07-19** relative to index-observed sessions within its history range.
- HNGSNGBEES lacks **2020-03-31**.
- GILT5YBEES lacks **2021-04-09, 2021-06-17, 2021-07-23 and 2021-08-03**.

There were no stale prices in actual rebalance score rows, held-position rebalance marks or daily held-position marks. That does not eliminate gap effects: missing observations alter history counts, lookback offsets and moving averages even when no held position needed a stale mark on the missing date.

The loader does not align each ETF to an exchange calendar before scoring. For an ETF with missing rows, “252 observations earlier” can span more than 252 exchange sessions. A separate QA replay with a verified calendar and a defined gap policy would be required to measure the trading impact.

## 7. The complete monthly decision sequence

All monthly decisions use the rebalance close or most recent earlier available close. There are no intramonth trades. The following order is exact.

### Step 1 — Cash interest before trades

Start with the cash left after the prior rebalance. Credit:

`interest = previous_cash × 0.05 × calendar_days_since_previous_rebalance / 365`.

Then add interest to cash. The first prior date is the requested START_DATE, not a pre-start trading date. If the first trading date were later than START_DATE, initial idle cash would earn interest for that gap. Here the first rebalance equaled START_DATE, so initial interest was zero.

Cash does not accrue separately every day in the daily chart. Interest is credited in a lump at the next rebalance. Earned interest remains in cash and can earn interest in subsequent intervals, so successive monthly credits compound through the cash balance even though each interval uses simple interest.

### Step 2 — Mark held positions

For each held symbol, use the last valid close on or before the rebalance date. Never use a later row. Mark `qty × price`. Existing quantity does not change during marking. Cash is not marked to ETF prices.

There is no maximum stale-price age, halt/delisting rule or tradability check. A missing same-day row would therefore permit a simulated fill at an older price. This did not occur in the completed run's scored or held rebalance rows, but it remains an implementation risk for other inputs.

### Step 3 — Ratchet the stored peak

Set `peak = max(previous_peak, rebalance_price)`. The initial peak is entry price. It is a maximum of observed **rebalance closes**, not daily closes or intraday highs. It never decreases during one position episode. A new episode after a sale resets the entry price, peak and trade ID.

### Step 4 — Compute all eligible momentum scores

For each ETF, slice history through the current date. Require at least 262 observations. Compute each return as `100 × (current_close / close_k_observations_earlier − 1)`. Form:

`score = 0.15×ret21 + 0.40×ret63 + 0.30×ret126 + 0.15×ret252`.

This is a weighted sum of percentage returns, not log returns, compounded returns, standardized returns or volatility-adjusted momentum. No score is calculated for ETFs with fewer than 262 available observations. History is measured from the downloaded warmup start, even if an ETF had older prices outside that window.

### Step 5 — Rank before applying the DMA gate

Sort all scored ETFs by descending score and select only the first six. Equal scores preserve the original universe insertion order; no alphabetical or category tie-breaker is added. No tolerance is applied to near-equal floating scores.

The top six is fixed before exits and new-entry checks. It is not recomputed after a skip. Lower ranks cannot substitute for a top-six ETF that fails its gate or cannot be purchased.

### Step 6 — Exit existing positions

Loop held positions in insertion order and evaluate:

1. **Hard stop:** `current_price <= entry_price × 0.85`.
2. **Trailing stop:** if no hard stop, `current_price <= stored_peak × 0.80`.
3. **Rotation:** if neither stop, symbol absent from current top six.
4. Otherwise hold.

Threshold equality triggers an exit. Only the first firing reason is recorded; multiple simultaneous conditions are not multiple exits. All units are sold. Proceeds are `qty × current_price`. There are no partial sales, stop-price fills, next-open fills, liquidity restrictions, fees or delayed cash settlement. All proceeds are immediately available to the entry loop.

The model is not a standing broker stop order. A close through a stop on a non-rebalance date has no trading effect. A gap through a threshold is sold at the rebalance close, not at the threshold.

### Step 7 — Enter new top-six symbols

After all exits, compute portfolio value once: remaining holdings at their current marks plus cash. Set target allocation once to that value divided by six. This total remains fixed during the entry loop; purchases merely exchange cash for stock at the same price, so the pre-fee total would not change.

Process targets in descending rank order:

- Already held: retain quantity, entry price and peak. Do not resize. Do not apply DMA as an exit rule.
- Not held and `price <= mean(last 200 available closes)`: skip.
- Not held and price strictly above that average: calculate desired integer quantity.
- `desired_qty = floor(target_allocation / price)`.
- `affordable_qty = floor(max(cash, 0) / price)`.
- `actual_qty = min(desired_qty, affordable_qty)`.
- Zero actual quantity means skip, not borrow, fractional fill or lower-rank substitution.
- Otherwise deduct `actual_qty × price`, assign the next sequential trade ID, and record entry.

Rank order matters when cash is scarce. A later-ranked purchase can be smaller because earlier purchases used cash. Cash-limited entries are not normalized back to full one-sixth weights later. The run had **49 cash-limited purchases out of 107 purchases**. This approved safeguard materially affects sizing; the strategy did not always buy a full one-sixth position.

The DMA is an **entry-only** gate. The run had four held-position snapshots at or below DMA which remained held because no exit condition fired. No positive-score threshold exists, although all actual entries had positive scores.

A stop exit does not remove the ETF from the already-fixed target list and there is no cooldown. If it remains top six and passes DMA, it can re-enter on the same date and price. That occurred once, for SILVERBEES on 2026-07-01: old trade 85 closed and new trade 104 opened. It is an exact consequence of the requested exit-then-entry sequence, not a separate intramonth signal.

### Step 8 — Record post-trade state

Record the date, month label, total portfolio value, cash, number held, monthly/cumulative return, monthly drawdown, holdings, exits and entries. Internally save the symbol-to-quantity state for reconstructing daily marks.

The main Excel monthly sheet excludes that internal `port_state` dictionary. This audit exports equivalent quantities, values and IDs to `holding_snapshots.csv`. The original output did not retain full decision reasons, affordability calculations, return components or DMA values; those are supplied in this audit's reconstructed ledgers.

## 8. Actual first-day example

On 2021-01-01, cash was ₹1,000,000, no positions were open, initial interest was zero and 15 ETFs were eligible. Target allocation was ₹166,666.6667 per new entry. The ranked purchases were BANKBEES, MID150BEES, MOM100, NIFTYBEES, MOM50 and PSUBNKBEES. All passed DMA. Integer rounding left **₹271.60** cash and portfolio value remained exactly ₹1,000,000.

The first-entry table in the appendix gives all prices, DMA values, scores, quantities, costs and remaining cash. It is a concrete reference case for testing score order and floor sizing.

On 2021-02-01, the ICICIB22 entry illustrates cash drift: target allocation was approximately ₹173,061.90, implying 5,105 units at ₹33.90. Available cash was ₹170,133.35, allowing only 5,018 units. The script bought 5,018 units for ₹170,110.20 and left ₹23.15. It did not sell winners to restore exact weights or finance the remaining 87 units.

## 9. Stops, peaks, skipped slots and real path examples

Only **three entry checks failed DMA**:

- DIVOPPBEES on 2022-06-01: close ₹43.47, DMA ₹44.94995, rank 6.
- EBBETF0430 on 2022-07-01: close ₹1,178.53, DMA ₹1,186.96955, rank 5.
- GILT5YBEES on 2022-07-01: close ₹48.67, DMA ₹49.17240, rank 6.

Those slots stayed empty. There were no zero-quantity skips. Holdings counts were six at 66 rebalances, five at June 2022's rebalance and four at July 2022's rebalance.

The actual exit counts were **99 Rotation, 2 Trail, 0 SL**. The trailing exits were:

- SELECTIPO trade 18: bought 2021-10-01 at ₹244.25, sold 2022-07-01 at ₹242.55, 717 units. Monthly-observed peak ₹305.00, trail threshold ₹244.00. Exit price was below the trail threshold and above the hard-stop threshold. PnL was −₹1,218.90, or −0.6960%.
- SILVERBEES trade 85: bought 2025-07-01 at ₹103.42, sold 2026-07-01 at ₹211.34, 4,586 units. Monthly-observed peak ₹274.65, trail threshold ₹219.72. PnL was ₹494,921.12, or 104.3512%. The same ETF was purchased again that date as trade 104.

Zero SL exits does not mean the 15% level was never breached. Daily-close path diagnostics found three lots that traded at or below entry minus 15% between rebalances:

| Trade | ETF | First daily-close breach | Worst daily-close return from entry | Breach dates count |
| --- | --- | --- | --- | --- |
| 22 | PSUBNKBEES | 2022-03-07 | −16.9497% | 2 |
| 67 | HNGSNGBEES | 2024-10-16 | −18.1264% | 9 |
| 94 | MOVALUE | 2026-03-23 | −15.6095% | 3 |

These diagnostics do not create retrospective daily exits. They establish that a daily stop variant would be a different strategy. Intraday lows might show additional breaches; this diagnostic uses daily closes only.

Across all 107 episodes, **82** had a higher daily-close peak than the stored monthly-observed peak. For SILVERBEES trade 85, the highest cached daily close during the episode was ₹351.91, while the stored exit-record peak was ₹274.65. This is consistent with the monthly peak-update rule. The column named `peak_price` should not be described as the highest price observed on every daily bar.

## 10. Fill feasibility and liquidity evidence

The strategy uses Close without volume constraints. QA found **12 fills associated with zero reported daily volume**: six purchases and six sales, involving DIVOPPBEES and FMCGIETF. These are six closed lots, each with both endpoints reporting zero volume. Their dates and quantities appear in the liquidity appendix and CSV.

A MOM50 purchase on **2021-09-01** bought **1,244 units** against reported daily volume of **821**, or **151.52%** of that day's recorded volume. Another MOM50 purchase, on 2021-01-01, used 59.37% of the reported daily volume. Full-day volume is already a generous reference for a close-specific fill; an end-of-day fill would normally have a smaller available window.

This is a material feasibility/data-validation issue. Zero volume may mean an actual zero-trade session, missing vendor volume, an adjusted/synthetic history or another field convention. This audit does not establish which explanation applies. If the volume units are exchange-traded units and the history is complete, a simulated purchase larger than all recorded units traded that day cannot be justified as a feasible fill at the recorded close. The program makes no such feasibility check.

Investigate provider volume units, price/volume lineage, independent exchange turnover, and whether these historical candles represent genuine ETF trading. Then define a participation/slippage rule and rerun a separate sensitivity case. Do not silently edit the baseline while calling it the original result.

## 11. Daily portfolio reconstruction

The daily curve was generated after the monthly trading loop, not by a daily execution simulator. For each segment from a rebalance date inclusive to the next rebalance exclusive:

`daily_value = recorded_post_rebalance_cash + sum(post_rebalance_qty × daily_available_close)`.

Quantities remain fixed. Prices are forward-filled without looking ahead. A zero-fill fallback exists for an impossible/unavailable starting mark, but with a valid entry history there should already be a prior price; no such mark was observed in this run. Cash remains constant across the segment. The next rebalance's recorded interest produces a cash jump at that next rebalance.

The monthly entry date uses post-trade positions. The prior day's state applies before it. Since trades exchange holdings and cash at the same Close with no fees, switching from pre-trade to post-trade state does not change equity at that date. This would require more care with spread/slippage, next-open fills, delayed settlement or different execution prices.

The daily date grid is **benchmark-observed dates**, not the union of all ETF dates and not an independently validated NSE calendar. A missing index bar can omit a trading date from the curve and can delay a rebalance if it was the true first trading day of a month. The audit found the warmup discrepancy described earlier; it did not independently reconcile every live-window session with an exchange calendar.

The portfolio curve is normalized to its first daily value, while the benchmark is normalized to its first index close. Both start at 100. The benchmark's rupee series assumes fractional index-equivalent investment with the same ₹1,000,000; it does not model purchasing an actual ETF, integer units, fees or tracking error. The index is never traded by the strategy.

## 12. End-of-run accounting

There is no 2026-08-31 rebalance or liquidation. Six positions remain open and are marked to their last available Close through that date. The open-position holding-day count uses the requested END_DATE; if data ended earlier in a different run, that count could be later than the final actual price mark. Here final data reach the requested end.

Cash is not credited for the 28 days from 2026-08-03 to 2026-08-31. The omitted terminal liquid interest would be approximately **₹0.0259** because terminal cash is only ₹6.7559. It is immaterial in this run but could matter in a cash-heavy ending portfolio.

The accounting bridge is:

| Component | INR |
| --- | ---: |
| Initial capital | 1,000,000.00 |
| Realized PnL on closed trades | 2,725,624.11 |
| Unrealized PnL on ending positions | 488,477.83 |
| Cash interest credited at rebalances | 3,309.24 |
| Final portfolio value | **4,217,411.18** |

The alternative endpoint bridge is final open-position market values plus final cash of ₹6.7559. Original workbook rounding displays ₹6.76 but calculations retain floating precision.

No realized/unrealized profit is counted twice. Entry costs remove cash; sale proceeds restore cash; realized profit is only the difference. Open-position profit is only final market value minus its remaining entry cost.

## 13. Every performance formula and time convention

### 13.1 Monthly return series

The monthly sheet records **post-trade first-trading-day snapshots**, not calendar month-end NAVs. The first return compares the first snapshot to initial capital; it equals zero in this run. Later returns compare consecutive rebalance snapshots. A value labelled March 2021 therefore covers 2021-02-01 close to 2021-03-01 close. It is not a return from March 1 to March 31.

There are 68 return values, including the initial zero, and 67 actual inter-rebalance holding intervals. The final 2026-08-03 to 2026-08-31 period is not a monthly snapshot return. It increased equity by **3.9563%** and is included in final value and CAGR, but excluded from Sharpe, Sortino, monthly volatility, monthly win rate, monthly MaxDD and the rebalance-month heatmap.

This is a mixed-frequency reporting convention. It follows the specified monthly snapshots and requested final valuation, but should be explicit in any comparison to another system.

### 13.2 CAGR and benchmark CAGR

`years = (END_DATE − START_DATE).days / 365.25`.

`CAGR% = 100 × ((final_daily_value / initial_capital)^(1/years) − 1)`.

The final daily value is ₹4,217,411.18, giving **28.94235%**. The last monthly snapshot was ₹4,056,909.09. Using that value with the same requested elapsed years would give **28.06174%**, an arithmetic diagnostic rather than an alternative correctly matched-endpoint performance estimate.

Benchmark value is `initial_capital × final_index_close / first_index_close`. Its final value is ₹2,025,983.17 and CAGR **13.28124%**. Benchmark CAGR uses the same requested elapsed years. In another run with missing start/end data, the elapsed requested period could differ from the actual mark-to-mark span; this run's endpoints exist.

### 13.3 Drawdown and Calmar

Monthly high-water starts at initial capital and updates at each monthly snapshot. `monthly_dd% = 100 × (snapshot_value / monthly_high_water − 1)`. The Summary/KPI value is the **most negative** monthly drawdown, **−12.71268%**.

Daily high-water uses the running daily maximum floored at initial capital. `daily_dd% = 100 × (daily_value / daily_high_water − 1)`. Daily maximum drawdown is **−26.56823%**. The peak was 2026-01-29, approximately ₹4,813,472.02; the trough was 2026-03-23, approximately ₹3,534,617.71. The peak was not recovered by 2026-08-31.

The saved Calmar uses CAGR divided by absolute **monthly** MaxDD: **2.27665**. Dividing the same CAGR by daily MaxDD gives **1.08936**. This second number is a risk-definition comparison, not a change to saved results. The daily chart uses the daily minimum for its line/annotation and does not borrow the monthly minimum.

### 13.4 Sharpe, volatility and Sortino

Returns are decimal monthly returns. Sample standard deviation uses `ddof=1`.

- `Sharpe = (mean(monthly_returns) − 0.06/12) / sample_std(monthly_returns) × sqrt(12)` = **1.20344**.
- `Volatility% = sample_std(monthly_returns) × sqrt(12) × 100` = **16.93080%**.
- `Sortino = (mean(monthly_returns) − 0.06/12) / sample_std(negative_monthly_returns_only) × sqrt(12)` = **1.99031**.

The risk-free deduction is the fixed 0.5% per return observation, even for the initial zero return and unequal calendar intervals. It is not scaled by actual days in each interval. Excluding just the initial zero produces Sharpe **1.21937**, holding all other conventions constant.

The Sortino numerator scaling was approved. Its denominator remains the prompt's conditional sample standard deviation of returns below zero. This is not an RMS downside deviation against the 0.5% target and is not based on all returns below the risk-free rate. Systems using those other definitions will not match this number. Undefined or zero denominators produce NaN/N/A rather than infinity.

### 13.5 Other summary metrics

- WinRate_M%: count of positive snapshot returns divided by all 68 values, including the initial zero = **67.64706%**.
- Alpha%: strategy CAGR minus benchmark CAGR = **15.66110 percentage points**. It is not a beta-adjusted regression alpha or statistical significance estimate.
- N_Trades: closed position episodes only = **101**; it excludes the six still-open episodes.
- Trade_WR%: closed trades with positive INR PnL divided by all closed trades = **61.38614%**, 62 wins and 39 losses/nonwins.
- Avg_Hold_Days: average calendar-day entry-to-exit span = **117.19802**. It is not trading sessions and is not inclusive date counting.
- Avg_PnL%: arithmetic unweighted mean of closed-trade percentage returns = **9.32312%**. It is not portfolio CAGR or capital-weighted expectancy.
- Best_Trade%: highest closed-trade percentage return = **104.35119%**, SILVERBEES trade 85.
- Worst_Trade%: lowest closed-trade percentage return = **−13.31682%**, MOVALUE trade 94.
- Exit counts: first recorded exit reason only; SL 0, Trail 2, Rotation 99.

Profit factor **5.02817**, realized/unrealized decomposition and intratrade path diagnostics are additional QA calculations, not additional fields silently added to the original strategy summary.

### 13.6 Annual returns

Annual returns use each year's final daily value divided by the previous year's final daily value. The first year is anchored to initial capital. 2026 is partial through August 31. These are calendar-year daily endpoints, distinct from the first-of-month risk series. This endpoint convention was an implementation choice for the unspecified annual-return detail.

Strategy returns were 32.32935%, 11.53725%, 42.82443%, 32.92182%, 35.47706%, and 11.09776% for 2021 through partial 2026. Benchmark counterparts and exact dates appear in the annual table and CSV.

## 14. Outputs: what they contain and omit

The original workbook has five sheets:

1. Summary: all requested metrics, daily chart MaxDD as an additional row, and annual returns.
2. Monthly_Portfolio: one row per rebalance with the requested 11 fields; quantities/internal state are not exported there.
3. Closed_Trades: all 16 requested trade-record fields, sorted by exit date; green rows for positive INR profit, red rows for zero/negative profit.
4. Open_Positions: the requested 11 fields; no original open-position trade ID column.
5. Momentum_Scores: 1,939 eligible ETF/date rows with score, top-six indicator and post-trade held indicator. Ineligible ETFs have no score rows; absence is not a score of zero.

The HTML includes the required ten sections in order: header, eight KPI cards, daily normalized portfolio/benchmark curve, daily drawdown curve, rebalance-month heatmap, annual returns, four trade-analysis plots, sortable full closed trades, open positions and strategy rules. Plotly JavaScript is bundled once inline; subsequent charts reuse it. No external script-source tag is present. Pie subplot type is explicitly `domain`. Color-coded trades and sorting use local HTML/JavaScript.

The closed-trades HTML table also includes momentum score at entry, beyond the shorter visual-column list in the prompt. Empty-trade cases show an empty-state message and NaN summary statistics as N/A. The report was verified structurally and with synthetic rendering-file creation; this audit did not perform a full visual browser screenshot review of every chart or browser-specific interaction.

The original script's skip behavior checks only whether both report paths exist. It does not check file size, file integrity, parameters, data freshness or agreement between the pair. Changing inputs and rerunning without moving both old outputs will open the old report and skip calculation. If one old output remains and a new attempt writes the other, an interrupted process can leave a mixed pair. Individual output-file writes are atomic, but the report pair is not transactional.

## 15. Compliance and interpretation matrix

| Requirement | Actual implementation | QA classification |
| --- | --- | --- |
| Exact C54 symbols/category labels | Retained | Matches specification; category meaning requires separate review |
| yfinance-only source | Replaced with cache-first Fyers | Expressly approved source change |
| 400-calendar-day warmup | 2019-11-28 through end | Matches |
| Full-window history exclusion | Fewer than 262 valid observations excluded | Matches |
| Point-in-time history gate | At least 262 observations through date | Matches |
| Exact trading lookbacks | `-1-k` indexing | Expressly approved conflict resolution |
| Weighted score | 15/40/30/15 weighted percentage returns | Matches |
| First trading day each month | First benchmark-observed date | Implementation calendar convention; validate against exchange dates |
| All actions at rebalance Close | Signals and fills at the same available Close | Matches requested model; executable timing unverified |
| No intramonth action | No intramonth trading or peak updates | Matches |
| Interest first | Prior idle cash, 5%, actual days/365 | Matches |
| Mark then ratchet peaks | Monthly marks only | Matches sequence; trade-field name can be misunderstood |
| Rank top six before gate | Fixed target list | Matches |
| SL before Trail before Rotation | First reason only | Matches |
| Full sale proceeds added to cash | No fees or settlement lag | Matches; execution/settlement assumption |
| New entry DMA | Strictly greater than last-200-close average | Matches |
| No rank-seven substitution | Slots remain empty | Matches |
| Equal-size new entries | Target V/6 before entry loop | Matches target; cash cap can reduce actual size |
| Cash-limited whole units | Minimum of target and affordable floors | Expressly approved addition |
| Existing positions drift | No rescaling, no DMA exit | Matches |
| Same-date stop re-entry | Allowed if top six and gate passes | Consequence of sequence; not explicitly prohibited |
| Final value | Final daily mark | Endpoint interpretation; risk series ends earlier |
| Terminal cash interest | None after final rebalance | Follows monthly-only interest sequence; document omission |
| Year length | Requested days/365.25 | Implementation convention |
| Sortino numerator | Monthly excess times sqrt(12) | Expressly approved |
| Sortino downside | Sample std of negative returns only | Literal denominator convention; differs from other downside measures |
| KPI MaxDD / Calmar | Monthly DD | Matches monthly-metric specification; does not measure worst daily risk |
| Daily curve and DD | Fixed segment state; constant cash | Matches requested reconstruction |
| Annual returns | Daily calendar-year endpoints | Implementation convention |
| Excel five sheets and colors | Present | Matches |
| Offline HTML and domain pie | Present | Matches structural checks |
| Skip before download | Also before installing dependencies | Matches functional requirement; resolves competing “auto-install first” instruction |
| Dependency list | Original five plus pyarrow and requests | Source/cache-driven extension, not literal original external-library list |
| Monetary text / Windows UTF-8 | Implemented | Matches |
| Whole backtest lookahead test | Not part of original nine tests | Unresolved test gap |
| Split/dividend parity | Not independently established | Unresolved data gap |
| Trading costs and liquidity | Not modeled | Requested gross model; material realism gap |

## 16. Prioritized QA findings and next checks

Severity here indicates potential importance, not proof that the reported return is wrong. Preserve the original baseline and make any changed-rule cases separately identifiable.

| ID | Priority | Finding / why it matters | Required QA action |
| --- | --- | --- | --- |
| QA-01 | High | Current-close signals are filled at that same Close, with unlimited assumed liquidity | Specify a feasible decision/fill timeline; test prior-close/next-open or justified close-auction execution in a separate case |
| QA-02 | High | 12 zero-volume fills; one 151.52%-of-daily-volume purchase | Verify provider volume units and historical turnover, then test feasible participation, spread and price impact |
| QA-03 | High | Source changed from Yahoo; no independent corporate-action/dividend reconciliation | Check adjustment conventions, quantities/cost bases around actions and benchmark comparability |
| QA-04 | High | Several symbols first appear on a shared 2023-12-20 date; first available price is not verified inception | Reconcile fund identities/ISINs and ticker changes; stitch history only with an explicit validated policy |
| QA-05 | High interpretation | Daily DD −26.57% versus displayed monthly −12.71%; monthly Calmar 2.28 versus daily-DD denominator 1.09 | Require explicit frequency labels and use matched-frequency risk comparisons |
| QA-06 | High interpretation | Monthly-only stops permit daily −15% breaches; 82 episode peaks exceed stored monthly peak | Verify that monthly stops were truly intended; alternative daily stops need a full independent replay |
| QA-07 | Medium | Final holding period contributes 3.9563% to final value/CAGR but not monthly risk metrics | Define matched endpoints for comparison; retain original as one documented convention |
| QA-08 | Medium | Initial zero included in Sharpe/volatility/win-rate; interval lengths vary | Test the documented count and an explicitly separate endpoint/initial-observation convention |
| QA-09 | Medium | Requested-window ledger suppresses repairs of incomplete/empty successful responses | Add a completeness audit and deliberate refresh policy in a future revision; do not confuse “requested” with “complete” |
| QA-10 | Medium | Benchmark calendar discrepancy and ETF missing observations | Cross-check an exchange calendar and define positional-vs-calendar gap semantics |
| QA-11 | Medium | Same-day SILVERBEES stop/re-entry; rank-first cash allocation | Decide whether this exact sequence is desired; test cooldown only as a changed strategy |
| QA-12 | Medium interpretation | Sortino denominator is conditional negative-return standard deviation; Alpha is CAGR difference | Match definitions across systems; avoid labeling them as alternative conventional measures |
| QA-13 | Medium reporting | MOM50 and MONQ50 prescribed category labels conflict with apparent fund descriptions | Verify categories for attribution/exposure reporting; category-only edits do not affect trading |
| QA-14 | Medium | Existence-only output skip can return stale or mixed reports | Future version should bind artifacts to input/config/data fingerprints and validate pair completeness |
| QA-15 | Medium | No original-run environment/source hash or point-in-time universe design | Preserve this audit bundle and require complete run manifests on future experiments |
| QA-16 | Lower here, larger in other runs | No terminal cash accrual; unbounded stale-price fallback; minute-cache branch assumptions | Test cash-heavy endings, missing final prices, halted assets, naive timestamps and special sessions |
| QA-17 | Medium | Returns are gross and final holdings are unliquidated; index comparison assumes ideal fractional exposure | Apply matched costs/terminal treatment in a separately named execution comparison |

No historical membership reconstruction, survivorship correction, re-selection of the C54 universe, walk-forward validation, bootstrap uncertainty, benchmark beta estimation, spread model, market-depth reconstruction, statutory tax model or settlement simulator was performed. These are additional research tasks, not hidden parts of this backtest.

## 17. Validation: what passed and what remains untested

Nine focused offline tests passed during this audit. They check:

1. Exact lookback arithmetic, 262-observation gate, and unchanged scoring after modifying future prices.
2. Synthetic SL priority, trailing exit, rotation, same-date re-entry, intramonth crash with no trade, integer units, nonnegative cash and daily/monthly endpoint alignment.
3. Actual-days cash interest and no replacement by rank seven when top-six entries fail strict DMA.
4. Missing-date range grouping, protection of cached required dates, and maximum chunk length.
5. Empty-trade Excel/HTML generation, sheet structure, inline Plotly and no external script tags.
6. Downloads only missing synthetic sessions and cache reuse without new calls.
7. Positive/negative trade-row coloring. Despite its broad name, this particular test does not independently test CAGR arithmetic.
8. A non-API HTTP rejection is not mislabeled as an expired token.
9. Explicit empty `no_data` response is accepted as a history absence.

The separate audit replay additionally checks all monthly cash/value/return/DD fields and holdings/exits/entries, every closed-trade field, every score/top-six/held row, final positions, all summary formulas and annual returns, sequential entry IDs, positive integer quantities, maximum holdings, nonnegative cash, daily drawdown and profit decomposition. Exact check count and pass/fail evidence are in `verification_checks.csv`. Floating calculations use strict explicit tolerances; spreadsheet numeric representation need not be bit-identical.

The replay uses independently written NumPy search-indexing and accounting code. It imports only the strategy's universe/configuration constants, not its score, backtest or metric functions for replay. Therefore it is stronger than calling the same backtest function twice, but it still implements the same intended assumptions and uses the same market data. A duplicated conceptual assumption can remain in both implementations.

Important untested cases include: a full backtest-prefix future-data invariance test; independently verified exchange sessions and corporate actions; missing/stale trade-day prices; duplicate/malformed cached CSVs; corrupt request ledgers; refreshed data inside previously successful empty windows; both-output skip with changed parameters; output pair interruption; exact tie ordering; tiny/high-priced instruments causing zero purchases; cache minute timestamp defects and special sessions; provider error/retry combinations beyond the two covered cases; realistic order fill/settlement/costs; alternative Sortino definitions; and screenshot/interaction QA across browsers.

No claim that “nine tests prove the strategy is correct” is appropriate. The tests and replay cover identified arithmetic and implementation conditions; they do not validate the market-data or execution assumptions.

## 18. Reproduction and evidence instructions

For the existing strategy's normal command, both saved outputs currently exist, so the script **will skip**:

`.venv/bin/python ETF_Momentum_Test_1.py`

To reproduce tests without refreshing data:

`.venv/bin/python -m pytest tests/test_etf_momentum_test_1.py -q`

To reproduce this independent read-only audit from repository root:

`.venv/bin/python scratch/build_etf_qa_report.py`

That writes QA CSV/JSON evidence only. It does not overwrite the original Excel/HTML and does not make Fyers requests. Run the narrative renderer only when deliberately regenerating the QA document from the evidence. The bundle includes a copy of the original pasted prompt, current source/tests, frozen relevant daily inputs and request ledgers, original results and this audit. No authentication file is bundled.

For future strategy variations, use separate names/output directories and record the precise changed rule. Do not remove the original outputs merely to experiment. Keep the baseline and changed-run artifacts distinguishable, especially for daily stop variants, alias-stitched history, transaction-cost cases and alternate return endpoints.

The following appendices contain the complete simulated trading story: every month, every candidate entry decision, every held-position exit/hold check, all final holdings, every closed trade, original metrics and evidence-file definitions. All eligible score rows and all daily individual position marks are supplied as CSV because those full matrices are larger than a readable narrative.




## Appendix A — Evidence inventory

| Evidence file | Contents |
| --- | --- |
| [rebalance_ledger.csv](/Users/pranjal007/Documents/ChatGPT/ALgo/ETF_Momentum_Output/QA/rebalance_ledger.csv) | 68 dates; original monthly fields plus pre-interest cash, interest days, credited interest, sell proceeds, buy cost, sizing value, target allocation, eligible count and target list. |
| [entry_ledger.csv](/Users/pranjal007/Documents/ChatGPT/ALgo/ETF_Momentum_Output/QA/entry_ledger.csv) | 107 episodes; entry ID, rank, score, DMA, observed price date, desired/affordable/actual quantity, cost, cash restriction and cash before/after. |
| [exit_ledger.csv](/Users/pranjal007/Documents/ChatGPT/ALgo/ETF_Momentum_Output/QA/exit_ledger.csv) | 101 closed trades; all original 16 trade-record fields, independently reconstructed. |
| [decision_ledger.csv](/Users/pranjal007/Documents/ChatGPT/ALgo/ETF_Momentum_Output/QA/decision_ledger.csv) | Every existing-position exit/hold check and every top-six entry/held/skip check; simultaneous exit flags, thresholds, ranks, DMA and cash calculation fields. |
| [holding_snapshots.csv](/Users/pranjal007/Documents/ChatGPT/ALgo/ETF_Momentum_Output/QA/holding_snapshots.csv) | Every post-trade monthly position; ID, quantity, entry details, close/source date, value, weight, stored peak, stops and DMA. |
| [momentum_components.csv](/Users/pranjal007/Documents/ChatGPT/ALgo/ETF_Momentum_Output/QA/momentum_components.csv) | All 1,939 eligible ETF/date observations; source close/date, history length, four percentage-return components, weighted score, rank, DMA, top-six and held flags. |
| [daily_equity.csv](/Users/pranjal007/Documents/ChatGPT/ALgo/ETF_Momentum_Output/QA/daily_equity.csv) | All 1,404 benchmark-observed dates; portfolio, cash, benchmark-equivalent value and strategy/benchmark drawdown. |
| [daily_holding_marks.csv](/Users/pranjal007/Documents/ChatGPT/ALgo/ETF_Momentum_Output/QA/daily_holding_marks.csv) | Every held ETF on each valuation date; episode ID, quantity, source-price date/age, close and marked value. |
| [final_positions.csv](/Users/pranjal007/Documents/ChatGPT/ALgo/ETF_Momentum_Output/QA/final_positions.csv) | Six final open episodes including reconstructed original entry IDs, valuation, cost, PnL and holding days. |
| [universe_coverage.csv](/Users/pranjal007/Documents/ChatGPT/ALgo/ETF_Momentum_Output/QA/universe_coverage.csv) | All 54 ETFs plus benchmark; identities, row counts, observed endpoints, 262nd observation, first eligible rebalance and calendar-gap counts. |
| [calendar_gaps.csv](/Users/pranjal007/Documents/ChatGPT/ALgo/ETF_Momentum_Output/QA/calendar_gaps.csv) | All index/ETF observed-session discrepancies within each instrument historical span; warmup included. |
| [raw_ohlcv_checks.csv](/Users/pranjal007/Documents/ChatGPT/ALgo/ETF_Momentum_Output/QA/raw_ohlcv_checks.csv) | Per-instrument duplicates, finiteness, positivity, OHLC bounds and zero-volume row counts. |
| [fill_liquidity_diagnostics.csv](/Users/pranjal007/Documents/ChatGPT/ALgo/ETF_Momentum_Output/QA/fill_liquidity_diagnostics.csv) | 208 simulated fills; daily reported volume and quantity/full-day-volume ratio when volume is positive. |
| [trade_path_diagnostics.csv](/Users/pranjal007/Documents/ChatGPT/ALgo/ETF_Momentum_Output/QA/trade_path_diagnostics.csv) | 107 episodes; daily-close MAE/MFE, daily versus stored monthly peak, observed hard-stop/trail breach dates and counts. These do not change actual trades. |
| [same_day_reentries.csv](/Users/pranjal007/Documents/ChatGPT/ALgo/ETF_Momentum_Output/QA/same_day_reentries.csv) | One SILVERBEES stop/re-entry case. |
| [annual_returns.csv](/Users/pranjal007/Documents/ChatGPT/ALgo/ETF_Momentum_Output/QA/annual_returns.csv) | Strategy and benchmark calendar-year endpoint returns and exact first/last mark dates. |
| [verification_checks.csv](/Users/pranjal007/Documents/ChatGPT/ALgo/ETF_Momentum_Output/QA/verification_checks.csv) | 75 reproducibility/preservation checks; all pass. |
| [audit_manifest.json](/Users/pranjal007/Documents/ChatGPT/ALgo/ETF_Momentum_Output/QA/audit_manifest.json) | Input/artifact SHA-256 fingerprints, audit environment versions, original result hashes and audit statistics. No credentials. |
| [audit_context.json](/Users/pranjal007/Documents/ChatGPT/ALgo/ETF_Momentum_Output/QA/audit_context.json) | Non-secret context used to generate the narrative. |
| [Original_User_Prompt.txt](/Users/pranjal007/Documents/ChatGPT/ALgo/ETF_Momentum_Output/QA/Original_User_Prompt.txt) | Original pasted user specification, retained verbatim. |


CSV floats are exported with 12 significant digits for review; raw cache CSVs and the original workbook retain their own precision. The recorded numeric comparisons occur before CSV formatting. Pandas date-only columns use YYYY-MM-DD. “—” in this narrative means absent/not applicable, not zero.


## Appendix B — Environment, source map and complete summary

| Package | Version |
| --- | --- |
| Python | 3.14.3 |
| pandas | 3.0.6 |
| numpy | 2.5.3 |
| openpyxl | 3.1.5 |
| plotly | 7.1.0 |
| pyarrow | 25.0.1 |
| requests | 2.34.2 |
| yfinance | 1.7.0 |

| Function | Source line | Source |
| --- | --- | --- |
| _ensure | 30 | [_ensure](/Users/pranjal007/Documents/ChatGPT/ALgo/ETF_Momentum_Test_1.py:30) |
| credentials | 117 | [credentials](/Users/pranjal007/Documents/ChatGPT/ALgo/ETF_Momentum_Test_1.py:117) |
| fyers_history | 133 | [fyers_history](/Users/pranjal007/Documents/ChatGPT/ALgo/ETF_Momentum_Test_1.py:133) |
| symbol_map | 189 | [symbol_map](/Users/pranjal007/Documents/ChatGPT/ALgo/ETF_Momentum_Test_1.py:189) |
| cached_minutes | 206 | [cached_minutes](/Users/pranjal007/Documents/ChatGPT/ALgo/ETF_Momentum_Test_1.py:206) |
| missing_ranges | 236 | [missing_ranges](/Users/pranjal007/Documents/ChatGPT/ALgo/ETF_Momentum_Test_1.py:236) |
| load_instrument | 253 | [load_instrument](/Users/pranjal007/Documents/ChatGPT/ALgo/ETF_Momentum_Test_1.py:253) |
| download_data | 294 | [download_data](/Users/pranjal007/Documents/ChatGPT/ALgo/ETF_Momentum_Test_1.py:294) |
| momentum_scores | 328 | [momentum_scores](/Users/pranjal007/Documents/ChatGPT/ALgo/ETF_Momentum_Test_1.py:328) |
| price_at | 341 | [price_at](/Users/pranjal007/Documents/ChatGPT/ALgo/ETF_Momentum_Test_1.py:341) |
| backtest | 345 | [backtest](/Users/pranjal007/Documents/ChatGPT/ALgo/ETF_Momentum_Test_1.py:345) |
| metrics | 447 | [metrics](/Users/pranjal007/Documents/ChatGPT/ALgo/ETF_Momentum_Test_1.py:447) |
| save_excel | 486 | [save_excel](/Users/pranjal007/Documents/ChatGPT/ALgo/ETF_Momentum_Test_1.py:486) |
| fmt | 523 | [fmt](/Users/pranjal007/Documents/ChatGPT/ALgo/ETF_Momentum_Test_1.py:523) |
| sortable_table | 529 | [sortable_table](/Users/pranjal007/Documents/ChatGPT/ALgo/ETF_Momentum_Test_1.py:529) |
| save_html | 559 | [save_html](/Users/pranjal007/Documents/ChatGPT/ALgo/ETF_Momentum_Test_1.py:559) |
| main | 656 | [main](/Users/pranjal007/Documents/ChatGPT/ALgo/ETF_Momentum_Test_1.py:656) |

| metric | value |
| --- | --- |
| CAGR% | 28.942346 |
| MaxDD% | -12.712675 |
| Sharpe | 1.20344 |
| Sortino | 1.990313 |
| Calmar | 2.276653 |
| Volatility% | 16.930796 |
| WinRate_M% | 67.647059 |
| BM_CAGR% | 13.281241 |
| Alpha% | 15.661105 |
| Final_Value | 4,217,411.17591 |
| N_Trades | 101 |
| Trade_WR% | 61.386139 |
| Avg_Hold_Days | 117.19802 |
| Avg_PnL% | 9.323122 |
| Best_Trade% | 104.351189 |
| Worst_Trade% | -13.316824 |
| Exit_SL | 0 |
| Exit_Trail | 2 |
| Exit_Rotation | 99 |
| Daily_MaxDD% (chart) | -26.56823 |
| Annual_Return_2021% | 32.329345 |
| Annual_Return_2022% | 11.537247 |
| Annual_Return_2023% | 42.824432 |
| Annual_Return_2024% | 32.921817 |
| Annual_Return_2025% | 35.477065 |
| Annual_Return_2026% | 11.097761 |


Annual benchmark returns below are additional QA calculations from the saved index closes, not extra baseline strategy trades.

| year | first_date | last_date | strategy_pct | benchmark_pct |
| --- | --- | --- | --- | --- |
| 2021 | 2021-01-01 | 2021-12-31 | 32.329345 | 29.559042 |
| 2022 | 2022-01-03 | 2022-12-30 | 11.537247 | 3.018098 |
| 2023 | 2023-01-02 | 2023-12-29 | 42.824432 | 25.765108 |
| 2024 | 2024-01-01 | 2024-12-31 | 32.921817 | 15.163774 |
| 2025 | 2025-01-01 | 2025-12-31 | 35.477065 | 6.686584 |
| 2026 | 2026-01-01 | 2026-08-31 | 11.097761 | -1.764443 |


## Appendix C — Every instrument and first possible eligibility

All observations are confined to 2019-11-28 through 2026-08-31. The first observed date is not claimed to be a verified inception date. A globally loaded symbol may have no eligible rebalance when it reaches 262 observations only after the final rebalance.

| symbol | category | yf_symbol | fyers_symbol | rows | first | last | loaded | history_262_date | first_eligible_rebalance | missing_sessions | extra_sessions | observations_at_start |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| NIFTYBEES | Broad_Equity | NIFTYBEES.NS | NSE:NIFTYBEES-EQ | 1679 | 2019-11-28 | 2026-08-31 | 1 | 2020-12-11 | 2021-01-01 | 0 | 1 | 276 |
| JUNIORBEES | Broad_Equity | JUNIORBEES.NS | NSE:JUNIORBEES-EQ | 1679 | 2019-11-28 | 2026-08-31 | 1 | 2020-12-11 | 2021-01-01 | 0 | 1 | 276 |
| MID150BEES | Broad_Equity | MID150BEES.NS | NSE:MID150BEES-EQ | 1679 | 2019-11-28 | 2026-08-31 | 1 | 2020-12-11 | 2021-01-01 | 0 | 1 | 276 |
| MIDSELIETF | Broad_Equity | MIDSELIETF.NS | NSE:MIDSELIETF-EQ | 669 | 2023-12-20 | 2026-08-31 | 1 | 2025-01-08 | 2025-02-01 | 0 | 0 | 0 |
| MONIFTY500 | Broad_Equity | MONIFTY500.NS | NSE:MONIFTY500-EQ | 720 | 2023-10-06 | 2026-08-31 | 1 | 2024-10-24 | 2024-11-01 | 0 | 0 | 0 |
| HDFCSML250 | Broad_Equity | HDFCSML250.NS | NSE:HDFCSML250-EQ | 873 | 2023-02-21 | 2026-08-31 | 1 | 2024-03-12 | 2024-04-01 | 0 | 0 | 0 |
| MOM100 | Broad_Equity | MOM100.NS | NSE:MOM100-EQ | 1679 | 2019-11-28 | 2026-08-31 | 1 | 2020-12-11 | 2021-01-01 | 0 | 1 | 276 |
| BANKBEES | Banking_Finance | BANKBEES.NS | NSE:BANKBEES-EQ | 1679 | 2019-11-28 | 2026-08-31 | 1 | 2020-12-11 | 2021-01-01 | 0 | 1 | 276 |
| PSUBNKBEES | Banking_Finance | PSUBNKBEES.NS | NSE:PSUBNKBEES-EQ | 1679 | 2019-11-28 | 2026-08-31 | 1 | 2020-12-11 | 2021-01-01 | 0 | 1 | 276 |
| PVTBANIETF | Banking_Finance | PVTBANIETF.NS | NSE:PVTBANIETF-EQ | 669 | 2023-12-20 | 2026-08-31 | 1 | 2025-01-08 | 2025-02-01 | 0 | 0 | 0 |
| FINIETF | Banking_Finance | FINIETF.NS | NSE:FINIETF-EQ | 669 | 2023-12-20 | 2026-08-31 | 1 | 2025-01-08 | 2025-02-01 | 0 | 0 | 0 |
| ITBEES | Sector | ITBEES.NS | NSE:ITBEES-EQ | 1533 | 2020-07-01 | 2026-08-31 | 1 | 2021-07-15 | 2021-08-02 | 0 | 1 | 130 |
| PHARMABEES | Sector | PHARMABEES.NS | NSE:PHARMABEES-EQ | 1278 | 2021-07-07 | 2026-08-31 | 1 | 2022-07-25 | 2022-08-01 | 0 | 0 | 0 |
| AUTOBEES | Sector | AUTOBEES.NS | NSE:AUTOBEES-EQ | 1140 | 2022-01-25 | 2026-08-31 | 1 | 2023-02-13 | 2023-03-01 | 0 | 0 | 0 |
| CONSUMBEES | Sector | CONSUMBEES.NS | NSE:CONSUMBEES-EQ | 1679 | 2019-11-28 | 2026-08-31 | 1 | 2020-12-11 | 2021-01-01 | 0 | 1 | 276 |
| CONSUMER | Sector | CONSUMER.NS | NSE:CONSUMER-EQ | 413 | 2025-01-01 | 2026-08-31 | 1 | 2026-01-20 | 2026-02-01 | 0 | 0 | 0 |
| FMCGIETF | Sector | FMCGIETF.NS | NSE:FMCGIETF-EQ | 1255 | 2021-08-10 | 2026-08-31 | 1 | 2022-08-29 | 2022-09-01 | 0 | 0 | 0 |
| CHEMICAL | Sector | CHEMICAL.NS | NSE:CHEMICAL-EQ | 194 | 2025-11-19 | 2026-08-31 | 0 | — | — | 0 | 0 | 0 |
| METALIETF | Sector | METALIETF.NS | NSE:METALIETF-EQ | 505 | 2024-08-20 | 2026-08-31 | 1 | 2025-09-05 | 2025-10-01 | 0 | 0 | 0 |
| OILIETF | Sector | OILIETF.NS | NSE:OILIETF-EQ | 523 | 2024-07-24 | 2026-08-31 | 1 | 2025-08-08 | 2025-09-01 | 0 | 0 | 0 |
| COMMOIETF | Sector | COMMOIETF.NS | NSE:COMMOIETF-EQ | 669 | 2023-12-20 | 2026-08-31 | 1 | 2025-01-08 | 2025-02-01 | 0 | 0 | 0 |
| INFRAIETF | Sector | INFRAIETF.NS | NSE:INFRAIETF-EQ | 669 | 2023-12-20 | 2026-08-31 | 1 | 2025-01-08 | 2025-02-01 | 0 | 0 | 0 |
| CPSEETF | Sector | CPSEETF.NS | NSE:CPSEETF-EQ | 1679 | 2019-11-28 | 2026-08-31 | 1 | 2020-12-11 | 2021-01-01 | 0 | 1 | 276 |
| ICICIB22 | Sector | ICICIB22.NS | NSE:ICICIB22-EQ | 1679 | 2019-11-28 | 2026-08-31 | 1 | 2020-12-11 | 2021-01-01 | 0 | 1 | 276 |
| MOCAPITAL | Sector | MOCAPITAL.NS | NSE:MOCAPITAL-EQ | 362 | 2025-03-13 | 2026-08-31 | 1 | 2026-04-07 | 2026-05-04 | 0 | 0 | 0 |
| MODEFENCE | Sector | MODEFENCE.NS | NSE:MODEFENCE-EQ | 500 | 2024-08-27 | 2026-08-31 | 1 | 2025-09-12 | 2025-10-01 | 0 | 0 | 0 |
| MOREALTY | Sector | MOREALTY.NS | NSE:MOREALTY-EQ | 605 | 2024-03-21 | 2026-08-31 | 1 | 2025-04-11 | 2025-05-02 | 0 | 0 | 0 |
| MOTOUR | Sector | MOTOUR.NS | NSE:MOTOUR-EQ | 303 | 2025-06-12 | 2026-08-31 | 1 | 2026-07-03 | 2026-08-03 | 0 | 0 | 0 |
| GROWWPOWER | Sector | GROWWPOWER.NS | NSE:GROWWPOWER-EQ | 263 | 2025-08-07 | 2026-08-31 | 1 | 2026-08-28 | — | 0 | 0 | 0 |
| GROWWRAIL | Sector | GROWWRAIL.NS | NSE:GROWWRAIL-EQ | 385 | 2025-02-07 | 2026-08-31 | 1 | 2026-02-27 | 2026-03-02 | 0 | 0 | 0 |
| GROWWHOSPI | Sector | GROWWHOSPI.NS | NSE:GROWWHOSPI-EQ | 121 | 2026-03-05 | 2026-08-31 | 0 | — | — | 0 | 0 | 0 |
| DIVOPPBEES | Thematic | DIVOPPBEES.NS | NSE:DIVOPPBEES-EQ | 1679 | 2019-11-28 | 2026-08-31 | 1 | 2020-12-11 | 2021-01-01 | 0 | 1 | 276 |
| EVINDIA | Thematic | EVINDIA.NS | NSE:EVINDIA-EQ | 528 | 2024-07-16 | 2026-08-31 | 1 | 2025-08-01 | 2025-08-01 | 0 | 0 | 0 |
| INTERNET | Thematic | INTERNET.NS | NSE:INTERNET-EQ | 285 | 2025-07-08 | 2026-08-31 | 1 | 2026-07-29 | 2026-08-03 | 0 | 0 | 0 |
| MNC | Thematic | MNC.NS | NSE:MNC-EQ | 606 | 2024-03-20 | 2026-08-31 | 1 | 2025-04-09 | 2025-05-02 | 0 | 0 | 0 |
| SELECTIPO | Thematic | SELECTIPO.NS | NSE:SELECTIPO-EQ | 1679 | 2019-11-28 | 2026-08-31 | 1 | 2020-12-11 | 2021-01-01 | 0 | 1 | 276 |
| TOP10ADD | Thematic | TOP10ADD.NS | NSE:TOP10ADD-EQ | 489 | 2024-09-11 | 2026-08-31 | 1 | 2025-09-29 | 2025-10-01 | 0 | 0 | 0 |
| LOWVOLIETF | Factor | LOWVOLIETF.NS | NSE:LOWVOLIETF-EQ | 669 | 2023-12-20 | 2026-08-31 | 1 | 2025-01-08 | 2025-02-01 | 0 | 0 | 0 |
| NV20IETF | Factor | NV20IETF.NS | NSE:NV20IETF-EQ | 669 | 2023-12-20 | 2026-08-31 | 1 | 2025-01-08 | 2025-02-01 | 0 | 0 | 0 |
| QUAL30IETF | Factor | QUAL30IETF.NS | NSE:QUAL30IETF-EQ | 669 | 2023-12-20 | 2026-08-31 | 1 | 2025-01-08 | 2025-02-01 | 0 | 0 | 0 |
| NIFTYQLITY | Factor | NIFTYQLITY.NS | NSE:NIFTYQLITY-EQ | 1000 | 2022-08-19 | 2026-08-31 | 1 | 2023-09-07 | 2023-10-03 | 0 | 0 | 0 |
| MONQ50 | Factor | MONQ50.NS | NSE:MONQ50-EQ | 1159 | 2021-12-29 | 2026-08-31 | 1 | 2023-01-16 | 2023-02-01 | 0 | 0 | 0 |
| HDFCGROWTH | Factor | HDFCGROWTH.NS | NSE:HDFCGROWTH-EQ | 972 | 2022-09-29 | 2026-08-31 | 1 | 2023-10-19 | 2023-11-01 | 0 | 0 | 0 |
| MOM50 | Factor | MOM50.NS | NSE:MOM50-EQ | 1679 | 2019-11-28 | 2026-08-31 | 1 | 2020-12-11 | 2021-01-01 | 0 | 1 | 276 |
| MOMENTUM50 | Factor | MOMENTUM50.NS | NSE:MOMENTUM50-EQ | 476 | 2024-09-30 | 2026-08-31 | 1 | 2025-10-17 | 2025-11-03 | 0 | 0 | 0 |
| MOVALUE | Factor | MOVALUE.NS | NSE:MOVALUE-EQ | 991 | 2022-08-26 | 2026-08-31 | 1 | 2023-09-21 | 2023-10-03 | 4 | 0 | 0 |
| MON100 | International | MON100.NS | NSE:MON100-EQ | 1679 | 2019-11-28 | 2026-08-31 | 1 | 2020-12-11 | 2021-01-01 | 0 | 1 | 276 |
| MAFANG | International | MAFANG.NS | NSE:MAFANG-EQ | 1316 | 2021-05-14 | 2026-08-31 | 1 | 2022-06-01 | 2022-06-01 | 0 | 0 | 0 |
| HNGSNGBEES | International | HNGSNGBEES.NS | NSE:HNGSNGBEES-EQ | 1678 | 2019-11-28 | 2026-08-31 | 1 | 2020-12-14 | 2021-01-01 | 1 | 1 | 275 |
| GOLDBEES | Gold_Silver | GOLDBEES.NS | NSE:GOLDBEES-EQ | 1679 | 2019-11-28 | 2026-08-31 | 1 | 2020-12-11 | 2021-01-01 | 0 | 1 | 276 |
| SILVERBEES | Gold_Silver | SILVERBEES.NS | NSE:SILVERBEES-EQ | 1132 | 2022-02-07 | 2026-08-31 | 1 | 2023-02-23 | 2023-03-01 | 0 | 0 | 0 |
| LTGILTBEES | Bonds | LTGILTBEES.NS | NSE:LTGILTBEES-EQ | 1071 | 2022-05-10 | 2026-08-31 | 1 | 2023-05-29 | 2023-06-01 | 0 | 0 | 0 |
| EBBETF0430 | Bonds | EBBETF0430.NS | NSE:EBBETF0430-EQ | 1655 | 2020-01-02 | 2026-08-31 | 1 | 2021-01-15 | 2021-02-01 | 0 | 1 | 252 |
| GILT5YBEES | Bonds | GILT5YBEES.NS | NSE:GILT5YBEES-EQ | 1335 | 2021-04-08 | 2026-08-31 | 1 | 2022-05-05 | 2022-06-01 | 4 | 0 | 0 |
| NIFTY500 | Benchmark | ^CRSLDX | NSE:NIFTY500-INDEX | 1678 | 2019-11-28 | 2026-08-31 | 1 | 2020-12-14 | 2021-01-01 | 0 | 0 | 275 |


Saved symbol-master descriptions are copied below for identity review; spelling/spacing comes from the saved provider file.

| Symbol | Prescribed category | Provider description |
| --- | --- | --- |
| NIFTYBEES | Broad_Equity | NIPPON INDIA ETF NIFTY 50 BEES |
| JUNIORBEES | Broad_Equity | NIPPON INDIA ETF NIFTY NEXT 50 JUNIOR BEES |
| MID150BEES | Broad_Equity | NIPPON INDIA ETF NIFTY MIDCAP 150 |
| MIDSELIETF | Broad_Equity | ICICI PRUDENTIAL BSE MIDCAP SELECT ETF |
| MONIFTY500 | Broad_Equity | MOTILAL OSWAL NIFTY 500 ETF |
| HDFCSML250 | Broad_Equity | HDFC NIFTY SMALLCAP 250 ETF |
| MOM100 | Broad_Equity | MOTILAL OSWAL NIFTY MIDCAP 100 ETF |
| BANKBEES | Banking_Finance | NIPPON INDIA ETF BANK BEES |
| PSUBNKBEES | Banking_Finance | NIPPON INDIA ETF PSU BANK BEES |
| PVTBANIETF | Banking_Finance | ICICI PRUDENTIAL NIFTY PRIVATE BANK ETF |
| FINIETF | Banking_Finance | ICICI PRUDENTIAL NIFTY FINANCIAL SERVICES EX-BANK ETF |
| ITBEES | Sector | NIPPON INDIA ETF NIFTY IT |
| PHARMABEES | Sector | NIPPON INDIA NIFTY PHARMA ETF |
| AUTOBEES | Sector | NIPPON INDIA NIFTY AUTO ETF |
| CONSUMBEES | Sector | NIPPON INDIA ETF CONSUMPTION |
| CONSUMER | Sector | MIRAE ASSET NIFTY INDIA NEW AGE CONSUMPTION ETF |
| FMCGIETF | Sector | ICICI PRUDENTIAL NIFTY FMCG ETF |
| CHEMICAL | Sector | KOTAK NIFTY CHEMICALS ETF |
| METALIETF | Sector | ICICI PRUDENTIAL NIFTY METAL ETF |
| OILIETF | Sector | ICICI PRUDENTIAL NIFTY OIL & GAS ETF |
| COMMOIETF | Sector | ICICI PRUDENTIAL NIFTY COMMODITIES ETF |
| INFRAIETF | Sector | ICICI PRUDENTIAL NIFTY INFRASTRUCTURE ETF |
| CPSEETF | Sector | CPSE ETF |
| ICICIB22 | Sector | BHARAT 22 ETF - ICICI PRUDENTIAL AMC |
| MOCAPITAL | Sector | MOTILAL OSWAL NIFTY CAPITAL MARKET ETF |
| MODEFENCE | Sector | MOTILAL OSWAL NIFTY INDIA DEFENCE ETF |
| MOREALTY | Sector | MOTILAL OSWAL NIFTY REALTY ETF |
| MOTOUR | Sector | MOTILAL OSWAL NIFTY INDIA TOURISM ETF |
| GROWWPOWER | Sector | GROWW BSE POWER ETF |
| GROWWRAIL | Sector | GROWW NIFTY INDIA RAILWAYS PSU ETF |
| GROWWHOSPI | Sector | GROWW BSE HOSPITALS ETF |
| DIVOPPBEES | Thematic | NIPPON INDIA ETF DIVIDEND OPPORTUNITIES |
| EVINDIA | Thematic | MIRAE ASSET NIFTY EV AND NEW AGE AUTOMOTIVE ETF |
| INTERNET | Thematic | MIRAE ASSET NIFTY INDIA INTERNET ETF |
| MNC | Thematic | KOTAK NIFTY MNC ETF |
| SELECTIPO | Thematic | MIRAE ASSET BSE SELECT IPO ETF A SCHEME UNDER MIRAE ASSET MUTUAL FUND |
| TOP10ADD | Thematic | DSP NIFTY TOP 10 EQUAL WEIGHT ETF |
| LOWVOLIETF | Factor | ICICI PRUDENTIAL NIFTY 100 LOW VOLATILITY 30 ETF |
| NV20IETF | Factor | ICICI PRUDENTIAL NIFTY50 VALUE 20 ETF |
| QUAL30IETF | Factor | ICICI PRUDENTIAL NIFTY 200 QUALITY 30 ETF |
| NIFTYQLITY | Factor | ADITYA BIRLA SUN LIFE NIFTY 200 QUALITY 30 ETF |
| MONQ50 | Factor | MOTILAL OSWAL NASDAQ Q 50 ETF |
| HDFCGROWTH | Factor | HDFC NIFTY GROWTH SECTORS 15 ETF |
| MOM50 | Factor | MOTILAL OSWAL NIFTY 50 ETF |
| MOMENTUM50 | Factor | MOTILAL OSWAL NIFTY 500 MOMENTUM 50 ETF |
| MOVALUE | Factor | MOTILAL OSWAL BSE ENHANCED VALUE ETF |
| MON100 | International | MOTILAL OSWAL NASDAQ 100 ETF |
| MAFANG | International | MIRAE ASSET NYSE FANG+ ETF |
| HNGSNGBEES | International | NIPPON INDIA ETF HANG SENG BEES |
| GOLDBEES | Gold_Silver | NIPPON INDIA ETF GOLD BEES |
| SILVERBEES | Gold_Silver | NIPPON INDIA SILVER ETF |
| LTGILTBEES | Bonds | NIPPON INDIA ETF LONG TERM GILT |
| EBBETF0430 | Bonds | BHARAT BOND ETF - APRIL 2030 |
| GILT5YBEES | Bonds | NIPPON INDIA ETF 5 YEAR GILT |
| NIFTY500 | Benchmark | NIFTY500-INDEX |


## Appendix D — Every rebalance, in chronological order

This is the full monthly trading story. Each month shows beginning cash, interest, eligible universe, all held-position exit checks, all six target entry checks and final quantities/weights. EXIT/HOLD checks use pre-entry position state; post-trade holdings include any fresh episode. The ENTRY table includes already-held targets because keeping them without resizing is itself a decision. No omitted lower-ranked ETF is purchased; all lower ranks and score components are in momentum_components.csv.


### 2021-01-01 — 2021-01

Eligible ETFs: **15**. Ranked target list: **BANKBEES, MID150BEES, MOM100, NIFTYBEES, MOM50, PSUBNKBEES**.

Beginning cash ₹1,000,000.000000; elapsed interest days 0; credited interest ₹0.000000. Sell proceeds ₹0.000000; purchase cost ₹999,728.400000. Post-exit sizing value ₹1,000,000.000000; one-sixth target ₹166,666.666667.


Existing-position exit checks (priority: SL, Trail, Rotation):

_No rows._


Top-six entry checks (desired quantities for ALREADY_HELD are diagnostic only and were not executed):

| rank | symbol | price | dma200 | dma_pass | score | action | reason | trade_id | target_qty | affordable_qty | qty | cash_before | cash_after |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| 1 | BANKBEES | 313.65 | 232.28315 | 1 | 28.338408 | BUY | Full target rounded down | 1 | 531 | 3,188 | 531 | 1,000,000 | 833,451.85 |
| 2 | MID150BEES | 80.37 | 61.0684 | 1 | 24.701078 | BUY | Full target rounded down | 2 | 2,073 | 10,370 | 2073 | 833,451.85 | 666,844.84 |
| 3 | MOM100 | 21.95 | 16.7647 | 1 | 24.128282 | BUY | Full target rounded down | 3 | 7,593 | 30,380 | 7593 | 666,844.84 | 500,178.49 |
| 4 | NIFTYBEES | 149.57 | 117.3011 | 1 | 21.826057 | BUY | Full target rounded down | 4 | 1,114 | 3,344 | 1114 | 500,178.49 | 333,557.51 |
| 5 | MOM50 | 136.58 | 108.1371 | 1 | 20.879237 | BUY | Full target rounded down | 5 | 1,220 | 2,442 | 1220 | 333,557.51 | 166,929.91 |
| 6 | PSUBNKBEES | 19.89 | 15.55035 | 1 | 20.612037 | BUY | Full target rounded down | 6 | 8,379 | 8,392 | 8379 | 166,929.91 | 271.6 |


Post-trade holdings (all prices are same-date in this completed run):

| symbol | trade_id | qty | entry_date | entry_price | close | value | weight_pct | peak_monthly | hard_stop | trail_stop | dma200 | below_dma |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| BANKBEES | 1 | 531 | 2021-01-01 | 313.65 | 313.65 | 166,548.15 | 16.654815 | 313.65 | 266.6025 | 250.92 | 232.28315 | 0 |
| MID150BEES | 2 | 2073 | 2021-01-01 | 80.37 | 80.37 | 166,607.01 | 16.660701 | 80.37 | 68.3145 | 64.296 | 61.0684 | 0 |
| MOM100 | 3 | 7593 | 2021-01-01 | 21.95 | 21.95 | 166,666.35 | 16.666635 | 21.95 | 18.6575 | 17.56 | 16.7647 | 0 |
| NIFTYBEES | 4 | 1114 | 2021-01-01 | 149.57 | 149.57 | 166,620.98 | 16.662098 | 149.57 | 127.1345 | 119.656 | 117.3011 | 0 |
| MOM50 | 5 | 1220 | 2021-01-01 | 136.58 | 136.58 | 166,627.6 | 16.66276 | 136.58 | 116.093 | 109.264 | 108.1371 | 0 |
| PSUBNKBEES | 6 | 8379 | 2021-01-01 | 19.89 | 19.89 | 166,658.31 | 16.665831 | 19.89 | 16.9065 | 15.912 | 15.55035 | 0 |

Ending cash **₹271.600000**; holdings **6**; portfolio **₹1,000,000.000000**. Snapshot return **0.000000%**, cumulative return **0.000000%**, monthly drawdown **0.000000%**.

Recorded sales: none. Recorded purchases: BANKBEES, MID150BEES, MOM100, NIFTYBEES, MOM50, PSUBNKBEES.


### 2021-02-01 — 2021-02

Eligible ETFs: **16**. Ranked target list: **BANKBEES, PSUBNKBEES, MOM100, ICICIB22, MID150BEES, NIFTYBEES**.

Beginning cash ₹271.600000; elapsed interest days 31; credited interest ₹1.153370. Sell proceeds ₹169,860.600000; purchase cost ₹170,110.200000. Post-exit sizing value ₹1,038,371.423370; one-sixth target ₹173,061.903895.


Existing-position exit checks (priority: SL, Trail, Rotation):

| symbol | trade_id | qty | entry_price | price | peak | sl_threshold | trail_threshold | sl_fired | trail_fired | rotation_fired | rank | action | reason |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| BANKBEES | 1 | 531 | 313.65 | 332.97 | 332.97 | 266.6025 | 266.376 | 0 | 0 | 0 | 1 | HOLD | No exit trigger |
| MID150BEES | 2 | 2073 | 80.37 | 82.02 | 82.02 | 68.3145 | 65.616 | 0 | 0 | 0 | 5 | HOLD | No exit trigger |
| MOM100 | 3 | 7593 | 21.95 | 22.71 | 22.71 | 18.6575 | 18.168 | 0 | 0 | 0 | 3 | HOLD | No exit trigger |
| NIFTYBEES | 4 | 1114 | 149.57 | 152.52 | 152.52 | 127.1345 | 122.016 | 0 | 0 | 0 | 6 | HOLD | No exit trigger |
| MOM50 | 5 | 1220 | 136.58 | 139.23 | 139.23 | 116.093 | 111.384 | 0 | 0 | 1 | 7 | SELL | Rotation |
| PSUBNKBEES | 6 | 8379 | 19.89 | 21.37 | 21.37 | 16.9065 | 17.096 | 0 | 0 | 0 | 2 | HOLD | No exit trigger |


Top-six entry checks (desired quantities for ALREADY_HELD are diagnostic only and were not executed):

| rank | symbol | price | dma200 | dma_pass | score | action | reason | trade_id | target_qty | affordable_qty | qty | cash_before | cash_after |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| 1 | BANKBEES | 332.97 | 244.7461 | 1 | 34.084734 | ALREADY_HELD | No resizing; no DMA exit gate | 1 | 519 | 510 | 531 | 170,133.35337 | 170,133.35337 |
| 2 | PSUBNKBEES | 21.37 | 16.08145 | 1 | 31.590438 | ALREADY_HELD | No resizing; no DMA exit gate | 6 | 8,098 | 7,961 | 8379 | 170,133.35337 | 170,133.35337 |
| 3 | MOM100 | 22.71 | 17.72355 | 1 | 26.050534 | ALREADY_HELD | No resizing; no DMA exit gate | 3 | 7,620 | 7,491 | 7593 | 170,133.35337 | 170,133.35337 |
| 4 | ICICIB22 | 33.9 | 26.8724 | 1 | 25.913672 | BUY | Cash-limited | 7 | 5,105 | 5,018 | 5018 | 170,133.35337 | 23.15337 |
| 5 | MID150BEES | 82.02 | 64.595 | 1 | 25.721413 | ALREADY_HELD | No resizing; no DMA exit gate | 2 | 2,109 | 0 | 2073 | 23.15337 | 23.15337 |
| 6 | NIFTYBEES | 152.52 | 123.3654 | 1 | 21.477071 | ALREADY_HELD | No resizing; no DMA exit gate | 4 | 1,134 | 0 | 1114 | 23.15337 | 23.15337 |


Post-trade holdings (all prices are same-date in this completed run):

| symbol | trade_id | qty | entry_date | entry_price | close | value | weight_pct | peak_monthly | hard_stop | trail_stop | dma200 | below_dma |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| BANKBEES | 1 | 531 | 2021-01-01 | 313.65 | 332.97 | 176,807.07 | 17.027344 | 332.97 | 266.6025 | 266.376 | 244.7461 | 0 |
| MID150BEES | 2 | 2073 | 2021-01-01 | 80.37 | 82.02 | 170,027.46 | 16.374436 | 82.02 | 68.3145 | 65.616 | 64.595 | 0 |
| MOM100 | 3 | 7593 | 2021-01-01 | 21.95 | 22.71 | 172,437.03 | 16.606488 | 22.71 | 18.6575 | 18.168 | 17.72355 | 0 |
| NIFTYBEES | 4 | 1114 | 2021-01-01 | 149.57 | 152.52 | 169,907.28 | 16.362862 | 152.52 | 127.1345 | 122.016 | 123.3654 | 0 |
| PSUBNKBEES | 6 | 8379 | 2021-01-01 | 19.89 | 21.37 | 179,059.23 | 17.244237 | 21.37 | 16.9065 | 17.096 | 16.08145 | 0 |
| ICICIB22 | 7 | 5018 | 2021-02-01 | 33.9 | 33.9 | 170,110.2 | 16.382404 | 33.9 | 28.815 | 27.12 | 26.8724 | 0 |

Ending cash **₹23.153370**; holdings **6**; portfolio **₹1,038,371.423370**. Snapshot return **3.837142%**, cumulative return **3.837142%**, monthly drawdown **0.000000%**.

Recorded sales: MOM50 (Rotation). Recorded purchases: ICICIB22.


### 2021-03-01 — 2021-03

Eligible ETFs: **16**. Ranked target list: **PSUBNKBEES, MOM100, ICICIB22, MID150BEES, CPSEETF, BANKBEES**.

Beginning cash ₹23.153370; elapsed interest days 28; credited interest ₹0.088807. Sell proceeds ₹176,023.140000; purchase cost ₹176,029.350000. Post-exit sizing value ₹1,150,003.732180; one-sixth target ₹191,667.288696.


Existing-position exit checks (priority: SL, Trail, Rotation):

| symbol | trade_id | qty | entry_price | price | peak | sl_threshold | trail_threshold | sl_fired | trail_fired | rotation_fired | rank | action | reason |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| BANKBEES | 1 | 531 | 313.65 | 354.96 | 354.96 | 266.6025 | 283.968 | 0 | 0 | 0 | 6 | HOLD | No exit trigger |
| MID150BEES | 2 | 2073 | 80.37 | 90.39 | 90.39 | 68.3145 | 72.312 | 0 | 0 | 0 | 4 | HOLD | No exit trigger |
| MOM100 | 3 | 7593 | 21.95 | 25.13 | 25.13 | 18.6575 | 20.104 | 0 | 0 | 0 | 2 | HOLD | No exit trigger |
| NIFTYBEES | 4 | 1114 | 149.57 | 158.01 | 158.01 | 127.1345 | 126.408 | 0 | 0 | 1 | 8 | SELL | Rotation |
| PSUBNKBEES | 6 | 8379 | 19.89 | 25.97 | 25.97 | 16.9065 | 20.776 | 0 | 0 | 0 | 1 | HOLD | No exit trigger |
| ICICIB22 | 7 | 5018 | 33.9 | 37.8 | 37.8 | 28.815 | 30.24 | 0 | 0 | 0 | 3 | HOLD | No exit trigger |


Top-six entry checks (desired quantities for ALREADY_HELD are diagnostic only and were not executed):

| rank | symbol | price | dma200 | dma_pass | score | action | reason | trade_id | target_qty | affordable_qty | qty | cash_before | cash_after |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| 1 | PSUBNKBEES | 25.97 | 17.241 | 1 | 43.657947 | ALREADY_HELD | No resizing; no DMA exit gate | 6 | 7,380 | 6,778 | 8379 | 176,046.382177 | 176,046.382177 |
| 2 | MOM100 | 25.13 | 18.76985 | 1 | 29.628294 | ALREADY_HELD | No resizing; no DMA exit gate | 3 | 7,627 | 7,005 | 7593 | 176,046.382177 | 176,046.382177 |
| 3 | ICICIB22 | 37.8 | 28.19485 | 1 | 29.440539 | ALREADY_HELD | No resizing; no DMA exit gate | 7 | 5,070 | 4,657 | 5018 | 176,046.382177 | 176,046.382177 |
| 4 | MID150BEES | 90.39 | 68.3543 | 1 | 28.361794 | ALREADY_HELD | No resizing; no DMA exit gate | 2 | 2,120 | 1,947 | 2073 | 176,046.382177 | 176,046.382177 |
| 5 | CPSEETF | 24.15 | 18.56655 | 1 | 27.521989 | BUY | Cash-limited | 8 | 7,936 | 7,289 | 7289 | 176,046.382177 | 17.032177 |
| 6 | BANKBEES | 354.96 | 260.97485 | 1 | 26.765895 | ALREADY_HELD | No resizing; no DMA exit gate | 1 | 539 | 0 | 531 | 17.032177 | 17.032177 |


Post-trade holdings (all prices are same-date in this completed run):

| symbol | trade_id | qty | entry_date | entry_price | close | value | weight_pct | peak_monthly | hard_stop | trail_stop | dma200 | below_dma |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| BANKBEES | 1 | 531 | 2021-01-01 | 313.65 | 354.96 | 188,483.76 | 16.389839 | 354.96 | 266.6025 | 283.968 | 260.97485 | 0 |
| MID150BEES | 2 | 2073 | 2021-01-01 | 80.37 | 90.39 | 187,378.47 | 16.293727 | 90.39 | 68.3145 | 72.312 | 68.3543 | 0 |
| MOM100 | 3 | 7593 | 2021-01-01 | 21.95 | 25.13 | 190,812.09 | 16.592302 | 25.13 | 18.6575 | 20.104 | 18.76985 | 0 |
| PSUBNKBEES | 6 | 8379 | 2021-01-01 | 19.89 | 25.97 | 217,602.63 | 18.921906 | 25.97 | 16.9065 | 20.776 | 17.241 | 0 |
| ICICIB22 | 7 | 5018 | 2021-02-01 | 33.9 | 37.8 | 189,680.4 | 16.493894 | 37.8 | 28.815 | 30.24 | 28.19485 | 0 |
| CPSEETF | 8 | 7289 | 2021-03-01 | 24.15 | 24.15 | 176,029.35 | 15.30685 | 24.15 | 20.5275 | 19.32 | 18.56655 | 0 |

Ending cash **₹17.032177**; holdings **6**; portfolio **₹1,150,003.732180**. Snapshot return **10.750711%**, cumulative return **15.000373%**, monthly drawdown **0.000000%**.

Recorded sales: NIFTYBEES (Rotation). Recorded purchases: CPSEETF.


### 2021-04-01 — 2021-04

Eligible ETFs: **16**. Ranked target list: **PSUBNKBEES, MID150BEES, MOM100, BANKBEES, ICICIB22, DIVOPPBEES**.

Beginning cash ₹17.032177; elapsed interest days 31; credited interest ₹0.072328. Sell proceeds ₹166,845.210000; purchase cost ₹166,852.080000. Post-exit sizing value ₹1,116,964.104510; one-sixth target ₹186,160.684084.


Existing-position exit checks (priority: SL, Trail, Rotation):

| symbol | trade_id | qty | entry_price | price | peak | sl_threshold | trail_threshold | sl_fired | trail_fired | rotation_fired | rank | action | reason |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| BANKBEES | 1 | 531 | 313.65 | 341.52 | 354.96 | 266.6025 | 283.968 | 0 | 0 | 0 | 4 | HOLD | No exit trigger |
| MID150BEES | 2 | 2073 | 80.37 | 92.5 | 92.5 | 68.3145 | 74 | 0 | 0 | 0 | 2 | HOLD | No exit trigger |
| MOM100 | 3 | 7593 | 21.95 | 25.33 | 25.33 | 18.6575 | 20.264 | 0 | 0 | 0 | 3 | HOLD | No exit trigger |
| PSUBNKBEES | 6 | 8379 | 19.89 | 24.02 | 25.97 | 16.9065 | 20.776 | 0 | 0 | 0 | 1 | HOLD | No exit trigger |
| ICICIB22 | 7 | 5018 | 33.9 | 36.55 | 37.8 | 28.815 | 30.24 | 0 | 0 | 0 | 5 | HOLD | No exit trigger |
| CPSEETF | 8 | 7289 | 24.15 | 22.89 | 24.15 | 20.5275 | 19.32 | 0 | 0 | 1 | 10 | SELL | Rotation |


Top-six entry checks (desired quantities for ALREADY_HELD are diagnostic only and were not executed):

| rank | symbol | price | dma200 | dma_pass | score | action | reason | trade_id | target_qty | affordable_qty | qty | cash_before | cash_after |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| 1 | PSUBNKBEES | 24.02 | 18.39025 | 1 | 38.768334 | ALREADY_HELD | No resizing; no DMA exit gate | 6 | 7,750 | 6,946 | 8379 | 166,862.314506 | 166,862.314506 |
| 2 | MID150BEES | 92.5 | 72.4604 | 1 | 35.536721 | ALREADY_HELD | No resizing; no DMA exit gate | 2 | 2,012 | 1,803 | 2073 | 166,862.314506 | 166,862.314506 |
| 3 | MOM100 | 25.33 | 19.89845 | 1 | 33.661152 | ALREADY_HELD | No resizing; no DMA exit gate | 3 | 7,349 | 6,587 | 7593 | 166,862.314506 | 166,862.314506 |
| 4 | BANKBEES | 341.52 | 276.73955 | 1 | 30.897826 | ALREADY_HELD | No resizing; no DMA exit gate | 1 | 545 | 488 | 531 | 166,862.314506 | 166,862.314506 |
| 5 | ICICIB22 | 36.55 | 29.5351 | 1 | 29.51164 | ALREADY_HELD | No resizing; no DMA exit gate | 7 | 5,093 | 4,565 | 5018 | 166,862.314506 | 166,862.314506 |
| 6 | DIVOPPBEES | 37.99 | 31.2121 | 1 | 28.375863 | BUY | Cash-limited | 9 | 4,900 | 4,392 | 4392 | 166,862.314506 | 10.234506 |


Post-trade holdings (all prices are same-date in this completed run):

| symbol | trade_id | qty | entry_date | entry_price | close | value | weight_pct | peak_monthly | hard_stop | trail_stop | dma200 | below_dma |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| BANKBEES | 1 | 531 | 2021-01-01 | 313.65 | 341.52 | 181,347.12 | 16.235716 | 354.96 | 266.6025 | 283.968 | 276.73955 | 0 |
| MID150BEES | 2 | 2073 | 2021-01-01 | 80.37 | 92.5 | 191,752.5 | 17.167293 | 92.5 | 68.3145 | 74 | 72.4604 | 0 |
| MOM100 | 3 | 7593 | 2021-01-01 | 21.95 | 25.33 | 192,330.69 | 17.219057 | 25.33 | 18.6575 | 20.264 | 19.89845 | 0 |
| PSUBNKBEES | 6 | 8379 | 2021-01-01 | 19.89 | 24.02 | 201,263.58 | 18.018805 | 25.97 | 16.9065 | 20.776 | 18.39025 | 0 |
| ICICIB22 | 7 | 5018 | 2021-02-01 | 33.9 | 36.55 | 183,407.9 | 16.420214 | 37.8 | 28.815 | 30.24 | 29.5351 | 0 |
| DIVOPPBEES | 9 | 4392 | 2021-04-01 | 37.99 | 37.99 | 166,852.08 | 14.937998 | 37.99 | 32.2915 | 30.392 | 31.2121 | 0 |

Ending cash **₹10.234506**; holdings **6**; portfolio **₹1,116,964.104510**. Snapshot return **-2.873002%**, cumulative return **11.696410%**, monthly drawdown **-2.873002%**.

Recorded sales: CPSEETF (Rotation). Recorded purchases: DIVOPPBEES.


### 2021-05-03 — 2021-05

Eligible ETFs: **16**. Ranked target list: **MOM100, MID150BEES, PSUBNKBEES, CPSEETF, ICICIB22, DIVOPPBEES**.

Beginning cash ₹10.234506; elapsed interest days 32; credited interest ₹0.044864. Sell proceeds ₹173,275.920000; purchase cost ₹173,266.830000. Post-exit sizing value ₹1,087,907.289370; one-sixth target ₹181,317.881562.


Existing-position exit checks (priority: SL, Trail, Rotation):

| symbol | trade_id | qty | entry_price | price | peak | sl_threshold | trail_threshold | sl_fired | trail_fired | rotation_fired | rank | action | reason |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| BANKBEES | 1 | 531 | 313.65 | 326.32 | 354.96 | 266.6025 | 283.968 | 0 | 0 | 1 | 7 | SELL | Rotation |
| MID150BEES | 2 | 2073 | 80.37 | 92.4 | 92.5 | 68.3145 | 74 | 0 | 0 | 0 | 2 | HOLD | No exit trigger |
| MOM100 | 3 | 7593 | 21.95 | 25.54 | 25.54 | 18.6575 | 20.432 | 0 | 0 | 0 | 1 | HOLD | No exit trigger |
| PSUBNKBEES | 6 | 8379 | 19.89 | 22.27 | 25.97 | 16.9065 | 20.776 | 0 | 0 | 0 | 3 | HOLD | No exit trigger |
| ICICIB22 | 7 | 5018 | 33.9 | 35.53 | 37.8 | 28.815 | 30.24 | 0 | 0 | 0 | 5 | HOLD | No exit trigger |
| DIVOPPBEES | 9 | 4392 | 37.99 | 37.4 | 37.99 | 32.2915 | 30.392 | 0 | 0 | 0 | 6 | HOLD | No exit trigger |


Top-six entry checks (desired quantities for ALREADY_HELD are diagnostic only and were not executed):

| rank | symbol | price | dma200 | dma_pass | score | action | reason | trade_id | target_qty | affordable_qty | qty | cash_before | cash_after |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| 1 | MOM100 | 25.54 | 20.80095 | 1 | 31.597276 | ALREADY_HELD | No resizing; no DMA exit gate | 3 | 7,099 | 6,784 | 7593 | 173,286.199369 | 173,286.199369 |
| 2 | MID150BEES | 92.4 | 75.6761 | 1 | 30.917846 | ALREADY_HELD | No resizing; no DMA exit gate | 2 | 1,962 | 1,875 | 2073 | 173,286.199369 | 173,286.199369 |
| 3 | PSUBNKBEES | 22.27 | 18.986 | 1 | 28.926985 | ALREADY_HELD | No resizing; no DMA exit gate | 6 | 8,141 | 7,781 | 8379 | 173,286.199369 | 173,286.199369 |
| 4 | CPSEETF | 23.13 | 19.66 | 1 | 24.622041 | BUY | Cash-limited | 10 | 7,839 | 7,491 | 7491 | 173,286.199369 | 19.369369 |
| 5 | ICICIB22 | 35.53 | 30.42965 | 1 | 23.272209 | ALREADY_HELD | No resizing; no DMA exit gate | 7 | 5,103 | 0 | 5018 | 19.369369 | 19.369369 |
| 6 | DIVOPPBEES | 37.4 | 32.1988 | 1 | 20.424065 | ALREADY_HELD | No resizing; no DMA exit gate | 9 | 4,848 | 0 | 4392 | 19.369369 | 19.369369 |


Post-trade holdings (all prices are same-date in this completed run):

| symbol | trade_id | qty | entry_date | entry_price | close | value | weight_pct | peak_monthly | hard_stop | trail_stop | dma200 | below_dma |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| MID150BEES | 2 | 2073 | 2021-01-01 | 80.37 | 92.4 | 191,545.2 | 17.606758 | 92.5 | 68.3145 | 74 | 75.6761 | 0 |
| MOM100 | 3 | 7593 | 2021-01-01 | 21.95 | 25.54 | 193,925.22 | 17.825528 | 25.54 | 18.6575 | 20.432 | 20.80095 | 0 |
| PSUBNKBEES | 6 | 8379 | 2021-01-01 | 19.89 | 22.27 | 186,600.33 | 17.152227 | 25.97 | 16.9065 | 20.776 | 18.986 | 0 |
| ICICIB22 | 7 | 5018 | 2021-02-01 | 33.9 | 35.53 | 178,289.54 | 16.388303 | 37.8 | 28.815 | 30.24 | 30.42965 | 0 |
| DIVOPPBEES | 9 | 4392 | 2021-04-01 | 37.99 | 37.4 | 164,260.8 | 15.098787 | 37.99 | 32.2915 | 30.392 | 32.1988 | 0 |
| CPSEETF | 10 | 7491 | 2021-05-03 | 23.13 | 23.13 | 173,266.83 | 15.926617 | 23.13 | 19.6605 | 18.504 | 19.66 | 0 |

Ending cash **₹19.369369**; holdings **6**; portfolio **₹1,087,907.289370**. Snapshot return **-2.601410%**, cumulative return **8.790729%**, monthly drawdown **-5.399673%**.

Recorded sales: BANKBEES (Rotation). Recorded purchases: CPSEETF.


### 2021-06-01 — 2021-06

Eligible ETFs: **16**. Ranked target list: **PSUBNKBEES, MOM100, MID150BEES, SELECTIPO, ICICIB22, CPSEETF**.

Beginning cash ₹19.369369; elapsed interest days 29; credited interest ₹0.076947. Sell proceeds ₹167,159.520000; purchase cost ₹167,127.300000. Post-exit sizing value ₹1,180,689.536320; one-sixth target ₹196,781.589386.


Existing-position exit checks (priority: SL, Trail, Rotation):

| symbol | trade_id | qty | entry_price | price | peak | sl_threshold | trail_threshold | sl_fired | trail_fired | rotation_fired | rank | action | reason |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| MID150BEES | 2 | 2073 | 80.37 | 98.13 | 98.13 | 68.3145 | 78.504 | 0 | 0 | 0 | 3 | HOLD | No exit trigger |
| MOM100 | 3 | 7593 | 21.95 | 27.13 | 27.13 | 18.6575 | 21.704 | 0 | 0 | 0 | 2 | HOLD | No exit trigger |
| PSUBNKBEES | 6 | 8379 | 19.89 | 26.32 | 26.32 | 16.9065 | 21.056 | 0 | 0 | 0 | 1 | HOLD | No exit trigger |
| ICICIB22 | 7 | 5018 | 33.9 | 39.1 | 39.1 | 28.815 | 31.28 | 0 | 0 | 0 | 5 | HOLD | No exit trigger |
| DIVOPPBEES | 9 | 4392 | 37.99 | 38.06 | 38.06 | 32.2915 | 30.448 | 0 | 0 | 1 | 8 | SELL | Rotation |
| CPSEETF | 10 | 7491 | 23.13 | 25.01 | 25.01 | 19.6605 | 20.008 | 0 | 0 | 0 | 6 | HOLD | No exit trigger |


Top-six entry checks (desired quantities for ALREADY_HELD are diagnostic only and were not executed):

| rank | symbol | price | dma200 | dma_pass | score | action | reason | trade_id | target_qty | affordable_qty | qty | cash_before | cash_after |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| 1 | PSUBNKBEES | 26.32 | 19.9006 | 1 | 36.713786 | ALREADY_HELD | No resizing; no DMA exit gate | 6 | 7,476 | 6,351 | 8379 | 167,178.966316 | 167,178.966316 |
| 2 | MOM100 | 27.13 | 21.8224 | 1 | 29.186846 | ALREADY_HELD | No resizing; no DMA exit gate | 3 | 7,253 | 6,162 | 7593 | 167,178.966316 | 167,178.966316 |
| 3 | MID150BEES | 98.13 | 79.3068 | 1 | 28.823088 | ALREADY_HELD | No resizing; no DMA exit gate | 2 | 2,005 | 1,703 | 2073 | 167,178.966316 | 167,178.966316 |
| 4 | SELECTIPO | 197.55 | 164.5005 | 1 | 23.892507 | BUY | Cash-limited | 11 | 996 | 846 | 846 | 167,178.966316 | 51.666316 |
| 5 | ICICIB22 | 39.1 | 31.6245 | 1 | 22.75244 | ALREADY_HELD | No resizing; no DMA exit gate | 7 | 5,032 | 1 | 5018 | 51.666316 | 51.666316 |
| 6 | CPSEETF | 25.01 | 20.39575 | 1 | 21.738944 | ALREADY_HELD | No resizing; no DMA exit gate | 10 | 7,868 | 2 | 7491 | 51.666316 | 51.666316 |


Post-trade holdings (all prices are same-date in this completed run):

| symbol | trade_id | qty | entry_date | entry_price | close | value | weight_pct | peak_monthly | hard_stop | trail_stop | dma200 | below_dma |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| MID150BEES | 2 | 2073 | 2021-01-01 | 80.37 | 98.13 | 203,423.49 | 17.229211 | 98.13 | 68.3145 | 78.504 | 79.3068 | 0 |
| MOM100 | 3 | 7593 | 2021-01-01 | 21.95 | 27.13 | 205,998.09 | 17.44727 | 27.13 | 18.6575 | 21.704 | 21.8224 | 0 |
| PSUBNKBEES | 6 | 8379 | 2021-01-01 | 19.89 | 26.32 | 220,535.28 | 18.678516 | 26.32 | 16.9065 | 21.056 | 19.9006 | 0 |
| ICICIB22 | 7 | 5018 | 2021-02-01 | 33.9 | 39.1 | 196,203.8 | 16.61773 | 39.1 | 28.815 | 31.28 | 31.6245 | 0 |
| CPSEETF | 10 | 7491 | 2021-05-03 | 23.13 | 25.01 | 187,349.91 | 15.867839 | 25.01 | 19.6605 | 20.008 | 20.39575 | 0 |
| SELECTIPO | 11 | 846 | 2021-06-01 | 197.55 | 197.55 | 167,127.3 | 14.155059 | 197.55 | 167.9175 | 158.04 | 164.5005 | 0 |

Ending cash **₹51.666316**; holdings **6**; portfolio **₹1,180,689.536320**. Snapshot return **8.528507%**, cumulative return **18.068954%**, monthly drawdown **0.000000%**.

Recorded sales: DIVOPPBEES (Rotation). Recorded purchases: SELECTIPO.


### 2021-07-01 — 2021-07

Eligible ETFs: **16**. Ranked target list: **PSUBNKBEES, MID150BEES, MOM100, SELECTIPO, CPSEETF, ICICIB22**.

Beginning cash ₹51.666316; elapsed interest days 30; credited interest ₹0.212327. Sell proceeds ₹0.000000; purchase cost ₹0.000000. Post-exit sizing value ₹1,234,273.248640; one-sixth target ₹205,712.208107.


Existing-position exit checks (priority: SL, Trail, Rotation):

| symbol | trade_id | qty | entry_price | price | peak | sl_threshold | trail_threshold | sl_fired | trail_fired | rotation_fired | rank | action | reason |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| MID150BEES | 2 | 2073 | 80.37 | 102.98 | 102.98 | 68.3145 | 82.384 | 0 | 0 | 0 | 2 | HOLD | No exit trigger |
| MOM100 | 3 | 7593 | 21.95 | 28.13 | 28.13 | 18.6575 | 22.504 | 0 | 0 | 0 | 3 | HOLD | No exit trigger |
| PSUBNKBEES | 6 | 8379 | 19.89 | 27.51 | 27.51 | 16.9065 | 22.008 | 0 | 0 | 0 | 1 | HOLD | No exit trigger |
| ICICIB22 | 7 | 5018 | 33.9 | 39.65 | 39.65 | 28.815 | 31.72 | 0 | 0 | 0 | 6 | HOLD | No exit trigger |
| CPSEETF | 10 | 7491 | 23.13 | 26.25 | 26.25 | 19.6605 | 21 | 0 | 0 | 0 | 5 | HOLD | No exit trigger |
| SELECTIPO | 11 | 846 | 197.55 | 214 | 214 | 167.9175 | 171.2 | 0 | 0 | 0 | 4 | HOLD | No exit trigger |


Top-six entry checks (desired quantities for ALREADY_HELD are diagnostic only and were not executed):

| rank | symbol | price | dma200 | dma_pass | score | action | reason | trade_id | target_qty | affordable_qty | qty | cash_before | cash_after |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| 1 | PSUBNKBEES | 27.51 | 21.09555 | 1 | 31.540258 | ALREADY_HELD | No resizing; no DMA exit gate | 6 | 7,477 | 1 | 8379 | 51.878643 | 51.878643 |
| 2 | MID150BEES | 102.98 | 83.46535 | 1 | 27.609936 | ALREADY_HELD | No resizing; no DMA exit gate | 2 | 1,997 | 0 | 2073 | 51.878643 | 51.878643 |
| 3 | MOM100 | 28.13 | 22.9716 | 1 | 27.459297 | ALREADY_HELD | No resizing; no DMA exit gate | 3 | 7,312 | 1 | 7593 | 51.878643 | 51.878643 |
| 4 | SELECTIPO | 214 | 172.09 | 1 | 23.00682 | ALREADY_HELD | No resizing; no DMA exit gate | 11 | 961 | 0 | 846 | 51.878643 | 51.878643 |
| 5 | CPSEETF | 26.25 | 21.2502 | 1 | 22.265563 | ALREADY_HELD | No resizing; no DMA exit gate | 10 | 7,836 | 1 | 7491 | 51.878643 | 51.878643 |
| 6 | ICICIB22 | 39.65 | 33.04325 | 1 | 20.358636 | ALREADY_HELD | No resizing; no DMA exit gate | 7 | 5,188 | 1 | 5018 | 51.878643 | 51.878643 |


Post-trade holdings (all prices are same-date in this completed run):

| symbol | trade_id | qty | entry_date | entry_price | close | value | weight_pct | peak_monthly | hard_stop | trail_stop | dma200 | below_dma |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| MID150BEES | 2 | 2073 | 2021-01-01 | 80.37 | 102.98 | 213,477.54 | 17.295809 | 102.98 | 68.3145 | 82.384 | 83.46535 | 0 |
| MOM100 | 3 | 7593 | 2021-01-01 | 21.95 | 28.13 | 213,591.09 | 17.305008 | 28.13 | 18.6575 | 22.504 | 22.9716 | 0 |
| PSUBNKBEES | 6 | 8379 | 2021-01-01 | 19.89 | 27.51 | 230,506.29 | 18.675467 | 27.51 | 16.9065 | 22.008 | 21.09555 | 0 |
| ICICIB22 | 7 | 5018 | 2021-02-01 | 33.9 | 39.65 | 198,963.7 | 16.119907 | 39.65 | 28.815 | 31.72 | 33.04325 | 0 |
| CPSEETF | 10 | 7491 | 2021-05-03 | 23.13 | 26.25 | 196,638.75 | 15.931541 | 26.25 | 19.6605 | 21 | 21.2502 | 0 |
| SELECTIPO | 11 | 846 | 2021-06-01 | 197.55 | 214 | 181,044 | 14.668065 | 214 | 167.9175 | 171.2 | 172.09 | 0 |

Ending cash **₹51.878643**; holdings **6**; portfolio **₹1,234,273.248640**. Snapshot return **4.538341%**, cumulative return **23.427325%**, monthly drawdown **0.000000%**.

Recorded sales: none. Recorded purchases: none.


### 2021-08-02 — 2021-08

Eligible ETFs: **17**. Ranked target list: **SELECTIPO, MOM100, MID150BEES, PSUBNKBEES, ITBEES, ICICIB22**.

Beginning cash ₹51.878643; elapsed interest days 32; credited interest ₹0.227413. Sell proceeds ₹194,766.000000; purchase cost ₹194,809.940000. Post-exit sizing value ₹1,261,158.376060; one-sixth target ₹210,193.062676.


Existing-position exit checks (priority: SL, Trail, Rotation):

| symbol | trade_id | qty | entry_price | price | peak | sl_threshold | trail_threshold | sl_fired | trail_fired | rotation_fired | rank | action | reason |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| MID150BEES | 2 | 2073 | 80.37 | 107.5 | 107.5 | 68.3145 | 86 | 0 | 0 | 0 | 3 | HOLD | No exit trigger |
| MOM100 | 3 | 7593 | 21.95 | 29.7 | 29.7 | 18.6575 | 23.76 | 0 | 0 | 0 | 2 | HOLD | No exit trigger |
| PSUBNKBEES | 6 | 8379 | 19.89 | 26.79 | 27.51 | 16.9065 | 22.008 | 0 | 0 | 0 | 4 | HOLD | No exit trigger |
| ICICIB22 | 7 | 5018 | 33.9 | 40.57 | 40.57 | 28.815 | 32.456 | 0 | 0 | 0 | 6 | HOLD | No exit trigger |
| CPSEETF | 10 | 7491 | 23.13 | 26 | 26.25 | 19.6605 | 21 | 0 | 0 | 1 | 7 | SELL | Rotation |
| SELECTIPO | 11 | 846 | 197.55 | 224.5 | 224.5 | 167.9175 | 179.6 | 0 | 0 | 0 | 1 | HOLD | No exit trigger |


Top-six entry checks (desired quantities for ALREADY_HELD are diagnostic only and were not executed):

| rank | symbol | price | dma200 | dma_pass | score | action | reason | trade_id | target_qty | affordable_qty | qty | cash_before | cash_after |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| 1 | SELECTIPO | 224.5 | 181.337 | 1 | 34.218883 | ALREADY_HELD | No resizing; no DMA exit gate | 11 | 936 | 867 | 846 | 194,818.106057 | 194,818.106057 |
| 2 | MOM100 | 29.7 | 24.11805 | 1 | 29.66178 | ALREADY_HELD | No resizing; no DMA exit gate | 3 | 7,077 | 6,559 | 7593 | 194,818.106057 | 194,818.106057 |
| 3 | MID150BEES | 107.5 | 87.62655 | 1 | 29.649924 | ALREADY_HELD | No resizing; no DMA exit gate | 2 | 1,955 | 1,812 | 2073 | 194,818.106057 | 194,818.106057 |
| 4 | PSUBNKBEES | 26.79 | 22.37685 | 1 | 28.848485 | ALREADY_HELD | No resizing; no DMA exit gate | 6 | 7,845 | 7,272 | 8379 | 194,818.106057 | 194,818.106057 |
| 5 | ITBEES | 31.33 | 25.7364 | 1 | 26.366588 | BUY | Cash-limited | 12 | 6,709 | 6,218 | 6218 | 194,818.106057 | 8.166057 |
| 6 | ICICIB22 | 40.57 | 34.6713 | 1 | 21.670608 | ALREADY_HELD | No resizing; no DMA exit gate | 7 | 5,180 | 0 | 5018 | 8.166057 | 8.166057 |


Post-trade holdings (all prices are same-date in this completed run):

| symbol | trade_id | qty | entry_date | entry_price | close | value | weight_pct | peak_monthly | hard_stop | trail_stop | dma200 | below_dma |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| MID150BEES | 2 | 2073 | 2021-01-01 | 80.37 | 107.5 | 222,847.5 | 17.670065 | 107.5 | 68.3145 | 86 | 87.62655 | 0 |
| MOM100 | 3 | 7593 | 2021-01-01 | 21.95 | 29.7 | 225,512.1 | 17.881347 | 29.7 | 18.6575 | 23.76 | 24.11805 | 0 |
| PSUBNKBEES | 6 | 8379 | 2021-01-01 | 19.89 | 26.79 | 224,473.41 | 17.798987 | 27.51 | 16.9065 | 22.008 | 22.37685 | 0 |
| ICICIB22 | 7 | 5018 | 2021-02-01 | 33.9 | 40.57 | 203,580.26 | 16.142323 | 40.57 | 28.815 | 32.456 | 34.6713 | 0 |
| SELECTIPO | 11 | 846 | 2021-06-01 | 197.55 | 224.5 | 189,927 | 15.059726 | 224.5 | 167.9175 | 179.6 | 181.337 | 0 |
| ITBEES | 12 | 6218 | 2021-08-02 | 31.33 | 31.33 | 194,809.94 | 15.446905 | 31.33 | 26.6305 | 25.064 | 25.7364 | 0 |

Ending cash **₹8.166057**; holdings **6**; portfolio **₹1,261,158.376060**. Snapshot return **2.178215%**, cumulative return **26.115838%**, monthly drawdown **0.000000%**.

Recorded sales: CPSEETF (Rotation). Recorded purchases: ITBEES.


### 2021-09-01 — 2021-09

Eligible ETFs: **17**. Ranked target list: **ITBEES, MID150BEES, DIVOPPBEES, MOM100, MOM50, JUNIORBEES**.

Beginning cash ₹8.166057; elapsed interest days 30; credited interest ₹0.033559. Sell proceeds ₹599,706.310000; purchase cost ₹599,602.130000. Post-exit sizing value ₹1,269,441.279620; one-sixth target ₹211,573.546603.


Existing-position exit checks (priority: SL, Trail, Rotation):

| symbol | trade_id | qty | entry_price | price | peak | sl_threshold | trail_threshold | sl_fired | trail_fired | rotation_fired | rank | action | reason |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| MID150BEES | 2 | 2073 | 80.37 | 109.34 | 109.34 | 68.3145 | 87.472 | 0 | 0 | 0 | 2 | HOLD | No exit trigger |
| MOM100 | 3 | 7593 | 21.95 | 29.87 | 29.87 | 18.6575 | 23.896 | 0 | 0 | 0 | 4 | HOLD | No exit trigger |
| PSUBNKBEES | 6 | 8379 | 19.89 | 25.73 | 27.51 | 16.9065 | 22.008 | 0 | 0 | 1 | 14 | SELL | Rotation |
| ICICIB22 | 7 | 5018 | 33.9 | 41.48 | 41.48 | 28.815 | 33.184 | 0 | 0 | 1 | 10 | SELL | Rotation |
| SELECTIPO | 11 | 846 | 197.55 | 208 | 224.5 | 167.9175 | 179.6 | 0 | 0 | 1 | 11 | SELL | Rotation |
| ITBEES | 12 | 6218 | 31.33 | 34.78 | 34.78 | 26.6305 | 27.824 | 0 | 0 | 0 | 1 | HOLD | No exit trigger |


Top-six entry checks (desired quantities for ALREADY_HELD are diagnostic only and were not executed):

| rank | symbol | price | dma200 | dma_pass | score | action | reason | trade_id | target_qty | affordable_qty | qty | cash_before | cash_after |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| 1 | ITBEES | 34.78 | 26.9807 | 1 | 37.749099 | ALREADY_HELD | No resizing; no DMA exit gate | 12 | 6,083 | 17,243 | 6218 | 599,714.509616 | 599,714.509616 |
| 2 | MID150BEES | 109.34 | 91.82 | 1 | 20.687073 | ALREADY_HELD | No resizing; no DMA exit gate | 2 | 1,935 | 5,484 | 2073 | 599,714.509616 | 599,714.509616 |
| 3 | DIVOPPBEES | 44.03 | 37.17485 | 1 | 19.714037 | BUY | Full target rounded down | 13 | 4,805 | 13,620 | 4805 | 599,714.509616 | 388,150.359616 |
| 4 | MOM100 | 29.87 | 25.2792 | 1 | 19.384411 | ALREADY_HELD | No resizing; no DMA exit gate | 3 | 7,083 | 12,994 | 7593 | 388,150.359616 | 388,150.359616 |
| 5 | MOM50 | 169.99 | 146.3732 | 1 | 17.677415 | BUY | Full target rounded down | 14 | 1,244 | 2,283 | 1244 | 388,150.359616 | 176,682.799616 |
| 6 | JUNIORBEES | 438.14 | 371.6105 | 1 | 17.656834 | BUY | Cash-limited | 15 | 482 | 403 | 403 | 176,682.799616 | 112.379616 |


Post-trade holdings (all prices are same-date in this completed run):

| symbol | trade_id | qty | entry_date | entry_price | close | value | weight_pct | peak_monthly | hard_stop | trail_stop | dma200 | below_dma |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| MID150BEES | 2 | 2073 | 2021-01-01 | 80.37 | 109.34 | 226,661.82 | 17.855243 | 109.34 | 68.3145 | 87.472 | 91.82 | 0 |
| MOM100 | 3 | 7593 | 2021-01-01 | 21.95 | 29.87 | 226,802.91 | 17.866357 | 29.87 | 18.6575 | 23.896 | 25.2792 | 0 |
| ITBEES | 12 | 6218 | 2021-08-02 | 31.33 | 34.78 | 216,262.04 | 17.036002 | 34.78 | 26.6305 | 27.824 | 26.9807 | 0 |
| DIVOPPBEES | 13 | 4805 | 2021-09-01 | 44.03 | 44.03 | 211,564.15 | 16.665926 | 44.03 | 37.4255 | 35.224 | 37.17485 | 0 |
| MOM50 | 14 | 1244 | 2021-09-01 | 169.99 | 169.99 | 211,467.56 | 16.658318 | 169.99 | 144.4915 | 135.992 | 146.3732 | 0 |
| JUNIORBEES | 15 | 403 | 2021-09-01 | 438.14 | 438.14 | 176,570.42 | 13.909302 | 438.14 | 372.419 | 350.512 | 371.6105 | 0 |

Ending cash **₹112.379616**; holdings **6**; portfolio **₹1,269,441.279620**. Snapshot return **0.656769%**, cumulative return **26.944128%**, monthly drawdown **0.000000%**.

Recorded sales: PSUBNKBEES (Rotation), ICICIB22 (Rotation), SELECTIPO (Rotation). Recorded purchases: DIVOPPBEES, MOM50, JUNIORBEES.


### 2021-10-01 — 2021-10

Eligible ETFs: **17**. Ranked target list: **CPSEETF, ITBEES, ICICIB22, SELECTIPO, MOM100, MID150BEES**.

Beginning cash ₹112.379616; elapsed interest days 30; credited interest ₹0.461834. Sell proceeds ₹613,783.920000; purchase cost ₹613,701.320000. Post-exit sizing value ₹1,315,916.921450; one-sixth target ₹219,319.486908.


Existing-position exit checks (priority: SL, Trail, Rotation):

| symbol | trade_id | qty | entry_price | price | peak | sl_threshold | trail_threshold | sl_fired | trail_fired | rotation_fired | rank | action | reason |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| MID150BEES | 2 | 2073 | 80.37 | 115.13 | 115.13 | 68.3145 | 92.104 | 0 | 0 | 0 | 6 | HOLD | No exit trigger |
| MOM100 | 3 | 7593 | 21.95 | 32.01 | 32.01 | 18.6575 | 25.608 | 0 | 0 | 0 | 5 | HOLD | No exit trigger |
| ITBEES | 12 | 6218 | 31.33 | 35.43 | 35.43 | 26.6305 | 28.344 | 0 | 0 | 0 | 2 | HOLD | No exit trigger |
| DIVOPPBEES | 13 | 4805 | 44.03 | 45.43 | 45.43 | 37.4255 | 36.344 | 0 | 0 | 1 | 7 | SELL | Rotation |
| MOM50 | 14 | 1244 | 169.99 | 174.23 | 174.23 | 144.4915 | 139.384 | 0 | 0 | 1 | 8 | SELL | Rotation |
| JUNIORBEES | 15 | 403 | 438.14 | 443.55 | 443.55 | 372.419 | 354.84 | 0 | 0 | 1 | 9 | SELL | Rotation |


Top-six entry checks (desired quantities for ALREADY_HELD are diagnostic only and were not executed):

| rank | symbol | price | dma200 | dma_pass | score | action | reason | trade_id | target_qty | affordable_qty | qty | cash_before | cash_after |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| 1 | CPSEETF | 30.58 | 24.15645 | 1 | 32.651358 | BUY | Full target rounded down | 16 | 7,171 | 20,075 | 7171 | 613,896.76145 | 394,607.58145 |
| 2 | ITBEES | 35.43 | 28.46115 | 1 | 29.948415 | ALREADY_HELD | No resizing; no DMA exit gate | 12 | 6,190 | 11,137 | 6218 | 394,607.58145 | 394,607.58145 |
| 3 | ICICIB22 | 45.41 | 37.787 | 1 | 28.588432 | BUY | Full target rounded down | 17 | 4,829 | 8,689 | 4829 | 394,607.58145 | 175,322.69145 |
| 4 | SELECTIPO | 244.25 | 193.62375 | 1 | 27.836467 | BUY | Cash-limited | 18 | 897 | 717 | 717 | 175,322.69145 | 195.44145 |
| 5 | MOM100 | 32.01 | 26.4415 | 1 | 27.719497 | ALREADY_HELD | No resizing; no DMA exit gate | 3 | 6,851 | 6 | 7593 | 195.44145 | 195.44145 |
| 6 | MID150BEES | 115.13 | 95.9422 | 1 | 25.87815 | ALREADY_HELD | No resizing; no DMA exit gate | 2 | 1,904 | 1 | 2073 | 195.44145 | 195.44145 |


Post-trade holdings (all prices are same-date in this completed run):

| symbol | trade_id | qty | entry_date | entry_price | close | value | weight_pct | peak_monthly | hard_stop | trail_stop | dma200 | below_dma |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| MID150BEES | 2 | 2073 | 2021-01-01 | 80.37 | 115.13 | 238,664.49 | 18.136745 | 115.13 | 68.3145 | 92.104 | 95.9422 | 0 |
| MOM100 | 3 | 7593 | 2021-01-01 | 21.95 | 32.01 | 243,051.93 | 18.470158 | 32.01 | 18.6575 | 25.608 | 26.4415 | 0 |
| ITBEES | 12 | 6218 | 2021-08-02 | 31.33 | 35.43 | 220,303.74 | 16.741463 | 35.43 | 26.6305 | 28.344 | 28.46115 | 0 |
| CPSEETF | 16 | 7171 | 2021-10-01 | 30.58 | 30.58 | 219,289.18 | 16.664364 | 30.58 | 25.993 | 24.464 | 24.15645 | 0 |
| ICICIB22 | 17 | 4829 | 2021-10-01 | 45.41 | 45.41 | 219,284.89 | 16.664038 | 45.41 | 38.5985 | 36.328 | 37.787 | 0 |
| SELECTIPO | 18 | 717 | 2021-10-01 | 244.25 | 244.25 | 175,127.25 | 13.308382 | 244.25 | 207.6125 | 195.4 | 193.62375 | 0 |

Ending cash **₹195.441450**; holdings **6**; portfolio **₹1,315,916.921450**. Snapshot return **3.661110%**, cumulative return **31.591692%**, monthly drawdown **0.000000%**.

Recorded sales: DIVOPPBEES (Rotation), MOM50 (Rotation), JUNIORBEES (Rotation). Recorded purchases: CPSEETF, ICICIB22, SELECTIPO.


### 2021-11-01 — 2021-11

Eligible ETFs: **17**. Ranked target list: **PSUBNKBEES, SELECTIPO, ITBEES, MOM100, CPSEETF, ICICIB22**.

Beginning cash ₹195.441450; elapsed interest days 31; credited interest ₹0.829957. Sell proceeds ₹242,126.400000; purchase cost ₹224,446.800000. Post-exit sizing value ₹1,346,750.021410; one-sixth target ₹224,458.336901.


Existing-position exit checks (priority: SL, Trail, Rotation):

| symbol | trade_id | qty | entry_price | price | peak | sl_threshold | trail_threshold | sl_fired | trail_fired | rotation_fired | rank | action | reason |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| MID150BEES | 2 | 2073 | 80.37 | 116.8 | 116.8 | 68.3145 | 93.44 | 0 | 0 | 1 | 7 | SELL | Rotation |
| MOM100 | 3 | 7593 | 21.95 | 33 | 33 | 18.6575 | 26.4 | 0 | 0 | 0 | 4 | HOLD | No exit trigger |
| ITBEES | 12 | 6218 | 31.33 | 35.97 | 35.97 | 26.6305 | 28.776 | 0 | 0 | 0 | 3 | HOLD | No exit trigger |
| CPSEETF | 16 | 7171 | 30.58 | 29.95 | 30.58 | 25.993 | 24.464 | 0 | 0 | 0 | 5 | HOLD | No exit trigger |
| ICICIB22 | 17 | 4829 | 45.41 | 45.76 | 45.76 | 38.5985 | 36.608 | 0 | 0 | 0 | 6 | HOLD | No exit trigger |
| SELECTIPO | 18 | 717 | 244.25 | 271.2 | 271.2 | 207.6125 | 216.96 | 0 | 0 | 0 | 2 | HOLD | No exit trigger |


Top-six entry checks (desired quantities for ALREADY_HELD are diagnostic only and were not executed):

| rank | symbol | price | dma200 | dma_pass | score | action | reason | trade_id | target_qty | affordable_qty | qty | cash_before | cash_after |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| 1 | PSUBNKBEES | 31.26 | 25.5066 | 1 | 38.92459 | BUY | Full target rounded down | 19 | 7,180 | 7,751 | 7180 | 242,322.671407 | 17,875.871407 |
| 2 | SELECTIPO | 271.2 | 203.127 | 1 | 36.614834 | ALREADY_HELD | No resizing; no DMA exit gate | 18 | 827 | 65 | 717 | 17,875.871407 | 17,875.871407 |
| 3 | ITBEES | 35.97 | 29.6554 | 1 | 28.197827 | ALREADY_HELD | No resizing; no DMA exit gate | 12 | 6,240 | 496 | 6218 | 17,875.871407 | 17,875.871407 |
| 4 | MOM100 | 33 | 27.5708 | 1 | 27.208223 | ALREADY_HELD | No resizing; no DMA exit gate | 3 | 6,801 | 541 | 7593 | 17,875.871407 | 17,875.871407 |
| 5 | CPSEETF | 29.95 | 25.20845 | 1 | 26.867603 | ALREADY_HELD | No resizing; no DMA exit gate | 16 | 7,494 | 596 | 7171 | 17,875.871407 | 17,875.871407 |
| 6 | ICICIB22 | 45.76 | 39.28635 | 1 | 26.800796 | ALREADY_HELD | No resizing; no DMA exit gate | 17 | 4,905 | 390 | 4829 | 17,875.871407 | 17,875.871407 |


Post-trade holdings (all prices are same-date in this completed run):

| symbol | trade_id | qty | entry_date | entry_price | close | value | weight_pct | peak_monthly | hard_stop | trail_stop | dma200 | below_dma |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| MOM100 | 3 | 7593 | 2021-01-01 | 21.95 | 33 | 250,569 | 18.605457 | 33 | 18.6575 | 26.4 | 27.5708 | 0 |
| ITBEES | 12 | 6218 | 2021-08-02 | 31.33 | 35.97 | 223,661.46 | 16.607496 | 35.97 | 26.6305 | 28.776 | 29.6554 | 0 |
| CPSEETF | 16 | 7171 | 2021-10-01 | 30.58 | 29.95 | 214,771.45 | 15.947388 | 30.58 | 25.993 | 24.464 | 25.20845 | 0 |
| ICICIB22 | 17 | 4829 | 2021-10-01 | 45.41 | 45.76 | 220,975.04 | 16.408022 | 45.76 | 38.5985 | 36.608 | 39.28635 | 0 |
| SELECTIPO | 18 | 717 | 2021-10-01 | 244.25 | 271.2 | 194,450.4 | 14.438492 | 271.2 | 207.6125 | 216.96 | 203.127 | 0 |
| PSUBNKBEES | 19 | 7180 | 2021-11-01 | 31.26 | 31.26 | 224,446.8 | 16.66581 | 31.26 | 26.571 | 25.008 | 25.5066 | 0 |

Ending cash **₹17,875.871407**; holdings **6**; portfolio **₹1,346,750.021410**. Snapshot return **2.343089%**, cumulative return **34.675002%**, monthly drawdown **0.000000%**.

Recorded sales: MID150BEES (Rotation). Recorded purchases: PSUBNKBEES.


### 2021-12-01 — 2021-12

Eligible ETFs: **17**. Ranked target list: **SELECTIPO, ITBEES, CPSEETF, PSUBNKBEES, MON100, MOM100**.

Beginning cash ₹17,875.871407; elapsed interest days 30; credited interest ₹73.462485. Sell proceeds ₹211,123.880000; purchase cost ₹216,411.000000. Post-exit sizing value ₹1,299,127.183890; one-sixth target ₹216,521.197315.


Existing-position exit checks (priority: SL, Trail, Rotation):

| symbol | trade_id | qty | entry_price | price | peak | sl_threshold | trail_threshold | sl_fired | trail_fired | rotation_fired | rank | action | reason |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| MOM100 | 3 | 7593 | 21.95 | 31.42 | 33 | 18.6575 | 26.4 | 0 | 0 | 0 | 6 | HOLD | No exit trigger |
| ITBEES | 12 | 6218 | 31.33 | 36.32 | 36.32 | 26.6305 | 29.056 | 0 | 0 | 0 | 2 | HOLD | No exit trigger |
| CPSEETF | 16 | 7171 | 30.58 | 29.6 | 30.58 | 25.993 | 24.464 | 0 | 0 | 0 | 3 | HOLD | No exit trigger |
| ICICIB22 | 17 | 4829 | 45.41 | 43.72 | 45.76 | 38.5985 | 36.608 | 0 | 0 | 1 | 8 | SELL | Rotation |
| SELECTIPO | 18 | 717 | 244.25 | 260.95 | 271.2 | 207.6125 | 216.96 | 0 | 0 | 0 | 1 | HOLD | No exit trigger |
| PSUBNKBEES | 19 | 7180 | 31.26 | 28.73 | 31.26 | 26.571 | 25.008 | 0 | 0 | 0 | 4 | HOLD | No exit trigger |


Top-six entry checks (desired quantities for ALREADY_HELD are diagnostic only and were not executed):

| rank | symbol | price | dma200 | dma_pass | score | action | reason | trade_id | target_qty | affordable_qty | qty | cash_before | cash_after |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| 1 | SELECTIPO | 260.95 | 214.6975 | 1 | 30.092323 | ALREADY_HELD | No resizing; no DMA exit gate | 18 | 829 | 877 | 717 | 229,073.213892 | 229,073.213892 |
| 2 | ITBEES | 36.32 | 30.66545 | 1 | 21.763446 | ALREADY_HELD | No resizing; no DMA exit gate | 12 | 5,961 | 6,307 | 6218 | 229,073.213892 | 229,073.213892 |
| 3 | CPSEETF | 29.6 | 26.1072 | 1 | 20.724268 | ALREADY_HELD | No resizing; no DMA exit gate | 16 | 7,314 | 7,738 | 7171 | 229,073.213892 | 229,073.213892 |
| 4 | PSUBNKBEES | 28.73 | 26.42925 | 1 | 18.515542 | ALREADY_HELD | No resizing; no DMA exit gate | 19 | 7,536 | 7,973 | 7180 | 229,073.213892 | 229,073.213892 |
| 5 | MON100 | 120.9 | 105.6401 | 1 | 16.39142 | BUY | Full target rounded down | 20 | 1,790 | 1,894 | 1790 | 229,073.213892 | 12,662.213892 |
| 6 | MOM100 | 31.42 | 28.5704 | 1 | 15.615057 | ALREADY_HELD | No resizing; no DMA exit gate | 3 | 6,891 | 402 | 7593 | 12,662.213892 | 12,662.213892 |


Post-trade holdings (all prices are same-date in this completed run):

| symbol | trade_id | qty | entry_date | entry_price | close | value | weight_pct | peak_monthly | hard_stop | trail_stop | dma200 | below_dma |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| MOM100 | 3 | 7593 | 2021-01-01 | 21.95 | 31.42 | 238,572.06 | 18.364026 | 33 | 18.6575 | 26.4 | 28.5704 | 0 |
| ITBEES | 12 | 6218 | 2021-08-02 | 31.33 | 36.32 | 225,837.76 | 17.383807 | 36.32 | 26.6305 | 29.056 | 30.66545 | 0 |
| CPSEETF | 16 | 7171 | 2021-10-01 | 30.58 | 29.6 | 212,261.6 | 16.338785 | 30.58 | 25.993 | 24.464 | 26.1072 | 0 |
| SELECTIPO | 18 | 717 | 2021-10-01 | 244.25 | 260.95 | 187,101.15 | 14.402066 | 271.2 | 207.6125 | 216.96 | 214.6975 | 0 |
| PSUBNKBEES | 19 | 7180 | 2021-11-01 | 31.26 | 28.73 | 206,281.4 | 15.878461 | 31.26 | 26.571 | 25.008 | 26.42925 | 0 |
| MON100 | 20 | 1790 | 2021-12-01 | 120.9 | 120.9 | 216,411 | 16.658184 | 120.9 | 102.765 | 96.72 | 105.6401 | 0 |

Ending cash **₹12,662.213892**; holdings **6**; portfolio **₹1,299,127.183890**. Snapshot return **-3.536130%**, cumulative return **29.912718%**, monthly drawdown **-3.536130%**.

Recorded sales: ICICIB22 (Rotation). Recorded purchases: MON100.


### 2022-01-03 — 2022-01

Eligible ETFs: **17**. Ranked target list: **ITBEES, SELECTIPO, MID150BEES, MON100, MOM100, CPSEETF**.

Beginning cash ₹12,662.213892; elapsed interest days 33; credited interest ₹57.240145. Sell proceeds ₹203,481.200000; purchase cost ₹216,189.570000. Post-exit sizing value ₹1,336,640.924040; one-sixth target ₹222,773.487339.


Existing-position exit checks (priority: SL, Trail, Rotation):

| symbol | trade_id | qty | entry_price | price | peak | sl_threshold | trail_threshold | sl_fired | trail_fired | rotation_fired | rank | action | reason |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| MOM100 | 3 | 7593 | 21.95 | 32.19 | 33 | 18.6575 | 26.4 | 0 | 0 | 0 | 5 | HOLD | No exit trigger |
| ITBEES | 12 | 6218 | 31.33 | 40 | 40 | 26.6305 | 32 | 0 | 0 | 0 | 1 | HOLD | No exit trigger |
| CPSEETF | 16 | 7171 | 30.58 | 30.1 | 30.58 | 25.993 | 24.464 | 0 | 0 | 0 | 6 | HOLD | No exit trigger |
| SELECTIPO | 18 | 717 | 244.25 | 273.6 | 273.6 | 207.6125 | 218.88 | 0 | 0 | 0 | 2 | HOLD | No exit trigger |
| PSUBNKBEES | 19 | 7180 | 31.26 | 28.34 | 31.26 | 26.571 | 25.008 | 0 | 0 | 1 | 8 | SELL | Rotation |
| MON100 | 20 | 1790 | 120.9 | 120.27 | 120.9 | 102.765 | 96.72 | 0 | 0 | 0 | 4 | HOLD | No exit trigger |


Top-six entry checks (desired quantities for ALREADY_HELD are diagnostic only and were not executed):

| rank | symbol | price | dma200 | dma_pass | score | action | reason | trade_id | target_qty | affordable_qty | qty | cash_before | cash_after |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| 1 | ITBEES | 40 | 32.03655 | 1 | 26.871987 | ALREADY_HELD | No resizing; no DMA exit gate | 12 | 5,569 | 5,405 | 6218 | 216,200.654037 | 216,200.654037 |
| 2 | SELECTIPO | 273.6 | 224.32925 | 1 | 23.732704 | ALREADY_HELD | No resizing; no DMA exit gate | 18 | 814 | 790 | 717 | 216,200.654037 | 216,200.654037 |
| 3 | MID150BEES | 118.59 | 106.39315 | 1 | 13.587959 | BUY | Cash-limited | 21 | 1,878 | 1,823 | 1823 | 216,200.654037 | 11.084037 |
| 4 | MON100 | 120.27 | 108.47535 | 1 | 13.14576 | ALREADY_HELD | No resizing; no DMA exit gate | 20 | 1,852 | 0 | 1790 | 11.084037 | 11.084037 |
| 5 | MOM100 | 32.19 | 29.4 | 1 | 11.945808 | ALREADY_HELD | No resizing; no DMA exit gate | 3 | 6,920 | 0 | 7593 | 11.084037 | 11.084037 |
| 6 | CPSEETF | 30.1 | 26.8639 | 1 | 10.856569 | ALREADY_HELD | No resizing; no DMA exit gate | 16 | 7,401 | 0 | 7171 | 11.084037 | 11.084037 |


Post-trade holdings (all prices are same-date in this completed run):

| symbol | trade_id | qty | entry_date | entry_price | close | value | weight_pct | peak_monthly | hard_stop | trail_stop | dma200 | below_dma |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| MOM100 | 3 | 7593 | 2021-01-01 | 21.95 | 32.19 | 244,418.67 | 18.286038 | 33 | 18.6575 | 26.4 | 29.4 | 0 |
| ITBEES | 12 | 6218 | 2021-08-02 | 31.33 | 40 | 248,720 | 18.60784 | 40 | 26.6305 | 32 | 32.03655 | 0 |
| CPSEETF | 16 | 7171 | 2021-10-01 | 30.58 | 30.1 | 215,847.1 | 16.148473 | 30.58 | 25.993 | 24.464 | 26.8639 | 0 |
| SELECTIPO | 18 | 717 | 2021-10-01 | 244.25 | 273.6 | 196,171.2 | 14.676432 | 273.6 | 207.6125 | 218.88 | 224.32925 | 0 |
| MON100 | 20 | 1790 | 2021-12-01 | 120.9 | 120.27 | 215,283.3 | 16.106293 | 120.9 | 102.765 | 96.72 | 108.47535 | 0 |
| MID150BEES | 21 | 1823 | 2022-01-03 | 118.59 | 118.59 | 216,189.57 | 16.174095 | 118.59 | 100.8015 | 94.872 | 106.39315 | 0 |

Ending cash **₹11.084037**; holdings **6**; portfolio **₹1,336,640.924040**. Snapshot return **2.887611%**, cumulative return **33.664092%**, monthly drawdown **-0.750629%**.

Recorded sales: PSUBNKBEES (Rotation). Recorded purchases: MID150BEES.


### 2022-02-01 — 2022-02

Eligible ETFs: **17**. Ranked target list: **SELECTIPO, CPSEETF, PSUBNKBEES, ICICIB22, MID150BEES, DIVOPPBEES**.

Beginning cash ₹11.084037; elapsed interest days 29; credited interest ₹0.044032. Sell proceeds ₹667,194.110000; purchase cost ₹667,153.500000. Post-exit sizing value ₹1,334,408.188070; one-sixth target ₹222,401.364678.


Existing-position exit checks (priority: SL, Trail, Rotation):

| symbol | trade_id | qty | entry_price | price | peak | sl_threshold | trail_threshold | sl_fired | trail_fired | rotation_fired | rank | action | reason |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| MOM100 | 3 | 7593 | 21.95 | 32.19 | 33 | 18.6575 | 26.4 | 0 | 0 | 1 | 8 | SELL | Rotation |
| ITBEES | 12 | 6218 | 31.33 | 36.28 | 40 | 26.6305 | 32 | 0 | 0 | 1 | 7 | SELL | Rotation |
| CPSEETF | 16 | 7171 | 30.58 | 32.65 | 32.65 | 25.993 | 26.12 | 0 | 0 | 0 | 2 | HOLD | No exit trigger |
| SELECTIPO | 18 | 717 | 244.25 | 305 | 305 | 207.6125 | 244 | 0 | 0 | 0 | 1 | HOLD | No exit trigger |
| MON100 | 20 | 1790 | 120.9 | 110.16 | 120.9 | 102.765 | 96.72 | 0 | 0 | 1 | 16 | SELL | Rotation |
| MID150BEES | 21 | 1823 | 118.59 | 117.6 | 118.59 | 100.8015 | 94.872 | 0 | 0 | 0 | 5 | HOLD | No exit trigger |


Top-six entry checks (desired quantities for ALREADY_HELD are diagnostic only and were not executed):

| rank | symbol | price | dma200 | dma_pass | score | action | reason | trade_id | target_qty | affordable_qty | qty | cash_before | cash_after |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| 1 | SELECTIPO | 305 | 234.391 | 1 | 30.531265 | ALREADY_HELD | No resizing; no DMA exit gate | 18 | 729 | 2,187 | 717 | 667,205.238069 | 667,205.238069 |
| 2 | CPSEETF | 32.65 | 27.75865 | 1 | 22.0805 | ALREADY_HELD | No resizing; no DMA exit gate | 16 | 6,811 | 20,435 | 7171 | 667,205.238069 | 667,205.238069 |
| 3 | PSUBNKBEES | 32.39 | 27.3733 | 1 | 19.599249 | BUY | Full target rounded down | 22 | 6,866 | 20,599 | 6866 | 667,205.238069 | 444,815.498069 |
| 4 | ICICIB22 | 48.3 | 42.3634 | 1 | 16.693167 | BUY | Full target rounded down | 23 | 4,604 | 9,209 | 4604 | 444,815.498069 | 222,442.298069 |
| 5 | MID150BEES | 117.6 | 109.1262 | 1 | 10.091918 | ALREADY_HELD | No resizing; no DMA exit gate | 21 | 1,891 | 1,891 | 1823 | 222,442.298069 | 222,442.298069 |
| 6 | DIVOPPBEES | 45.92 | 42.74595 | 1 | 9.857861 | BUY | Full target rounded down | 24 | 4,843 | 4,844 | 4843 | 222,442.298069 | 51.738069 |


Post-trade holdings (all prices are same-date in this completed run):

| symbol | trade_id | qty | entry_date | entry_price | close | value | weight_pct | peak_monthly | hard_stop | trail_stop | dma200 | below_dma |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| CPSEETF | 16 | 7171 | 2021-10-01 | 30.58 | 32.65 | 234,133.15 | 17.545842 | 32.65 | 25.993 | 26.12 | 27.75865 | 0 |
| SELECTIPO | 18 | 717 | 2021-10-01 | 244.25 | 305 | 218,685 | 16.388164 | 305 | 207.6125 | 244 | 234.391 | 0 |
| MID150BEES | 21 | 1823 | 2022-01-03 | 118.59 | 117.6 | 214,384.8 | 16.065909 | 118.59 | 100.8015 | 94.872 | 109.1262 | 0 |
| PSUBNKBEES | 22 | 6866 | 2022-02-01 | 32.39 | 32.39 | 222,389.74 | 16.665796 | 32.39 | 27.5315 | 25.912 | 27.3733 | 0 |
| ICICIB22 | 23 | 4604 | 2022-02-01 | 48.3 | 48.3 | 222,373.2 | 16.664556 | 48.3 | 41.055 | 38.64 | 42.3634 | 0 |
| DIVOPPBEES | 24 | 4843 | 2022-02-01 | 45.92 | 45.92 | 222,390.56 | 16.665857 | 45.92 | 39.032 | 36.736 | 42.74595 | 0 |

Ending cash **₹51.738069**; holdings **6**; portfolio **₹1,334,408.188070**. Snapshot return **-0.167041%**, cumulative return **33.440819%**, monthly drawdown **-0.916416%**.

Recorded sales: MOM100 (Rotation), ITBEES (Rotation), MON100 (Rotation). Recorded purchases: PSUBNKBEES, ICICIB22, DIVOPPBEES.


### 2022-03-02 — 2022-03

Eligible ETFs: **17**. Ranked target list: **CPSEETF, SELECTIPO, ICICIB22, GOLDBEES, PSUBNKBEES, DIVOPPBEES**.

Beginning cash ₹51.738069; elapsed interest days 29; credited interest ₹0.205535. Sell proceeds ₹196,829.310000; purchase cost ₹196,869.650000. Post-exit sizing value ₹1,259,112.593600; one-sixth target ₹209,852.098934.


Existing-position exit checks (priority: SL, Trail, Rotation):

| symbol | trade_id | qty | entry_price | price | peak | sl_threshold | trail_threshold | sl_fired | trail_fired | rotation_fired | rank | action | reason |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| CPSEETF | 16 | 7171 | 30.58 | 33.17 | 33.17 | 25.993 | 26.536 | 0 | 0 | 0 | 1 | HOLD | No exit trigger |
| SELECTIPO | 18 | 717 | 244.25 | 272.8 | 305 | 207.6125 | 244 | 0 | 0 | 0 | 2 | HOLD | No exit trigger |
| MID150BEES | 21 | 1823 | 118.59 | 107.97 | 118.59 | 100.8015 | 94.872 | 0 | 0 | 1 | 10 | SELL | Rotation |
| PSUBNKBEES | 22 | 6866 | 32.39 | 28.81 | 32.39 | 27.5315 | 25.912 | 0 | 0 | 0 | 5 | HOLD | No exit trigger |
| ICICIB22 | 23 | 4604 | 48.3 | 47.08 | 48.3 | 41.055 | 38.64 | 0 | 0 | 0 | 3 | HOLD | No exit trigger |
| DIVOPPBEES | 24 | 4843 | 45.92 | 44.23 | 45.92 | 39.032 | 36.736 | 0 | 0 | 0 | 6 | HOLD | No exit trigger |


Top-six entry checks (desired quantities for ALREADY_HELD are diagnostic only and were not executed):

| rank | symbol | price | dma200 | dma_pass | score | action | reason | trade_id | target_qty | affordable_qty | qty | cash_before | cash_after |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| 1 | CPSEETF | 33.17 | 28.64955 | 1 | 20.370128 | ALREADY_HELD | No resizing; no DMA exit gate | 16 | 6,326 | 5,935 | 7171 | 196,881.253604 | 196,881.253604 |
| 2 | SELECTIPO | 272.8 | 244.74325 | 1 | 19.373231 | ALREADY_HELD | No resizing; no DMA exit gate | 18 | 769 | 721 | 717 | 196,881.253604 | 196,881.253604 |
| 3 | ICICIB22 | 47.08 | 43.535 | 1 | 11.421186 | ALREADY_HELD | No resizing; no DMA exit gate | 23 | 4,457 | 4,181 | 4604 | 196,881.253604 | 196,881.253604 |
| 4 | GOLDBEES | 44.39 | 41.51365 | 1 | 8.073034 | BUY | Cash-limited | 25 | 4,727 | 4,435 | 4435 | 196,881.253604 | 11.603604 |
| 5 | PSUBNKBEES | 28.81 | 28.22835 | 1 | 3.991289 | ALREADY_HELD | No resizing; no DMA exit gate | 22 | 7,284 | 0 | 6866 | 11.603604 | 11.603604 |
| 6 | DIVOPPBEES | 44.23 | 43.51615 | 1 | 3.315638 | ALREADY_HELD | No resizing; no DMA exit gate | 24 | 4,744 | 0 | 4843 | 11.603604 | 11.603604 |


Post-trade holdings (all prices are same-date in this completed run):

| symbol | trade_id | qty | entry_date | entry_price | close | value | weight_pct | peak_monthly | hard_stop | trail_stop | dma200 | below_dma |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| CPSEETF | 16 | 7171 | 2021-10-01 | 30.58 | 33.17 | 237,862.07 | 18.891247 | 33.17 | 25.993 | 26.536 | 28.64955 | 0 |
| SELECTIPO | 18 | 717 | 2021-10-01 | 244.25 | 272.8 | 195,597.6 | 15.53456 | 305 | 207.6125 | 244 | 244.74325 | 0 |
| PSUBNKBEES | 22 | 6866 | 2022-02-01 | 32.39 | 28.81 | 197,809.46 | 15.710228 | 32.39 | 27.5315 | 25.912 | 28.22835 | 0 |
| ICICIB22 | 23 | 4604 | 2022-02-01 | 48.3 | 47.08 | 216,756.32 | 17.215007 | 48.3 | 41.055 | 38.64 | 43.535 | 0 |
| DIVOPPBEES | 24 | 4843 | 2022-02-01 | 45.92 | 44.23 | 214,205.89 | 17.012449 | 45.92 | 39.032 | 36.736 | 43.51615 | 0 |
| GOLDBEES | 25 | 4435 | 2022-03-02 | 44.39 | 44.39 | 196,869.65 | 15.635587 | 44.39 | 37.7315 | 35.512 | 41.51365 | 0 |

Ending cash **₹11.603604**; holdings **6**; portfolio **₹1,259,112.593600**. Snapshot return **-5.642621%**, cumulative return **25.911259%**, monthly drawdown **-6.507327%**.

Recorded sales: MID150BEES (Rotation). Recorded purchases: GOLDBEES.


### 2022-04-01 — 2022-04

Eligible ETFs: **17**. Ranked target list: **SELECTIPO, CPSEETF, PSUBNKBEES, ICICIB22, GOLDBEES, DIVOPPBEES**.

Beginning cash ₹11.603604; elapsed interest days 30; credited interest ₹0.047686. Sell proceeds ₹0.000000; purchase cost ₹0.000000. Post-exit sizing value ₹1,328,902.781290; one-sixth target ₹221,483.796882.


Existing-position exit checks (priority: SL, Trail, Rotation):

| symbol | trade_id | qty | entry_price | price | peak | sl_threshold | trail_threshold | sl_fired | trail_fired | rotation_fired | rank | action | reason |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| CPSEETF | 16 | 7171 | 30.58 | 34.51 | 34.51 | 25.993 | 27.608 | 0 | 0 | 0 | 2 | HOLD | No exit trigger |
| SELECTIPO | 18 | 717 | 244.25 | 300 | 305 | 207.6125 | 244 | 0 | 0 | 0 | 1 | HOLD | No exit trigger |
| PSUBNKBEES | 22 | 6866 | 32.39 | 30.76 | 32.39 | 27.5315 | 25.912 | 0 | 0 | 0 | 3 | HOLD | No exit trigger |
| ICICIB22 | 23 | 4604 | 48.3 | 49.51 | 49.51 | 41.055 | 39.608 | 0 | 0 | 0 | 4 | HOLD | No exit trigger |
| DIVOPPBEES | 24 | 4843 | 45.92 | 47.39 | 47.39 | 39.032 | 37.912 | 0 | 0 | 0 | 6 | HOLD | No exit trigger |
| GOLDBEES | 25 | 4435 | 44.39 | 44.57 | 44.57 | 37.7315 | 35.656 | 0 | 0 | 0 | 5 | HOLD | No exit trigger |


Top-six entry checks (desired quantities for ALREADY_HELD are diagnostic only and were not executed):

| rank | symbol | price | dma200 | dma_pass | score | action | reason | trade_id | target_qty | affordable_qty | qty | cash_before | cash_after |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| 1 | SELECTIPO | 300 | 254.05025 | 1 | 24.428779 | ALREADY_HELD | No resizing; no DMA exit gate | 18 | 738 | 0 | 717 | 11.65129 | 11.65129 |
| 2 | CPSEETF | 34.51 | 29.49455 | 1 | 19.036063 | ALREADY_HELD | No resizing; no DMA exit gate | 16 | 6,417 | 0 | 7171 | 11.65129 | 11.65129 |
| 3 | PSUBNKBEES | 30.76 | 28.5288 | 1 | 15.819749 | ALREADY_HELD | No resizing; no DMA exit gate | 22 | 7,200 | 0 | 6866 | 11.65129 | 11.65129 |
| 4 | ICICIB22 | 49.51 | 44.44205 | 1 | 14.491628 | ALREADY_HELD | No resizing; no DMA exit gate | 23 | 4,473 | 0 | 4604 | 11.65129 | 11.65129 |
| 5 | GOLDBEES | 44.57 | 41.76025 | 1 | 8.913263 | ALREADY_HELD | No resizing; no DMA exit gate | 25 | 4,969 | 0 | 4435 | 11.65129 | 11.65129 |
| 6 | DIVOPPBEES | 47.39 | 44.17655 | 1 | 8.778765 | ALREADY_HELD | No resizing; no DMA exit gate | 24 | 4,673 | 0 | 4843 | 11.65129 | 11.65129 |


Post-trade holdings (all prices are same-date in this completed run):

| symbol | trade_id | qty | entry_date | entry_price | close | value | weight_pct | peak_monthly | hard_stop | trail_stop | dma200 | below_dma |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| CPSEETF | 16 | 7171 | 2021-10-01 | 30.58 | 34.51 | 247,471.21 | 18.622221 | 34.51 | 25.993 | 27.608 | 29.49455 | 0 |
| SELECTIPO | 18 | 717 | 2021-10-01 | 244.25 | 300 | 215,100 | 16.186286 | 305 | 207.6125 | 244 | 254.05025 | 0 |
| PSUBNKBEES | 22 | 6866 | 2022-02-01 | 32.39 | 30.76 | 211,198.16 | 15.892672 | 32.39 | 27.5315 | 25.912 | 28.5288 | 0 |
| ICICIB22 | 23 | 4604 | 2022-02-01 | 48.3 | 49.51 | 227,944.04 | 17.1528 | 49.51 | 41.055 | 39.608 | 44.44205 | 0 |
| DIVOPPBEES | 24 | 4843 | 2022-02-01 | 45.92 | 47.39 | 229,509.77 | 17.270622 | 47.39 | 39.032 | 37.912 | 44.17655 | 0 |
| GOLDBEES | 25 | 4435 | 2022-03-02 | 44.39 | 44.57 | 197,667.95 | 14.874523 | 44.57 | 37.7315 | 35.656 | 41.76025 | 0 |

Ending cash **₹11.651290**; holdings **6**; portfolio **₹1,328,902.781290**. Snapshot return **5.542808%**, cumulative return **32.890278%**, monthly drawdown **-1.325208%**.

Recorded sales: none. Recorded purchases: none.


### 2022-05-02 — 2022-05

Eligible ETFs: **17**. Ranked target list: **CPSEETF, SELECTIPO, ICICIB22, JUNIORBEES, GOLDBEES, CONSUMBEES**.

Beginning cash ₹11.651290; elapsed interest days 31; credited interest ₹0.049478. Sell proceeds ₹421,275.260000; purchase cost ₹421,211.450000. Post-exit sizing value ₹1,301,595.730770; one-sixth target ₹216,932.621795.


Existing-position exit checks (priority: SL, Trail, Rotation):

| symbol | trade_id | qty | entry_price | price | peak | sl_threshold | trail_threshold | sl_fired | trail_fired | rotation_fired | rank | action | reason |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| CPSEETF | 16 | 7171 | 30.58 | 35.6 | 35.6 | 25.993 | 28.48 | 0 | 0 | 0 | 1 | HOLD | No exit trigger |
| SELECTIPO | 18 | 717 | 244.25 | 282.45 | 305 | 207.6125 | 244 | 0 | 0 | 0 | 2 | HOLD | No exit trigger |
| PSUBNKBEES | 22 | 6866 | 32.39 | 29.94 | 32.39 | 27.5315 | 25.912 | 0 | 0 | 1 | 10 | SELL | Rotation |
| ICICIB22 | 23 | 4604 | 48.3 | 49.23 | 49.51 | 41.055 | 39.608 | 0 | 0 | 0 | 3 | HOLD | No exit trigger |
| DIVOPPBEES | 24 | 4843 | 45.92 | 44.54 | 47.39 | 39.032 | 37.912 | 0 | 0 | 1 | 9 | SELL | Rotation |
| GOLDBEES | 25 | 4435 | 44.39 | 44.16 | 44.57 | 37.7315 | 35.656 | 0 | 0 | 0 | 5 | HOLD | No exit trigger |


Top-six entry checks (desired quantities for ALREADY_HELD are diagnostic only and were not executed):

| rank | symbol | price | dma200 | dma_pass | score | action | reason | trade_id | target_qty | affordable_qty | qty | cash_before | cash_after |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| 1 | CPSEETF | 35.6 | 30.45485 | 1 | 19.267599 | ALREADY_HELD | No resizing; no DMA exit gate | 16 | 6,093 | 11,833 | 7171 | 421,286.960768 | 421,286.960768 |
| 2 | SELECTIPO | 282.45 | 261.88075 | 1 | 10.600251 | ALREADY_HELD | No resizing; no DMA exit gate | 18 | 768 | 1,491 | 717 | 421,286.960768 | 421,286.960768 |
| 3 | ICICIB22 | 49.23 | 45.48515 | 1 | 9.608077 | ALREADY_HELD | No resizing; no DMA exit gate | 23 | 4,406 | 8,557 | 4604 | 421,286.960768 | 421,286.960768 |
| 4 | JUNIORBEES | 446.39 | 437.96305 | 1 | 5.982428 | BUY | Full target rounded down | 26 | 485 | 943 | 485 | 421,286.960768 | 204,787.810768 |
| 5 | GOLDBEES | 44.16 | 42.1127 | 1 | 5.433999 | ALREADY_HELD | No resizing; no DMA exit gate | 25 | 4,912 | 4,637 | 4435 | 204,787.810768 | 204,787.810768 |
| 6 | CONSUMBEES | 76.7 | 75.235 | 1 | 5.406315 | BUY | Cash-limited | 27 | 2,828 | 2,669 | 2669 | 204,787.810768 | 75.510768 |


Post-trade holdings (all prices are same-date in this completed run):

| symbol | trade_id | qty | entry_date | entry_price | close | value | weight_pct | peak_monthly | hard_stop | trail_stop | dma200 | below_dma |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| CPSEETF | 16 | 7171 | 2021-10-01 | 30.58 | 35.6 | 255,287.6 | 19.613432 | 35.6 | 25.993 | 28.48 | 30.45485 | 0 |
| SELECTIPO | 18 | 717 | 2021-10-01 | 244.25 | 282.45 | 202,516.65 | 15.559105 | 305 | 207.6125 | 244 | 261.88075 | 0 |
| ICICIB22 | 23 | 4604 | 2022-02-01 | 48.3 | 49.23 | 226,654.92 | 17.413619 | 49.51 | 41.055 | 39.608 | 45.48515 | 0 |
| GOLDBEES | 25 | 4435 | 2022-03-02 | 44.39 | 44.16 | 195,849.6 | 15.046884 | 44.57 | 37.7315 | 35.656 | 42.1127 | 0 |
| JUNIORBEES | 26 | 485 | 2022-05-02 | 446.39 | 446.39 | 216,499.15 | 16.633364 | 446.39 | 379.4315 | 357.112 | 437.96305 | 0 |
| CONSUMBEES | 27 | 2669 | 2022-05-02 | 76.7 | 76.7 | 204,712.3 | 15.727794 | 76.7 | 65.195 | 61.36 | 75.235 | 0 |

Ending cash **₹75.510768**; holdings **6**; portfolio **₹1,301,595.730770**. Snapshot return **-2.054857%**, cumulative return **30.159573%**, monthly drawdown **-3.352834%**.

Recorded sales: PSUBNKBEES (Rotation), DIVOPPBEES (Rotation). Recorded purchases: JUNIORBEES, CONSUMBEES.


### 2022-06-01 — 2022-06

Eligible ETFs: **19**. Ranked target list: **CPSEETF, SELECTIPO, ICICIB22, CONSUMBEES, GOLDBEES, DIVOPPBEES**.

Beginning cash ₹75.510768; elapsed interest days 30; credited interest ₹0.310318. Sell proceeds ₹197,710.250000; purchase cost ₹0.000000. Post-exit sizing value ₹1,261,142.991090; one-sixth target ₹210,190.498514.


Existing-position exit checks (priority: SL, Trail, Rotation):

| symbol | trade_id | qty | entry_price | price | peak | sl_threshold | trail_threshold | sl_fired | trail_fired | rotation_fired | rank | action | reason |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| CPSEETF | 16 | 7171 | 30.58 | 35.08 | 35.6 | 25.993 | 28.48 | 0 | 0 | 0 | 1 | HOLD | No exit trigger |
| SELECTIPO | 18 | 717 | 244.25 | 274.45 | 305 | 207.6125 | 244 | 0 | 0 | 0 | 2 | HOLD | No exit trigger |
| ICICIB22 | 23 | 4604 | 48.3 | 48.42 | 49.51 | 41.055 | 39.608 | 0 | 0 | 0 | 3 | HOLD | No exit trigger |
| GOLDBEES | 25 | 4435 | 44.39 | 43.52 | 44.57 | 37.7315 | 35.656 | 0 | 0 | 0 | 5 | HOLD | No exit trigger |
| JUNIORBEES | 26 | 485 | 446.39 | 407.65 | 446.39 | 379.4315 | 357.112 | 0 | 0 | 1 | 15 | SELL | Rotation |
| CONSUMBEES | 27 | 2669 | 76.7 | 74.59 | 76.7 | 65.195 | 61.36 | 0 | 0 | 0 | 4 | HOLD | No exit trigger |


Top-six entry checks (desired quantities for ALREADY_HELD are diagnostic only and were not executed):

| rank | symbol | price | dma200 | dma_pass | score | action | reason | trade_id | target_qty | affordable_qty | qty | cash_before | cash_after |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| 1 | CPSEETF | 35.08 | 31.3682 | 1 | 16.785518 | ALREADY_HELD | No resizing; no DMA exit gate | 16 | 5,991 | 5,638 | 7171 | 197,786.071087 | 197,786.071087 |
| 2 | SELECTIPO | 274.45 | 266.98325 | 1 | 10.546523 | ALREADY_HELD | No resizing; no DMA exit gate | 18 | 765 | 720 | 717 | 197,786.071087 | 197,786.071087 |
| 3 | ICICIB22 | 48.42 | 46.2429 | 1 | 8.99068 | ALREADY_HELD | No resizing; no DMA exit gate | 23 | 4,340 | 4,084 | 4604 | 197,786.071087 | 197,786.071087 |
| 4 | CONSUMBEES | 74.59 | 75.5909 | 0 | 1.713418 | ALREADY_HELD | No resizing; no DMA exit gate | 27 | 2,817 | 2,651 | 2669 | 197,786.071087 | 197,786.071087 |
| 5 | GOLDBEES | 43.52 | 42.37525 | 1 | 1.4603 | ALREADY_HELD | No resizing; no DMA exit gate | 25 | 4,829 | 4,544 | 4435 | 197,786.071087 | 197,786.071087 |
| 6 | DIVOPPBEES | 43.47 | 44.94995 | 0 | 0.727253 | SKIP | DMA gate failed | — | 4,835 | 4,549 | 0 | 197,786.071087 | 197,786.071087 |


Post-trade holdings (all prices are same-date in this completed run):

| symbol | trade_id | qty | entry_date | entry_price | close | value | weight_pct | peak_monthly | hard_stop | trail_stop | dma200 | below_dma |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| CPSEETF | 16 | 7171 | 2021-10-01 | 30.58 | 35.08 | 251,558.68 | 19.94688 | 35.6 | 25.993 | 28.48 | 31.3682 | 0 |
| SELECTIPO | 18 | 717 | 2021-10-01 | 244.25 | 274.45 | 196,780.65 | 15.603358 | 305 | 207.6125 | 244 | 266.98325 | 0 |
| ICICIB22 | 23 | 4604 | 2022-02-01 | 48.3 | 48.42 | 222,925.68 | 17.676479 | 49.51 | 41.055 | 39.608 | 46.2429 | 0 |
| GOLDBEES | 25 | 4435 | 2022-03-02 | 44.39 | 43.52 | 193,011.2 | 15.304466 | 44.57 | 37.7315 | 35.656 | 42.37525 | 0 |
| CONSUMBEES | 27 | 2669 | 2022-05-02 | 76.7 | 74.59 | 199,080.71 | 15.785737 | 76.7 | 65.195 | 61.36 | 75.5909 | 1 |

Ending cash **₹197,786.071087**; holdings **5**; portfolio **₹1,261,142.991090**. Snapshot return **-3.107934%**, cumulative return **26.114299%**, monthly drawdown **-6.356564%**.

Recorded sales: JUNIORBEES (Rotation). Recorded purchases: none.


### 2022-07-01 — 2022-07

Eligible ETFs: **19**. Ranked target list: **GOLDBEES, CPSEETF, CONSUMBEES, ICICIB22, EBBETF0430, GILT5YBEES**.

Beginning cash ₹197,786.071087; elapsed interest days 30; credited interest ₹812.819470. Sell proceeds ₹173,908.350000; purchase cost ₹0.000000. Post-exit sizing value ₹1,204,787.490560; one-sixth target ₹200,797.915093.


Existing-position exit checks (priority: SL, Trail, Rotation):

| symbol | trade_id | qty | entry_price | price | peak | sl_threshold | trail_threshold | sl_fired | trail_fired | rotation_fired | rank | action | reason |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| CPSEETF | 16 | 7171 | 30.58 | 31.59 | 35.6 | 25.993 | 28.48 | 0 | 0 | 0 | 2 | HOLD | No exit trigger |
| SELECTIPO | 18 | 717 | 244.25 | 242.55 | 305 | 207.6125 | 244 | 0 | 1 | 1 | 16 | SELL | Trail |
| ICICIB22 | 23 | 4604 | 48.3 | 45.87 | 49.51 | 41.055 | 39.608 | 0 | 0 | 0 | 4 | HOLD | No exit trigger |
| GOLDBEES | 25 | 4435 | 44.39 | 44.36 | 44.57 | 37.7315 | 35.656 | 0 | 0 | 0 | 1 | HOLD | No exit trigger |
| CONSUMBEES | 27 | 2669 | 76.7 | 74.12 | 76.7 | 65.195 | 61.36 | 0 | 0 | 0 | 3 | HOLD | No exit trigger |


Top-six entry checks (desired quantities for ALREADY_HELD are diagnostic only and were not executed):

| rank | symbol | price | dma200 | dma_pass | score | action | reason | trade_id | target_qty | affordable_qty | qty | cash_before | cash_after |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| 1 | GOLDBEES | 44.36 | 42.7038 | 1 | 3.715496 | ALREADY_HELD | No resizing; no DMA exit gate | 25 | 4,526 | 8,397 | 4435 | 372,507.240557 | 372,507.240557 |
| 2 | CPSEETF | 31.59 | 32.21965 | 0 | 1.306039 | ALREADY_HELD | No resizing; no DMA exit gate | 16 | 6,356 | 11,791 | 7171 | 372,507.240557 | 372,507.240557 |
| 3 | CONSUMBEES | 74.12 | 75.4941 | 0 | 0.530245 | ALREADY_HELD | No resizing; no DMA exit gate | 27 | 2,709 | 5,025 | 2669 | 372,507.240557 | 372,507.240557 |
| 4 | ICICIB22 | 45.87 | 46.84905 | 0 | 0.36892 | ALREADY_HELD | No resizing; no DMA exit gate | 23 | 4,377 | 8,120 | 4604 | 372,507.240557 | 372,507.240557 |
| 5 | EBBETF0430 | 1,178.53 | 1,186.96955 | 0 | -0.999754 | SKIP | DMA gate failed | — | 170 | 316 | 0 | 372,507.240557 | 372,507.240557 |
| 6 | GILT5YBEES | 48.67 | 49.1724 | 0 | -3.070484 | SKIP | DMA gate failed | — | 4,125 | 7,653 | 0 | 372,507.240557 | 372,507.240557 |


Post-trade holdings (all prices are same-date in this completed run):

| symbol | trade_id | qty | entry_date | entry_price | close | value | weight_pct | peak_monthly | hard_stop | trail_stop | dma200 | below_dma |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| CPSEETF | 16 | 7171 | 2021-10-01 | 30.58 | 31.59 | 226,531.89 | 18.802643 | 35.6 | 25.993 | 28.48 | 32.21965 | 1 |
| ICICIB22 | 23 | 4604 | 2022-02-01 | 48.3 | 45.87 | 211,185.48 | 17.528857 | 49.51 | 41.055 | 39.608 | 46.84905 | 1 |
| GOLDBEES | 25 | 4435 | 2022-03-02 | 44.39 | 44.36 | 196,736.6 | 16.329569 | 44.57 | 37.7315 | 35.656 | 42.7038 | 0 |
| CONSUMBEES | 27 | 2669 | 2022-05-02 | 76.7 | 74.12 | 197,826.28 | 16.420014 | 76.7 | 65.195 | 61.36 | 75.4941 | 1 |

Ending cash **₹372,507.240557**; holdings **4**; portfolio **₹1,204,787.490560**. Snapshot return **-4.468605%**, cumulative return **20.478749%**, monthly drawdown **-10.541120%**.

Recorded sales: SELECTIPO (Trail). Recorded purchases: none.


### 2022-08-01 — 2022-08

Eligible ETFs: **20**. Ranked target list: **CONSUMBEES, ICICIB22, PSUBNKBEES, CPSEETF, BANKBEES, MOM100**.

Beginning cash ₹372,507.240557; elapsed interest days 31; credited interest ₹1,581.880063. Sell proceeds ₹196,115.700000; purchase cost ₹570,196.970000. Post-exit sizing value ₹1,275,119.340620; one-sixth target ₹212,519.890103.


Existing-position exit checks (priority: SL, Trail, Rotation):

| symbol | trade_id | qty | entry_price | price | peak | sl_threshold | trail_threshold | sl_fired | trail_fired | rotation_fired | rank | action | reason |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| CPSEETF | 16 | 7171 | 30.58 | 34.68 | 35.6 | 25.993 | 28.48 | 0 | 0 | 0 | 4 | HOLD | No exit trigger |
| ICICIB22 | 23 | 4604 | 48.3 | 51 | 51 | 41.055 | 40.8 | 0 | 0 | 0 | 2 | HOLD | No exit trigger |
| GOLDBEES | 25 | 4435 | 44.39 | 44.22 | 44.57 | 37.7315 | 35.656 | 0 | 0 | 1 | 12 | SELL | Rotation |
| CONSUMBEES | 27 | 2669 | 76.7 | 82.96 | 82.96 | 65.195 | 66.368 | 0 | 0 | 0 | 1 | HOLD | No exit trigger |


Top-six entry checks (desired quantities for ALREADY_HELD are diagnostic only and were not executed):

| rank | symbol | price | dma200 | dma_pass | score | action | reason | trade_id | target_qty | affordable_qty | qty | cash_before | cash_after |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| 1 | CONSUMBEES | 82.96 | 75.53165 | 1 | 12.796681 | ALREADY_HELD | No resizing; no DMA exit gate | 27 | 2,561 | 6,873 | 2669 | 570,204.820619 | 570,204.820619 |
| 2 | ICICIB22 | 51 | 47.19245 | 1 | 9.937167 | ALREADY_HELD | No resizing; no DMA exit gate | 23 | 4,167 | 11,180 | 4604 | 570,204.820619 | 570,204.820619 |
| 3 | PSUBNKBEES | 31.48 | 29.48645 | 1 | 8.84298 | BUY | Full target rounded down | 28 | 6,750 | 18,113 | 6750 | 570,204.820619 | 357,714.820619 |
| 4 | CPSEETF | 34.68 | 32.53375 | 1 | 7.520323 | ALREADY_HELD | No resizing; no DMA exit gate | 16 | 6,128 | 10,314 | 7171 | 357,714.820619 | 357,714.820619 |
| 5 | BANKBEES | 382.53 | 366.88065 | 1 | 6.632444 | BUY | Full target rounded down | 29 | 555 | 935 | 555 | 357,714.820619 | 145,410.670619 |
| 6 | MOM100 | 32.02 | 31.10515 | 1 | 5.786058 | BUY | Cash-limited | 30 | 6,637 | 4,541 | 4541 | 145,410.670619 | 7.850619 |


Post-trade holdings (all prices are same-date in this completed run):

| symbol | trade_id | qty | entry_date | entry_price | close | value | weight_pct | peak_monthly | hard_stop | trail_stop | dma200 | below_dma |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| CPSEETF | 16 | 7171 | 2021-10-01 | 30.58 | 34.68 | 248,690.28 | 19.503294 | 35.6 | 25.993 | 28.48 | 32.53375 | 0 |
| ICICIB22 | 23 | 4604 | 2022-02-01 | 48.3 | 51 | 234,804 | 18.414276 | 51 | 41.055 | 40.8 | 47.19245 | 0 |
| CONSUMBEES | 27 | 2669 | 2022-05-02 | 76.7 | 82.96 | 221,420.24 | 17.364668 | 82.96 | 65.195 | 66.368 | 75.53165 | 0 |
| PSUBNKBEES | 28 | 6750 | 2022-08-01 | 31.48 | 31.48 | 212,490 | 16.664323 | 31.48 | 26.758 | 25.184 | 29.48645 | 0 |
| BANKBEES | 29 | 555 | 2022-08-01 | 382.53 | 382.53 | 212,304.15 | 16.649747 | 382.53 | 325.1505 | 306.024 | 366.88065 | 0 |
| MOM100 | 30 | 4541 | 2022-08-01 | 32.02 | 32.02 | 145,402.82 | 11.403075 | 32.02 | 27.217 | 25.616 | 31.10515 | 0 |

Ending cash **₹7.850619**; holdings **6**; portfolio **₹1,275,119.340620**. Snapshot return **5.837698%**, cumulative return **27.511934%**, monthly drawdown **-5.318781%**.

Recorded sales: GOLDBEES (Rotation). Recorded purchases: PSUBNKBEES, BANKBEES, MOM100.


### 2022-09-01 — 2022-09

Eligible ETFs: **21**. Ranked target list: **SELECTIPO, PSUBNKBEES, CONSUMBEES, CPSEETF, FMCGIETF, ICICIB22**.

Beginning cash ₹7.850619; elapsed interest days 31; credited interest ₹0.033338. Sell proceeds ₹372,393.400000; purchase cost ₹372,375.900000. Post-exit sizing value ₹1,338,085.003960; one-sixth target ₹223,014.167326.


Existing-position exit checks (priority: SL, Trail, Rotation):

| symbol | trade_id | qty | entry_price | price | peak | sl_threshold | trail_threshold | sl_fired | trail_fired | rotation_fired | rank | action | reason |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| CPSEETF | 16 | 7171 | 30.58 | 36.75 | 36.75 | 25.993 | 29.4 | 0 | 0 | 0 | 4 | HOLD | No exit trigger |
| ICICIB22 | 23 | 4604 | 48.3 | 52.96 | 52.96 | 41.055 | 42.368 | 0 | 0 | 0 | 6 | HOLD | No exit trigger |
| CONSUMBEES | 27 | 2669 | 76.7 | 86.77 | 86.77 | 65.195 | 69.416 | 0 | 0 | 0 | 3 | HOLD | No exit trigger |
| PSUBNKBEES | 28 | 6750 | 31.48 | 33.59 | 33.59 | 26.758 | 26.872 | 0 | 0 | 0 | 2 | HOLD | No exit trigger |
| BANKBEES | 29 | 555 | 382.53 | 398.11 | 398.11 | 325.1505 | 318.488 | 0 | 0 | 1 | 10 | SELL | Rotation |
| MOM100 | 30 | 4541 | 32.02 | 33.35 | 33.35 | 27.217 | 26.68 | 0 | 0 | 1 | 8 | SELL | Rotation |


Top-six entry checks (desired quantities for ALREADY_HELD are diagnostic only and were not executed):

| rank | symbol | price | dma200 | dma_pass | score | action | reason | trade_id | target_qty | affordable_qty | qty | cash_before | cash_after |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| 1 | SELECTIPO | 305.85 | 275.83925 | 1 | 19.150571 | BUY | Full target rounded down | 31 | 729 | 1,217 | 729 | 372,401.283958 | 149,436.633958 |
| 2 | PSUBNKBEES | 33.59 | 29.57045 | 1 | 18.923219 | ALREADY_HELD | No resizing; no DMA exit gate | 28 | 6,639 | 4,448 | 6750 | 149,436.633958 | 149,436.633958 |
| 3 | CONSUMBEES | 86.77 | 76.1938 | 1 | 16.06656 | ALREADY_HELD | No resizing; no DMA exit gate | 27 | 2,570 | 1,722 | 2669 | 149,436.633958 | 149,436.633958 |
| 4 | CPSEETF | 36.75 | 33.0217 | 1 | 15.080554 | ALREADY_HELD | No resizing; no DMA exit gate | 16 | 6,068 | 4,066 | 7171 | 149,436.633958 | 149,436.633958 |
| 5 | FMCGIETF | 44.27 | 38.6468 | 1 | 14.704247 | BUY | Cash-limited | 32 | 5,037 | 3,375 | 3375 | 149,436.633958 | 25.383958 |
| 6 | ICICIB22 | 52.96 | 47.6811 | 1 | 14.077266 | ALREADY_HELD | No resizing; no DMA exit gate | 23 | 4,210 | 0 | 4604 | 25.383958 | 25.383958 |


Post-trade holdings (all prices are same-date in this completed run):

| symbol | trade_id | qty | entry_date | entry_price | close | value | weight_pct | peak_monthly | hard_stop | trail_stop | dma200 | below_dma |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| CPSEETF | 16 | 7171 | 2021-10-01 | 30.58 | 36.75 | 263,534.25 | 19.694881 | 36.75 | 25.993 | 29.4 | 33.0217 | 0 |
| ICICIB22 | 23 | 4604 | 2022-02-01 | 48.3 | 52.96 | 243,827.84 | 18.222149 | 52.96 | 41.055 | 42.368 | 47.6811 | 0 |
| CONSUMBEES | 27 | 2669 | 2022-05-02 | 76.7 | 86.77 | 231,589.13 | 17.307505 | 86.77 | 65.195 | 69.416 | 76.1938 | 0 |
| PSUBNKBEES | 28 | 6750 | 2022-08-01 | 31.48 | 33.59 | 226,732.5 | 16.944551 | 33.59 | 26.758 | 26.872 | 29.57045 | 0 |
| SELECTIPO | 31 | 729 | 2022-09-01 | 305.85 | 305.85 | 222,964.65 | 16.662966 | 305.85 | 259.9725 | 244.68 | 275.83925 | 0 |
| FMCGIETF | 32 | 3375 | 2022-09-01 | 44.27 | 44.27 | 149,411.25 | 11.166051 | 44.27 | 37.6295 | 35.416 | 38.6468 | 0 |

Ending cash **₹25.383958**; holdings **6**; portfolio **₹1,338,085.003960**. Snapshot return **4.938021%**, cumulative return **33.808500%**, monthly drawdown **-0.643402%**.

Recorded sales: BANKBEES (Rotation), MOM100 (Rotation). Recorded purchases: SELECTIPO, FMCGIETF.


### 2022-10-03 — 2022-10

Eligible ETFs: **21**. Ranked target list: **SELECTIPO, PSUBNKBEES, FMCGIETF, CONSUMBEES, CPSEETF, ICICIB22**.

Beginning cash ₹25.383958; elapsed interest days 32; credited interest ₹0.111272. Sell proceeds ₹0.000000; purchase cost ₹0.000000. Post-exit sizing value ₹1,321,380.265230; one-sixth target ₹220,230.044205.


Existing-position exit checks (priority: SL, Trail, Rotation):

| symbol | trade_id | qty | entry_price | price | peak | sl_threshold | trail_threshold | sl_fired | trail_fired | rotation_fired | rank | action | reason |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| CPSEETF | 16 | 7171 | 30.58 | 35.05 | 36.75 | 25.993 | 29.4 | 0 | 0 | 0 | 5 | HOLD | No exit trigger |
| ICICIB22 | 23 | 4604 | 48.3 | 50.95 | 52.96 | 41.055 | 42.368 | 0 | 0 | 0 | 6 | HOLD | No exit trigger |
| CONSUMBEES | 27 | 2669 | 76.7 | 84.33 | 86.77 | 65.195 | 69.416 | 0 | 0 | 0 | 4 | HOLD | No exit trigger |
| PSUBNKBEES | 28 | 6750 | 31.48 | 32.32 | 33.59 | 26.758 | 26.872 | 0 | 0 | 0 | 2 | HOLD | No exit trigger |
| SELECTIPO | 31 | 729 | 305.85 | 332.35 | 332.35 | 259.9725 | 265.88 | 0 | 0 | 0 | 1 | HOLD | No exit trigger |
| FMCGIETF | 32 | 3375 | 44.27 | 44.42 | 44.42 | 37.6295 | 35.536 | 0 | 0 | 0 | 3 | HOLD | No exit trigger |


Top-six entry checks (desired quantities for ALREADY_HELD are diagnostic only and were not executed):

| rank | symbol | price | dma200 | dma_pass | score | action | reason | trade_id | target_qty | affordable_qty | qty | cash_before | cash_after |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| 1 | SELECTIPO | 332.35 | 282.103 | 1 | 26.333491 | ALREADY_HELD | No resizing; no DMA exit gate | 31 | 662 | 0 | 729 | 25.49523 | 25.49523 |
| 2 | PSUBNKBEES | 32.32 | 30.0664 | 1 | 13.207272 | ALREADY_HELD | No resizing; no DMA exit gate | 28 | 6,814 | 0 | 6750 | 25.49523 | 25.49523 |
| 3 | FMCGIETF | 44.42 | 39.3827 | 1 | 12.682664 | ALREADY_HELD | No resizing; no DMA exit gate | 32 | 4,957 | 0 | 3375 | 25.49523 | 25.49523 |
| 4 | CONSUMBEES | 84.33 | 77.19855 | 1 | 10.352208 | ALREADY_HELD | No resizing; no DMA exit gate | 27 | 2,611 | 0 | 2669 | 25.49523 | 25.49523 |
| 5 | CPSEETF | 35.05 | 33.74745 | 1 | 7.982929 | ALREADY_HELD | No resizing; no DMA exit gate | 16 | 6,283 | 0 | 7171 | 25.49523 | 25.49523 |
| 6 | ICICIB22 | 50.95 | 48.60225 | 1 | 7.441125 | ALREADY_HELD | No resizing; no DMA exit gate | 23 | 4,322 | 0 | 4604 | 25.49523 | 25.49523 |


Post-trade holdings (all prices are same-date in this completed run):

| symbol | trade_id | qty | entry_date | entry_price | close | value | weight_pct | peak_monthly | hard_stop | trail_stop | dma200 | below_dma |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| CPSEETF | 16 | 7171 | 2021-10-01 | 30.58 | 35.05 | 251,343.55 | 19.021288 | 36.75 | 25.993 | 29.4 | 33.74745 | 0 |
| ICICIB22 | 23 | 4604 | 2022-02-01 | 48.3 | 50.95 | 234,573.8 | 17.75218 | 52.96 | 41.055 | 42.368 | 48.60225 | 0 |
| CONSUMBEES | 27 | 2669 | 2022-05-02 | 76.7 | 84.33 | 225,076.77 | 17.033459 | 86.77 | 65.195 | 69.416 | 77.19855 | 0 |
| PSUBNKBEES | 28 | 6750 | 2022-08-01 | 31.48 | 32.32 | 218,160 | 16.510009 | 33.59 | 26.758 | 26.872 | 30.0664 | 0 |
| SELECTIPO | 31 | 729 | 2022-09-01 | 305.85 | 332.35 | 242,283.15 | 18.335611 | 332.35 | 259.9725 | 265.88 | 282.103 | 0 |
| FMCGIETF | 32 | 3375 | 2022-09-01 | 44.27 | 44.42 | 149,917.5 | 11.345523 | 44.42 | 37.6295 | 35.536 | 39.3827 | 0 |

Ending cash **₹25.495230**; holdings **6**; portfolio **₹1,321,380.265230**. Snapshot return **-1.248406%**, cumulative return **32.138027%**, monthly drawdown **-1.883776%**.

Recorded sales: none. Recorded purchases: none.


### 2022-11-01 — 2022-11

Eligible ETFs: **21**. Ranked target list: **SELECTIPO, PSUBNKBEES, CPSEETF, ICICIB22, BANKBEES, FMCGIETF**.

Beginning cash ₹25.495230; elapsed interest days 29; credited interest ₹0.101282. Sell proceeds ₹232,416.520000; purchase cost ₹232,074.400000. Post-exit sizing value ₹1,442,043.166510; one-sixth target ₹240,340.527752.


Existing-position exit checks (priority: SL, Trail, Rotation):

| symbol | trade_id | qty | entry_price | price | peak | sl_threshold | trail_threshold | sl_fired | trail_fired | rotation_fired | rank | action | reason |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| CPSEETF | 16 | 7171 | 30.58 | 38.78 | 38.78 | 25.993 | 31.024 | 0 | 0 | 0 | 3 | HOLD | No exit trigger |
| ICICIB22 | 23 | 4604 | 48.3 | 56.33 | 56.33 | 41.055 | 45.064 | 0 | 0 | 0 | 4 | HOLD | No exit trigger |
| CONSUMBEES | 27 | 2669 | 76.7 | 87.08 | 87.08 | 65.195 | 69.664 | 0 | 0 | 1 | 7 | SELL | Rotation |
| PSUBNKBEES | 28 | 6750 | 31.48 | 38.19 | 38.19 | 26.758 | 30.552 | 0 | 0 | 0 | 2 | HOLD | No exit trigger |
| SELECTIPO | 31 | 729 | 305.85 | 358.15 | 358.15 | 259.9725 | 286.52 | 0 | 0 | 0 | 1 | HOLD | No exit trigger |
| FMCGIETF | 32 | 3375 | 44.27 | 45.42 | 45.42 | 37.6295 | 36.336 | 0 | 0 | 0 | 6 | HOLD | No exit trigger |


Top-six entry checks (desired quantities for ALREADY_HELD are diagnostic only and were not executed):

| rank | symbol | price | dma200 | dma_pass | score | action | reason | trade_id | target_qty | affordable_qty | qty | cash_before | cash_after |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| 1 | SELECTIPO | 358.15 | 287.87725 | 1 | 27.789111 | ALREADY_HELD | No resizing; no DMA exit gate | 31 | 671 | 649 | 729 | 232,442.116512 | 232,442.116512 |
| 2 | PSUBNKBEES | 38.19 | 30.7367 | 1 | 23.029189 | ALREADY_HELD | No resizing; no DMA exit gate | 28 | 6,293 | 6,086 | 6750 | 232,442.116512 | 232,442.116512 |
| 3 | CPSEETF | 38.78 | 34.4009 | 1 | 14.794681 | ALREADY_HELD | No resizing; no DMA exit gate | 16 | 6,197 | 5,993 | 7171 | 232,442.116512 | 232,442.116512 |
| 4 | ICICIB22 | 56.33 | 49.4685 | 1 | 13.633583 | ALREADY_HELD | No resizing; no DMA exit gate | 23 | 4,266 | 4,126 | 4604 | 232,442.116512 | 232,442.116512 |
| 5 | BANKBEES | 417.4 | 373.39815 | 1 | 10.227209 | BUY | Cash-limited | 33 | 575 | 556 | 556 | 232,442.116512 | 367.716512 |
| 6 | FMCGIETF | 45.42 | 40.07625 | 1 | 9.795831 | ALREADY_HELD | No resizing; no DMA exit gate | 32 | 5,291 | 8 | 3375 | 367.716512 | 367.716512 |


Post-trade holdings (all prices are same-date in this completed run):

| symbol | trade_id | qty | entry_date | entry_price | close | value | weight_pct | peak_monthly | hard_stop | trail_stop | dma200 | below_dma |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| CPSEETF | 16 | 7171 | 2021-10-01 | 30.58 | 38.78 | 278,091.38 | 19.284539 | 38.78 | 25.993 | 31.024 | 34.4009 | 0 |
| ICICIB22 | 23 | 4604 | 2022-02-01 | 48.3 | 56.33 | 259,343.32 | 17.984435 | 56.33 | 41.055 | 45.064 | 49.4685 | 0 |
| PSUBNKBEES | 28 | 6750 | 2022-08-01 | 31.48 | 38.19 | 257,782.5 | 17.876199 | 38.19 | 26.758 | 30.552 | 30.7367 | 0 |
| SELECTIPO | 31 | 729 | 2022-09-01 | 305.85 | 358.15 | 261,091.35 | 18.105654 | 358.15 | 259.9725 | 286.52 | 287.87725 | 0 |
| FMCGIETF | 32 | 3375 | 2022-09-01 | 44.27 | 45.42 | 153,292.5 | 10.63023 | 45.42 | 37.6295 | 36.336 | 40.07625 | 0 |
| BANKBEES | 33 | 556 | 2022-11-01 | 417.4 | 417.4 | 232,074.4 | 16.093443 | 417.4 | 354.79 | 333.92 | 373.39815 | 0 |

Ending cash **₹367.716512**; holdings **6**; portfolio **₹1,442,043.166510**. Snapshot return **9.131580%**, cumulative return **44.204317%**, monthly drawdown **0.000000%**.

Recorded sales: CONSUMBEES (Rotation). Recorded purchases: BANKBEES.


### 2022-12-01 — 2022-12

Eligible ETFs: **21**. Ranked target list: **PSUBNKBEES, BANKBEES, ICICIB22, FMCGIETF, CPSEETF, NIFTYBEES**.

Beginning cash ₹367.716512; elapsed interest days 30; credited interest ₹1.511164. Sell proceeds ₹230,364.000000; purchase cost ₹230,615.880000. Post-exit sizing value ₹1,475,653.397680; one-sixth target ₹245,942.232946.


Existing-position exit checks (priority: SL, Trail, Rotation):

| symbol | trade_id | qty | entry_price | price | peak | sl_threshold | trail_threshold | sl_fired | trail_fired | rotation_fired | rank | action | reason |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| CPSEETF | 16 | 7171 | 30.58 | 38.64 | 38.78 | 25.993 | 31.024 | 0 | 0 | 0 | 5 | HOLD | No exit trigger |
| ICICIB22 | 23 | 4604 | 48.3 | 57.32 | 57.32 | 41.055 | 45.856 | 0 | 0 | 0 | 3 | HOLD | No exit trigger |
| PSUBNKBEES | 28 | 6750 | 31.48 | 45.18 | 45.18 | 26.758 | 36.144 | 0 | 0 | 0 | 1 | HOLD | No exit trigger |
| SELECTIPO | 31 | 729 | 305.85 | 316 | 358.15 | 259.9725 | 286.52 | 0 | 0 | 1 | 9 | SELL | Rotation |
| FMCGIETF | 32 | 3375 | 44.27 | 46.27 | 46.27 | 37.6295 | 37.016 | 0 | 0 | 0 | 4 | HOLD | No exit trigger |
| BANKBEES | 33 | 556 | 417.4 | 436.7 | 436.7 | 354.79 | 349.36 | 0 | 0 | 0 | 2 | HOLD | No exit trigger |


Top-six entry checks (desired quantities for ALREADY_HELD are diagnostic only and were not executed):

| rank | symbol | price | dma200 | dma_pass | score | action | reason | trade_id | target_qty | affordable_qty | qty | cash_before | cash_after |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| 1 | PSUBNKBEES | 45.18 | 31.9197 | 1 | 43.82873 | ALREADY_HELD | No resizing; no DMA exit gate | 28 | 5,443 | 5,106 | 6750 | 230,733.227676 | 230,733.227676 |
| 2 | BANKBEES | 436.7 | 377.918 | 1 | 14.032953 | ALREADY_HELD | No resizing; no DMA exit gate | 33 | 563 | 528 | 556 | 230,733.227676 | 230,733.227676 |
| 3 | ICICIB22 | 57.32 | 50.4054 | 1 | 13.604985 | ALREADY_HELD | No resizing; no DMA exit gate | 23 | 4,290 | 4,025 | 4604 | 230,733.227676 | 230,733.227676 |
| 4 | FMCGIETF | 46.27 | 40.92585 | 1 | 10.467468 | ALREADY_HELD | No resizing; no DMA exit gate | 32 | 5,315 | 4,986 | 3375 | 230,733.227676 | 230,733.227676 |
| 5 | CPSEETF | 38.64 | 35.064 | 1 | 9.394381 | ALREADY_HELD | No resizing; no DMA exit gate | 16 | 6,364 | 5,971 | 7171 | 230,733.227676 | 230,733.227676 |
| 6 | NIFTYBEES | 205.54 | 185.70795 | 1 | 8.960739 | BUY | Cash-limited | 34 | 1,196 | 1,122 | 1122 | 230,733.227676 | 117.347676 |


Post-trade holdings (all prices are same-date in this completed run):

| symbol | trade_id | qty | entry_date | entry_price | close | value | weight_pct | peak_monthly | hard_stop | trail_stop | dma200 | below_dma |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| CPSEETF | 16 | 7171 | 2021-10-01 | 30.58 | 38.64 | 277,087.44 | 18.777271 | 38.78 | 25.993 | 31.024 | 35.064 | 0 |
| ICICIB22 | 23 | 4604 | 2022-02-01 | 48.3 | 57.32 | 263,901.28 | 17.88369 | 57.32 | 41.055 | 45.856 | 50.4054 | 0 |
| PSUBNKBEES | 28 | 6750 | 2022-08-01 | 31.48 | 45.18 | 304,965 | 20.666438 | 45.18 | 26.758 | 36.144 | 31.9197 | 0 |
| FMCGIETF | 32 | 3375 | 2022-09-01 | 44.27 | 46.27 | 156,161.25 | 10.582516 | 46.27 | 37.6295 | 37.016 | 40.92585 | 0 |
| BANKBEES | 33 | 556 | 2022-11-01 | 417.4 | 436.7 | 242,805.2 | 16.454081 | 436.7 | 354.79 | 349.36 | 377.918 | 0 |
| NIFTYBEES | 34 | 1122 | 2022-12-01 | 205.54 | 205.54 | 230,615.88 | 15.628052 | 205.54 | 174.709 | 164.432 | 185.70795 | 0 |

Ending cash **₹117.347676**; holdings **6**; portfolio **₹1,475,653.397680**. Snapshot return **2.330737%**, cumulative return **47.565340%**, monthly drawdown **0.000000%**.

Recorded sales: SELECTIPO (Rotation). Recorded purchases: NIFTYBEES.


### 2023-01-02 — 2023-01

Eligible ETFs: **21**. Ranked target list: **PSUBNKBEES, BANKBEES, ICICIB22, CPSEETF, GOLDBEES, MOM100**.

Beginning cash ₹117.347676; elapsed interest days 32; credited interest ₹0.514401. Sell proceeds ₹376,175.730000; purchase cost ₹376,265.460000. Post-exit sizing value ₹1,486,484.472080; one-sixth target ₹247,747.412013.


Existing-position exit checks (priority: SL, Trail, Rotation):

| symbol | trade_id | qty | entry_price | price | peak | sl_threshold | trail_threshold | sl_fired | trail_fired | rotation_fired | rank | action | reason |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| CPSEETF | 16 | 7171 | 30.58 | 38.48 | 38.78 | 25.993 | 31.024 | 0 | 0 | 0 | 4 | HOLD | No exit trigger |
| ICICIB22 | 23 | 4604 | 48.3 | 57.68 | 57.68 | 41.055 | 46.144 | 0 | 0 | 0 | 3 | HOLD | No exit trigger |
| PSUBNKBEES | 28 | 6750 | 31.48 | 48.24 | 48.24 | 26.758 | 38.592 | 0 | 0 | 0 | 1 | HOLD | No exit trigger |
| FMCGIETF | 32 | 3375 | 44.27 | 45.19 | 46.27 | 37.6295 | 37.016 | 0 | 0 | 1 | 8 | SELL | Rotation |
| BANKBEES | 33 | 556 | 417.4 | 437.18 | 437.18 | 354.79 | 349.744 | 0 | 0 | 0 | 2 | HOLD | No exit trigger |
| NIFTYBEES | 34 | 1122 | 205.54 | 199.34 | 205.54 | 174.709 | 164.432 | 0 | 0 | 1 | 7 | SELL | Rotation |


Top-six entry checks (desired quantities for ALREADY_HELD are diagnostic only and were not executed):

| rank | symbol | price | dma200 | dma_pass | score | action | reason | trade_id | target_qty | affordable_qty | qty | cash_before | cash_after |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| 1 | PSUBNKBEES | 48.24 | 33.87375 | 1 | 53.765515 | ALREADY_HELD | No resizing; no DMA exit gate | 28 | 5,135 | 7,800 | 6750 | 376,293.592077 | 376,293.592077 |
| 2 | BANKBEES | 437.18 | 385.873 | 1 | 17.156229 | ALREADY_HELD | No resizing; no DMA exit gate | 33 | 566 | 860 | 556 | 376,293.592077 | 376,293.592077 |
| 3 | ICICIB22 | 57.68 | 51.55105 | 1 | 16.838721 | ALREADY_HELD | No resizing; no DMA exit gate | 23 | 4,295 | 6,523 | 4604 | 376,293.592077 | 376,293.592077 |
| 4 | CPSEETF | 38.48 | 35.69905 | 1 | 13.543474 | ALREADY_HELD | No resizing; no DMA exit gate | 16 | 6,438 | 9,778 | 7171 | 376,293.592077 | 376,293.592077 |
| 5 | GOLDBEES | 47.17 | 44.27185 | 1 | 8.480234 | BUY | Full target rounded down | 35 | 5,252 | 7,977 | 5252 | 376,293.592077 | 128,556.752077 |
| 6 | MOM100 | 33.77 | 31.70915 | 1 | 8.177599 | BUY | Cash-limited | 36 | 7,336 | 3,806 | 3806 | 128,556.752077 | 28.132077 |


Post-trade holdings (all prices are same-date in this completed run):

| symbol | trade_id | qty | entry_date | entry_price | close | value | weight_pct | peak_monthly | hard_stop | trail_stop | dma200 | below_dma |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| CPSEETF | 16 | 7171 | 2021-10-01 | 30.58 | 38.48 | 275,940.08 | 18.563267 | 38.78 | 25.993 | 31.024 | 35.69905 | 0 |
| ICICIB22 | 23 | 4604 | 2022-02-01 | 48.3 | 57.68 | 265,558.72 | 17.864884 | 57.68 | 41.055 | 46.144 | 51.55105 | 0 |
| PSUBNKBEES | 28 | 6750 | 2022-08-01 | 31.48 | 48.24 | 325,620 | 21.905375 | 48.24 | 26.758 | 38.592 | 33.87375 | 0 |
| BANKBEES | 33 | 556 | 2022-11-01 | 417.4 | 437.18 | 243,072.08 | 16.352144 | 437.18 | 354.79 | 349.744 | 385.873 | 0 |
| GOLDBEES | 35 | 5252 | 2023-01-02 | 47.17 | 47.17 | 247,736.84 | 16.665955 | 47.17 | 40.0945 | 37.736 | 44.27185 | 0 |
| MOM100 | 36 | 3806 | 2023-01-02 | 33.77 | 33.77 | 128,528.62 | 8.646483 | 33.77 | 28.7045 | 27.016 | 31.70915 | 0 |

Ending cash **₹28.132077**; holdings **6**; portfolio **₹1,486,484.472080**. Snapshot return **0.733985%**, cumulative return **48.648447%**, monthly drawdown **0.000000%**.

Recorded sales: FMCGIETF (Rotation), NIFTYBEES (Rotation). Recorded purchases: GOLDBEES, MOM100.


### 2023-02-01 — 2023-02

Eligible ETFs: **22**. Ranked target list: **HNGSNGBEES, PSUBNKBEES, GOLDBEES, DIVOPPBEES, FMCGIETF, ICICIB22**.

Beginning cash ₹28.132077; elapsed interest days 30; credited interest ₹0.115611. Sell proceeds ₹621,272.120000; purchase cost ₹621,272.580000. Post-exit sizing value ₹1,424,857.267690; one-sixth target ₹237,476.211281.


Existing-position exit checks (priority: SL, Trail, Rotation):

| symbol | trade_id | qty | entry_price | price | peak | sl_threshold | trail_threshold | sl_fired | trail_fired | rotation_fired | rank | action | reason |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| CPSEETF | 16 | 7171 | 30.58 | 37.64 | 38.78 | 25.993 | 31.024 | 0 | 0 | 1 | 8 | SELL | Rotation |
| ICICIB22 | 23 | 4604 | 48.3 | 56.52 | 57.68 | 41.055 | 46.144 | 0 | 0 | 0 | 6 | HOLD | No exit trigger |
| PSUBNKBEES | 28 | 6750 | 31.48 | 42.05 | 48.24 | 26.758 | 38.592 | 0 | 0 | 0 | 2 | HOLD | No exit trigger |
| BANKBEES | 33 | 556 | 417.4 | 410.42 | 437.18 | 354.79 | 349.744 | 0 | 0 | 1 | 11 | SELL | Rotation |
| GOLDBEES | 35 | 5252 | 47.17 | 49.41 | 49.41 | 40.0945 | 39.528 | 0 | 0 | 0 | 3 | HOLD | No exit trigger |
| MOM100 | 36 | 3806 | 33.77 | 32.36 | 33.77 | 28.7045 | 27.016 | 0 | 0 | 1 | 16 | SELL | Rotation |


Top-six entry checks (desired quantities for ALREADY_HELD are diagnostic only and were not executed):

| rank | symbol | price | dma200 | dma_pass | score | action | reason | trade_id | target_qty | affordable_qty | qty | cash_before | cash_after |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| 1 | HNGSNGBEES | 317.83 | 281.56985 | 1 | 19.694691 | BUY | Full target rounded down | 37 | 747 | 1,954 | 747 | 621,300.367688 | 383,881.357688 |
| 2 | PSUBNKBEES | 42.05 | 35.54235 | 1 | 18.28035 | ALREADY_HELD | No resizing; no DMA exit gate | 28 | 5,647 | 9,129 | 6750 | 383,881.357688 | 383,881.357688 |
| 3 | GOLDBEES | 49.41 | 44.67815 | 1 | 12.511941 | ALREADY_HELD | No resizing; no DMA exit gate | 35 | 4,806 | 7,769 | 5252 | 383,881.357688 | 383,881.357688 |
| 4 | DIVOPPBEES | 49.48 | 45.5422 | 1 | 6.967406 | BUY | Full target rounded down | 38 | 4,799 | 7,758 | 4799 | 383,881.357688 | 146,426.837688 |
| 5 | FMCGIETF | 45.85 | 42.91575 | 1 | 6.545955 | BUY | Cash-limited | 39 | 5,179 | 3,193 | 3193 | 146,426.837688 | 27.787688 |
| 6 | ICICIB22 | 56.52 | 52.41875 | 1 | 6.456547 | ALREADY_HELD | No resizing; no DMA exit gate | 23 | 4,201 | 0 | 4604 | 27.787688 | 27.787688 |


Post-trade holdings (all prices are same-date in this completed run):

| symbol | trade_id | qty | entry_date | entry_price | close | value | weight_pct | peak_monthly | hard_stop | trail_stop | dma200 | below_dma |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| ICICIB22 | 23 | 4604 | 2022-02-01 | 48.3 | 56.52 | 260,218.08 | 18.262747 | 57.68 | 41.055 | 46.144 | 52.41875 | 0 |
| PSUBNKBEES | 28 | 6750 | 2022-08-01 | 31.48 | 42.05 | 283,837.5 | 19.920416 | 48.24 | 26.758 | 38.592 | 35.54235 | 0 |
| GOLDBEES | 35 | 5252 | 2023-01-02 | 47.17 | 49.41 | 259,501.32 | 18.212443 | 49.41 | 40.0945 | 39.528 | 44.67815 | 0 |
| HNGSNGBEES | 37 | 747 | 2023-02-01 | 317.83 | 317.83 | 237,419.01 | 16.662652 | 317.83 | 270.1555 | 254.264 | 281.56985 | 0 |
| DIVOPPBEES | 38 | 4799 | 2023-02-01 | 49.48 | 49.48 | 237,454.52 | 16.665144 | 49.48 | 42.058 | 39.584 | 45.5422 | 0 |
| FMCGIETF | 39 | 3193 | 2023-02-01 | 45.85 | 45.85 | 146,399.05 | 10.274647 | 45.85 | 38.9725 | 36.68 | 42.91575 | 0 |

Ending cash **₹27.787688**; holdings **6**; portfolio **₹1,424,857.267690**. Snapshot return **-4.145836%**, cumulative return **42.485727%**, monthly drawdown **-4.145836%**.

Recorded sales: CPSEETF (Rotation), BANKBEES (Rotation), MOM100 (Rotation). Recorded purchases: HNGSNGBEES, DIVOPPBEES, FMCGIETF.


### 2023-03-01 — 2023-03

Eligible ETFs: **24**. Ranked target list: **PSUBNKBEES, MAFANG, ICICIB22, CPSEETF, FMCGIETF, GOLDBEES**.

Beginning cash ₹27.787688; elapsed interest days 28; credited interest ₹0.106583. Sell proceeds ₹452,861.860000; purchase cost ₹452,859.110000. Post-exit sizing value ₹1,402,536.894270; one-sixth target ₹233,756.149045.


Existing-position exit checks (priority: SL, Trail, Rotation):

| symbol | trade_id | qty | entry_price | price | peak | sl_threshold | trail_threshold | sl_fired | trail_fired | rotation_fired | rank | action | reason |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| ICICIB22 | 23 | 4604 | 48.3 | 58.44 | 58.44 | 41.055 | 46.752 | 0 | 0 | 0 | 3 | HOLD | No exit trigger |
| PSUBNKBEES | 28 | 6750 | 31.48 | 41.72 | 48.24 | 26.758 | 38.592 | 0 | 0 | 0 | 1 | HOLD | No exit trigger |
| GOLDBEES | 35 | 5252 | 47.17 | 47.77 | 49.41 | 40.0945 | 39.528 | 0 | 0 | 0 | 6 | HOLD | No exit trigger |
| HNGSNGBEES | 37 | 747 | 317.83 | 293.31 | 317.83 | 270.1555 | 254.264 | 0 | 0 | 1 | 7 | SELL | Rotation |
| DIVOPPBEES | 38 | 4799 | 49.48 | 48.71 | 49.48 | 42.058 | 39.584 | 0 | 0 | 1 | 9 | SELL | Rotation |
| FMCGIETF | 39 | 3193 | 45.85 | 46.38 | 46.38 | 38.9725 | 37.104 | 0 | 0 | 0 | 5 | HOLD | No exit trigger |


Top-six entry checks (desired quantities for ALREADY_HELD are diagnostic only and were not executed):

| rank | symbol | price | dma200 | dma_pass | score | action | reason | trade_id | target_qty | affordable_qty | qty | cash_before | cash_after |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| 1 | PSUBNKBEES | 41.72 | 36.823 | 1 | 11.069189 | ALREADY_HELD | No resizing; no DMA exit gate | 28 | 5,602 | 10,855 | 6750 | 452,889.754271 | 452,889.754271 |
| 2 | MAFANG | 45.39 | 40.3777 | 1 | 8.873151 | BUY | Full target rounded down | 40 | 5,149 | 9,977 | 5149 | 452,889.754271 | 219,176.644271 |
| 3 | ICICIB22 | 58.44 | 53.3024 | 1 | 8.784434 | ALREADY_HELD | No resizing; no DMA exit gate | 23 | 3,999 | 3,750 | 4604 | 219,176.644271 | 219,176.644271 |
| 4 | CPSEETF | 39.5 | 36.34495 | 1 | 8.003577 | BUY | Cash-limited | 41 | 5,917 | 5,548 | 5548 | 219,176.644271 | 30.644271 |
| 5 | FMCGIETF | 46.38 | 43.78465 | 1 | 6.176692 | ALREADY_HELD | No resizing; no DMA exit gate | 39 | 5,040 | 0 | 3193 | 30.644271 | 30.644271 |
| 6 | GOLDBEES | 47.77 | 45.0692 | 1 | 5.542146 | ALREADY_HELD | No resizing; no DMA exit gate | 35 | 4,893 | 0 | 5252 | 30.644271 | 30.644271 |


Post-trade holdings (all prices are same-date in this completed run):

| symbol | trade_id | qty | entry_date | entry_price | close | value | weight_pct | peak_monthly | hard_stop | trail_stop | dma200 | below_dma |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| ICICIB22 | 23 | 4604 | 2022-02-01 | 48.3 | 58.44 | 269,057.76 | 19.183649 | 58.44 | 41.055 | 46.752 | 53.3024 | 0 |
| PSUBNKBEES | 28 | 6750 | 2022-08-01 | 31.48 | 41.72 | 281,610 | 20.078616 | 48.24 | 26.758 | 38.592 | 36.823 | 0 |
| GOLDBEES | 35 | 5252 | 2023-01-02 | 47.17 | 47.77 | 250,888.04 | 17.88816 | 49.41 | 40.0945 | 39.528 | 45.0692 | 0 |
| FMCGIETF | 39 | 3193 | 2023-02-01 | 45.85 | 46.38 | 148,091.34 | 10.55882 | 46.38 | 38.9725 | 37.104 | 43.78465 | 0 |
| MAFANG | 40 | 5149 | 2023-03-01 | 45.39 | 45.39 | 233,713.11 | 16.663598 | 45.39 | 38.5815 | 36.312 | 40.3777 | 0 |
| CPSEETF | 41 | 5548 | 2023-03-01 | 39.5 | 39.5 | 219,146 | 15.624972 | 39.5 | 33.575 | 31.6 | 36.34495 | 0 |

Ending cash **₹30.644271**; holdings **6**; portfolio **₹1,402,536.894270**. Snapshot return **-1.566499%**, cumulative return **40.253689%**, monthly drawdown **-5.647390%**.

Recorded sales: HNGSNGBEES (Rotation), DIVOPPBEES (Rotation). Recorded purchases: MAFANG, CPSEETF.


### 2023-04-03 — 2023-04

Eligible ETFs: **24**. Ranked target list: **MAFANG, SILVERBEES, GOLDBEES, MON100, CPSEETF, PSUBNKBEES**.

Beginning cash ₹30.644271; elapsed interest days 33; credited interest ₹0.138529. Sell proceeds ₹420,785.470000; purchase cost ₹420,790.640000. Post-exit sizing value ₹1,449,683.312800; one-sixth target ₹241,613.885467.


Existing-position exit checks (priority: SL, Trail, Rotation):

| symbol | trade_id | qty | entry_price | price | peak | sl_threshold | trail_threshold | sl_fired | trail_fired | rotation_fired | rank | action | reason |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| ICICIB22 | 23 | 4604 | 48.3 | 58.89 | 58.89 | 41.055 | 47.112 | 0 | 0 | 1 | 7 | SELL | Rotation |
| PSUBNKBEES | 28 | 6750 | 31.48 | 41.49 | 48.24 | 26.758 | 38.592 | 0 | 0 | 0 | 6 | HOLD | No exit trigger |
| GOLDBEES | 35 | 5252 | 47.17 | 50.8 | 50.8 | 40.0945 | 40.64 | 0 | 0 | 0 | 3 | HOLD | No exit trigger |
| FMCGIETF | 39 | 3193 | 45.85 | 46.87 | 46.87 | 38.9725 | 37.496 | 0 | 0 | 1 | 8 | SELL | Rotation |
| MAFANG | 40 | 5149 | 45.39 | 50.48 | 50.48 | 38.5815 | 40.384 | 0 | 0 | 0 | 1 | HOLD | No exit trigger |
| CPSEETF | 41 | 5548 | 39.5 | 40.03 | 40.03 | 33.575 | 32.024 | 0 | 0 | 0 | 5 | HOLD | No exit trigger |


Top-six entry checks (desired quantities for ALREADY_HELD are diagnostic only and were not executed):

| rank | symbol | price | dma200 | dma_pass | score | action | reason | trade_id | target_qty | affordable_qty | qty | cash_before | cash_after |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| 1 | MAFANG | 50.48 | 41.069 | 1 | 22.778018 | ALREADY_HELD | No resizing; no DMA exit gate | 40 | 4,786 | 8,336 | 5149 | 420,816.2528 | 420,816.2528 |
| 2 | SILVERBEES | 70.39 | 61.17655 | 1 | 12.440317 | BUY | Full target rounded down | 42 | 3,432 | 5,978 | 3432 | 420,816.2528 | 179,237.7728 |
| 3 | GOLDBEES | 50.8 | 45.6482 | 1 | 12.151616 | ALREADY_HELD | No resizing; no DMA exit gate | 35 | 4,756 | 3,528 | 5252 | 179,237.7728 | 179,237.7728 |
| 4 | MON100 | 104.68 | 95.002 | 1 | 10.750938 | BUY | Cash-limited | 43 | 2,308 | 1,712 | 1712 | 179,237.7728 | 25.6128 |
| 5 | CPSEETF | 40.03 | 36.85745 | 1 | 9.779595 | ALREADY_HELD | No resizing; no DMA exit gate | 41 | 6,035 | 0 | 5548 | 25.6128 | 25.6128 |
| 6 | PSUBNKBEES | 41.49 | 38.26375 | 1 | 9.183343 | ALREADY_HELD | No resizing; no DMA exit gate | 28 | 5,823 | 0 | 6750 | 25.6128 | 25.6128 |


Post-trade holdings (all prices are same-date in this completed run):

| symbol | trade_id | qty | entry_date | entry_price | close | value | weight_pct | peak_monthly | hard_stop | trail_stop | dma200 | below_dma |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| PSUBNKBEES | 28 | 6750 | 2022-08-01 | 31.48 | 41.49 | 280,057.5 | 19.31853 | 48.24 | 26.758 | 38.592 | 38.26375 | 0 |
| GOLDBEES | 35 | 5252 | 2023-01-02 | 47.17 | 50.8 | 266,801.6 | 18.40413 | 50.8 | 40.0945 | 40.64 | 45.6482 | 0 |
| MAFANG | 40 | 5149 | 2023-03-01 | 45.39 | 50.48 | 259,921.52 | 17.929538 | 50.48 | 38.5815 | 40.384 | 41.069 | 0 |
| CPSEETF | 41 | 5548 | 2023-03-01 | 39.5 | 40.03 | 222,086.44 | 15.319652 | 40.03 | 33.575 | 32.024 | 36.85745 | 0 |
| SILVERBEES | 42 | 3432 | 2023-04-03 | 70.39 | 70.39 | 241,578.48 | 16.664224 | 70.39 | 59.8315 | 56.312 | 61.17655 | 0 |
| MON100 | 43 | 1712 | 2023-04-03 | 104.68 | 104.68 | 179,212.16 | 12.362159 | 104.68 | 88.978 | 83.744 | 95.002 | 0 |

Ending cash **₹25.612800**; holdings **6**; portfolio **₹1,449,683.312800**. Snapshot return **3.361510%**, cumulative return **44.968331%**, monthly drawdown **-2.475718%**.

Recorded sales: ICICIB22 (Rotation), FMCGIETF (Rotation). Recorded purchases: SILVERBEES, MON100.


### 2023-05-02 — 2023-05

Eligible ETFs: **24**. Ranked target list: **MAFANG, PSUBNKBEES, SILVERBEES, ICICIB22, FMCGIETF, CPSEETF**.

Beginning cash ₹25.612800; elapsed interest days 29; credited interest ₹0.101749. Sell proceeds ₹449,428.440000; purchase cost ₹449,420.910000. Post-exit sizing value ₹1,501,478.474550; one-sixth target ₹250,246.412425.


Existing-position exit checks (priority: SL, Trail, Rotation):

| symbol | trade_id | qty | entry_price | price | peak | sl_threshold | trail_threshold | sl_fired | trail_fired | rotation_fired | rank | action | reason |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| PSUBNKBEES | 28 | 6750 | 31.48 | 46.33 | 48.24 | 26.758 | 38.592 | 0 | 0 | 0 | 2 | HOLD | No exit trigger |
| GOLDBEES | 35 | 5252 | 47.17 | 51.31 | 51.31 | 40.0945 | 41.048 | 0 | 0 | 1 | 7 | SELL | Rotation |
| MAFANG | 40 | 5149 | 45.39 | 49.46 | 50.48 | 38.5815 | 40.384 | 0 | 0 | 0 | 1 | HOLD | No exit trigger |
| CPSEETF | 41 | 5548 | 39.5 | 42.2 | 42.2 | 33.575 | 33.76 | 0 | 0 | 0 | 6 | HOLD | No exit trigger |
| SILVERBEES | 42 | 3432 | 70.39 | 72.99 | 72.99 | 59.8315 | 58.392 | 0 | 0 | 0 | 3 | HOLD | No exit trigger |
| MON100 | 43 | 1712 | 104.68 | 105.11 | 105.11 | 88.978 | 84.088 | 0 | 0 | 1 | 8 | SELL | Rotation |


Top-six entry checks (desired quantities for ALREADY_HELD are diagnostic only and were not executed):

| rank | symbol | price | dma200 | dma_pass | score | action | reason | trade_id | target_qty | affordable_qty | qty | cash_before | cash_after |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| 1 | MAFANG | 49.46 | 41.8676 | 1 | 20.258915 | ALREADY_HELD | No resizing; no DMA exit gate | 40 | 5,059 | 9,087 | 5149 | 449,454.154549 | 449,454.154549 |
| 2 | PSUBNKBEES | 46.33 | 39.6417 | 1 | 17.286882 | ALREADY_HELD | No resizing; no DMA exit gate | 28 | 5,401 | 9,701 | 6750 | 449,454.154549 | 449,454.154549 |
| 3 | SILVERBEES | 72.99 | 62.37625 | 1 | 14.883261 | ALREADY_HELD | No resizing; no DMA exit gate | 42 | 3,428 | 6,157 | 3432 | 449,454.154549 | 449,454.154549 |
| 4 | ICICIB22 | 62.89 | 55.7479 | 1 | 12.663236 | BUY | Full target rounded down | 44 | 3,979 | 7,146 | 3979 | 449,454.154549 | 199,214.844549 |
| 5 | FMCGIETF | 49.12 | 45.38825 | 1 | 11.908258 | BUY | Cash-limited | 45 | 5,094 | 4,055 | 4055 | 199,214.844549 | 33.244549 |
| 6 | CPSEETF | 42.2 | 37.6074 | 1 | 11.493819 | ALREADY_HELD | No resizing; no DMA exit gate | 41 | 5,930 | 0 | 5548 | 33.244549 | 33.244549 |


Post-trade holdings (all prices are same-date in this completed run):

| symbol | trade_id | qty | entry_date | entry_price | close | value | weight_pct | peak_monthly | hard_stop | trail_stop | dma200 | below_dma |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| PSUBNKBEES | 28 | 6750 | 2022-08-01 | 31.48 | 46.33 | 312,727.5 | 20.827971 | 48.24 | 26.758 | 38.592 | 39.6417 | 0 |
| MAFANG | 40 | 5149 | 2023-03-01 | 45.39 | 49.46 | 254,669.54 | 16.961251 | 50.48 | 38.5815 | 40.384 | 41.8676 | 0 |
| CPSEETF | 41 | 5548 | 2023-03-01 | 39.5 | 42.2 | 234,125.6 | 15.593004 | 42.2 | 33.575 | 33.76 | 37.6074 | 0 |
| SILVERBEES | 42 | 3432 | 2023-04-03 | 70.39 | 72.99 | 250,501.68 | 16.683668 | 72.99 | 59.8315 | 58.392 | 62.37625 | 0 |
| ICICIB22 | 44 | 3979 | 2023-05-02 | 62.89 | 62.89 | 250,239.31 | 16.666194 | 62.89 | 53.4565 | 50.312 | 55.7479 | 0 |
| FMCGIETF | 45 | 4055 | 2023-05-02 | 49.12 | 49.12 | 199,181.6 | 13.265698 | 49.12 | 41.752 | 39.296 | 45.38825 | 0 |

Ending cash **₹33.244549**; holdings **6**; portfolio **₹1,501,478.474550**. Snapshot return **3.572860%**, cumulative return **50.147847%**, monthly drawdown **0.000000%**.

Recorded sales: GOLDBEES (Rotation), MON100 (Rotation). Recorded purchases: ICICIB22, FMCGIETF.


### 2023-06-01 — 2023-06

Eligible ETFs: **25**. Ranked target list: **MAFANG, MON100, FMCGIETF, PSUBNKBEES, AUTOBEES, ICICIB22**.

Beginning cash ₹33.244549; elapsed interest days 30; credited interest ₹0.136621. Sell proceeds ₹472,732.160000; purchase cost ₹472,682.800000. Post-exit sizing value ₹1,543,292.671170; one-sixth target ₹257,215.445195.


Existing-position exit checks (priority: SL, Trail, Rotation):

| symbol | trade_id | qty | entry_price | price | peak | sl_threshold | trail_threshold | sl_fired | trail_fired | rotation_fired | rank | action | reason |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| PSUBNKBEES | 28 | 6750 | 31.48 | 45.03 | 48.24 | 26.758 | 38.592 | 0 | 0 | 0 | 4 | HOLD | No exit trigger |
| MAFANG | 40 | 5149 | 45.39 | 58.57 | 58.57 | 38.5815 | 46.856 | 0 | 0 | 0 | 1 | HOLD | No exit trigger |
| CPSEETF | 41 | 5548 | 39.5 | 41.72 | 42.2 | 33.575 | 33.76 | 0 | 0 | 1 | 13 | SELL | Rotation |
| SILVERBEES | 42 | 3432 | 70.39 | 70.3 | 72.99 | 59.8315 | 58.392 | 0 | 0 | 1 | 9 | SELL | Rotation |
| ICICIB22 | 44 | 3979 | 62.89 | 63.35 | 63.35 | 53.4565 | 50.68 | 0 | 0 | 0 | 6 | HOLD | No exit trigger |
| FMCGIETF | 45 | 4055 | 49.12 | 52.51 | 52.51 | 41.752 | 42.008 | 0 | 0 | 0 | 3 | HOLD | No exit trigger |


Top-six entry checks (desired quantities for ALREADY_HELD are diagnostic only and were not executed):

| rank | symbol | price | dma200 | dma_pass | score | action | reason | trade_id | target_qty | affordable_qty | qty | cash_before | cash_after |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| 1 | MAFANG | 58.57 | 43.1579 | 1 | 40.11228 | ALREADY_HELD | No resizing; no DMA exit gate | 40 | 4,391 | 8,071 | 5149 | 472,765.541171 | 472,765.541171 |
| 2 | MON100 | 114 | 97.33775 | 1 | 16.725224 | BUY | Full target rounded down | 46 | 2,256 | 4,147 | 2256 | 472,765.541171 | 215,581.541171 |
| 3 | FMCGIETF | 52.51 | 46.26975 | 1 | 16.396121 | ALREADY_HELD | No resizing; no DMA exit gate | 45 | 4,898 | 4,105 | 4055 | 215,581.541171 | 215,581.541171 |
| 4 | PSUBNKBEES | 45.03 | 41.1908 | 1 | 14.41779 | ALREADY_HELD | No resizing; no DMA exit gate | 28 | 5,712 | 4,787 | 6750 | 215,581.541171 | 215,581.541171 |
| 5 | AUTOBEES | 144.05 | 131.14435 | 1 | 12.684588 | BUY | Cash-limited | 47 | 1,785 | 1,496 | 1496 | 215,581.541171 | 82.741171 |
| 6 | ICICIB22 | 63.35 | 57.27535 | 1 | 12.079724 | ALREADY_HELD | No resizing; no DMA exit gate | 44 | 4,060 | 1 | 3979 | 82.741171 | 82.741171 |


Post-trade holdings (all prices are same-date in this completed run):

| symbol | trade_id | qty | entry_date | entry_price | close | value | weight_pct | peak_monthly | hard_stop | trail_stop | dma200 | below_dma |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| PSUBNKBEES | 28 | 6750 | 2022-08-01 | 31.48 | 45.03 | 303,952.5 | 19.695065 | 48.24 | 26.758 | 38.592 | 41.1908 | 0 |
| MAFANG | 40 | 5149 | 2023-03-01 | 45.39 | 58.57 | 301,576.93 | 19.541137 | 58.57 | 38.5815 | 46.856 | 43.1579 | 0 |
| ICICIB22 | 44 | 3979 | 2023-05-02 | 62.89 | 63.35 | 252,069.65 | 16.333237 | 63.35 | 53.4565 | 50.68 | 57.27535 | 0 |
| FMCGIETF | 45 | 4055 | 2023-05-02 | 49.12 | 52.51 | 212,928.05 | 13.796997 | 52.51 | 41.752 | 42.008 | 46.26975 | 0 |
| MON100 | 46 | 2256 | 2023-06-01 | 114 | 114 | 257,184 | 16.664629 | 114 | 96.9 | 91.2 | 97.33775 | 0 |
| AUTOBEES | 47 | 1496 | 2023-06-01 | 144.05 | 144.05 | 215,498.8 | 13.963573 | 144.05 | 122.4425 | 115.24 | 131.14435 | 0 |

Ending cash **₹82.741171**; holdings **6**; portfolio **₹1,543,292.671170**. Snapshot return **2.784868%**, cumulative return **54.329267%**, monthly drawdown **0.000000%**.

Recorded sales: CPSEETF (Rotation), SILVERBEES (Rotation). Recorded purchases: MON100, AUTOBEES.


### 2023-07-03 — 2023-07

Eligible ETFs: **25**. Ranked target list: **MAFANG, MON100, AUTOBEES, ICICIB22, PSUBNKBEES, MOM100**.

Beginning cash ₹82.741171; elapsed interest days 32; credited interest ₹0.362701. Sell proceeds ₹220,267.600000; purchase cost ₹220,313.910000. Post-exit sizing value ₹1,631,842.463870; one-sixth target ₹271,973.743979.


Existing-position exit checks (priority: SL, Trail, Rotation):

| symbol | trade_id | qty | entry_price | price | peak | sl_threshold | trail_threshold | sl_fired | trail_fired | rotation_fired | rank | action | reason |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| PSUBNKBEES | 28 | 6750 | 31.48 | 47.3 | 48.24 | 26.758 | 38.592 | 0 | 0 | 0 | 5 | HOLD | No exit trigger |
| MAFANG | 40 | 5149 | 45.39 | 62.87 | 62.87 | 38.5815 | 50.296 | 0 | 0 | 0 | 1 | HOLD | No exit trigger |
| ICICIB22 | 44 | 3979 | 62.89 | 67.15 | 67.15 | 53.4565 | 53.72 | 0 | 0 | 0 | 4 | HOLD | No exit trigger |
| FMCGIETF | 45 | 4055 | 49.12 | 54.32 | 54.32 | 41.752 | 43.456 | 0 | 0 | 1 | 7 | SELL | Rotation |
| MON100 | 46 | 2256 | 114 | 120.9 | 120.9 | 96.9 | 96.72 | 0 | 0 | 0 | 2 | HOLD | No exit trigger |
| AUTOBEES | 47 | 1496 | 144.05 | 152.78 | 152.78 | 122.4425 | 122.224 | 0 | 0 | 0 | 3 | HOLD | No exit trigger |


Top-six entry checks (desired quantities for ALREADY_HELD are diagnostic only and were not executed):

| rank | symbol | price | dma200 | dma_pass | score | action | reason | trade_id | target_qty | affordable_qty | qty | cash_before | cash_after |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| 1 | MAFANG | 62.87 | 45.1168 | 1 | 42.234002 | ALREADY_HELD | No resizing; no DMA exit gate | 40 | 4,325 | 3,504 | 5149 | 220,350.703872 | 220,350.703872 |
| 2 | MON100 | 120.9 | 99.23675 | 1 | 23.702831 | ALREADY_HELD | No resizing; no DMA exit gate | 46 | 2,249 | 1,822 | 2256 | 220,350.703872 | 220,350.703872 |
| 3 | AUTOBEES | 152.78 | 132.90545 | 1 | 22.623517 | ALREADY_HELD | No resizing; no DMA exit gate | 47 | 1,780 | 1,442 | 1496 | 220,350.703872 | 220,350.703872 |
| 4 | ICICIB22 | 67.15 | 58.62185 | 1 | 20.841829 | ALREADY_HELD | No resizing; no DMA exit gate | 44 | 4,050 | 3,281 | 3979 | 220,350.703872 | 220,350.703872 |
| 5 | PSUBNKBEES | 47.3 | 42.50205 | 1 | 20.083947 | ALREADY_HELD | No resizing; no DMA exit gate | 28 | 5,749 | 4,658 | 6750 | 220,350.703872 | 220,350.703872 |
| 6 | MOM100 | 38.11 | 33.5819 | 1 | 19.709395 | BUY | Cash-limited | 48 | 7,136 | 5,781 | 5781 | 220,350.703872 | 36.793872 |


Post-trade holdings (all prices are same-date in this completed run):

| symbol | trade_id | qty | entry_date | entry_price | close | value | weight_pct | peak_monthly | hard_stop | trail_stop | dma200 | below_dma |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| PSUBNKBEES | 28 | 6750 | 2022-08-01 | 31.48 | 47.3 | 319,275 | 19.565308 | 48.24 | 26.758 | 38.592 | 42.50205 | 0 |
| MAFANG | 40 | 5149 | 2023-03-01 | 45.39 | 62.87 | 323,717.63 | 19.837554 | 62.87 | 38.5815 | 50.296 | 45.1168 | 0 |
| ICICIB22 | 44 | 3979 | 2023-05-02 | 62.89 | 67.15 | 267,189.85 | 16.373508 | 67.15 | 53.4565 | 53.72 | 58.62185 | 0 |
| MON100 | 46 | 2256 | 2023-06-01 | 114 | 120.9 | 272,750.4 | 16.71426 | 120.9 | 96.9 | 96.72 | 99.23675 | 0 |
| AUTOBEES | 47 | 1496 | 2023-06-01 | 144.05 | 152.78 | 228,558.88 | 14.006185 | 152.78 | 122.4425 | 122.224 | 132.90545 | 0 |
| MOM100 | 48 | 5781 | 2023-07-03 | 38.11 | 38.11 | 220,313.91 | 13.50093 | 38.11 | 32.3935 | 30.488 | 33.5819 | 0 |

Ending cash **₹36.793872**; holdings **6**; portfolio **₹1,631,842.463870**. Snapshot return **5.737719%**, cumulative return **63.184246%**, monthly drawdown **0.000000%**.

Recorded sales: FMCGIETF (Rotation). Recorded purchases: MOM100.


### 2023-08-01 — 2023-08

Eligible ETFs: **25**. Ranked target list: **MAFANG, MON100, CPSEETF, ICICIB22, PSUBNKBEES, MOM100**.

Beginning cash ₹36.793872; elapsed interest days 29; credited interest ₹0.146167. Sell proceeds ₹238,088.400000; purchase cost ₹238,119.700000. Post-exit sizing value ₹1,722,095.630040; one-sixth target ₹287,015.938340.


Existing-position exit checks (priority: SL, Trail, Rotation):

| symbol | trade_id | qty | entry_price | price | peak | sl_threshold | trail_threshold | sl_fired | trail_fired | rotation_fired | rank | action | reason |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| PSUBNKBEES | 28 | 6750 | 31.48 | 51.06 | 51.06 | 26.758 | 40.848 | 0 | 0 | 0 | 5 | HOLD | No exit trigger |
| MAFANG | 40 | 5149 | 45.39 | 65.83 | 65.83 | 38.5815 | 52.664 | 0 | 0 | 0 | 1 | HOLD | No exit trigger |
| ICICIB22 | 44 | 3979 | 62.89 | 71.31 | 71.31 | 53.4565 | 57.048 | 0 | 0 | 0 | 4 | HOLD | No exit trigger |
| MON100 | 46 | 2256 | 114 | 126.06 | 126.06 | 96.9 | 100.848 | 0 | 0 | 0 | 2 | HOLD | No exit trigger |
| AUTOBEES | 47 | 1496 | 144.05 | 159.15 | 159.15 | 122.4425 | 127.32 | 0 | 0 | 1 | 9 | SELL | Rotation |
| MOM100 | 48 | 5781 | 38.11 | 40.17 | 40.17 | 32.3935 | 32.136 | 0 | 0 | 0 | 6 | HOLD | No exit trigger |


Top-six entry checks (desired quantities for ALREADY_HELD are diagnostic only and were not executed):

| rank | symbol | price | dma200 | dma_pass | score | action | reason | trade_id | target_qty | affordable_qty | qty | cash_before | cash_after |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| 1 | MAFANG | 65.83 | 47.6963 | 1 | 41.204365 | ALREADY_HELD | No resizing; no DMA exit gate | 40 | 4,359 | 3,617 | 5149 | 238,125.340039 | 238,125.340039 |
| 2 | MON100 | 126.06 | 102.3924 | 1 | 24.272457 | ALREADY_HELD | No resizing; no DMA exit gate | 46 | 2,276 | 1,888 | 2256 | 238,125.340039 | 238,125.340039 |
| 3 | CPSEETF | 47.95 | 40.30055 | 1 | 20.448019 | BUY | Cash-limited | 49 | 5,985 | 4,966 | 4966 | 238,125.340039 | 5.640039 |
| 4 | ICICIB22 | 71.31 | 60.27485 | 1 | 19.990378 | ALREADY_HELD | No resizing; no DMA exit gate | 44 | 4,024 | 0 | 3979 | 5.640039 | 5.640039 |
| 5 | PSUBNKBEES | 51.06 | 44.17105 | 1 | 19.808419 | ALREADY_HELD | No resizing; no DMA exit gate | 28 | 5,621 | 0 | 6750 | 5.640039 | 5.640039 |
| 6 | MOM100 | 40.17 | 34.18505 | 1 | 19.611626 | ALREADY_HELD | No resizing; no DMA exit gate | 48 | 7,145 | 0 | 5781 | 5.640039 | 5.640039 |


Post-trade holdings (all prices are same-date in this completed run):

| symbol | trade_id | qty | entry_date | entry_price | close | value | weight_pct | peak_monthly | hard_stop | trail_stop | dma200 | below_dma |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| PSUBNKBEES | 28 | 6750 | 2022-08-01 | 31.48 | 51.06 | 344,655 | 20.013697 | 51.06 | 26.758 | 40.848 | 44.17105 | 0 |
| MAFANG | 40 | 5149 | 2023-03-01 | 45.39 | 65.83 | 338,958.67 | 19.682918 | 65.83 | 38.5815 | 52.664 | 47.6963 | 0 |
| ICICIB22 | 44 | 3979 | 2023-05-02 | 62.89 | 71.31 | 283,742.49 | 16.476582 | 71.31 | 53.4565 | 57.048 | 60.27485 | 0 |
| MON100 | 46 | 2256 | 2023-06-01 | 114 | 126.06 | 284,391.36 | 16.514261 | 126.06 | 96.9 | 100.848 | 102.3924 | 0 |
| MOM100 | 48 | 5781 | 2023-07-03 | 38.11 | 40.17 | 232,222.77 | 13.484894 | 40.17 | 32.3935 | 32.136 | 34.18505 | 0 |
| CPSEETF | 49 | 4966 | 2023-08-01 | 47.95 | 47.95 | 238,119.7 | 13.827322 | 47.95 | 40.7575 | 38.36 | 40.30055 | 0 |

Ending cash **₹5.640039**; holdings **6**; portfolio **₹1,722,095.630040**. Snapshot return **5.530752%**, cumulative return **72.209563%**, monthly drawdown **0.000000%**.

Recorded sales: AUTOBEES (Rotation). Recorded purchases: CPSEETF.


### 2023-09-01 — 2023-09

Eligible ETFs: **25**. Ranked target list: **MAFANG, MOM100, CPSEETF, MID150BEES, PSUBNKBEES, PHARMABEES**.

Beginning cash ₹5.640039; elapsed interest days 31; credited interest ₹0.023951. Sell proceeds ₹565,954.210000; purchase cost ₹565,952.130000. Post-exit sizing value ₹1,725,585.883990; one-sixth target ₹287,597.647332.


Existing-position exit checks (priority: SL, Trail, Rotation):

| symbol | trade_id | qty | entry_price | price | peak | sl_threshold | trail_threshold | sl_fired | trail_fired | rotation_fired | rank | action | reason |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| PSUBNKBEES | 28 | 6750 | 31.48 | 50.48 | 51.06 | 26.758 | 40.848 | 0 | 0 | 0 | 5 | HOLD | No exit trigger |
| MAFANG | 40 | 5149 | 45.39 | 64.24 | 65.83 | 38.5815 | 52.664 | 0 | 0 | 0 | 1 | HOLD | No exit trigger |
| ICICIB22 | 44 | 3979 | 62.89 | 71.59 | 71.59 | 53.4565 | 57.272 | 0 | 0 | 1 | 7 | SELL | Rotation |
| MON100 | 46 | 2256 | 114 | 124.6 | 126.06 | 96.9 | 100.848 | 0 | 0 | 1 | 9 | SELL | Rotation |
| MOM100 | 48 | 5781 | 38.11 | 41.99 | 41.99 | 32.3935 | 33.592 | 0 | 0 | 0 | 2 | HOLD | No exit trigger |
| CPSEETF | 49 | 4966 | 47.95 | 49.41 | 49.41 | 40.7575 | 39.528 | 0 | 0 | 0 | 3 | HOLD | No exit trigger |


Top-six entry checks (desired quantities for ALREADY_HELD are diagnostic only and were not executed):

| rank | symbol | price | dma200 | dma_pass | score | action | reason | trade_id | target_qty | affordable_qty | qty | cash_before | cash_after |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| 1 | MAFANG | 64.24 | 50.5831 | 1 | 22.56942 | ALREADY_HELD | No resizing; no DMA exit gate | 40 | 4,476 | 8,810 | 5149 | 565,959.87399 | 565,959.87399 |
| 2 | MOM100 | 41.99 | 35.0252 | 1 | 21.362772 | ALREADY_HELD | No resizing; no DMA exit gate | 48 | 6,849 | 13,478 | 5781 | 565,959.87399 | 565,959.87399 |
| 3 | CPSEETF | 49.41 | 41.404 | 1 | 20.882278 | ALREADY_HELD | No resizing; no DMA exit gate | 49 | 5,820 | 11,454 | 4966 | 565,959.87399 | 565,959.87399 |
| 4 | MID150BEES | 151.19 | 126.9156 | 1 | 20.593927 | BUY | Full target rounded down | 50 | 1,902 | 3,743 | 1902 | 565,959.87399 | 278,396.49399 |
| 5 | PSUBNKBEES | 50.48 | 45.58 | 1 | 19.998788 | ALREADY_HELD | No resizing; no DMA exit gate | 28 | 5,697 | 5,514 | 6750 | 278,396.49399 | 278,396.49399 |
| 6 | PHARMABEES | 15.25 | 13.16545 | 1 | 17.749296 | BUY | Cash-limited | 51 | 18,858 | 18,255 | 18255 | 278,396.49399 | 7.74399 |


Post-trade holdings (all prices are same-date in this completed run):

| symbol | trade_id | qty | entry_date | entry_price | close | value | weight_pct | peak_monthly | hard_stop | trail_stop | dma200 | below_dma |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| PSUBNKBEES | 28 | 6750 | 2022-08-01 | 31.48 | 50.48 | 340,740 | 19.746337 | 51.06 | 26.758 | 40.848 | 45.58 | 0 |
| MAFANG | 40 | 5149 | 2023-03-01 | 45.39 | 64.24 | 330,771.76 | 19.168664 | 65.83 | 38.5815 | 52.664 | 50.5831 | 0 |
| MOM100 | 48 | 5781 | 2023-07-03 | 38.11 | 41.99 | 242,744.19 | 14.067349 | 41.99 | 32.3935 | 33.592 | 35.0252 | 0 |
| CPSEETF | 49 | 4966 | 2023-08-01 | 47.95 | 49.41 | 245,370.06 | 14.219522 | 49.41 | 40.7575 | 39.528 | 41.404 | 0 |
| MID150BEES | 50 | 1902 | 2023-09-01 | 151.19 | 151.19 | 287,563.38 | 16.664681 | 151.19 | 128.5115 | 120.952 | 126.9156 | 0 |
| PHARMABEES | 51 | 18255 | 2023-09-01 | 15.25 | 15.25 | 278,388.75 | 16.132999 | 15.25 | 12.9625 | 12.2 | 13.16545 | 0 |

Ending cash **₹7.743990**; holdings **6**; portfolio **₹1,725,585.883990**. Snapshot return **0.202675%**, cumulative return **72.558588%**, monthly drawdown **0.000000%**.

Recorded sales: ICICIB22 (Rotation), MON100 (Rotation). Recorded purchases: MID150BEES, PHARMABEES.


### 2023-10-03 — 2023-10

Eligible ETFs: **27**. Ranked target list: **PSUBNKBEES, CPSEETF, MOVALUE, MOM100, ICICIB22, MID150BEES**.

Beginning cash ₹7.743990; elapsed interest days 32; credited interest ₹0.033946. Sell proceeds ₹601,399.410000; purchase cost ₹601,402.840000. Post-exit sizing value ₹1,812,864.897940; one-sixth target ₹302,144.149656.


Existing-position exit checks (priority: SL, Trail, Rotation):

| symbol | trade_id | qty | entry_price | price | peak | sl_threshold | trail_threshold | sl_fired | trail_fired | rotation_fired | rank | action | reason |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| PSUBNKBEES | 28 | 6750 | 31.48 | 59.8 | 59.8 | 26.758 | 47.84 | 0 | 0 | 0 | 1 | HOLD | No exit trigger |
| MAFANG | 40 | 5149 | 45.39 | 61.74 | 65.83 | 38.5815 | 52.664 | 0 | 0 | 1 | 9 | SELL | Rotation |
| MOM100 | 48 | 5781 | 38.11 | 43.33 | 43.33 | 32.3935 | 34.664 | 0 | 0 | 0 | 4 | HOLD | No exit trigger |
| CPSEETF | 49 | 4966 | 47.95 | 52.88 | 52.88 | 40.7575 | 42.304 | 0 | 0 | 0 | 2 | HOLD | No exit trigger |
| MID150BEES | 50 | 1902 | 151.19 | 154.95 | 154.95 | 128.5115 | 123.96 | 0 | 0 | 0 | 6 | HOLD | No exit trigger |
| PHARMABEES | 51 | 18255 | 15.25 | 15.53 | 15.53 | 12.9625 | 12.424 | 0 | 0 | 1 | 7 | SELL | Rotation |


Top-six entry checks (desired quantities for ALREADY_HELD are diagnostic only and were not executed):

| rank | symbol | price | dma200 | dma_pass | score | action | reason | trade_id | target_qty | affordable_qty | qty | cash_before | cash_after |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| 1 | PSUBNKBEES | 59.8 | 46.64585 | 1 | 41.485063 | ALREADY_HELD | No resizing; no DMA exit gate | 28 | 5,052 | 10,056 | 6750 | 601,407.187936 | 601,407.187936 |
| 2 | CPSEETF | 52.88 | 42.7552 | 1 | 28.62827 | ALREADY_HELD | No resizing; no DMA exit gate | 49 | 5,713 | 11,373 | 4966 | 601,407.187936 | 601,407.187936 |
| 3 | MOVALUE | 64.39 | 52.83495 | 1 | 23.986867 | BUY | Full target rounded down | 52 | 4,692 | 9,340 | 4692 | 601,407.187936 | 299,289.307936 |
| 4 | MOM100 | 43.33 | 35.96795 | 1 | 23.101879 | ALREADY_HELD | No resizing; no DMA exit gate | 48 | 6,973 | 6,907 | 5781 | 299,289.307936 | 299,289.307936 |
| 5 | ICICIB22 | 75.73 | 63.6924 | 1 | 23.055818 | BUY | Cash-limited | 53 | 3,989 | 3,952 | 3952 | 299,289.307936 | 4.347936 |
| 6 | MID150BEES | 154.95 | 130.15105 | 1 | 21.612657 | ALREADY_HELD | No resizing; no DMA exit gate | 50 | 1,949 | 0 | 1902 | 4.347936 | 4.347936 |


Post-trade holdings (all prices are same-date in this completed run):

| symbol | trade_id | qty | entry_date | entry_price | close | value | weight_pct | peak_monthly | hard_stop | trail_stop | dma200 | below_dma |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| PSUBNKBEES | 28 | 6750 | 2022-08-01 | 31.48 | 59.8 | 403,650 | 22.265862 | 59.8 | 26.758 | 47.84 | 46.64585 | 0 |
| MOM100 | 48 | 5781 | 2023-07-03 | 38.11 | 43.33 | 250,490.73 | 13.817396 | 43.33 | 32.3935 | 34.664 | 35.96795 | 0 |
| CPSEETF | 49 | 4966 | 2023-08-01 | 47.95 | 52.88 | 262,602.08 | 14.485474 | 52.88 | 40.7575 | 42.304 | 42.7552 | 0 |
| MID150BEES | 50 | 1902 | 2023-09-01 | 151.19 | 154.95 | 294,714.9 | 16.25686 | 154.95 | 128.5115 | 123.96 | 130.15105 | 0 |
| MOVALUE | 52 | 4692 | 2023-10-03 | 64.39 | 64.39 | 302,117.88 | 16.665218 | 64.39 | 54.7315 | 51.512 | 52.83495 | 0 |
| ICICIB22 | 53 | 3952 | 2023-10-03 | 75.73 | 75.73 | 299,284.96 | 16.50895 | 75.73 | 64.3705 | 60.584 | 63.6924 | 0 |

Ending cash **₹4.347936**; holdings **6**; portfolio **₹1,812,864.897940**. Snapshot return **5.057935%**, cumulative return **81.286490%**, monthly drawdown **0.000000%**.

Recorded sales: MAFANG (Rotation), PHARMABEES (Rotation). Recorded purchases: MOVALUE, ICICIB22.


### 2023-11-01 — 2023-11

Eligible ETFs: **28**. Ranked target list: **MOVALUE, CPSEETF, PSUBNKBEES, MAFANG, MOM100, ICICIB22**.

Beginning cash ₹4.347936; elapsed interest days 29; credited interest ₹0.017273. Sell proceeds ₹283,436.040000; purchase cost ₹283,440.020000. Post-exit sizing value ₹1,744,086.255210; one-sixth target ₹290,681.042535.


Existing-position exit checks (priority: SL, Trail, Rotation):

| symbol | trade_id | qty | entry_price | price | peak | sl_threshold | trail_threshold | sl_fired | trail_fired | rotation_fired | rank | action | reason |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| PSUBNKBEES | 28 | 6750 | 31.48 | 54.91 | 59.8 | 26.758 | 47.84 | 0 | 0 | 0 | 3 | HOLD | No exit trigger |
| MOM100 | 48 | 5781 | 38.11 | 41.49 | 43.33 | 32.3935 | 34.664 | 0 | 0 | 0 | 5 | HOLD | No exit trigger |
| CPSEETF | 49 | 4966 | 47.95 | 52.71 | 52.88 | 40.7575 | 42.304 | 0 | 0 | 0 | 2 | HOLD | No exit trigger |
| MID150BEES | 50 | 1902 | 151.19 | 149.02 | 154.95 | 128.5115 | 123.96 | 0 | 0 | 1 | 7 | SELL | Rotation |
| MOVALUE | 52 | 4692 | 64.39 | 63.47 | 64.39 | 54.7315 | 51.512 | 0 | 0 | 0 | 1 | HOLD | No exit trigger |
| ICICIB22 | 53 | 3952 | 75.73 | 73.53 | 75.73 | 64.3705 | 60.584 | 0 | 0 | 0 | 6 | HOLD | No exit trigger |


Top-six entry checks (desired quantities for ALREADY_HELD are diagnostic only and were not executed):

| rank | symbol | price | dma200 | dma_pass | score | action | reason | trade_id | target_qty | affordable_qty | qty | cash_before | cash_after |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| 1 | MOVALUE | 63.47 | 54.2771 | 1 | 18.179292 | ALREADY_HELD | No resizing; no DMA exit gate | 52 | 4,579 | 4,465 | 4692 | 283,440.405209 | 283,440.405209 |
| 2 | CPSEETF | 52.71 | 44.25155 | 1 | 17.742812 | ALREADY_HELD | No resizing; no DMA exit gate | 49 | 5,514 | 5,377 | 4966 | 283,440.405209 | 283,440.405209 |
| 3 | PSUBNKBEES | 54.91 | 47.4622 | 1 | 14.068067 | ALREADY_HELD | No resizing; no DMA exit gate | 28 | 5,293 | 5,161 | 6750 | 283,440.405209 | 283,440.405209 |
| 4 | MAFANG | 60.59 | 55.40275 | 1 | 12.231013 | BUY | Cash-limited | 54 | 4,797 | 4,678 | 4678 | 283,440.405209 | 0.385209 |
| 5 | MOM100 | 41.49 | 36.84505 | 1 | 11.406336 | ALREADY_HELD | No resizing; no DMA exit gate | 48 | 7,006 | 0 | 5781 | 0.385209 | 0.385209 |
| 6 | ICICIB22 | 73.53 | 65.4308 | 1 | 10.80168 | ALREADY_HELD | No resizing; no DMA exit gate | 53 | 3,953 | 0 | 3952 | 0.385209 | 0.385209 |


Post-trade holdings (all prices are same-date in this completed run):

| symbol | trade_id | qty | entry_date | entry_price | close | value | weight_pct | peak_monthly | hard_stop | trail_stop | dma200 | below_dma |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| PSUBNKBEES | 28 | 6750 | 2022-08-01 | 31.48 | 54.91 | 370,642.5 | 21.251386 | 59.8 | 26.758 | 47.84 | 47.4622 | 0 |
| MOM100 | 48 | 5781 | 2023-07-03 | 38.11 | 41.49 | 239,853.69 | 13.752398 | 43.33 | 32.3935 | 34.664 | 36.84505 | 0 |
| CPSEETF | 49 | 4966 | 2023-08-01 | 47.95 | 52.71 | 261,757.86 | 15.008309 | 52.88 | 40.7575 | 42.304 | 44.25155 | 0 |
| MOVALUE | 52 | 4692 | 2023-10-03 | 64.39 | 63.47 | 297,801.24 | 17.074915 | 64.39 | 54.7315 | 51.512 | 54.2771 | 0 |
| ICICIB22 | 53 | 3952 | 2023-10-03 | 75.73 | 73.53 | 290,590.56 | 16.661479 | 75.73 | 64.3705 | 60.584 | 65.4308 | 0 |
| MAFANG | 54 | 4678 | 2023-11-01 | 60.59 | 60.59 | 283,440.02 | 16.251491 | 60.59 | 51.5015 | 48.472 | 55.40275 | 0 |

Ending cash **₹0.385209**; holdings **6**; portfolio **₹1,744,086.255210**. Snapshot return **-3.793920%**, cumulative return **74.408626%**, monthly drawdown **-3.793920%**.

Recorded sales: MID150BEES (Rotation). Recorded purchases: MAFANG.


### 2023-12-01 — 2023-12

Eligible ETFs: **28**. Ranked target list: **CPSEETF, MOVALUE, ICICIB22, MAFANG, MOM100, MID150BEES**.

Beginning cash ₹0.385209; elapsed interest days 30; credited interest ₹0.001583. Sell proceeds ₹385,155.000000; purchase cost ₹321,080.600000. Post-exit sizing value ₹1,927,378.136790; one-sixth target ₹321,229.689465.


Existing-position exit checks (priority: SL, Trail, Rotation):

| symbol | trade_id | qty | entry_price | price | peak | sl_threshold | trail_threshold | sl_fired | trail_fired | rotation_fired | rank | action | reason |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| PSUBNKBEES | 28 | 6750 | 31.48 | 57.06 | 59.8 | 26.758 | 47.84 | 0 | 0 | 1 | 8 | SELL | Rotation |
| MOM100 | 48 | 5781 | 38.11 | 46.21 | 46.21 | 32.3935 | 36.968 | 0 | 0 | 0 | 5 | HOLD | No exit trigger |
| CPSEETF | 49 | 4966 | 47.95 | 59.07 | 59.07 | 40.7575 | 47.256 | 0 | 0 | 0 | 1 | HOLD | No exit trigger |
| MOVALUE | 52 | 4692 | 64.39 | 71.92 | 71.92 | 54.7315 | 57.536 | 0 | 0 | 0 | 2 | HOLD | No exit trigger |
| ICICIB22 | 53 | 3952 | 75.73 | 81.78 | 81.78 | 64.3705 | 65.424 | 0 | 0 | 0 | 3 | HOLD | No exit trigger |
| MAFANG | 54 | 4678 | 60.59 | 68.64 | 68.64 | 51.5015 | 54.912 | 0 | 0 | 0 | 4 | HOLD | No exit trigger |


Top-six entry checks (desired quantities for ALREADY_HELD are diagnostic only and were not executed):

| rank | symbol | price | dma200 | dma_pass | score | action | reason | trade_id | target_qty | affordable_qty | qty | cash_before | cash_after |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| 1 | CPSEETF | 59.07 | 46.16485 | 1 | 30.97496 | ALREADY_HELD | No resizing; no DMA exit gate | 49 | 5,438 | 6,520 | 4966 | 385,155.386792 | 385,155.386792 |
| 2 | MOVALUE | 71.92 | 56.08935 | 1 | 30.793099 | ALREADY_HELD | No resizing; no DMA exit gate | 52 | 4,466 | 5,355 | 4692 | 385,155.386792 | 385,155.386792 |
| 3 | ICICIB22 | 81.78 | 67.5327 | 1 | 23.079111 | ALREADY_HELD | No resizing; no DMA exit gate | 53 | 3,927 | 4,709 | 3952 | 385,155.386792 | 385,155.386792 |
| 4 | MAFANG | 68.64 | 58.03185 | 1 | 22.052886 | ALREADY_HELD | No resizing; no DMA exit gate | 54 | 4,679 | 5,611 | 4678 | 385,155.386792 | 385,155.386792 |
| 5 | MOM100 | 46.21 | 38.017 | 1 | 20.688552 | ALREADY_HELD | No resizing; no DMA exit gate | 48 | 6,951 | 8,334 | 5781 | 385,155.386792 | 385,155.386792 |
| 6 | MID150BEES | 165.08 | 137.22575 | 1 | 19.24256 | BUY | Full target rounded down | 55 | 1,945 | 2,333 | 1945 | 385,155.386792 | 64,074.786792 |


Post-trade holdings (all prices are same-date in this completed run):

| symbol | trade_id | qty | entry_date | entry_price | close | value | weight_pct | peak_monthly | hard_stop | trail_stop | dma200 | below_dma |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| MOM100 | 48 | 5781 | 2023-07-03 | 38.11 | 46.21 | 267,140.01 | 13.86028 | 46.21 | 32.3935 | 36.968 | 38.017 | 0 |
| CPSEETF | 49 | 4966 | 2023-08-01 | 47.95 | 59.07 | 293,341.62 | 15.219723 | 59.07 | 40.7575 | 47.256 | 46.16485 | 0 |
| MOVALUE | 52 | 4692 | 2023-10-03 | 64.39 | 71.92 | 337,448.64 | 17.50817 | 71.92 | 54.7315 | 57.536 | 56.08935 | 0 |
| ICICIB22 | 53 | 3952 | 2023-10-03 | 75.73 | 81.78 | 323,194.56 | 16.768612 | 81.78 | 64.3705 | 65.424 | 67.5327 | 0 |
| MAFANG | 54 | 4678 | 2023-11-01 | 60.59 | 68.64 | 321,097.92 | 16.65983 | 68.64 | 51.5015 | 54.912 | 58.03185 | 0 |
| MID150BEES | 55 | 1945 | 2023-12-01 | 165.08 | 165.08 | 321,080.6 | 16.658931 | 165.08 | 140.318 | 132.064 | 137.22575 | 0 |

Ending cash **₹64,074.786792**; holdings **6**; portfolio **₹1,927,378.136790**. Snapshot return **10.509336%**, cumulative return **92.737814%**, monthly drawdown **0.000000%**.

Recorded sales: PSUBNKBEES (Rotation). Recorded purchases: MID150BEES.


### 2024-01-01 — 2024-01

Eligible ETFs: **28**. Ranked target list: **CPSEETF, MOVALUE, ICICIB22, MAFANG, PSUBNKBEES, MOM100**.

Beginning cash ₹64,074.786792; elapsed interest days 31; credited interest ₹272.098410. Sell proceeds ₹341,405.850000; purchase cost ₹351,021.660000. Post-exit sizing value ₹2,106,330.735200; one-sixth target ₹351,055.122534.


Existing-position exit checks (priority: SL, Trail, Rotation):

| symbol | trade_id | qty | entry_price | price | peak | sl_threshold | trail_threshold | sl_fired | trail_fired | rotation_fired | rank | action | reason |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| MOM100 | 48 | 5781 | 38.11 | 49.5 | 49.5 | 32.3935 | 39.6 | 0 | 0 | 0 | 6 | HOLD | No exit trigger |
| CPSEETF | 49 | 4966 | 47.95 | 67.17 | 67.17 | 40.7575 | 53.736 | 0 | 0 | 0 | 1 | HOLD | No exit trigger |
| MOVALUE | 52 | 4692 | 64.39 | 80.38 | 80.38 | 54.7315 | 64.304 | 0 | 0 | 0 | 2 | HOLD | No exit trigger |
| ICICIB22 | 53 | 3952 | 75.73 | 91.63 | 91.63 | 64.3705 | 73.304 | 0 | 0 | 0 | 3 | HOLD | No exit trigger |
| MAFANG | 54 | 4678 | 60.59 | 73.02 | 73.02 | 51.5015 | 58.416 | 0 | 0 | 0 | 4 | HOLD | No exit trigger |
| MID150BEES | 55 | 1945 | 165.08 | 175.53 | 175.53 | 140.318 | 140.424 | 0 | 0 | 1 | 8 | SELL | Rotation |


Top-six entry checks (desired quantities for ALREADY_HELD are diagnostic only and were not executed):

| rank | symbol | price | dma200 | dma_pass | score | action | reason | trade_id | target_qty | affordable_qty | qty | cash_before | cash_after |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| 1 | CPSEETF | 67.17 | 48.65505 | 1 | 42.142428 | ALREADY_HELD | No resizing; no DMA exit gate | 49 | 5,226 | 6,040 | 4966 | 405,752.735202 | 405,752.735202 |
| 2 | MOVALUE | 80.38 | 58.96455 | 1 | 38.94298 | ALREADY_HELD | No resizing; no DMA exit gate | 52 | 4,367 | 5,047 | 4692 | 405,752.735202 | 405,752.735202 |
| 3 | ICICIB22 | 91.63 | 70.46795 | 1 | 32.640936 | ALREADY_HELD | No resizing; no DMA exit gate | 53 | 3,831 | 4,428 | 3952 | 405,752.735202 | 405,752.735202 |
| 4 | MAFANG | 73.02 | 60.55585 | 1 | 28.733174 | ALREADY_HELD | No resizing; no DMA exit gate | 54 | 4,807 | 5,556 | 4678 | 405,752.735202 | 405,752.735202 |
| 5 | PSUBNKBEES | 64.02 | 50.624 | 1 | 26.714073 | BUY | Full target rounded down | 56 | 5,483 | 6,337 | 5483 | 405,752.735202 | 54,731.075202 |
| 6 | MOM100 | 49.5 | 39.58155 | 1 | 25.206648 | ALREADY_HELD | No resizing; no DMA exit gate | 48 | 7,092 | 1,105 | 5781 | 54,731.075202 | 54,731.075202 |


Post-trade holdings (all prices are same-date in this completed run):

| symbol | trade_id | qty | entry_date | entry_price | close | value | weight_pct | peak_monthly | hard_stop | trail_stop | dma200 | below_dma |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| MOM100 | 48 | 5781 | 2023-07-03 | 38.11 | 49.5 | 286,159.5 | 13.585687 | 49.5 | 32.3935 | 39.6 | 39.58155 | 0 |
| CPSEETF | 49 | 4966 | 2023-08-01 | 47.95 | 67.17 | 333,566.22 | 15.836365 | 67.17 | 40.7575 | 53.736 | 48.65505 | 0 |
| MOVALUE | 52 | 4692 | 2023-10-03 | 64.39 | 80.38 | 377,142.96 | 17.905211 | 80.38 | 54.7315 | 64.304 | 58.96455 | 0 |
| ICICIB22 | 53 | 3952 | 2023-10-03 | 75.73 | 91.63 | 362,121.76 | 17.192066 | 91.63 | 64.3705 | 73.304 | 70.46795 | 0 |
| MAFANG | 54 | 4678 | 2023-11-01 | 60.59 | 73.02 | 341,587.56 | 16.217185 | 73.02 | 51.5015 | 58.416 | 60.55585 | 0 |
| PSUBNKBEES | 56 | 5483 | 2024-01-01 | 64.02 | 64.02 | 351,021.66 | 16.665078 | 64.02 | 54.417 | 51.216 | 50.624 | 0 |

Ending cash **₹54,731.075202**; holdings **6**; portfolio **₹2,106,330.735200**. Snapshot return **9.284769%**, cumulative return **110.633074%**, monthly drawdown **0.000000%**.

Recorded sales: MID150BEES (Rotation). Recorded purchases: PSUBNKBEES.


### 2024-02-01 — 2024-02

Eligible ETFs: **28**. Ranked target list: **CPSEETF, MOVALUE, PSUBNKBEES, ICICIB22, MOM100, DIVOPPBEES**.

Beginning cash ₹54,731.075202; elapsed interest days 31; credited interest ₹232.419634. Sell proceeds ₹349,259.480000; purchase cost ₹375,812.800000. Post-exit sizing value ₹2,254,895.904840; one-sixth target ₹375,815.984139.


Existing-position exit checks (priority: SL, Trail, Rotation):

| symbol | trade_id | qty | entry_price | price | peak | sl_threshold | trail_threshold | sl_fired | trail_fired | rotation_fired | rank | action | reason |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| MOM100 | 48 | 5781 | 38.11 | 51.47 | 51.47 | 32.3935 | 41.176 | 0 | 0 | 0 | 5 | HOLD | No exit trigger |
| CPSEETF | 49 | 4966 | 47.95 | 74.76 | 74.76 | 40.7575 | 59.808 | 0 | 0 | 0 | 1 | HOLD | No exit trigger |
| MOVALUE | 52 | 4692 | 64.39 | 87.01 | 87.01 | 54.7315 | 69.608 | 0 | 0 | 0 | 2 | HOLD | No exit trigger |
| ICICIB22 | 53 | 3952 | 75.73 | 96.11 | 96.11 | 64.3705 | 76.888 | 0 | 0 | 0 | 4 | HOLD | No exit trigger |
| MAFANG | 54 | 4678 | 60.59 | 74.66 | 74.66 | 51.5015 | 59.728 | 0 | 0 | 1 | 7 | SELL | Rotation |
| PSUBNKBEES | 56 | 5483 | 64.02 | 71.82 | 71.82 | 54.417 | 57.456 | 0 | 0 | 0 | 3 | HOLD | No exit trigger |


Top-six entry checks (desired quantities for ALREADY_HELD are diagnostic only and were not executed):

| rank | symbol | price | dma200 | dma_pass | score | action | reason | trade_id | target_qty | affordable_qty | qty | cash_before | cash_after |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| 1 | CPSEETF | 74.76 | 51.9732 | 1 | 49.25235 | ALREADY_HELD | No resizing; no DMA exit gate | 49 | 5,026 | 5,406 | 4966 | 404,222.974836 | 404,222.974836 |
| 2 | MOVALUE | 87.01 | 62.7151 | 1 | 41.183759 | ALREADY_HELD | No resizing; no DMA exit gate | 52 | 4,319 | 4,645 | 4692 | 404,222.974836 | 404,222.974836 |
| 3 | PSUBNKBEES | 71.82 | 53.34065 | 1 | 34.352404 | ALREADY_HELD | No resizing; no DMA exit gate | 56 | 5,232 | 5,628 | 5483 | 404,222.974836 | 404,222.974836 |
| 4 | ICICIB22 | 96.11 | 74.2574 | 1 | 33.14003 | ALREADY_HELD | No resizing; no DMA exit gate | 53 | 3,910 | 4,205 | 3952 | 404,222.974836 | 404,222.974836 |
| 5 | MOM100 | 51.47 | 41.62935 | 1 | 27.296234 | ALREADY_HELD | No resizing; no DMA exit gate | 48 | 7,301 | 7,853 | 5781 | 404,222.974836 | 404,222.974836 |
| 6 | DIVOPPBEES | 71.72 | 57.8346 | 1 | 26.706288 | BUY | Full target rounded down | 57 | 5,240 | 5,636 | 5240 | 404,222.974836 | 28,410.174836 |


Post-trade holdings (all prices are same-date in this completed run):

| symbol | trade_id | qty | entry_date | entry_price | close | value | weight_pct | peak_monthly | hard_stop | trail_stop | dma200 | below_dma |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| MOM100 | 48 | 5781 | 2023-07-03 | 38.11 | 51.47 | 297,548.07 | 13.195646 | 51.47 | 32.3935 | 41.176 | 41.62935 | 0 |
| CPSEETF | 49 | 4966 | 2023-08-01 | 47.95 | 74.76 | 371,258.16 | 16.464537 | 74.76 | 40.7575 | 59.808 | 51.9732 | 0 |
| MOVALUE | 52 | 4692 | 2023-10-03 | 64.39 | 87.01 | 408,250.92 | 18.105089 | 87.01 | 54.7315 | 69.608 | 62.7151 | 0 |
| ICICIB22 | 53 | 3952 | 2023-10-03 | 75.73 | 96.11 | 379,826.72 | 16.844535 | 96.11 | 64.3705 | 76.888 | 74.2574 | 0 |
| PSUBNKBEES | 56 | 5483 | 2024-01-01 | 64.02 | 71.82 | 393,789.06 | 17.463736 | 71.82 | 54.417 | 57.456 | 53.34065 | 0 |
| DIVOPPBEES | 57 | 5240 | 2024-02-01 | 71.72 | 71.72 | 375,812.8 | 16.666525 | 71.72 | 60.962 | 57.376 | 57.8346 | 0 |

Ending cash **₹28,410.174836**; holdings **6**; portfolio **₹2,254,895.904840**. Snapshot return **7.053269%**, cumulative return **125.489590%**, monthly drawdown **0.000000%**.

Recorded sales: MAFANG (Rotation). Recorded purchases: DIVOPPBEES.


### 2024-03-01 — 2024-03

Eligible ETFs: **28**. Ranked target list: **CPSEETF, PSUBNKBEES, MOVALUE, ICICIB22, MAFANG, JUNIORBEES**.

Beginning cash ₹28,410.174836; elapsed interest days 29; credited interest ₹112.862338. Sell proceeds ₹690,256.390000; purchase cost ₹718,323.480000. Post-exit sizing value ₹2,397,527.347170; one-sixth target ₹399,587.891196.


Existing-position exit checks (priority: SL, Trail, Rotation):

| symbol | trade_id | qty | entry_price | price | peak | sl_threshold | trail_threshold | sl_fired | trail_fired | rotation_fired | rank | action | reason |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| MOM100 | 48 | 5781 | 38.11 | 52.19 | 52.19 | 32.3935 | 41.752 | 0 | 0 | 1 | 10 | SELL | Rotation |
| CPSEETF | 49 | 4966 | 47.95 | 81.58 | 81.58 | 40.7575 | 65.264 | 0 | 0 | 0 | 1 | HOLD | No exit trigger |
| MOVALUE | 52 | 4692 | 64.39 | 93.38 | 93.38 | 54.7315 | 74.704 | 0 | 0 | 0 | 3 | HOLD | No exit trigger |
| ICICIB22 | 53 | 3952 | 75.73 | 102.58 | 102.58 | 64.3705 | 82.064 | 0 | 0 | 0 | 4 | HOLD | No exit trigger |
| PSUBNKBEES | 56 | 5483 | 64.02 | 78.44 | 78.44 | 54.417 | 62.752 | 0 | 0 | 0 | 2 | HOLD | No exit trigger |
| DIVOPPBEES | 57 | 5240 | 71.72 | 74.15 | 74.15 | 60.962 | 59.32 | 0 | 0 | 1 | 8 | SELL | Rotation |


Top-six entry checks (desired quantities for ALREADY_HELD are diagnostic only and were not executed):

| rank | symbol | price | dma200 | dma_pass | score | action | reason | trade_id | target_qty | affordable_qty | qty | cash_before | cash_after |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| 1 | CPSEETF | 81.58 | 55.95295 | 1 | 54.140915 | ALREADY_HELD | No resizing; no DMA exit gate | 49 | 4,898 | 8,810 | 4966 | 718,779.427174 | 718,779.427174 |
| 2 | PSUBNKBEES | 78.44 | 56.7262 | 1 | 47.206343 | ALREADY_HELD | No resizing; no DMA exit gate | 56 | 5,094 | 9,163 | 5483 | 718,779.427174 | 718,779.427174 |
| 3 | MOVALUE | 93.38 | 67.18415 | 1 | 44.006565 | ALREADY_HELD | No resizing; no DMA exit gate | 52 | 4,279 | 7,697 | 4692 | 718,779.427174 | 718,779.427174 |
| 4 | ICICIB22 | 102.58 | 78.25715 | 1 | 36.116335 | ALREADY_HELD | No resizing; no DMA exit gate | 53 | 3,895 | 7,007 | 3952 | 718,779.427174 | 718,779.427174 |
| 5 | MAFANG | 83.45 | 66.6557 | 1 | 32.83809 | BUY | Full target rounded down | 58 | 4,788 | 8,613 | 4788 | 718,779.427174 | 319,220.827174 |
| 6 | JUNIORBEES | 632.47 | 505.92185 | 1 | 28.949736 | BUY | Cash-limited | 59 | 631 | 504 | 504 | 319,220.827174 | 455.947174 |


Post-trade holdings (all prices are same-date in this completed run):

| symbol | trade_id | qty | entry_date | entry_price | close | value | weight_pct | peak_monthly | hard_stop | trail_stop | dma200 | below_dma |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| CPSEETF | 49 | 4966 | 2023-08-01 | 47.95 | 81.58 | 405,126.28 | 16.897671 | 81.58 | 40.7575 | 65.264 | 55.95295 | 0 |
| MOVALUE | 52 | 4692 | 2023-10-03 | 64.39 | 93.38 | 438,138.96 | 18.274618 | 93.38 | 54.7315 | 74.704 | 67.18415 | 0 |
| ICICIB22 | 53 | 3952 | 2023-10-03 | 75.73 | 102.58 | 405,396.16 | 16.908927 | 102.58 | 64.3705 | 82.064 | 78.25715 | 0 |
| PSUBNKBEES | 56 | 5483 | 2024-01-01 | 64.02 | 78.44 | 430,086.52 | 17.938753 | 78.44 | 54.417 | 62.752 | 56.7262 | 0 |
| MAFANG | 58 | 4788 | 2024-03-01 | 83.45 | 83.45 | 399,558.6 | 16.665445 | 83.45 | 70.9325 | 66.76 | 66.6557 | 0 |
| JUNIORBEES | 59 | 504 | 2024-03-01 | 632.47 | 632.47 | 318,764.88 | 13.295568 | 632.47 | 537.5995 | 505.976 | 505.92185 | 0 |

Ending cash **₹455.947174**; holdings **6**; portfolio **₹2,397,527.347170**. Snapshot return **6.325411%**, cumulative return **139.752735%**, monthly drawdown **0.000000%**.

Recorded sales: MOM100 (Rotation), DIVOPPBEES (Rotation). Recorded purchases: MAFANG, JUNIORBEES.


### 2024-04-01 — 2024-04

Eligible ETFs: **29**. Ranked target list: **CPSEETF, MAFANG, PSUBNKBEES, MOVALUE, AUTOBEES, JUNIORBEES**.

Beginning cash ₹455.947174; elapsed interest days 31; credited interest ₹1.936214. Sell proceeds ₹404,526.720000; purchase cost ₹404,550.000000. Post-exit sizing value ₹2,427,654.073390; one-sixth target ₹404,609.012231.


Existing-position exit checks (priority: SL, Trail, Rotation):

| symbol | trade_id | qty | entry_price | price | peak | sl_threshold | trail_threshold | sl_fired | trail_fired | rotation_fired | rank | action | reason |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| CPSEETF | 49 | 4966 | 47.95 | 81.37 | 81.58 | 40.7575 | 65.264 | 0 | 0 | 0 | 1 | HOLD | No exit trigger |
| MOVALUE | 52 | 4692 | 64.39 | 92.47 | 93.38 | 54.7315 | 74.704 | 0 | 0 | 0 | 4 | HOLD | No exit trigger |
| ICICIB22 | 53 | 3952 | 75.73 | 102.36 | 102.58 | 64.3705 | 82.064 | 0 | 0 | 1 | 7 | SELL | Rotation |
| PSUBNKBEES | 56 | 5483 | 64.02 | 78.71 | 78.71 | 54.417 | 62.968 | 0 | 0 | 0 | 3 | HOLD | No exit trigger |
| MAFANG | 58 | 4788 | 83.45 | 88.27 | 88.27 | 70.9325 | 70.616 | 0 | 0 | 0 | 2 | HOLD | No exit trigger |
| JUNIORBEES | 59 | 504 | 632.47 | 655.78 | 655.78 | 537.5995 | 524.624 | 0 | 0 | 0 | 6 | HOLD | No exit trigger |


Top-six entry checks (desired quantities for ALREADY_HELD are diagnostic only and were not executed):

| rank | symbol | price | dma200 | dma_pass | score | action | reason | trade_id | target_qty | affordable_qty | qty | cash_before | cash_after |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| 1 | CPSEETF | 81.37 | 59.50345 | 1 | 41.406291 | ALREADY_HELD | No resizing; no DMA exit gate | 49 | 4,972 | 4,977 | 4966 | 404,984.603388 | 404,984.603388 |
| 2 | MAFANG | 88.27 | 69.2082 | 1 | 35.529254 | ALREADY_HELD | No resizing; no DMA exit gate | 58 | 4,583 | 4,588 | 4788 | 404,984.603388 | 404,984.603388 |
| 3 | PSUBNKBEES | 78.71 | 59.82535 | 1 | 35.079368 | ALREADY_HELD | No resizing; no DMA exit gate | 56 | 5,140 | 5,145 | 5483 | 404,984.603388 | 404,984.603388 |
| 4 | MOVALUE | 92.47 | 71.02305 | 1 | 32.494773 | ALREADY_HELD | No resizing; no DMA exit gate | 52 | 4,375 | 4,379 | 4692 | 404,984.603388 | 404,984.603388 |
| 5 | AUTOBEES | 217.5 | 175.5677 | 1 | 27.738546 | BUY | Full target rounded down | 60 | 1,860 | 1,861 | 1860 | 404,984.603388 | 434.603388 |
| 6 | JUNIORBEES | 655.78 | 523.83325 | 1 | 27.634088 | ALREADY_HELD | No resizing; no DMA exit gate | 59 | 616 | 0 | 504 | 434.603388 | 434.603388 |


Post-trade holdings (all prices are same-date in this completed run):

| symbol | trade_id | qty | entry_date | entry_price | close | value | weight_pct | peak_monthly | hard_stop | trail_stop | dma200 | below_dma |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| CPSEETF | 49 | 4966 | 2023-08-01 | 47.95 | 81.37 | 404,083.42 | 16.645016 | 81.58 | 40.7575 | 65.264 | 59.50345 | 0 |
| MOVALUE | 52 | 4692 | 2023-10-03 | 64.39 | 92.47 | 433,869.24 | 17.871955 | 93.38 | 54.7315 | 74.704 | 71.02305 | 0 |
| PSUBNKBEES | 56 | 5483 | 2024-01-01 | 64.02 | 78.71 | 431,566.93 | 17.777118 | 78.71 | 54.417 | 62.968 | 59.82535 | 0 |
| MAFANG | 58 | 4788 | 2024-03-01 | 83.45 | 88.27 | 422,636.76 | 17.409266 | 88.27 | 70.9325 | 70.616 | 69.2082 | 0 |
| JUNIORBEES | 59 | 504 | 2024-03-01 | 632.47 | 655.78 | 330,513.12 | 13.614506 | 655.78 | 537.5995 | 524.624 | 523.83325 | 0 |
| AUTOBEES | 60 | 1860 | 2024-04-01 | 217.5 | 217.5 | 404,550 | 16.664236 | 217.5 | 184.875 | 174 | 175.5677 | 0 |

Ending cash **₹434.603388**; holdings **6**; portfolio **₹2,427,654.073390**. Snapshot return **1.256575%**, cumulative return **142.765407%**, monthly drawdown **0.000000%**.

Recorded sales: ICICIB22 (Rotation). Recorded purchases: AUTOBEES.


### 2024-05-02 — 2024-05

Eligible ETFs: **29**. Ranked target list: **MAFANG, CPSEETF, MOVALUE, PSUBNKBEES, JUNIORBEES, AUTOBEES**.

Beginning cash ₹434.603388; elapsed interest days 31; credited interest ₹1.845576. Sell proceeds ₹0.000000; purchase cost ₹0.000000. Post-exit sizing value ₹2,623,260.228960; one-sixth target ₹437,210.038161.


Existing-position exit checks (priority: SL, Trail, Rotation):

| symbol | trade_id | qty | entry_price | price | peak | sl_threshold | trail_threshold | sl_fired | trail_fired | rotation_fired | rank | action | reason |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| CPSEETF | 49 | 4966 | 47.95 | 88.13 | 88.13 | 40.7575 | 70.504 | 0 | 0 | 0 | 2 | HOLD | No exit trigger |
| MOVALUE | 52 | 4692 | 64.39 | 101.82 | 101.82 | 54.7315 | 81.456 | 0 | 0 | 0 | 3 | HOLD | No exit trigger |
| PSUBNKBEES | 56 | 5483 | 64.02 | 84.16 | 84.16 | 54.417 | 67.328 | 0 | 0 | 0 | 4 | HOLD | No exit trigger |
| MAFANG | 58 | 4788 | 83.45 | 96.85 | 96.85 | 70.9325 | 77.48 | 0 | 0 | 0 | 1 | HOLD | No exit trigger |
| JUNIORBEES | 59 | 504 | 632.47 | 700.57 | 700.57 | 537.5995 | 560.456 | 0 | 0 | 0 | 5 | HOLD | No exit trigger |
| AUTOBEES | 60 | 1860 | 217.5 | 230.74 | 230.74 | 184.875 | 184.592 | 0 | 0 | 0 | 6 | HOLD | No exit trigger |


Top-six entry checks (desired quantities for ALREADY_HELD are diagnostic only and were not executed):

| rank | symbol | price | dma200 | dma_pass | score | action | reason | trade_id | target_qty | affordable_qty | qty | cash_before | cash_after |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| 1 | MAFANG | 96.85 | 72.446 | 1 | 47.017226 | ALREADY_HELD | No resizing; no DMA exit gate | 58 | 4,514 | 4 | 4788 | 436.448965 | 436.448965 |
| 2 | CPSEETF | 88.13 | 63.56345 | 1 | 45.897342 | ALREADY_HELD | No resizing; no DMA exit gate | 49 | 4,960 | 4 | 4966 | 436.448965 | 436.448965 |
| 3 | MOVALUE | 101.82 | 75.30235 | 1 | 44.182409 | ALREADY_HELD | No resizing; no DMA exit gate | 52 | 4,293 | 4 | 4692 | 436.448965 | 436.448965 |
| 4 | PSUBNKBEES | 84.16 | 63.21945 | 1 | 40.655252 | ALREADY_HELD | No resizing; no DMA exit gate | 56 | 5,194 | 5 | 5483 | 436.448965 | 436.448965 |
| 5 | JUNIORBEES | 700.57 | 544.74775 | 1 | 34.894678 | ALREADY_HELD | No resizing; no DMA exit gate | 59 | 624 | 0 | 504 | 436.448965 | 436.448965 |
| 6 | AUTOBEES | 230.74 | 182.74 | 1 | 32.491091 | ALREADY_HELD | No resizing; no DMA exit gate | 60 | 1,894 | 1 | 1860 | 436.448965 | 436.448965 |


Post-trade holdings (all prices are same-date in this completed run):

| symbol | trade_id | qty | entry_date | entry_price | close | value | weight_pct | peak_monthly | hard_stop | trail_stop | dma200 | below_dma |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| CPSEETF | 49 | 4966 | 2023-08-01 | 47.95 | 88.13 | 437,653.58 | 16.683575 | 88.13 | 40.7575 | 70.504 | 63.56345 | 0 |
| MOVALUE | 52 | 4692 | 2023-10-03 | 64.39 | 101.82 | 477,739.44 | 18.211668 | 101.82 | 54.7315 | 81.456 | 75.30235 | 0 |
| PSUBNKBEES | 56 | 5483 | 2024-01-01 | 64.02 | 84.16 | 461,449.28 | 17.590679 | 84.16 | 54.417 | 67.328 | 63.21945 | 0 |
| MAFANG | 58 | 4788 | 2024-03-01 | 83.45 | 96.85 | 463,717.8 | 17.677156 | 96.85 | 70.9325 | 77.48 | 72.446 | 0 |
| JUNIORBEES | 59 | 504 | 2024-03-01 | 632.47 | 700.57 | 353,087.28 | 13.459865 | 700.57 | 537.5995 | 560.456 | 544.74775 | 0 |
| AUTOBEES | 60 | 1860 | 2024-04-01 | 217.5 | 230.74 | 429,176.4 | 16.36042 | 230.74 | 184.875 | 184.592 | 182.74 | 0 |

Ending cash **₹436.448965**; holdings **6**; portfolio **₹2,623,260.228960**. Snapshot return **8.057415%**, cumulative return **162.326023%**, monthly drawdown **0.000000%**.

Recorded sales: none. Recorded purchases: none.


### 2024-06-03 — 2024-06

Eligible ETFs: **29**. Ranked target list: **CPSEETF, PSUBNKBEES, MOVALUE, JUNIORBEES, ICICIB22, AUTOBEES**.

Beginning cash ₹436.448965; elapsed interest days 32; credited interest ₹1.913201. Sell proceeds ₹452,992.680000; purchase cost ₹453,321.050000. Post-exit sizing value ₹2,769,564.832170; one-sixth target ₹461,594.138694.


Existing-position exit checks (priority: SL, Trail, Rotation):

| symbol | trade_id | qty | entry_price | price | peak | sl_threshold | trail_threshold | sl_fired | trail_fired | rotation_fired | rank | action | reason |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| CPSEETF | 49 | 4966 | 47.95 | 98.67 | 98.67 | 40.7575 | 78.936 | 0 | 0 | 0 | 1 | HOLD | No exit trigger |
| MOVALUE | 52 | 4692 | 64.39 | 107.32 | 107.32 | 54.7315 | 85.856 | 0 | 0 | 0 | 3 | HOLD | No exit trigger |
| PSUBNKBEES | 56 | 5483 | 64.02 | 89.71 | 89.71 | 54.417 | 71.768 | 0 | 0 | 0 | 2 | HOLD | No exit trigger |
| MAFANG | 58 | 4788 | 83.45 | 94.61 | 96.85 | 70.9325 | 77.48 | 0 | 0 | 1 | 8 | SELL | Rotation |
| JUNIORBEES | 59 | 504 | 632.47 | 750.2 | 750.2 | 537.5995 | 600.16 | 0 | 0 | 0 | 4 | HOLD | No exit trigger |
| AUTOBEES | 60 | 1860 | 217.5 | 243.34 | 243.34 | 184.875 | 194.672 | 0 | 0 | 0 | 6 | HOLD | No exit trigger |


Top-six entry checks (desired quantities for ALREADY_HELD are diagnostic only and were not executed):

| rank | symbol | price | dma200 | dma_pass | score | action | reason | trade_id | target_qty | affordable_qty | qty | cash_before | cash_after |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| 1 | CPSEETF | 98.67 | 68.37325 | 1 | 52.073779 | ALREADY_HELD | No resizing; no DMA exit gate | 49 | 4,678 | 4,595 | 4966 | 453,431.042165 | 453,431.042165 |
| 2 | PSUBNKBEES | 89.71 | 66.5831 | 1 | 41.154346 | ALREADY_HELD | No resizing; no DMA exit gate | 56 | 5,145 | 5,054 | 5483 | 453,431.042165 | 453,431.042165 |
| 3 | MOVALUE | 107.32 | 80.08065 | 1 | 40.788978 | ALREADY_HELD | No resizing; no DMA exit gate | 52 | 4,301 | 4,225 | 4692 | 453,431.042165 | 453,431.042165 |
| 4 | JUNIORBEES | 750.2 | 570.97225 | 1 | 34.350001 | ALREADY_HELD | No resizing; no DMA exit gate | 59 | 615 | 604 | 504 | 453,431.042165 | 453,431.042165 |
| 5 | ICICIB22 | 115.85 | 89.78815 | 1 | 33.356052 | BUY | Cash-limited | 61 | 3,984 | 3,913 | 3913 | 453,431.042165 | 109.992165 |
| 6 | AUTOBEES | 243.34 | 191.2825 | 1 | 29.568121 | ALREADY_HELD | No resizing; no DMA exit gate | 60 | 1,896 | 0 | 1860 | 109.992165 | 109.992165 |


Post-trade holdings (all prices are same-date in this completed run):

| symbol | trade_id | qty | entry_date | entry_price | close | value | weight_pct | peak_monthly | hard_stop | trail_stop | dma200 | below_dma |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| CPSEETF | 49 | 4966 | 2023-08-01 | 47.95 | 98.67 | 489,995.22 | 17.692138 | 98.67 | 40.7575 | 78.936 | 68.37325 | 0 |
| MOVALUE | 52 | 4692 | 2023-10-03 | 64.39 | 107.32 | 503,545.44 | 18.181392 | 107.32 | 54.7315 | 85.856 | 80.08065 | 0 |
| PSUBNKBEES | 56 | 5483 | 2024-01-01 | 64.02 | 89.71 | 491,879.93 | 17.760188 | 89.71 | 54.417 | 71.768 | 66.5831 | 0 |
| JUNIORBEES | 59 | 504 | 2024-03-01 | 632.47 | 750.2 | 378,100.8 | 13.651993 | 750.2 | 537.5995 | 600.16 | 570.97225 | 0 |
| AUTOBEES | 60 | 1860 | 2024-04-01 | 217.5 | 243.34 | 452,612.4 | 16.342365 | 243.34 | 184.875 | 194.672 | 191.2825 | 0 |
| ICICIB22 | 61 | 3913 | 2024-06-03 | 115.85 | 115.85 | 453,321.05 | 16.367952 | 115.85 | 98.4725 | 92.68 | 89.78815 | 0 |

Ending cash **₹109.992165**; holdings **6**; portfolio **₹2,769,564.832170**. Snapshot return **5.577205%**, cumulative return **176.956483%**, monthly drawdown **0.000000%**.

Recorded sales: MAFANG (Rotation). Recorded purchases: ICICIB22.


### 2024-07-01 — 2024-07

Eligible ETFs: **29**. Ranked target list: **SELECTIPO, CPSEETF, AUTOBEES, MOVALUE, JUNIORBEES, HDFCSML250**.

Beginning cash ₹109.992165; elapsed interest days 28; credited interest ₹0.421888. Sell proceeds ₹883,470.030000; purchase cost ₹883,562.620000. Post-exit sizing value ₹2,708,457.804050; one-sixth target ₹451,409.634009.


Existing-position exit checks (priority: SL, Trail, Rotation):

| symbol | trade_id | qty | entry_price | price | peak | sl_threshold | trail_threshold | sl_fired | trail_fired | rotation_fired | rank | action | reason |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| CPSEETF | 49 | 4966 | 47.95 | 93.94 | 98.67 | 40.7575 | 78.936 | 0 | 0 | 0 | 2 | HOLD | No exit trigger |
| MOVALUE | 52 | 4692 | 64.39 | 104.92 | 107.32 | 54.7315 | 85.856 | 0 | 0 | 0 | 4 | HOLD | No exit trigger |
| PSUBNKBEES | 56 | 5483 | 64.02 | 81.67 | 89.71 | 54.417 | 71.768 | 0 | 0 | 1 | 9 | SELL | Rotation |
| JUNIORBEES | 59 | 504 | 632.47 | 767.87 | 767.87 | 537.5995 | 614.296 | 0 | 0 | 0 | 5 | HOLD | No exit trigger |
| AUTOBEES | 60 | 1860 | 217.5 | 257.57 | 257.57 | 184.875 | 206.056 | 0 | 0 | 0 | 3 | HOLD | No exit trigger |
| ICICIB22 | 61 | 3913 | 115.85 | 111.34 | 115.85 | 98.4725 | 92.68 | 0 | 0 | 1 | 10 | SELL | Rotation |


Top-six entry checks (desired quantities for ALREADY_HELD are diagnostic only and were not executed):

| rank | symbol | price | dma200 | dma_pass | score | action | reason | trade_id | target_qty | affordable_qty | qty | cash_before | cash_after |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| 1 | SELECTIPO | 322.5 | 241.182 | 1 | 47.158495 | BUY | Full target rounded down | 62 | 1,399 | 2,739 | 1399 | 883,580.444053 | 432,402.944053 |
| 2 | CPSEETF | 93.94 | 72.51495 | 1 | 38.501842 | ALREADY_HELD | No resizing; no DMA exit gate | 49 | 4,805 | 4,602 | 4966 | 432,402.944053 | 432,402.944053 |
| 3 | AUTOBEES | 257.57 | 200.46305 | 1 | 32.374942 | ALREADY_HELD | No resizing; no DMA exit gate | 60 | 1,752 | 1,678 | 1860 | 432,402.944053 | 432,402.944053 |
| 4 | MOVALUE | 104.92 | 84.1907 | 1 | 31.49224 | ALREADY_HELD | No resizing; no DMA exit gate | 52 | 4,302 | 4,121 | 4692 | 432,402.944053 | 432,402.944053 |
| 5 | JUNIORBEES | 767.87 | 597.4953 | 1 | 30.751587 | ALREADY_HELD | No resizing; no DMA exit gate | 59 | 587 | 563 | 504 | 432,402.944053 | 432,402.944053 |
| 6 | HDFCSML250 | 174.56 | 143.45455 | 1 | 28.226466 | BUY | Cash-limited | 63 | 2,585 | 2,477 | 2477 | 432,402.944053 | 17.824053 |


Post-trade holdings (all prices are same-date in this completed run):

| symbol | trade_id | qty | entry_date | entry_price | close | value | weight_pct | peak_monthly | hard_stop | trail_stop | dma200 | below_dma |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| CPSEETF | 49 | 4966 | 2023-08-01 | 47.95 | 93.94 | 466,506.04 | 17.224047 | 98.67 | 40.7575 | 78.936 | 72.51495 | 0 |
| MOVALUE | 52 | 4692 | 2023-10-03 | 64.39 | 104.92 | 492,284.64 | 18.175828 | 107.32 | 54.7315 | 85.856 | 84.1907 | 0 |
| JUNIORBEES | 59 | 504 | 2024-03-01 | 632.47 | 767.87 | 387,006.48 | 14.288813 | 767.87 | 537.5995 | 614.296 | 597.4953 | 0 |
| AUTOBEES | 60 | 1860 | 2024-04-01 | 217.5 | 257.57 | 479,080.2 | 17.688302 | 257.57 | 184.875 | 206.056 | 200.46305 | 0 |
| SELECTIPO | 62 | 1399 | 2024-07-01 | 322.5 | 322.5 | 451,177.5 | 16.658096 | 322.5 | 274.125 | 258 | 241.182 | 0 |
| HDFCSML250 | 63 | 2477 | 2024-07-01 | 174.56 | 174.56 | 432,385.12 | 15.964255 | 174.56 | 148.376 | 139.648 | 143.45455 | 0 |

Ending cash **₹17.824053**; holdings **6**; portfolio **₹2,708,457.804050**. Snapshot return **-2.206377%**, cumulative return **170.845780%**, monthly drawdown **-2.206377%**.

Recorded sales: PSUBNKBEES (Rotation), ICICIB22 (Rotation). Recorded purchases: SELECTIPO, HDFCSML250.


### 2024-08-01 — 2024-08

Eligible ETFs: **29**. Ranked target list: **CPSEETF, SELECTIPO, AUTOBEES, MOVALUE, JUNIORBEES, ICICIB22**.

Beginning cash ₹17.824053; elapsed interest days 31; credited interest ₹0.075691. Sell proceeds ₹443,333.460000; purchase cost ₹443,262.600000. Post-exit sizing value ₹2,867,940.109740; one-sixth target ₹477,990.018291.


Existing-position exit checks (priority: SL, Trail, Rotation):

| symbol | trade_id | qty | entry_price | price | peak | sl_threshold | trail_threshold | sl_fired | trail_fired | rotation_fired | rank | action | reason |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| CPSEETF | 49 | 4966 | 47.95 | 106.17 | 106.17 | 40.7575 | 84.936 | 0 | 0 | 0 | 1 | HOLD | No exit trigger |
| MOVALUE | 52 | 4692 | 64.39 | 111.64 | 111.64 | 54.7315 | 89.312 | 0 | 0 | 0 | 4 | HOLD | No exit trigger |
| JUNIORBEES | 59 | 504 | 632.47 | 791.5 | 791.5 | 537.5995 | 633.2 | 0 | 0 | 0 | 5 | HOLD | No exit trigger |
| AUTOBEES | 60 | 1860 | 217.5 | 270.25 | 270.25 | 184.875 | 216.2 | 0 | 0 | 0 | 3 | HOLD | No exit trigger |
| SELECTIPO | 62 | 1399 | 322.5 | 337.35 | 337.35 | 274.125 | 269.88 | 0 | 0 | 0 | 2 | HOLD | No exit trigger |
| HDFCSML250 | 63 | 2477 | 174.56 | 178.98 | 178.98 | 148.376 | 143.184 | 0 | 0 | 1 | 12 | SELL | Rotation |


Top-six entry checks (desired quantities for ALREADY_HELD are diagnostic only and were not executed):

| rank | symbol | price | dma200 | dma_pass | score | action | reason | trade_id | target_qty | affordable_qty | qty | cash_before | cash_after |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| 1 | CPSEETF | 106.17 | 77.8 | 1 | 42.701795 | ALREADY_HELD | No resizing; no DMA exit gate | 49 | 4,502 | 4,175 | 4966 | 443,351.359744 | 443,351.359744 |
| 2 | SELECTIPO | 337.35 | 252.99025 | 1 | 31.558966 | ALREADY_HELD | No resizing; no DMA exit gate | 62 | 1,416 | 1,314 | 1399 | 443,351.359744 | 443,351.359744 |
| 3 | AUTOBEES | 270.25 | 211.06815 | 1 | 30.264644 | ALREADY_HELD | No resizing; no DMA exit gate | 60 | 1,768 | 1,640 | 1860 | 443,351.359744 | 443,351.359744 |
| 4 | MOVALUE | 111.64 | 89.0842 | 1 | 28.086115 | ALREADY_HELD | No resizing; no DMA exit gate | 52 | 4,281 | 3,971 | 4692 | 443,351.359744 | 443,351.359744 |
| 5 | JUNIORBEES | 791.5 | 630.4473 | 1 | 26.421161 | ALREADY_HELD | No resizing; no DMA exit gate | 59 | 603 | 560 | 504 | 443,351.359744 | 443,351.359744 |
| 6 | ICICIB22 | 121.11 | 98.0832 | 1 | 24.537255 | BUY | Cash-limited | 64 | 3,946 | 3,660 | 3660 | 443,351.359744 | 88.759744 |


Post-trade holdings (all prices are same-date in this completed run):

| symbol | trade_id | qty | entry_date | entry_price | close | value | weight_pct | peak_monthly | hard_stop | trail_stop | dma200 | below_dma |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| CPSEETF | 49 | 4966 | 2023-08-01 | 47.95 | 106.17 | 527,240.22 | 18.383934 | 106.17 | 40.7575 | 84.936 | 77.8 | 0 |
| MOVALUE | 52 | 4692 | 2023-10-03 | 64.39 | 111.64 | 523,814.88 | 18.264499 | 111.64 | 54.7315 | 89.312 | 89.0842 | 0 |
| JUNIORBEES | 59 | 504 | 2024-03-01 | 632.47 | 791.5 | 398,916 | 13.909495 | 791.5 | 537.5995 | 633.2 | 630.4473 | 0 |
| AUTOBEES | 60 | 1860 | 2024-04-01 | 217.5 | 270.25 | 502,665 | 17.52704 | 270.25 | 184.875 | 216.2 | 211.06815 | 0 |
| SELECTIPO | 62 | 1399 | 2024-07-01 | 322.5 | 337.35 | 471,952.65 | 16.456154 | 337.35 | 274.125 | 269.88 | 252.99025 | 0 |
| ICICIB22 | 64 | 3660 | 2024-08-01 | 121.11 | 121.11 | 443,262.6 | 15.455783 | 121.11 | 102.9435 | 96.888 | 98.0832 | 0 |

Ending cash **₹88.759744**; holdings **6**; portfolio **₹2,867,940.109740**. Snapshot return **5.888307%**, cumulative return **186.794011%**, monthly drawdown **0.000000%**.

Recorded sales: HDFCSML250 (Rotation). Recorded purchases: ICICIB22.


### 2024-09-02 — 2024-09

Eligible ETFs: **29**. Ranked target list: **CPSEETF, PHARMABEES, ITBEES, JUNIORBEES, MOVALUE, SELECTIPO**.

Beginning cash ₹88.759744; elapsed interest days 32; credited interest ₹0.389084. Sell proceeds ₹930,067.200000; purchase cost ₹930,121.900000. Post-exit sizing value ₹2,813,679.008830; one-sixth target ₹468,946.501471.


Existing-position exit checks (priority: SL, Trail, Rotation):

| symbol | trade_id | qty | entry_price | price | peak | sl_threshold | trail_threshold | sl_fired | trail_fired | rotation_fired | rank | action | reason |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| CPSEETF | 49 | 4966 | 47.95 | 102.71 | 106.17 | 40.7575 | 84.936 | 0 | 0 | 0 | 1 | HOLD | No exit trigger |
| MOVALUE | 52 | 4692 | 64.39 | 111.17 | 111.64 | 54.7315 | 89.312 | 0 | 0 | 0 | 5 | HOLD | No exit trigger |
| JUNIORBEES | 59 | 504 | 632.47 | 802.49 | 802.49 | 537.5995 | 641.992 | 0 | 0 | 0 | 4 | HOLD | No exit trigger |
| AUTOBEES | 60 | 1860 | 217.5 | 266.17 | 270.25 | 184.875 | 216.2 | 0 | 0 | 1 | 7 | SELL | Rotation |
| SELECTIPO | 62 | 1399 | 322.5 | 319.8 | 337.35 | 274.125 | 269.88 | 0 | 0 | 0 | 6 | HOLD | No exit trigger |
| ICICIB22 | 64 | 3660 | 121.11 | 118.85 | 121.11 | 102.9435 | 96.888 | 0 | 0 | 1 | 14 | SELL | Rotation |


Top-six entry checks (desired quantities for ALREADY_HELD are diagnostic only and were not executed):

| rank | symbol | price | dma200 | dma_pass | score | action | reason | trade_id | target_qty | affordable_qty | qty | cash_before | cash_after |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| 1 | CPSEETF | 102.71 | 82.9205 | 1 | 29.602639 | ALREADY_HELD | No resizing; no DMA exit gate | 49 | 4,565 | 9,056 | 4966 | 930,156.348828 | 930,156.348828 |
| 2 | PHARMABEES | 23.5 | 19.2224 | 1 | 24.589336 | BUY | Full target rounded down | 65 | 19,955 | 39,581 | 19955 | 930,156.348828 | 461,213.848828 |
| 3 | ITBEES | 45.98 | 38.30095 | 1 | 24.518326 | BUY | Cash-limited | 66 | 10,198 | 10,030 | 10030 | 461,213.848828 | 34.448828 |
| 4 | JUNIORBEES | 802.49 | 662.8403 | 1 | 23.825531 | ALREADY_HELD | No resizing; no DMA exit gate | 59 | 584 | 0 | 504 | 34.448828 | 34.448828 |
| 5 | MOVALUE | 111.17 | 93.71495 | 1 | 23.431332 | ALREADY_HELD | No resizing; no DMA exit gate | 52 | 4,218 | 0 | 4692 | 34.448828 | 34.448828 |
| 6 | SELECTIPO | 319.8 | 263.4215 | 1 | 23.066987 | ALREADY_HELD | No resizing; no DMA exit gate | 62 | 1,466 | 0 | 1399 | 34.448828 | 34.448828 |


Post-trade holdings (all prices are same-date in this completed run):

| symbol | trade_id | qty | entry_date | entry_price | close | value | weight_pct | peak_monthly | hard_stop | trail_stop | dma200 | below_dma |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| CPSEETF | 49 | 4966 | 2023-08-01 | 47.95 | 102.71 | 510,057.86 | 18.127791 | 106.17 | 40.7575 | 84.936 | 82.9205 | 0 |
| MOVALUE | 52 | 4692 | 2023-10-03 | 64.39 | 111.17 | 521,609.64 | 18.538349 | 111.64 | 54.7315 | 89.312 | 93.71495 | 0 |
| JUNIORBEES | 59 | 504 | 2024-03-01 | 632.47 | 802.49 | 404,454.96 | 14.374595 | 802.49 | 537.5995 | 641.992 | 662.8403 | 0 |
| SELECTIPO | 62 | 1399 | 2024-07-01 | 322.5 | 319.8 | 447,400.2 | 15.900897 | 337.35 | 274.125 | 269.88 | 263.4215 | 0 |
| PHARMABEES | 65 | 19955 | 2024-09-02 | 23.5 | 23.5 | 468,942.5 | 16.666524 | 23.5 | 19.975 | 18.8 | 19.2224 | 0 |
| ITBEES | 66 | 10030 | 2024-09-02 | 45.98 | 45.98 | 461,179.4 | 16.390619 | 45.98 | 39.083 | 36.784 | 38.30095 | 0 |

Ending cash **₹34.448828**; holdings **6**; portfolio **₹2,813,679.008830**. Snapshot return **-1.891989%**, cumulative return **181.367901%**, monthly drawdown **-1.891989%**.

Recorded sales: AUTOBEES (Rotation), ICICIB22 (Rotation). Recorded purchases: PHARMABEES, ITBEES.


### 2024-10-01 — 2024-10

Eligible ETFs: **29**. Ranked target list: **HNGSNGBEES, SELECTIPO, CPSEETF, PHARMABEES, CONSUMBEES, JUNIORBEES**.

Beginning cash ₹34.448828; elapsed interest days 29; credited interest ₹0.136852. Sell proceeds ₹973,944.620000; purchase cost ₹952,143.650000. Post-exit sizing value ₹2,857,116.665680; one-sixth target ₹476,186.110947.


Existing-position exit checks (priority: SL, Trail, Rotation):

| symbol | trade_id | qty | entry_price | price | peak | sl_threshold | trail_threshold | sl_fired | trail_fired | rotation_fired | rank | action | reason |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| CPSEETF | 49 | 4966 | 47.95 | 100.94 | 106.17 | 40.7575 | 84.936 | 0 | 0 | 0 | 3 | HOLD | No exit trigger |
| MOVALUE | 52 | 4692 | 64.39 | 110.76 | 111.64 | 54.7315 | 89.312 | 0 | 0 | 1 | 11 | SELL | Rotation |
| JUNIORBEES | 59 | 504 | 632.47 | 821.83 | 821.83 | 537.5995 | 657.464 | 0 | 0 | 0 | 6 | HOLD | No exit trigger |
| SELECTIPO | 62 | 1399 | 322.5 | 352.35 | 352.35 | 274.125 | 281.88 | 0 | 0 | 0 | 2 | HOLD | No exit trigger |
| PHARMABEES | 65 | 19955 | 23.5 | 23.79 | 23.79 | 19.975 | 19.032 | 0 | 0 | 0 | 4 | HOLD | No exit trigger |
| ITBEES | 66 | 10030 | 45.98 | 45.29 | 45.98 | 39.083 | 36.784 | 0 | 0 | 1 | 16 | SELL | Rotation |


Top-six entry checks (desired quantities for ALREADY_HELD are diagnostic only and were not executed):

| rank | symbol | price | dma200 | dma_pass | score | action | reason | trade_id | target_qty | affordable_qty | qty | cash_before | cash_after |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| 1 | HNGSNGBEES | 380.77 | 273.7071 | 1 | 37.860058 | BUY | Full target rounded down | 67 | 1,250 | 2,557 | 1250 | 973,979.20568 | 498,016.70568 |
| 2 | SELECTIPO | 352.35 | 274.4185 | 1 | 35.313587 | ALREADY_HELD | No resizing; no DMA exit gate | 62 | 1,351 | 1,413 | 1399 | 498,016.70568 | 498,016.70568 |
| 3 | CPSEETF | 100.94 | 87.16885 | 1 | 24.341476 | ALREADY_HELD | No resizing; no DMA exit gate | 49 | 4,717 | 4,933 | 4966 | 498,016.70568 | 498,016.70568 |
| 4 | PHARMABEES | 23.79 | 20.0077 | 1 | 22.948903 | ALREADY_HELD | No resizing; no DMA exit gate | 65 | 20,016 | 20,933 | 19955 | 498,016.70568 | 498,016.70568 |
| 5 | CONSUMBEES | 141.51 | 117.6018 | 1 | 22.836896 | BUY | Full target rounded down | 68 | 3,365 | 3,519 | 3365 | 498,016.70568 | 21,835.55568 |
| 6 | JUNIORBEES | 821.83 | 693.91635 | 1 | 22.181125 | ALREADY_HELD | No resizing; no DMA exit gate | 59 | 579 | 26 | 504 | 21,835.55568 | 21,835.55568 |


Post-trade holdings (all prices are same-date in this completed run):

| symbol | trade_id | qty | entry_date | entry_price | close | value | weight_pct | peak_monthly | hard_stop | trail_stop | dma200 | below_dma |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| CPSEETF | 49 | 4966 | 2023-08-01 | 47.95 | 100.94 | 501,268.04 | 17.544542 | 106.17 | 40.7575 | 84.936 | 87.16885 | 0 |
| JUNIORBEES | 59 | 504 | 2024-03-01 | 632.47 | 821.83 | 414,202.32 | 14.497214 | 821.83 | 537.5995 | 657.464 | 693.91635 | 0 |
| SELECTIPO | 62 | 1399 | 2024-07-01 | 322.5 | 352.35 | 492,937.65 | 17.252976 | 352.35 | 274.125 | 281.88 | 274.4185 | 0 |
| PHARMABEES | 65 | 19955 | 2024-09-02 | 23.5 | 23.79 | 474,729.45 | 16.615683 | 23.79 | 19.975 | 19.032 | 20.0077 | 0 |
| HNGSNGBEES | 67 | 1250 | 2024-10-01 | 380.77 | 380.77 | 475,962.5 | 16.65884 | 380.77 | 323.6545 | 304.616 | 273.7071 | 0 |
| CONSUMBEES | 68 | 3365 | 2024-10-01 | 141.51 | 141.51 | 476,181.15 | 16.666493 | 141.51 | 120.2835 | 113.208 | 117.6018 | 0 |

Ending cash **₹21,835.555680**; holdings **6**; portfolio **₹2,857,116.665680**. Snapshot return **1.543803%**, cumulative return **185.711667%**, monthly drawdown **-0.377394%**.

Recorded sales: MOVALUE (Rotation), ITBEES (Rotation). Recorded purchases: HNGSNGBEES, CONSUMBEES.


### 2024-11-01 — 2024-11

Eligible ETFs: **30**. Ranked target list: **SILVERBEES, PHARMABEES, MON100, ITBEES, HNGSNGBEES, GOLDBEES**.

Beginning cash ₹21,835.555680; elapsed interest days 31; credited interest ₹92.726332. Sell proceeds ₹1,717,032.740000; purchase cost ₹1,738,935.260000. Post-exit sizing value ₹2,621,009.822010; one-sixth target ₹436,834.970335.


Existing-position exit checks (priority: SL, Trail, Rotation):

| symbol | trade_id | qty | entry_price | price | peak | sl_threshold | trail_threshold | sl_fired | trail_fired | rotation_fired | rank | action | reason |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| CPSEETF | 49 | 4966 | 47.95 | 93.5 | 106.17 | 40.7575 | 84.936 | 0 | 0 | 1 | 18 | SELL | Rotation |
| JUNIORBEES | 59 | 504 | 632.47 | 756.06 | 821.83 | 537.5995 | 657.464 | 0 | 0 | 1 | 11 | SELL | Rotation |
| SELECTIPO | 62 | 1399 | 322.5 | 314.05 | 352.35 | 274.125 | 281.88 | 0 | 0 | 1 | 9 | SELL | Rotation |
| PHARMABEES | 65 | 19955 | 23.5 | 23.36 | 23.79 | 19.975 | 19.032 | 0 | 0 | 0 | 2 | HOLD | No exit trigger |
| HNGSNGBEES | 67 | 1250 | 380.77 | 332.72 | 380.77 | 323.6545 | 304.616 | 0 | 0 | 0 | 5 | HOLD | No exit trigger |
| CONSUMBEES | 68 | 3365 | 141.51 | 128.47 | 141.51 | 120.2835 | 113.208 | 0 | 0 | 1 | 13 | SELL | Rotation |


Top-six entry checks (desired quantities for ALREADY_HELD are diagnostic only and were not executed):

| rank | symbol | price | dma200 | dma_pass | score | action | reason | trade_id | target_qty | affordable_qty | qty | cash_before | cash_after |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| 1 | SILVERBEES | 92.93 | 81.1844 | 1 | 16.186432 | BUY | Full target rounded down | 69 | 4,700 | 18,712 | 4700 | 1,738,961.02201 | 1,302,190.02201 |
| 2 | PHARMABEES | 23.36 | 20.718 | 1 | 16.101775 | ALREADY_HELD | No resizing; no DMA exit gate | 65 | 18,700 | 55,744 | 19955 | 1,302,190.02201 | 1,302,190.02201 |
| 3 | MON100 | 165.97 | 153.28035 | 1 | 14.460856 | BUY | Full target rounded down | 70 | 2,632 | 7,845 | 2632 | 1,302,190.02201 | 865,356.982012 |
| 4 | ITBEES | 43.74 | 40.34485 | 1 | 13.458578 | BUY | Full target rounded down | 71 | 9,987 | 19,784 | 9987 | 865,356.982012 | 428,525.602012 |
| 5 | HNGSNGBEES | 332.72 | 284.72055 | 1 | 12.876056 | ALREADY_HELD | No resizing; no DMA exit gate | 67 | 1,312 | 1,287 | 1250 | 428,525.602012 | 428,525.602012 |
| 6 | GOLDBEES | 66.62 | 59.45655 | 1 | 12.604573 | BUY | Cash-limited | 72 | 6,557 | 6,432 | 6432 | 428,525.602012 | 25.762012 |


Post-trade holdings (all prices are same-date in this completed run):

| symbol | trade_id | qty | entry_date | entry_price | close | value | weight_pct | peak_monthly | hard_stop | trail_stop | dma200 | below_dma |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| PHARMABEES | 65 | 19955 | 2024-09-02 | 23.5 | 23.36 | 466,148.8 | 17.785084 | 23.79 | 19.975 | 19.032 | 20.718 | 0 |
| HNGSNGBEES | 67 | 1250 | 2024-10-01 | 380.77 | 332.72 | 415,900 | 15.86793 | 380.77 | 323.6545 | 304.616 | 284.72055 | 0 |
| SILVERBEES | 69 | 4700 | 2024-11-01 | 92.93 | 92.93 | 436,771 | 16.664226 | 92.93 | 78.9905 | 74.344 | 81.1844 | 0 |
| MON100 | 70 | 2632 | 2024-11-01 | 165.97 | 165.97 | 436,833.04 | 16.666593 | 165.97 | 141.0745 | 132.776 | 153.28035 | 0 |
| ITBEES | 71 | 9987 | 2024-11-01 | 43.74 | 43.74 | 436,831.38 | 16.66653 | 43.74 | 37.179 | 34.992 | 40.34485 | 0 |
| GOLDBEES | 72 | 6432 | 2024-11-01 | 66.62 | 66.62 | 428,499.84 | 16.348654 | 66.62 | 56.627 | 53.296 | 59.45655 | 0 |

Ending cash **₹25.762012**; holdings **6**; portfolio **₹2,621,009.822010**. Snapshot return **-8.263815%**, cumulative return **162.100982%**, monthly drawdown **-8.610022%**.

Recorded sales: CPSEETF (Rotation), JUNIORBEES (Rotation), SELECTIPO (Rotation), CONSUMBEES (Rotation). Recorded purchases: SILVERBEES, MON100, ITBEES, GOLDBEES.


### 2024-12-02 — 2024-12

Eligible ETFs: **30**. Ranked target list: **MONQ50, MAFANG, ITBEES, MON100, HNGSNGBEES, SELECTIPO**.

Beginning cash ₹25.762012; elapsed interest days 31; credited interest ₹0.109400. Sell proceeds ₹1,272,060.470000; purchase cost ₹1,272,061.870000. Post-exit sizing value ₹2,621,862.381410; one-sixth target ₹436,977.063569.


Existing-position exit checks (priority: SL, Trail, Rotation):

| symbol | trade_id | qty | entry_price | price | peak | sl_threshold | trail_threshold | sl_fired | trail_fired | rotation_fired | rank | action | reason |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| PHARMABEES | 65 | 19955 | 23.5 | 22.93 | 23.79 | 19.975 | 19.032 | 0 | 0 | 1 | 7 | SELL | Rotation |
| HNGSNGBEES | 67 | 1250 | 380.77 | 330.79 | 380.77 | 323.6545 | 304.616 | 0 | 0 | 0 | 5 | HOLD | No exit trigger |
| SILVERBEES | 69 | 4700 | 92.93 | 86.04 | 92.93 | 78.9905 | 74.344 | 0 | 0 | 1 | 29 | SELL | Rotation |
| MON100 | 70 | 2632 | 165.97 | 178.38 | 178.38 | 141.0745 | 142.704 | 0 | 0 | 0 | 4 | HOLD | No exit trigger |
| ITBEES | 71 | 9987 | 43.74 | 46.74 | 46.74 | 37.179 | 37.392 | 0 | 0 | 0 | 3 | HOLD | No exit trigger |
| GOLDBEES | 72 | 6432 | 66.62 | 63.76 | 66.62 | 56.627 | 53.296 | 0 | 0 | 1 | 13 | SELL | Rotation |


Top-six entry checks (desired quantities for ALREADY_HELD are diagnostic only and were not executed):

| rank | symbol | price | dma200 | dma_pass | score | action | reason | trade_id | target_qty | affordable_qty | qty | cash_before | cash_after |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| 1 | MONQ50 | 78.02 | 63.91705 | 1 | 25.963173 | BUY | Full target rounded down | 73 | 5,600 | 16,304 | 5600 | 1,272,086.34141 | 835,174.341412 |
| 2 | MAFANG | 113.69 | 94.66415 | 1 | 25.841035 | BUY | Full target rounded down | 74 | 3,843 | 7,346 | 3843 | 835,174.341412 | 398,263.671412 |
| 3 | ITBEES | 46.74 | 40.95435 | 1 | 17.306459 | ALREADY_HELD | No resizing; no DMA exit gate | 71 | 9,349 | 8,520 | 9987 | 398,263.671412 | 398,263.671412 |
| 4 | MON100 | 178.38 | 156.3723 | 1 | 16.552314 | ALREADY_HELD | No resizing; no DMA exit gate | 70 | 2,449 | 2,232 | 2632 | 398,263.671412 | 398,263.671412 |
| 5 | HNGSNGBEES | 330.79 | 294.81275 | 1 | 11.974795 | ALREADY_HELD | No resizing; no DMA exit gate | 67 | 1,321 | 1,203 | 1250 | 398,263.671412 | 398,263.671412 |
| 6 | SELECTIPO | 322.2 | 290.624 | 1 | 11.306818 | BUY | Cash-limited | 75 | 1,356 | 1,236 | 1236 | 398,263.671412 | 24.471412 |


Post-trade holdings (all prices are same-date in this completed run):

| symbol | trade_id | qty | entry_date | entry_price | close | value | weight_pct | peak_monthly | hard_stop | trail_stop | dma200 | below_dma |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| HNGSNGBEES | 67 | 1250 | 2024-10-01 | 380.77 | 330.79 | 413,487.5 | 15.770755 | 380.77 | 323.6545 | 304.616 | 294.81275 | 0 |
| MON100 | 70 | 2632 | 2024-11-01 | 165.97 | 178.38 | 469,496.16 | 17.906972 | 178.38 | 141.0745 | 142.704 | 156.3723 | 0 |
| ITBEES | 71 | 9987 | 2024-11-01 | 43.74 | 46.74 | 466,792.38 | 17.803847 | 46.74 | 37.179 | 37.392 | 40.95435 | 0 |
| MONQ50 | 73 | 5600 | 2024-12-02 | 78.02 | 78.02 | 436,912 | 16.664185 | 78.02 | 66.317 | 62.416 | 63.91705 | 0 |
| MAFANG | 74 | 3843 | 2024-12-02 | 113.69 | 113.69 | 436,910.67 | 16.664134 | 113.69 | 96.6365 | 90.952 | 94.66415 | 0 |
| SELECTIPO | 75 | 1236 | 2024-12-02 | 322.2 | 322.2 | 398,239.2 | 15.189173 | 322.2 | 273.87 | 257.76 | 290.624 | 0 |

Ending cash **₹24.471412**; holdings **6**; portfolio **₹2,621,862.381410**. Snapshot return **0.032528%**, cumulative return **162.186238%**, monthly drawdown **-8.580295%**.

Recorded sales: PHARMABEES (Rotation), SILVERBEES (Rotation), GOLDBEES (Rotation). Recorded purchases: MONQ50, MAFANG, SELECTIPO.


### 2025-01-01 — 2025-01

Eligible ETFs: **30**. Ranked target list: **MAFANG, MON100, MONQ50, PHARMABEES, ITBEES, HNGSNGBEES**.

Beginning cash ₹24.471412; elapsed interest days 30; credited interest ₹0.100567. Sell proceeds ₹348,366.600000; purchase cost ₹348,382.650000. Post-exit sizing value ₹2,797,407.771980; one-sixth target ₹466,234.628663.


Existing-position exit checks (priority: SL, Trail, Rotation):

| symbol | trade_id | qty | entry_price | price | peak | sl_threshold | trail_threshold | sl_fired | trail_fired | rotation_fired | rank | action | reason |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| HNGSNGBEES | 67 | 1250 | 380.77 | 342.46 | 380.77 | 323.6545 | 304.616 | 0 | 0 | 0 | 6 | HOLD | No exit trigger |
| MON100 | 70 | 2632 | 165.97 | 212.41 | 212.41 | 141.0745 | 169.928 | 0 | 0 | 0 | 2 | HOLD | No exit trigger |
| ITBEES | 71 | 9987 | 43.74 | 46.54 | 46.74 | 37.179 | 37.392 | 0 | 0 | 0 | 5 | HOLD | No exit trigger |
| MONQ50 | 73 | 5600 | 78.02 | 85.75 | 85.75 | 66.317 | 68.6 | 0 | 0 | 0 | 3 | HOLD | No exit trigger |
| MAFANG | 74 | 3843 | 113.69 | 134.5 | 134.5 | 96.6365 | 107.6 | 0 | 0 | 0 | 1 | HOLD | No exit trigger |
| SELECTIPO | 75 | 1236 | 322.2 | 281.85 | 322.2 | 273.87 | 257.76 | 0 | 0 | 1 | 30 | SELL | Rotation |


Top-six entry checks (desired quantities for ALREADY_HELD are diagnostic only and were not executed):

| rank | symbol | price | dma200 | dma_pass | score | action | reason | trade_id | target_qty | affordable_qty | qty | cash_before | cash_after |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| 1 | MAFANG | 134.5 | 99.85755 | 1 | 44.691538 | ALREADY_HELD | No resizing; no DMA exit gate | 74 | 3,466 | 2,590 | 3843 | 348,391.17198 | 348,391.17198 |
| 2 | MON100 | 212.41 | 162.30455 | 1 | 32.582787 | ALREADY_HELD | No resizing; no DMA exit gate | 70 | 2,194 | 1,640 | 2632 | 348,391.17198 | 348,391.17198 |
| 3 | MONQ50 | 85.75 | 66.39315 | 1 | 31.549903 | ALREADY_HELD | No resizing; no DMA exit gate | 73 | 5,437 | 4,062 | 5600 | 348,391.17198 | 348,391.17198 |
| 4 | PHARMABEES | 23.87 | 21.5402 | 1 | 12.623798 | BUY | Cash-limited | 76 | 19,532 | 14,595 | 14595 | 348,391.17198 | 8.52198 |
| 5 | ITBEES | 46.54 | 41.78025 | 1 | 10.389354 | ALREADY_HELD | No resizing; no DMA exit gate | 71 | 10,017 | 0 | 9987 | 8.52198 | 8.52198 |
| 6 | HNGSNGBEES | 342.46 | 305.22065 | 1 | 7.111268 | ALREADY_HELD | No resizing; no DMA exit gate | 67 | 1,361 | 0 | 1250 | 8.52198 | 8.52198 |


Post-trade holdings (all prices are same-date in this completed run):

| symbol | trade_id | qty | entry_date | entry_price | close | value | weight_pct | peak_monthly | hard_stop | trail_stop | dma200 | below_dma |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| HNGSNGBEES | 67 | 1250 | 2024-10-01 | 380.77 | 342.46 | 428,075 | 15.30256 | 380.77 | 323.6545 | 304.616 | 305.22065 | 0 |
| MON100 | 70 | 2632 | 2024-11-01 | 165.97 | 212.41 | 559,063.12 | 19.985042 | 212.41 | 141.0745 | 169.928 | 162.30455 | 0 |
| ITBEES | 71 | 9987 | 2024-11-01 | 43.74 | 46.54 | 464,794.98 | 16.615203 | 46.74 | 37.179 | 37.392 | 41.78025 | 0 |
| MONQ50 | 73 | 5600 | 2024-12-02 | 78.02 | 85.75 | 480,200 | 17.165892 | 85.75 | 66.317 | 68.6 | 66.39315 | 0 |
| MAFANG | 74 | 3843 | 2024-12-02 | 113.69 | 134.5 | 516,883.5 | 18.477231 | 134.5 | 96.6365 | 107.6 | 99.85755 | 0 |
| PHARMABEES | 76 | 14595 | 2025-01-01 | 23.87 | 23.87 | 348,382.65 | 12.453767 | 23.87 | 20.2895 | 19.096 | 21.5402 | 0 |

Ending cash **₹8.521980**; holdings **6**; portfolio **₹2,797,407.771980**. Snapshot return **6.695446%**, cumulative return **179.740777%**, monthly drawdown **-2.459338%**.

Recorded sales: SELECTIPO (Rotation). Recorded purchases: PHARMABEES.


### 2025-02-01 — 2025-02

Eligible ETFs: **38**. Ranked target list: **MAFANG, MONQ50, MON100, HNGSNGBEES, GOLDBEES, SILVERBEES**.

Beginning cash ₹8.521980; elapsed interest days 31; credited interest ₹0.036189. Sell proceeds ₹771,196.740000; purchase cost ₹771,196.610000. Post-exit sizing value ₹2,777,790.998170; one-sixth target ₹462,965.166362.


Existing-position exit checks (priority: SL, Trail, Rotation):

| symbol | trade_id | qty | entry_price | price | peak | sl_threshold | trail_threshold | sl_fired | trail_fired | rotation_fired | rank | action | reason |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| HNGSNGBEES | 67 | 1250 | 380.77 | 353.71 | 380.77 | 323.6545 | 304.616 | 0 | 0 | 0 | 4 | HOLD | No exit trigger |
| MON100 | 70 | 2632 | 165.97 | 206.58 | 212.41 | 141.0745 | 169.928 | 0 | 0 | 0 | 3 | HOLD | No exit trigger |
| ITBEES | 71 | 9987 | 43.74 | 45.42 | 46.74 | 37.179 | 37.392 | 0 | 0 | 1 | 7 | SELL | Rotation |
| MONQ50 | 73 | 5600 | 78.02 | 89.3 | 89.3 | 66.317 | 71.44 | 0 | 0 | 0 | 2 | HOLD | No exit trigger |
| MAFANG | 74 | 3843 | 113.69 | 135.48 | 135.48 | 96.6365 | 108.384 | 0 | 0 | 0 | 1 | HOLD | No exit trigger |
| PHARMABEES | 76 | 14595 | 23.87 | 21.76 | 23.87 | 20.2895 | 19.096 | 0 | 0 | 1 | 17 | SELL | Rotation |


Top-six entry checks (desired quantities for ALREADY_HELD are diagnostic only and were not executed):

| rank | symbol | price | dma200 | dma_pass | score | action | reason | trade_id | target_qty | affordable_qty | qty | cash_before | cash_after |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| 1 | MAFANG | 135.48 | 105.1173 | 1 | 39.129705 | ALREADY_HELD | No resizing; no DMA exit gate | 74 | 3,417 | 5,692 | 3843 | 771,205.298169 | 771,205.298169 |
| 2 | MONQ50 | 89.3 | 69.3509 | 1 | 37.331776 | ALREADY_HELD | No resizing; no DMA exit gate | 73 | 5,184 | 8,636 | 5600 | 771,205.298169 | 771,205.298169 |
| 3 | MON100 | 206.58 | 168.93055 | 1 | 26.524787 | ALREADY_HELD | No resizing; no DMA exit gate | 70 | 2,241 | 3,733 | 2632 | 771,205.298169 | 771,205.298169 |
| 4 | HNGSNGBEES | 353.71 | 314.9699 | 1 | 17.350992 | ALREADY_HELD | No resizing; no DMA exit gate | 67 | 1,308 | 2,180 | 1250 | 771,205.298169 | 771,205.298169 |
| 5 | GOLDBEES | 68.95 | 62.679 | 1 | 11.425465 | BUY | Full target rounded down | 77 | 6,714 | 11,184 | 6714 | 771,205.298169 | 308,274.998169 |
| 6 | SILVERBEES | 90.11 | 86.06745 | 1 | 6.576167 | BUY | Cash-limited | 78 | 5,137 | 3,421 | 3421 | 308,274.998169 | 8.688169 |


Post-trade holdings (all prices are same-date in this completed run):

| symbol | trade_id | qty | entry_date | entry_price | close | value | weight_pct | peak_monthly | hard_stop | trail_stop | dma200 | below_dma |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| HNGSNGBEES | 67 | 1250 | 2024-10-01 | 380.77 | 353.71 | 442,137.5 | 15.916874 | 380.77 | 323.6545 | 304.616 | 314.9699 | 0 |
| MON100 | 70 | 2632 | 2024-11-01 | 165.97 | 206.58 | 543,718.56 | 19.573775 | 212.41 | 141.0745 | 169.928 | 168.93055 | 0 |
| MONQ50 | 73 | 5600 | 2024-12-02 | 78.02 | 89.3 | 500,080 | 18.002794 | 89.3 | 66.317 | 71.44 | 69.3509 | 0 |
| MAFANG | 74 | 3843 | 2024-12-02 | 113.69 | 135.48 | 520,649.64 | 18.743298 | 135.48 | 96.6365 | 108.384 | 105.1173 | 0 |
| GOLDBEES | 77 | 6714 | 2025-02-01 | 68.95 | 68.95 | 462,930.3 | 16.665411 | 68.95 | 58.6075 | 55.16 | 62.679 | 0 |
| SILVERBEES | 78 | 3421 | 2025-02-01 | 90.11 | 90.11 | 308,266.31 | 11.097534 | 90.11 | 76.5935 | 72.088 | 86.06745 | 0 |

Ending cash **₹8.688169**; holdings **6**; portfolio **₹2,777,790.998170**. Snapshot return **-0.701248%**, cumulative return **177.779100%**, monthly drawdown **-3.143340%**.

Recorded sales: ITBEES (Rotation), PHARMABEES (Rotation). Recorded purchases: GOLDBEES, SILVERBEES.


### 2025-03-03 — 2025-03

Eligible ETFs: **38**. Ranked target list: **HNGSNGBEES, MAFANG, MONQ50, GOLDBEES, SILVERBEES, MON100**.

Beginning cash ₹8.688169; elapsed interest days 30; credited interest ₹0.035705. Sell proceeds ₹0.000000; purchase cost ₹0.000000. Post-exit sizing value ₹2,812,186.763870; one-sixth target ₹468,697.793979.


Existing-position exit checks (priority: SL, Trail, Rotation):

| symbol | trade_id | qty | entry_price | price | peak | sl_threshold | trail_threshold | sl_fired | trail_fired | rotation_fired | rank | action | reason |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| HNGSNGBEES | 67 | 1250 | 380.77 | 431.38 | 431.38 | 323.6545 | 345.104 | 0 | 0 | 0 | 1 | HOLD | No exit trigger |
| MON100 | 70 | 2632 | 165.97 | 187.63 | 212.41 | 141.0745 | 169.928 | 0 | 0 | 0 | 6 | HOLD | No exit trigger |
| MONQ50 | 73 | 5600 | 78.02 | 86.67 | 89.3 | 66.317 | 71.44 | 0 | 0 | 0 | 3 | HOLD | No exit trigger |
| MAFANG | 74 | 3843 | 113.69 | 130.61 | 135.48 | 96.6365 | 108.384 | 0 | 0 | 0 | 2 | HOLD | No exit trigger |
| GOLDBEES | 77 | 6714 | 68.95 | 71.36 | 71.36 | 58.6075 | 57.088 | 0 | 0 | 0 | 4 | HOLD | No exit trigger |
| SILVERBEES | 78 | 3421 | 90.11 | 91.41 | 91.41 | 76.5935 | 73.128 | 0 | 0 | 0 | 5 | HOLD | No exit trigger |


Top-six entry checks (desired quantities for ALREADY_HELD are diagnostic only and were not executed):

| rank | symbol | price | dma200 | dma_pass | score | action | reason | trade_id | target_qty | affordable_qty | qty | cash_before | cash_after |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| 1 | HNGSNGBEES | 431.38 | 326.82805 | 1 | 41.028487 | ALREADY_HELD | No resizing; no DMA exit gate | 67 | 1,086 | 0 | 1250 | 8.723874 | 8.723874 |
| 2 | MAFANG | 130.61 | 109.5449 | 1 | 24.470077 | ALREADY_HELD | No resizing; no DMA exit gate | 74 | 3,588 | 0 | 3843 | 8.723874 | 8.723874 |
| 3 | MONQ50 | 86.67 | 72.2114 | 1 | 19.485679 | ALREADY_HELD | No resizing; no DMA exit gate | 73 | 5,407 | 0 | 5600 | 8.723874 | 8.723874 |
| 4 | GOLDBEES | 71.36 | 63.73915 | 1 | 15.861823 | ALREADY_HELD | No resizing; no DMA exit gate | 77 | 6,568 | 0 | 6714 | 8.723874 | 8.723874 |
| 5 | SILVERBEES | 91.41 | 87.2717 | 1 | 10.713781 | ALREADY_HELD | No resizing; no DMA exit gate | 78 | 5,127 | 0 | 3421 | 8.723874 | 8.723874 |
| 6 | MON100 | 187.63 | 174.70345 | 1 | 9.408524 | ALREADY_HELD | No resizing; no DMA exit gate | 70 | 2,497 | 0 | 2632 | 8.723874 | 8.723874 |


Post-trade holdings (all prices are same-date in this completed run):

| symbol | trade_id | qty | entry_date | entry_price | close | value | weight_pct | peak_monthly | hard_stop | trail_stop | dma200 | below_dma |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| HNGSNGBEES | 67 | 1250 | 2024-10-01 | 380.77 | 431.38 | 539,225 | 19.17458 | 431.38 | 323.6545 | 345.104 | 326.82805 | 0 |
| MON100 | 70 | 2632 | 2024-11-01 | 165.97 | 187.63 | 493,842.16 | 17.560788 | 212.41 | 141.0745 | 169.928 | 174.70345 | 0 |
| MONQ50 | 73 | 5600 | 2024-12-02 | 78.02 | 86.67 | 485,352 | 17.258882 | 89.3 | 66.317 | 71.44 | 72.2114 | 0 |
| MAFANG | 74 | 3843 | 2024-12-02 | 113.69 | 130.61 | 501,934.23 | 17.848538 | 135.48 | 96.6365 | 108.384 | 109.5449 | 0 |
| GOLDBEES | 77 | 6714 | 2025-02-01 | 68.95 | 71.36 | 479,111.04 | 17.036957 | 71.36 | 58.6075 | 57.088 | 63.73915 | 0 |
| SILVERBEES | 78 | 3421 | 2025-02-01 | 90.11 | 91.41 | 312,713.61 | 11.119945 | 91.41 | 76.5935 | 73.128 | 87.2717 | 0 |

Ending cash **₹8.723874**; holdings **6**; portfolio **₹2,812,186.763870**. Snapshot return **1.238242%**, cumulative return **181.218676%**, monthly drawdown **-1.944021%**.

Recorded sales: none. Recorded purchases: none.


### 2025-04-01 — 2025-04

Eligible ETFs: **38**. Ranked target list: **GOLDBEES, HNGSNGBEES, SILVERBEES, MAFANG, LTGILTBEES, GILT5YBEES**.

Beginning cash ₹8.723874; elapsed interest days 29; credited interest ₹0.034656. Sell proceeds ₹901,440.960000; purchase cost ₹897,017.550000. Post-exit sizing value ₹2,691,172.498530; one-sixth target ₹448,528.749755.


Existing-position exit checks (priority: SL, Trail, Rotation):

| symbol | trade_id | qty | entry_price | price | peak | sl_threshold | trail_threshold | sl_fired | trail_fired | rotation_fired | rank | action | reason |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| HNGSNGBEES | 67 | 1250 | 380.77 | 393.57 | 431.38 | 323.6545 | 345.104 | 0 | 0 | 0 | 2 | HOLD | No exit trigger |
| MON100 | 70 | 2632 | 165.97 | 180.28 | 212.41 | 141.0745 | 169.928 | 0 | 0 | 1 | 14 | SELL | Rotation |
| MONQ50 | 73 | 5600 | 78.02 | 76.24 | 89.3 | 66.317 | 71.44 | 0 | 0 | 1 | 8 | SELL | Rotation |
| MAFANG | 74 | 3843 | 113.69 | 117.56 | 135.48 | 96.6365 | 108.384 | 0 | 0 | 0 | 4 | HOLD | No exit trigger |
| GOLDBEES | 77 | 6714 | 68.95 | 76.72 | 76.72 | 58.6075 | 61.376 | 0 | 0 | 0 | 1 | HOLD | No exit trigger |
| SILVERBEES | 78 | 3421 | 90.11 | 96.72 | 96.72 | 76.5935 | 77.376 | 0 | 0 | 0 | 3 | HOLD | No exit trigger |


Top-six entry checks (desired quantities for ALREADY_HELD are diagnostic only and were not executed):

| rank | symbol | price | dma200 | dma_pass | score | action | reason | trade_id | target_qty | affordable_qty | qty | cash_before | cash_after |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| 1 | GOLDBEES | 76.72 | 64.88495 | 1 | 20.590268 | ALREADY_HELD | No resizing; no DMA exit gate | 77 | 5,846 | 11,749 | 6714 | 901,449.71853 | 901,449.71853 |
| 2 | HNGSNGBEES | 393.57 | 337.56665 | 1 | 18.859677 | ALREADY_HELD | No resizing; no DMA exit gate | 67 | 1,139 | 2,290 | 1250 | 901,449.71853 | 901,449.71853 |
| 3 | SILVERBEES | 96.72 | 87.87395 | 1 | 14.746556 | ALREADY_HELD | No resizing; no DMA exit gate | 78 | 4,637 | 9,320 | 3421 | 901,449.71853 | 901,449.71853 |
| 4 | MAFANG | 117.56 | 111.9465 | 1 | 5.423354 | ALREADY_HELD | No resizing; no DMA exit gate | 74 | 3,815 | 7,667 | 3843 | 901,449.71853 | 901,449.71853 |
| 5 | LTGILTBEES | 28.27 | 26.9164 | 1 | 5.102338 | BUY | Full target rounded down | 79 | 15,865 | 31,887 | 15865 | 901,449.71853 | 452,946.16853 |
| 6 | GILT5YBEES | 60.61 | 58.26525 | 1 | 4.236184 | BUY | Full target rounded down | 80 | 7,400 | 7,473 | 7400 | 452,946.16853 | 4,432.16853 |


Post-trade holdings (all prices are same-date in this completed run):

| symbol | trade_id | qty | entry_date | entry_price | close | value | weight_pct | peak_monthly | hard_stop | trail_stop | dma200 | below_dma |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| HNGSNGBEES | 67 | 1250 | 2024-10-01 | 380.77 | 393.57 | 491,962.5 | 18.280601 | 431.38 | 323.6545 | 345.104 | 337.56665 | 0 |
| MAFANG | 74 | 3843 | 2024-12-02 | 113.69 | 117.56 | 451,783.08 | 16.787593 | 135.48 | 96.6365 | 108.384 | 111.9465 | 0 |
| GOLDBEES | 77 | 6714 | 2025-02-01 | 68.95 | 76.72 | 515,098.08 | 19.140285 | 76.72 | 58.6075 | 61.376 | 64.88495 | 0 |
| SILVERBEES | 78 | 3421 | 2025-02-01 | 90.11 | 96.72 | 330,879.12 | 12.29498 | 96.72 | 76.5935 | 77.376 | 87.87395 | 0 |
| LTGILTBEES | 79 | 15865 | 2025-04-01 | 28.27 | 28.27 | 448,503.55 | 16.66573 | 28.27 | 24.0295 | 22.616 | 26.9164 | 0 |
| GILT5YBEES | 80 | 7400 | 2025-04-01 | 60.61 | 60.61 | 448,514 | 16.666119 | 60.61 | 51.5185 | 48.488 | 58.26525 | 0 |

Ending cash **₹4,432.168530**; holdings **6**; portfolio **₹2,691,172.498530**. Snapshot return **-4.303209%**, cumulative return **169.117250%**, monthly drawdown **-6.163574%**.

Recorded sales: MON100 (Rotation), MONQ50 (Rotation). Recorded purchases: LTGILTBEES, GILT5YBEES.


### 2025-05-02 — 2025-05

Eligible ETFs: **40**. Ranked target list: **GOLDBEES, PVTBANIETF, BANKBEES, HNGSNGBEES, FINIETF, MAFANG**.

Beginning cash ₹4,432.168530; elapsed interest days 31; credited interest ₹18.821538. Sell proceeds ₹1,225,550.620000; purchase cost ₹1,229,997.470000. Post-exit sizing value ₹2,697,962.920070; one-sixth target ₹449,660.486678.


Existing-position exit checks (priority: SL, Trail, Rotation):

| symbol | trade_id | qty | entry_price | price | peak | sl_threshold | trail_threshold | sl_fired | trail_fired | rotation_fired | rank | action | reason |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| HNGSNGBEES | 67 | 1250 | 380.77 | 370.87 | 431.38 | 323.6545 | 345.104 | 0 | 0 | 0 | 4 | HOLD | No exit trigger |
| MAFANG | 74 | 3843 | 113.69 | 123.49 | 135.48 | 96.6365 | 108.384 | 0 | 0 | 0 | 6 | HOLD | No exit trigger |
| GOLDBEES | 77 | 6714 | 68.95 | 78.91 | 78.91 | 58.6075 | 63.128 | 0 | 0 | 0 | 1 | HOLD | No exit trigger |
| SILVERBEES | 78 | 3421 | 90.11 | 91.67 | 96.72 | 76.5935 | 77.376 | 0 | 0 | 1 | 15 | SELL | Rotation |
| LTGILTBEES | 79 | 15865 | 28.27 | 28.67 | 28.67 | 24.0295 | 22.936 | 0 | 0 | 1 | 7 | SELL | Rotation |
| GILT5YBEES | 80 | 7400 | 60.61 | 61.77 | 61.77 | 51.5185 | 49.416 | 0 | 0 | 1 | 8 | SELL | Rotation |


Top-six entry checks (desired quantities for ALREADY_HELD are diagnostic only and were not executed):

| rank | symbol | price | dma200 | dma_pass | score | action | reason | trade_id | target_qty | affordable_qty | qty | cash_before | cash_after |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| 1 | GOLDBEES | 78.91 | 66.528 | 1 | 18.287174 | ALREADY_HELD | No resizing; no DMA exit gate | 77 | 5,698 | 15,587 | 6714 | 1,230,001.61007 | 1,230,001.61007 |
| 2 | PVTBANIETF | 27.4 | 25.43685 | 1 | 11.612951 | BUY | Full target rounded down | 81 | 16,410 | 44,890 | 16410 | 1,230,001.61007 | 780,367.610068 |
| 3 | BANKBEES | 564.11 | 524.7884 | 1 | 11.238078 | BUY | Full target rounded down | 82 | 797 | 1,383 | 797 | 780,367.610068 | 330,771.940068 |
| 4 | HNGSNGBEES | 370.87 | 344.2063 | 1 | 10.686403 | ALREADY_HELD | No resizing; no DMA exit gate | 67 | 1,212 | 891 | 1250 | 330,771.940068 | 330,771.940068 |
| 5 | FINIETF | 27.61 | 26.22165 | 1 | 10.105567 | BUY | Cash-limited | 83 | 16,286 | 11,980 | 11980 | 330,771.940068 | 4.140068 |
| 6 | MAFANG | 123.49 | 113.6752 | 1 | 9.289755 | ALREADY_HELD | No resizing; no DMA exit gate | 74 | 3,641 | 0 | 3843 | 4.140068 | 4.140068 |


Post-trade holdings (all prices are same-date in this completed run):

| symbol | trade_id | qty | entry_date | entry_price | close | value | weight_pct | peak_monthly | hard_stop | trail_stop | dma200 | below_dma |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| HNGSNGBEES | 67 | 1250 | 2024-10-01 | 380.77 | 370.87 | 463,587.5 | 17.182871 | 431.38 | 323.6545 | 345.104 | 344.2063 | 0 |
| MAFANG | 74 | 3843 | 2024-12-02 | 113.69 | 123.49 | 474,572.07 | 17.590015 | 135.48 | 96.6365 | 108.384 | 113.6752 | 0 |
| GOLDBEES | 77 | 6714 | 2025-02-01 | 68.95 | 78.91 | 529,801.74 | 19.637102 | 78.91 | 58.6075 | 63.128 | 66.528 | 0 |
| PVTBANIETF | 81 | 16410 | 2025-05-02 | 27.4 | 27.4 | 449,634 | 16.665685 | 27.4 | 23.29 | 21.92 | 25.43685 | 0 |
| BANKBEES | 82 | 797 | 2025-05-02 | 564.11 | 564.11 | 449,595.67 | 16.664264 | 564.11 | 479.4935 | 451.288 | 524.7884 | 0 |
| FINIETF | 83 | 11980 | 2025-05-02 | 27.61 | 27.61 | 330,767.8 | 12.259909 | 27.61 | 23.4685 | 22.088 | 26.22165 | 0 |

Ending cash **₹4.140068**; holdings **6**; portfolio **₹2,697,962.920070**. Snapshot return **0.252322%**, cumulative return **169.796292%**, monthly drawdown **-5.926804%**.

Recorded sales: SILVERBEES (Rotation), LTGILTBEES (Rotation), GILT5YBEES (Rotation). Recorded purchases: PVTBANIETF, BANKBEES, FINIETF.


### 2025-06-02 — 2025-06

Eligible ETFs: **40**. Ranked target list: **GOLDBEES, FINIETF, MAFANG, PSUBNKBEES, BANKBEES, PVTBANIETF**.

Beginning cash ₹4.140068; elapsed interest days 31; credited interest ₹0.017581. Sell proceeds ₹476,837.500000; purchase cost ₹467,933.820000. Post-exit sizing value ₹2,807,603.117650; one-sixth target ₹467,933.852942.


Existing-position exit checks (priority: SL, Trail, Rotation):

| symbol | trade_id | qty | entry_price | price | peak | sl_threshold | trail_threshold | sl_fired | trail_fired | rotation_fired | rank | action | reason |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| HNGSNGBEES | 67 | 1250 | 380.77 | 381.47 | 431.38 | 323.6545 | 345.104 | 0 | 0 | 1 | 31 | SELL | Rotation |
| MAFANG | 74 | 3843 | 113.69 | 135.68 | 135.68 | 96.6365 | 108.544 | 0 | 0 | 0 | 3 | HOLD | No exit trigger |
| GOLDBEES | 77 | 6714 | 68.95 | 80.52 | 80.52 | 58.6075 | 64.416 | 0 | 0 | 0 | 1 | HOLD | No exit trigger |
| PVTBANIETF | 81 | 16410 | 27.4 | 27.69 | 27.69 | 23.29 | 22.152 | 0 | 0 | 0 | 6 | HOLD | No exit trigger |
| BANKBEES | 82 | 797 | 564.11 | 573.52 | 573.52 | 479.4935 | 458.816 | 0 | 0 | 0 | 5 | HOLD | No exit trigger |
| FINIETF | 83 | 11980 | 27.61 | 29.82 | 29.82 | 23.4685 | 23.856 | 0 | 0 | 0 | 2 | HOLD | No exit trigger |


Top-six entry checks (desired quantities for ALREADY_HELD are diagnostic only and were not executed):

| rank | symbol | price | dma200 | dma_pass | score | action | reason | trade_id | target_qty | affordable_qty | qty | cash_before | cash_after |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| 1 | GOLDBEES | 80.52 | 68.5664 | 1 | 17.237036 | ALREADY_HELD | No resizing; no DMA exit gate | 77 | 5,811 | 5,922 | 6714 | 476,841.657649 | 476,841.657649 |
| 2 | FINIETF | 29.82 | 26.58015 | 1 | 16.873762 | ALREADY_HELD | No resizing; no DMA exit gate | 83 | 15,691 | 15,990 | 11980 | 476,841.657649 | 476,841.657649 |
| 3 | MAFANG | 135.68 | 117.3651 | 1 | 13.154378 | ALREADY_HELD | No resizing; no DMA exit gate | 74 | 3,448 | 3,514 | 3843 | 476,841.657649 | 476,841.657649 |
| 4 | PSUBNKBEES | 79.54 | 72.4686 | 1 | 10.560709 | BUY | Full target rounded down | 84 | 5,883 | 5,994 | 5883 | 476,841.657649 | 8,907.837649 |
| 5 | BANKBEES | 573.52 | 528.7323 | 1 | 10.328829 | ALREADY_HELD | No resizing; no DMA exit gate | 82 | 815 | 15 | 797 | 8,907.837649 | 8,907.837649 |
| 6 | PVTBANIETF | 27.69 | 25.6205 | 1 | 9.894107 | ALREADY_HELD | No resizing; no DMA exit gate | 81 | 16,899 | 321 | 16410 | 8,907.837649 | 8,907.837649 |


Post-trade holdings (all prices are same-date in this completed run):

| symbol | trade_id | qty | entry_date | entry_price | close | value | weight_pct | peak_monthly | hard_stop | trail_stop | dma200 | below_dma |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| MAFANG | 74 | 3843 | 2024-12-02 | 113.69 | 135.68 | 521,418.24 | 18.571651 | 135.68 | 96.6365 | 108.544 | 117.3651 | 0 |
| GOLDBEES | 77 | 6714 | 2025-02-01 | 68.95 | 80.52 | 540,611.28 | 19.25526 | 80.52 | 58.6075 | 64.416 | 68.5664 | 0 |
| PVTBANIETF | 81 | 16410 | 2025-05-02 | 27.4 | 27.69 | 454,392.9 | 16.184371 | 27.69 | 23.29 | 22.152 | 25.6205 | 0 |
| BANKBEES | 82 | 797 | 2025-05-02 | 564.11 | 573.52 | 457,095.44 | 16.280629 | 573.52 | 479.4935 | 458.816 | 528.7323 | 0 |
| FINIETF | 83 | 11980 | 2025-05-02 | 27.61 | 29.82 | 357,243.6 | 12.724149 | 29.82 | 23.4685 | 23.856 | 26.58015 | 0 |
| PSUBNKBEES | 84 | 5883 | 2025-06-02 | 79.54 | 79.54 | 467,933.82 | 16.666665 | 79.54 | 67.609 | 63.632 | 72.4686 | 0 |

Ending cash **₹8,907.837649**; holdings **6**; portfolio **₹2,807,603.117650**. Snapshot return **4.063814%**, cumulative return **180.760312%**, monthly drawdown **-2.103844%**.

Recorded sales: HNGSNGBEES (Rotation). Recorded purchases: PSUBNKBEES.


### 2025-07-01 — 2025-07

Eligible ETFs: **40**. Ranked target list: **FINIETF, MAFANG, GOLDBEES, SILVERBEES, BANKBEES, PSUBNKBEES**.

Beginning cash ₹8,907.837649; elapsed interest days 29; credited interest ₹35.387300. Sell proceeds ₹465,387.600000; purchase cost ₹474,284.120000. Post-exit sizing value ₹2,892,423.764950; one-sixth target ₹482,070.627492.


Existing-position exit checks (priority: SL, Trail, Rotation):

| symbol | trade_id | qty | entry_price | price | peak | sl_threshold | trail_threshold | sl_fired | trail_fired | rotation_fired | rank | action | reason |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| MAFANG | 74 | 3843 | 113.69 | 143.2 | 143.2 | 96.6365 | 114.56 | 0 | 0 | 0 | 2 | HOLD | No exit trigger |
| GOLDBEES | 77 | 6714 | 68.95 | 81.05 | 81.05 | 58.6075 | 64.84 | 0 | 0 | 0 | 3 | HOLD | No exit trigger |
| PVTBANIETF | 81 | 16410 | 27.4 | 28.36 | 28.36 | 23.29 | 22.688 | 0 | 0 | 1 | 9 | SELL | Rotation |
| BANKBEES | 82 | 797 | 564.11 | 591.16 | 591.16 | 479.4935 | 472.928 | 0 | 0 | 0 | 5 | HOLD | No exit trigger |
| FINIETF | 83 | 11980 | 27.61 | 31.36 | 31.36 | 23.4685 | 25.088 | 0 | 0 | 0 | 1 | HOLD | No exit trigger |
| PSUBNKBEES | 84 | 5883 | 79.54 | 81.04 | 81.04 | 67.609 | 64.832 | 0 | 0 | 0 | 6 | HOLD | No exit trigger |


Top-six entry checks (desired quantities for ALREADY_HELD are diagnostic only and were not executed):

| rank | symbol | price | dma200 | dma_pass | score | action | reason | trade_id | target_qty | affordable_qty | qty | cash_before | cash_after |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| 1 | FINIETF | 31.36 | 27.00645 | 1 | 18.234693 | ALREADY_HELD | No resizing; no DMA exit gate | 83 | 15,372 | 15,125 | 11980 | 474,330.824949 | 474,330.824949 |
| 2 | MAFANG | 143.2 | 121.7742 | 1 | 17.606843 | ALREADY_HELD | No resizing; no DMA exit gate | 74 | 3,366 | 3,312 | 3843 | 474,330.824949 | 474,330.824949 |
| 3 | GOLDBEES | 81.05 | 70.80075 | 1 | 17.004542 | ALREADY_HELD | No resizing; no DMA exit gate | 77 | 5,947 | 5,852 | 6714 | 474,330.824949 | 474,330.824949 |
| 4 | SILVERBEES | 103.42 | 91.6213 | 1 | 13.923264 | BUY | Cash-limited | 85 | 4,661 | 4,586 | 4586 | 474,330.824949 | 46.704949 |
| 5 | BANKBEES | 591.16 | 534.5418 | 1 | 10.228572 | ALREADY_HELD | No resizing; no DMA exit gate | 82 | 815 | 0 | 797 | 46.704949 | 46.704949 |
| 6 | PSUBNKBEES | 81.04 | 72.6077 | 1 | 9.712985 | ALREADY_HELD | No resizing; no DMA exit gate | 84 | 5,948 | 0 | 5883 | 46.704949 | 46.704949 |


Post-trade holdings (all prices are same-date in this completed run):

| symbol | trade_id | qty | entry_date | entry_price | close | value | weight_pct | peak_monthly | hard_stop | trail_stop | dma200 | below_dma |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| MAFANG | 74 | 3843 | 2024-12-02 | 113.69 | 143.2 | 550,317.6 | 19.026175 | 143.2 | 96.6365 | 114.56 | 121.7742 | 0 |
| GOLDBEES | 77 | 6714 | 2025-02-01 | 68.95 | 81.05 | 544,169.7 | 18.813623 | 81.05 | 58.6075 | 64.84 | 70.80075 | 0 |
| BANKBEES | 82 | 797 | 2025-05-02 | 564.11 | 591.16 | 471,154.52 | 16.289263 | 591.16 | 479.4935 | 472.928 | 534.5418 | 0 |
| FINIETF | 83 | 11980 | 2025-05-02 | 27.61 | 31.36 | 375,692.8 | 12.988857 | 31.36 | 23.4685 | 25.088 | 27.00645 | 0 |
| PSUBNKBEES | 84 | 5883 | 2025-06-02 | 79.54 | 81.04 | 476,758.32 | 16.483004 | 81.04 | 67.609 | 64.832 | 72.6077 | 0 |
| SILVERBEES | 85 | 4586 | 2025-07-01 | 103.42 | 103.42 | 474,284.12 | 16.397463 | 103.42 | 87.907 | 82.736 | 91.6213 | 0 |

Ending cash **₹46.704949**; holdings **6**; portfolio **₹2,892,423.764950**. Snapshot return **3.021105%**, cumulative return **189.242376%**, monthly drawdown **0.000000%**.

Recorded sales: PVTBANIETF (Rotation). Recorded purchases: SILVERBEES.


### 2025-08-01 — 2025-08

Eligible ETFs: **41**. Ranked target list: **MAFANG, SILVERBEES, HNGSNGBEES, MON100, GOLDBEES, FINIETF**.

Beginning cash ₹46.704949; elapsed interest days 31; credited interest ₹0.198336. Sell proceeds ₹902,723.570000; purchase cost ₹902,661.800000. Post-exit sizing value ₹2,890,515.263290; one-sixth target ₹481,752.543881.


Existing-position exit checks (priority: SL, Trail, Rotation):

| symbol | trade_id | qty | entry_price | price | peak | sl_threshold | trail_threshold | sl_fired | trail_fired | rotation_fired | rank | action | reason |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| MAFANG | 74 | 3843 | 113.69 | 156.61 | 156.61 | 96.6365 | 125.288 | 0 | 0 | 0 | 1 | HOLD | No exit trigger |
| GOLDBEES | 77 | 6714 | 68.95 | 81.95 | 81.95 | 58.6075 | 65.56 | 0 | 0 | 0 | 5 | HOLD | No exit trigger |
| BANKBEES | 82 | 797 | 564.11 | 573.73 | 591.16 | 479.4935 | 472.928 | 0 | 0 | 1 | 7 | SELL | Rotation |
| FINIETF | 83 | 11980 | 27.61 | 29.29 | 31.36 | 23.4685 | 25.088 | 0 | 0 | 0 | 6 | HOLD | No exit trigger |
| PSUBNKBEES | 84 | 5883 | 79.54 | 75.72 | 81.04 | 67.609 | 64.832 | 0 | 0 | 1 | 11 | SELL | Rotation |
| SILVERBEES | 85 | 4586 | 103.42 | 105.71 | 105.71 | 87.907 | 84.568 | 0 | 0 | 0 | 2 | HOLD | No exit trigger |


Top-six entry checks (desired quantities for ALREADY_HELD are diagnostic only and were not executed):

| rank | symbol | price | dma200 | dma_pass | score | action | reason | trade_id | target_qty | affordable_qty | qty | cash_before | cash_after |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| 1 | MAFANG | 156.61 | 128.4132 | 1 | 25.56022 | ALREADY_HELD | No resizing; no DMA exit gate | 74 | 3,076 | 5,764 | 3843 | 902,770.473285 | 902,770.473285 |
| 2 | SILVERBEES | 105.71 | 94.0005 | 1 | 16.576638 | ALREADY_HELD | No resizing; no DMA exit gate | 85 | 4,557 | 8,540 | 4586 | 902,770.473285 | 902,770.473285 |
| 3 | HNGSNGBEES | 413.85 | 373.90545 | 1 | 16.523493 | BUY | Full target rounded down | 86 | 1,164 | 2,181 | 1164 | 902,770.473285 | 421,049.073285 |
| 4 | MON100 | 204.34 | 186.8261 | 1 | 13.199887 | BUY | Cash-limited | 87 | 2,357 | 2,060 | 2060 | 421,049.073285 | 108.673285 |
| 5 | GOLDBEES | 81.95 | 72.9613 | 1 | 12.382226 | ALREADY_HELD | No resizing; no DMA exit gate | 77 | 5,878 | 1 | 6714 | 108.673285 | 108.673285 |
| 6 | FINIETF | 29.29 | 27.29995 | 1 | 8.618107 | ALREADY_HELD | No resizing; no DMA exit gate | 83 | 16,447 | 3 | 11980 | 108.673285 | 108.673285 |


Post-trade holdings (all prices are same-date in this completed run):

| symbol | trade_id | qty | entry_date | entry_price | close | value | weight_pct | peak_monthly | hard_stop | trail_stop | dma200 | below_dma |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| MAFANG | 74 | 3843 | 2024-12-02 | 113.69 | 156.61 | 601,852.23 | 20.821624 | 156.61 | 96.6365 | 125.288 | 128.4132 | 0 |
| GOLDBEES | 77 | 6714 | 2025-02-01 | 68.95 | 81.95 | 550,212.3 | 19.035094 | 81.95 | 58.6075 | 65.56 | 72.9613 | 0 |
| FINIETF | 83 | 11980 | 2025-05-02 | 27.61 | 29.29 | 350,894.2 | 12.139503 | 31.36 | 23.4685 | 25.088 | 27.29995 | 0 |
| SILVERBEES | 85 | 4586 | 2025-07-01 | 103.42 | 105.71 | 484,786.06 | 16.771614 | 105.71 | 87.907 | 84.568 | 94.0005 | 0 |
| HNGSNGBEES | 86 | 1164 | 2025-08-01 | 413.85 | 413.85 | 481,721.4 | 16.665589 | 413.85 | 351.7725 | 331.08 | 373.90545 | 0 |
| MON100 | 87 | 2060 | 2025-08-01 | 204.34 | 204.34 | 420,940.4 | 14.562815 | 204.34 | 173.689 | 163.472 | 186.8261 | 0 |

Ending cash **₹108.673285**; holdings **6**; portfolio **₹2,890,515.263290**. Snapshot return **-0.065983%**, cumulative return **189.051526%**, monthly drawdown **-0.065983%**.

Recorded sales: BANKBEES (Rotation), PSUBNKBEES (Rotation). Recorded purchases: HNGSNGBEES, MON100.


### 2025-09-01 — 2025-09

Eligible ETFs: **42**. Ranked target list: **SILVERBEES, HNGSNGBEES, MAFANG, GOLDBEES, AUTOBEES, MON100**.

Beginning cash ₹108.673285; elapsed interest days 31; credited interest ₹0.461489. Sell proceeds ₹350,654.600000; purchase cost ₹350,545.470000. Post-exit sizing value ₹3,070,956.924770; one-sixth target ₹511,826.154129.


Existing-position exit checks (priority: SL, Trail, Rotation):

| symbol | trade_id | qty | entry_price | price | peak | sl_threshold | trail_threshold | sl_fired | trail_fired | rotation_fired | rank | action | reason |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| MAFANG | 74 | 3843 | 113.69 | 161.13 | 161.13 | 96.6365 | 128.904 | 0 | 0 | 0 | 3 | HOLD | No exit trigger |
| GOLDBEES | 77 | 6714 | 68.95 | 86.61 | 86.61 | 58.6075 | 69.288 | 0 | 0 | 0 | 4 | HOLD | No exit trigger |
| FINIETF | 83 | 11980 | 27.61 | 29.27 | 31.36 | 23.4685 | 25.088 | 0 | 0 | 1 | 13 | SELL | Rotation |
| SILVERBEES | 85 | 4586 | 103.42 | 118.59 | 118.59 | 87.907 | 94.872 | 0 | 0 | 0 | 1 | HOLD | No exit trigger |
| HNGSNGBEES | 86 | 1164 | 413.85 | 477.73 | 477.73 | 351.7725 | 382.184 | 0 | 0 | 0 | 2 | HOLD | No exit trigger |
| MON100 | 87 | 2060 | 204.34 | 203.66 | 204.34 | 173.689 | 163.472 | 0 | 0 | 0 | 6 | HOLD | No exit trigger |


Top-six entry checks (desired quantities for ALREADY_HELD are diagnostic only and were not executed):

| rank | symbol | price | dma200 | dma_pass | score | action | reason | trade_id | target_qty | affordable_qty | qty | cash_before | cash_after |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| 1 | SILVERBEES | 118.59 | 95.7527 | 1 | 25.670147 | ALREADY_HELD | No resizing; no DMA exit gate | 85 | 4,315 | 2,957 | 4586 | 350,763.734775 | 350,763.734775 |
| 2 | HNGSNGBEES | 477.73 | 384.4453 | 1 | 24.862647 | ALREADY_HELD | No resizing; no DMA exit gate | 86 | 1,071 | 734 | 1164 | 350,763.734775 | 350,763.734775 |
| 3 | MAFANG | 161.13 | 134.04835 | 1 | 22.843733 | ALREADY_HELD | No resizing; no DMA exit gate | 74 | 3,176 | 2,176 | 3843 | 350,763.734775 | 350,763.734775 |
| 4 | GOLDBEES | 86.61 | 74.66535 | 1 | 16.03871 | ALREADY_HELD | No resizing; no DMA exit gate | 77 | 5,909 | 4,049 | 6714 | 350,763.734775 | 350,763.734775 |
| 5 | AUTOBEES | 263.37 | 234.91685 | 1 | 11.425062 | BUY | Cash-limited | 88 | 1,943 | 1,331 | 1331 | 350,763.734775 | 218.264775 |
| 6 | MON100 | 203.66 | 190.25735 | 1 | 10.732649 | ALREADY_HELD | No resizing; no DMA exit gate | 87 | 2,513 | 1 | 2060 | 218.264775 | 218.264775 |


Post-trade holdings (all prices are same-date in this completed run):

| symbol | trade_id | qty | entry_date | entry_price | close | value | weight_pct | peak_monthly | hard_stop | trail_stop | dma200 | below_dma |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| MAFANG | 74 | 3843 | 2024-12-02 | 113.69 | 161.13 | 619,222.59 | 20.163832 | 161.13 | 96.6365 | 128.904 | 134.04835 | 0 |
| GOLDBEES | 77 | 6714 | 2025-02-01 | 68.95 | 86.61 | 581,499.54 | 18.935451 | 86.61 | 58.6075 | 69.288 | 74.66535 | 0 |
| SILVERBEES | 85 | 4586 | 2025-07-01 | 103.42 | 118.59 | 543,853.74 | 17.709585 | 118.59 | 87.907 | 94.872 | 95.7527 | 0 |
| HNGSNGBEES | 86 | 1164 | 2025-08-01 | 413.85 | 477.73 | 556,077.72 | 18.107637 | 477.73 | 351.7725 | 382.184 | 384.4453 | 0 |
| MON100 | 87 | 2060 | 2025-08-01 | 204.34 | 203.66 | 419,539.6 | 13.661527 | 204.34 | 173.689 | 163.472 | 190.25735 | 0 |
| AUTOBEES | 88 | 1331 | 2025-09-01 | 263.37 | 263.37 | 350,545.47 | 11.414861 | 263.37 | 223.8645 | 210.696 | 234.91685 | 0 |

Ending cash **₹218.264775**; holdings **6**; portfolio **₹3,070,956.924770**. Snapshot return **6.242543%**, cumulative return **207.095692%**, monthly drawdown **0.000000%**.

Recorded sales: FINIETF (Rotation). Recorded purchases: AUTOBEES.


### 2025-10-01 — 2025-10

Eligible ETFs: **45**. Ranked target list: **SILVERBEES, HNGSNGBEES, MAFANG, MONQ50, GOLDBEES, MON100**.

Beginning cash ₹218.264775; elapsed interest days 30; credited interest ₹0.896979. Sell proceeds ₹366,570.710000; purchase cost ₹366,757.000000. Post-exit sizing value ₹3,390,489.391750; one-sixth target ₹565,081.565292.


Existing-position exit checks (priority: SL, Trail, Rotation):

| symbol | trade_id | qty | entry_price | price | peak | sl_threshold | trail_threshold | sl_fired | trail_fired | rotation_fired | rank | action | reason |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| MAFANG | 74 | 3843 | 113.69 | 169.52 | 169.52 | 96.6365 | 135.616 | 0 | 0 | 0 | 3 | HOLD | No exit trigger |
| GOLDBEES | 77 | 6714 | 68.95 | 97.63 | 97.63 | 58.6075 | 78.104 | 0 | 0 | 0 | 5 | HOLD | No exit trigger |
| SILVERBEES | 85 | 4586 | 103.42 | 139.87 | 139.87 | 87.907 | 111.896 | 0 | 0 | 0 | 1 | HOLD | No exit trigger |
| HNGSNGBEES | 86 | 1164 | 413.85 | 531.78 | 531.78 | 351.7725 | 425.424 | 0 | 0 | 0 | 2 | HOLD | No exit trigger |
| MON100 | 87 | 2060 | 204.34 | 221.51 | 221.51 | 173.689 | 177.208 | 0 | 0 | 0 | 6 | HOLD | No exit trigger |
| AUTOBEES | 88 | 1331 | 263.37 | 275.41 | 275.41 | 223.8645 | 220.328 | 0 | 0 | 1 | 7 | SELL | Rotation |


Top-six entry checks (desired quantities for ALREADY_HELD are diagnostic only and were not executed):

| rank | symbol | price | dma200 | dma_pass | score | action | reason | trade_id | target_qty | affordable_qty | qty | cash_before | cash_after |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| 1 | SILVERBEES | 139.87 | 99.91925 | 1 | 38.839846 | ALREADY_HELD | No resizing; no DMA exit gate | 85 | 4,040 | 2,622 | 4586 | 366,789.871753 | 366,789.871753 |
| 2 | HNGSNGBEES | 531.78 | 403.57175 | 1 | 36.845684 | ALREADY_HELD | No resizing; no DMA exit gate | 86 | 1,062 | 689 | 1164 | 366,789.871753 | 366,789.871753 |
| 3 | MAFANG | 169.52 | 139.49095 | 1 | 32.310823 | ALREADY_HELD | No resizing; no DMA exit gate | 74 | 3,333 | 2,163 | 3843 | 366,789.871753 | 366,789.871753 |
| 4 | MONQ50 | 99.5 | 80.64635 | 1 | 31.039229 | BUY | Cash-limited | 89 | 5,679 | 3,686 | 3686 | 366,789.871753 | 32.871753 |
| 5 | GOLDBEES | 97.63 | 77.74125 | 1 | 27.514413 | ALREADY_HELD | No resizing; no DMA exit gate | 77 | 5,787 | 0 | 6714 | 32.871753 | 32.871753 |
| 6 | MON100 | 221.51 | 193.8682 | 1 | 19.798152 | ALREADY_HELD | No resizing; no DMA exit gate | 87 | 2,551 | 0 | 2060 | 32.871753 | 32.871753 |


Post-trade holdings (all prices are same-date in this completed run):

| symbol | trade_id | qty | entry_date | entry_price | close | value | weight_pct | peak_monthly | hard_stop | trail_stop | dma200 | below_dma |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| MAFANG | 74 | 3843 | 2024-12-02 | 113.69 | 169.52 | 651,465.36 | 19.214493 | 169.52 | 96.6365 | 135.616 | 139.49095 | 0 |
| GOLDBEES | 77 | 6714 | 2025-02-01 | 68.95 | 97.63 | 655,487.82 | 19.333133 | 97.63 | 58.6075 | 78.104 | 77.74125 | 0 |
| SILVERBEES | 85 | 4586 | 2025-07-01 | 103.42 | 139.87 | 641,443.82 | 18.918915 | 139.87 | 87.907 | 111.896 | 99.91925 | 0 |
| HNGSNGBEES | 86 | 1164 | 2025-08-01 | 413.85 | 531.78 | 618,991.92 | 18.256713 | 531.78 | 351.7725 | 425.424 | 403.57175 | 0 |
| MON100 | 87 | 2060 | 2025-08-01 | 204.34 | 221.51 | 456,310.6 | 13.458547 | 221.51 | 173.689 | 177.208 | 193.8682 | 0 |
| MONQ50 | 89 | 3686 | 2025-10-01 | 99.5 | 99.5 | 366,757 | 10.817229 | 99.5 | 84.575 | 79.6 | 80.64635 | 0 |

Ending cash **₹32.871753**; holdings **6**; portfolio **₹3,390,489.391750**. Snapshot return **10.404980%**, cumulative return **239.048939%**, monthly drawdown **0.000000%**.

Recorded sales: AUTOBEES (Rotation). Recorded purchases: MONQ50.


### 2025-11-03 — 2025-11

Eligible ETFs: **46**. Ranked target list: **SILVERBEES, MONQ50, MAFANG, HNGSNGBEES, MON100, GOLDBEES**.

Beginning cash ₹32.871753; elapsed interest days 33; credited interest ₹0.148598. Sell proceeds ₹0.000000; purchase cost ₹0.000000. Post-exit sizing value ₹3,489,673.230350; one-sixth target ₹581,612.205059.


Existing-position exit checks (priority: SL, Trail, Rotation):

| symbol | trade_id | qty | entry_price | price | peak | sl_threshold | trail_threshold | sl_fired | trail_fired | rotation_fired | rank | action | reason |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| MAFANG | 74 | 3843 | 113.69 | 176.23 | 176.23 | 96.6365 | 140.984 | 0 | 0 | 0 | 3 | HOLD | No exit trigger |
| GOLDBEES | 77 | 6714 | 68.95 | 100.05 | 100.05 | 58.6075 | 80.04 | 0 | 0 | 0 | 6 | HOLD | No exit trigger |
| SILVERBEES | 85 | 4586 | 103.42 | 142.47 | 142.47 | 87.907 | 113.976 | 0 | 0 | 0 | 1 | HOLD | No exit trigger |
| HNGSNGBEES | 86 | 1164 | 413.85 | 525.37 | 531.78 | 351.7725 | 425.424 | 0 | 0 | 0 | 4 | HOLD | No exit trigger |
| MON100 | 87 | 2060 | 204.34 | 245.44 | 245.44 | 173.689 | 196.352 | 0 | 0 | 0 | 5 | HOLD | No exit trigger |
| MONQ50 | 89 | 3686 | 99.5 | 100.42 | 100.42 | 84.575 | 80.336 | 0 | 0 | 0 | 2 | HOLD | No exit trigger |


Top-six entry checks (desired quantities for ALREADY_HELD are diagnostic only and were not executed):

| rank | symbol | price | dma200 | dma_pass | score | action | reason | trade_id | target_qty | affordable_qty | qty | cash_before | cash_after |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| 1 | SILVERBEES | 142.47 | 106.54235 | 1 | 38.170347 | ALREADY_HELD | No resizing; no DMA exit gate | 85 | 4,082 | 0 | 4586 | 33.020352 | 33.020352 |
| 2 | MONQ50 | 100.42 | 82.39305 | 1 | 31.092587 | ALREADY_HELD | No resizing; no DMA exit gate | 89 | 5,791 | 0 | 3686 | 33.020352 | 33.020352 |
| 3 | MAFANG | 176.23 | 143.1995 | 1 | 30.417746 | ALREADY_HELD | No resizing; no DMA exit gate | 74 | 3,300 | 0 | 3843 | 33.020352 | 33.020352 |
| 4 | HNGSNGBEES | 525.37 | 422.9435 | 1 | 30.172384 | ALREADY_HELD | No resizing; no DMA exit gate | 86 | 1,107 | 0 | 1164 | 33.020352 | 33.020352 |
| 5 | MON100 | 245.44 | 197.3046 | 1 | 28.781955 | ALREADY_HELD | No resizing; no DMA exit gate | 87 | 2,369 | 0 | 2060 | 33.020352 | 33.020352 |
| 6 | GOLDBEES | 100.05 | 81.64725 | 1 | 24.589392 | ALREADY_HELD | No resizing; no DMA exit gate | 77 | 5,813 | 0 | 6714 | 33.020352 | 33.020352 |


Post-trade holdings (all prices are same-date in this completed run):

| symbol | trade_id | qty | entry_date | entry_price | close | value | weight_pct | peak_monthly | hard_stop | trail_stop | dma200 | below_dma |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| MAFANG | 74 | 3843 | 2024-12-02 | 113.69 | 176.23 | 677,251.89 | 19.407315 | 176.23 | 96.6365 | 140.984 | 143.1995 | 0 |
| GOLDBEES | 77 | 6714 | 2025-02-01 | 68.95 | 100.05 | 671,735.7 | 19.249244 | 100.05 | 58.6075 | 80.04 | 81.64725 | 0 |
| SILVERBEES | 85 | 4586 | 2025-07-01 | 103.42 | 142.47 | 653,367.42 | 18.722883 | 142.47 | 87.907 | 113.976 | 106.54235 | 0 |
| HNGSNGBEES | 86 | 1164 | 2025-08-01 | 413.85 | 525.37 | 611,530.68 | 17.52401 | 531.78 | 351.7725 | 425.424 | 422.9435 | 0 |
| MON100 | 87 | 2060 | 2025-08-01 | 204.34 | 245.44 | 505,606.4 | 14.488646 | 245.44 | 173.689 | 196.352 | 197.3046 | 0 |
| MONQ50 | 89 | 3686 | 2025-10-01 | 99.5 | 100.42 | 370,148.12 | 10.606956 | 100.42 | 84.575 | 80.336 | 82.39305 | 0 |

Ending cash **₹33.020352**; holdings **6**; portfolio **₹3,489,673.230350**. Snapshot return **2.925355%**, cumulative return **248.967323%**, monthly drawdown **0.000000%**.

Recorded sales: none. Recorded purchases: none.


### 2025-12-01 — 2025-12

Eligible ETFs: **46**. Ranked target list: **SILVERBEES, GOLDBEES, MONQ50, HNGSNGBEES, PSUBNKBEES, MAFANG**.

Beginning cash ₹33.020352; elapsed interest days 28; credited interest ₹0.126653. Sell proceeds ₹480,433.200000; purchase cost ₹480,401.760000. Post-exit sizing value ₹3,602,266.257000; one-sixth target ₹600,377.709501.


Existing-position exit checks (priority: SL, Trail, Rotation):

| symbol | trade_id | qty | entry_price | price | peak | sl_threshold | trail_threshold | sl_fired | trail_fired | rotation_fired | rank | action | reason |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| MAFANG | 74 | 3843 | 113.69 | 173.59 | 176.23 | 96.6365 | 140.984 | 0 | 0 | 0 | 6 | HOLD | No exit trigger |
| GOLDBEES | 77 | 6714 | 68.95 | 106.72 | 106.72 | 58.6075 | 85.376 | 0 | 0 | 0 | 2 | HOLD | No exit trigger |
| SILVERBEES | 85 | 4586 | 103.42 | 166.21 | 166.21 | 87.907 | 132.968 | 0 | 0 | 0 | 1 | HOLD | No exit trigger |
| HNGSNGBEES | 86 | 1164 | 413.85 | 522.02 | 531.78 | 351.7725 | 425.424 | 0 | 0 | 0 | 4 | HOLD | No exit trigger |
| MON100 | 87 | 2060 | 204.34 | 233.22 | 245.44 | 173.689 | 196.352 | 0 | 0 | 1 | 7 | SELL | Rotation |
| MONQ50 | 89 | 3686 | 99.5 | 99.92 | 100.42 | 84.575 | 80.336 | 0 | 0 | 0 | 3 | HOLD | No exit trigger |


Top-six entry checks (desired quantities for ALREADY_HELD are diagnostic only and were not executed):

| rank | symbol | price | dma200 | dma_pass | score | action | reason | trade_id | target_qty | affordable_qty | qty | cash_before | cash_after |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| 1 | SILVERBEES | 166.21 | 112.3062 | 1 | 58.11298 | ALREADY_HELD | No resizing; no DMA exit gate | 85 | 3,612 | 2,890 | 4586 | 480,466.347005 | 480,466.347005 |
| 2 | GOLDBEES | 106.72 | 84.93095 | 1 | 31.610441 | ALREADY_HELD | No resizing; no DMA exit gate | 77 | 5,625 | 4,502 | 6714 | 480,466.347005 | 480,466.347005 |
| 3 | MONQ50 | 99.92 | 83.30555 | 1 | 24.916613 | ALREADY_HELD | No resizing; no DMA exit gate | 89 | 6,008 | 4,808 | 3686 | 480,466.347005 | 480,466.347005 |
| 4 | HNGSNGBEES | 522.02 | 439.392 | 1 | 24.564793 | ALREADY_HELD | No resizing; no DMA exit gate | 86 | 1,150 | 920 | 1164 | 480,466.347005 | 480,466.347005 |
| 5 | PSUBNKBEES | 95.28 | 77.69175 | 1 | 22.136998 | BUY | Cash-limited | 90 | 6,301 | 5,042 | 5042 | 480,466.347005 | 64.587005 |
| 6 | MAFANG | 173.59 | 146.6136 | 1 | 20.741387 | ALREADY_HELD | No resizing; no DMA exit gate | 74 | 3,458 | 0 | 3843 | 64.587005 | 64.587005 |


Post-trade holdings (all prices are same-date in this completed run):

| symbol | trade_id | qty | entry_date | entry_price | close | value | weight_pct | peak_monthly | hard_stop | trail_stop | dma200 | below_dma |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| MAFANG | 74 | 3843 | 2024-12-02 | 113.69 | 173.59 | 667,106.37 | 18.519074 | 176.23 | 96.6365 | 140.984 | 146.6136 | 0 |
| GOLDBEES | 77 | 6714 | 2025-02-01 | 68.95 | 106.72 | 716,518.08 | 19.890758 | 106.72 | 58.6075 | 85.376 | 84.93095 | 0 |
| SILVERBEES | 85 | 4586 | 2025-07-01 | 103.42 | 166.21 | 762,239.06 | 21.159987 | 166.21 | 87.907 | 132.968 | 112.3062 | 0 |
| HNGSNGBEES | 86 | 1164 | 2025-08-01 | 413.85 | 522.02 | 607,631.28 | 16.868028 | 531.78 | 351.7725 | 425.424 | 439.392 | 0 |
| MONQ50 | 89 | 3686 | 2025-10-01 | 99.5 | 99.92 | 368,305.12 | 10.224261 | 100.42 | 84.575 | 80.336 | 83.30555 | 0 |
| PSUBNKBEES | 90 | 5042 | 2025-12-01 | 95.28 | 95.28 | 480,401.76 | 13.336098 | 95.28 | 80.988 | 76.224 | 77.69175 | 0 |

Ending cash **₹64.587005**; holdings **6**; portfolio **₹3,602,266.257000**. Snapshot return **3.226463%**, cumulative return **260.226626%**, monthly drawdown **0.000000%**.

Recorded sales: MON100 (Rotation). Recorded purchases: PSUBNKBEES.


### 2026-01-01 — 2026-01

Eligible ETFs: **46**. Ranked target list: **SILVERBEES, GOLDBEES, METALIETF, PSUBNKBEES, AUTOBEES, HNGSNGBEES**.

Beginning cash ₹64.587005; elapsed interest days 31; credited interest ₹0.274274. Sell proceeds ₹1,015,061.750000; purchase cost ₹1,014,890.970000. Post-exit sizing value ₹3,802,022.371280; one-sixth target ₹633,670.395213.


Existing-position exit checks (priority: SL, Trail, Rotation):

| symbol | trade_id | qty | entry_price | price | peak | sl_threshold | trail_threshold | sl_fired | trail_fired | rotation_fired | rank | action | reason |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| MAFANG | 74 | 3843 | 113.69 | 169.11 | 176.23 | 96.6365 | 140.984 | 0 | 0 | 1 | 12 | SELL | Rotation |
| GOLDBEES | 77 | 6714 | 68.95 | 110.52 | 110.52 | 58.6075 | 88.416 | 0 | 0 | 0 | 2 | HOLD | No exit trigger |
| SILVERBEES | 85 | 4586 | 103.42 | 214.95 | 214.95 | 87.907 | 171.96 | 0 | 0 | 0 | 1 | HOLD | No exit trigger |
| HNGSNGBEES | 86 | 1164 | 413.85 | 497.21 | 531.78 | 351.7725 | 425.424 | 0 | 0 | 0 | 6 | HOLD | No exit trigger |
| MONQ50 | 89 | 3686 | 99.5 | 99.07 | 100.42 | 84.575 | 80.336 | 0 | 0 | 1 | 7 | SELL | Rotation |
| PSUBNKBEES | 90 | 5042 | 95.28 | 95.27 | 95.28 | 80.988 | 76.224 | 0 | 0 | 0 | 4 | HOLD | No exit trigger |


Top-six entry checks (desired quantities for ALREADY_HELD are diagnostic only and were not executed):

| rank | symbol | price | dma200 | dma_pass | score | action | reason | trade_id | target_qty | affordable_qty | qty | cash_before | cash_after |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| 1 | SILVERBEES | 214.95 | 123.06495 | 1 | 82.659465 | ALREADY_HELD | No resizing; no DMA exit gate | 85 | 2,947 | 4,722 | 4586 | 1,015,126.61128 | 1,015,126.61128 |
| 2 | GOLDBEES | 110.52 | 89.0452 | 1 | 28.542961 | ALREADY_HELD | No resizing; no DMA exit gate | 77 | 5,733 | 9,185 | 6714 | 1,015,126.61128 | 1,015,126.61128 |
| 3 | METALIETF | 11.31 | 9.6352 | 1 | 15.929365 | BUY | Full target rounded down | 91 | 56,027 | 89,754 | 56027 | 1,015,126.61128 | 381,461.241279 |
| 4 | PSUBNKBEES | 95.27 | 80.65255 | 1 | 15.222455 | ALREADY_HELD | No resizing; no DMA exit gate | 90 | 6,651 | 4,004 | 5042 | 381,461.241279 | 381,461.241279 |
| 5 | AUTOBEES | 292.8 | 254.61505 | 1 | 12.764261 | BUY | Cash-limited | 92 | 2,164 | 1,302 | 1302 | 381,461.241279 | 235.641279 |
| 6 | HNGSNGBEES | 497.21 | 449.0488 | 1 | 12.346389 | ALREADY_HELD | No resizing; no DMA exit gate | 86 | 1,274 | 0 | 1164 | 235.641279 | 235.641279 |


Post-trade holdings (all prices are same-date in this completed run):

| symbol | trade_id | qty | entry_date | entry_price | close | value | weight_pct | peak_monthly | hard_stop | trail_stop | dma200 | below_dma |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| GOLDBEES | 77 | 6714 | 2025-02-01 | 68.95 | 110.52 | 742,031.28 | 19.516752 | 110.52 | 58.6075 | 88.416 | 89.0452 | 0 |
| SILVERBEES | 85 | 4586 | 2025-07-01 | 103.42 | 214.95 | 985,760.7 | 25.927272 | 214.95 | 87.907 | 171.96 | 123.06495 | 0 |
| HNGSNGBEES | 86 | 1164 | 2025-08-01 | 413.85 | 497.21 | 578,752.44 | 15.222226 | 531.78 | 351.7725 | 425.424 | 449.0488 | 0 |
| PSUBNKBEES | 90 | 5042 | 2025-12-01 | 95.28 | 95.27 | 480,351.34 | 12.634101 | 95.28 | 80.988 | 76.224 | 80.65255 | 0 |
| METALIETF | 91 | 56027 | 2026-01-01 | 11.31 | 11.31 | 633,665.37 | 16.666534 | 11.31 | 9.6135 | 9.048 | 9.6352 | 0 |
| AUTOBEES | 92 | 1302 | 2026-01-01 | 292.8 | 292.8 | 381,225.6 | 10.026916 | 292.8 | 248.88 | 234.24 | 254.61505 | 0 |

Ending cash **₹235.641279**; holdings **6**; portfolio **₹3,802,022.371280**. Snapshot return **5.545290%**, cumulative return **280.202237%**, monthly drawdown **0.000000%**.

Recorded sales: MAFANG (Rotation), MONQ50 (Rotation). Recorded purchases: METALIETF, AUTOBEES.


### 2026-02-01 — 2026-02

Eligible ETFs: **47**. Ranked target list: **SILVERBEES, GOLDBEES, HNGSNGBEES, PSUBNKBEES, METALIETF, MONQ50**.

Beginning cash ₹235.641279; elapsed interest days 31; credited interest ₹1.000668. Sell proceeds ₹351,487.920000; purchase cost ₹351,635.040000. Post-exit sizing value ₹4,089,892.241950; one-sixth target ₹681,648.706991.


Existing-position exit checks (priority: SL, Trail, Rotation):

| symbol | trade_id | qty | entry_price | price | peak | sl_threshold | trail_threshold | sl_fired | trail_fired | rotation_fired | rank | action | reason |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| GOLDBEES | 77 | 6714 | 68.95 | 122.31 | 122.31 | 58.6075 | 97.848 | 0 | 0 | 0 | 2 | HOLD | No exit trigger |
| SILVERBEES | 85 | 4586 | 103.42 | 252.5 | 252.5 | 87.907 | 202 | 0 | 0 | 0 | 1 | HOLD | No exit trigger |
| HNGSNGBEES | 86 | 1164 | 413.85 | 554.52 | 554.52 | 351.7725 | 443.616 | 0 | 0 | 0 | 3 | HOLD | No exit trigger |
| PSUBNKBEES | 90 | 5042 | 95.28 | 94.4 | 95.28 | 80.988 | 76.224 | 0 | 0 | 0 | 4 | HOLD | No exit trigger |
| METALIETF | 91 | 56027 | 11.31 | 11.38 | 11.38 | 9.6135 | 9.104 | 0 | 0 | 0 | 5 | HOLD | No exit trigger |
| AUTOBEES | 92 | 1302 | 292.8 | 269.96 | 292.8 | 248.88 | 234.24 | 0 | 0 | 1 | 11 | SELL | Rotation |


Top-six entry checks (desired quantities for ALREADY_HELD are diagnostic only and were not executed):

| rank | symbol | price | dma200 | dma_pass | score | action | reason | trade_id | target_qty | affordable_qty | qty | cash_before | cash_after |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| 1 | SILVERBEES | 252.5 | 140.64275 | 1 | 101.337015 | ALREADY_HELD | No resizing; no DMA exit gate | 85 | 2,699 | 1,392 | 4586 | 351,724.561947 | 351,724.561947 |
| 2 | GOLDBEES | 122.31 | 93.84275 | 1 | 37.611475 | ALREADY_HELD | No resizing; no DMA exit gate | 77 | 5,573 | 2,875 | 6714 | 351,724.561947 | 351,724.561947 |
| 3 | HNGSNGBEES | 554.52 | 462.3943 | 1 | 21.365478 | ALREADY_HELD | No resizing; no DMA exit gate | 86 | 1,229 | 634 | 1164 | 351,724.561947 | 351,724.561947 |
| 4 | PSUBNKBEES | 94.4 | 83.67595 | 1 | 14.072688 | ALREADY_HELD | No resizing; no DMA exit gate | 90 | 7,220 | 3,725 | 5042 | 351,724.561947 | 351,724.561947 |
| 5 | METALIETF | 11.38 | 9.91495 | 1 | 13.893858 | ALREADY_HELD | No resizing; no DMA exit gate | 91 | 59,898 | 30,907 | 56027 | 351,724.561947 | 351,724.561947 |
| 6 | MONQ50 | 99.36 | 86.8969 | 1 | 9.476202 | BUY | Cash-limited | 93 | 6,860 | 3,539 | 3539 | 351,724.561947 | 89.521947 |


Post-trade holdings (all prices are same-date in this completed run):

| symbol | trade_id | qty | entry_date | entry_price | close | value | weight_pct | peak_monthly | hard_stop | trail_stop | dma200 | below_dma |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| GOLDBEES | 77 | 6714 | 2025-02-01 | 68.95 | 122.31 | 821,189.34 | 20.078508 | 122.31 | 58.6075 | 97.848 | 93.84275 | 0 |
| SILVERBEES | 85 | 4586 | 2025-07-01 | 103.42 | 252.5 | 1,157,965 | 28.312849 | 252.5 | 87.907 | 202 | 140.64275 | 0 |
| HNGSNGBEES | 86 | 1164 | 2025-08-01 | 413.85 | 554.52 | 645,461.28 | 15.781865 | 554.52 | 351.7725 | 443.616 | 462.3943 | 0 |
| PSUBNKBEES | 90 | 5042 | 2025-12-01 | 95.28 | 94.4 | 475,964.8 | 11.637588 | 95.28 | 80.988 | 76.224 | 83.67595 | 0 |
| METALIETF | 91 | 56027 | 2026-01-01 | 11.31 | 11.38 | 637,587.26 | 15.589341 | 11.38 | 9.6135 | 9.104 | 9.91495 | 0 |
| MONQ50 | 93 | 3539 | 2026-02-01 | 99.36 | 99.36 | 351,635.04 | 8.59766 | 99.36 | 84.456 | 79.488 | 86.8969 | 0 |

Ending cash **₹89.521947**; holdings **6**; portfolio **₹4,089,892.241950**. Snapshot return **7.571493%**, cumulative return **308.989224%**, monthly drawdown **0.000000%**.

Recorded sales: AUTOBEES (Rotation). Recorded purchases: MONQ50.


### 2026-03-02 — 2026-03

Eligible ETFs: **48**. Ranked target list: **SILVERBEES, GOLDBEES, PSUBNKBEES, METALIETF, MOVALUE, CPSEETF**.

Beginning cash ₹89.521947; elapsed interest days 29; credited interest ₹0.355635. Sell proceeds ₹948,018.960000; purchase cost ₹948,045.760000. Post-exit sizing value ₹4,366,024.787580; one-sixth target ₹727,670.797930.


Existing-position exit checks (priority: SL, Trail, Rotation):

| symbol | trade_id | qty | entry_price | price | peak | sl_threshold | trail_threshold | sl_fired | trail_fired | rotation_fired | rank | action | reason |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| GOLDBEES | 77 | 6714 | 68.95 | 138.32 | 138.32 | 58.6075 | 110.656 | 0 | 0 | 0 | 2 | HOLD | No exit trigger |
| SILVERBEES | 85 | 4586 | 103.42 | 274.65 | 274.65 | 87.907 | 219.72 | 0 | 0 | 0 | 1 | HOLD | No exit trigger |
| HNGSNGBEES | 86 | 1164 | 413.85 | 517.83 | 554.52 | 351.7725 | 443.616 | 0 | 0 | 1 | 14 | SELL | Rotation |
| PSUBNKBEES | 90 | 5042 | 95.28 | 107.1 | 107.1 | 80.988 | 85.68 | 0 | 0 | 0 | 3 | HOLD | No exit trigger |
| METALIETF | 91 | 56027 | 11.31 | 12.31 | 12.31 | 9.6135 | 9.848 | 0 | 0 | 0 | 4 | HOLD | No exit trigger |
| MONQ50 | 93 | 3539 | 99.36 | 97.56 | 99.36 | 84.456 | 79.488 | 0 | 0 | 1 | 17 | SELL | Rotation |


Top-six entry checks (desired quantities for ALREADY_HELD are diagnostic only and were not executed):

| rank | symbol | price | dma200 | dma_pass | score | action | reason | trade_id | target_qty | affordable_qty | qty | cash_before | cash_after |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| 1 | SILVERBEES | 274.65 | 156.26625 | 1 | 98.7557 | ALREADY_HELD | No resizing; no DMA exit gate | 85 | 2,649 | 3,452 | 4586 | 948,108.837582 | 948,108.837582 |
| 2 | GOLDBEES | 138.32 | 98.90095 | 1 | 46.216541 | ALREADY_HELD | No resizing; no DMA exit gate | 77 | 5,260 | 6,854 | 6714 | 948,108.837582 | 948,108.837582 |
| 3 | PSUBNKBEES | 107.1 | 87.0073 | 1 | 28.971646 | ALREADY_HELD | No resizing; no DMA exit gate | 90 | 6,794 | 8,852 | 5042 | 948,108.837582 | 948,108.837582 |
| 4 | METALIETF | 12.31 | 10.27575 | 1 | 25.140639 | ALREADY_HELD | No resizing; no DMA exit gate | 91 | 59,112 | 77,019 | 56027 | 948,108.837582 | 948,108.837582 |
| 5 | MOVALUE | 125.18 | 109.46215 | 1 | 18.758662 | BUY | Full target rounded down | 94 | 5,812 | 7,573 | 5812 | 948,108.837582 | 220,562.677582 |
| 6 | CPSEETF | 102.32 | 93.14255 | 1 | 14.86817 | BUY | Cash-limited | 95 | 7,111 | 2,155 | 2155 | 220,562.677582 | 63.077582 |


Post-trade holdings (all prices are same-date in this completed run):

| symbol | trade_id | qty | entry_date | entry_price | close | value | weight_pct | peak_monthly | hard_stop | trail_stop | dma200 | below_dma |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| GOLDBEES | 77 | 6714 | 2025-02-01 | 68.95 | 138.32 | 928,680.48 | 21.270619 | 138.32 | 58.6075 | 110.656 | 98.90095 | 0 |
| SILVERBEES | 85 | 4586 | 2025-07-01 | 103.42 | 274.65 | 1,259,544.9 | 28.84878 | 274.65 | 87.907 | 219.72 | 156.26625 | 0 |
| PSUBNKBEES | 90 | 5042 | 2025-12-01 | 95.28 | 107.1 | 539,998.2 | 12.368189 | 107.1 | 80.988 | 85.68 | 87.0073 | 0 |
| METALIETF | 91 | 56027 | 2026-01-01 | 11.31 | 12.31 | 689,692.37 | 15.796804 | 12.31 | 9.6135 | 9.848 | 10.27575 | 0 |
| MOVALUE | 94 | 5812 | 2026-03-02 | 125.18 | 125.18 | 727,546.16 | 16.663812 | 125.18 | 106.403 | 100.144 | 109.46215 | 0 |
| CPSEETF | 95 | 2155 | 2026-03-02 | 102.32 | 102.32 | 220,499.6 | 5.050352 | 102.32 | 86.972 | 81.856 | 93.14255 | 0 |

Ending cash **₹63.077582**; holdings **6**; portfolio **₹4,366,024.787580**. Snapshot return **6.751585%**, cumulative return **336.602479%**, monthly drawdown **0.000000%**.

Recorded sales: HNGSNGBEES (Rotation), MONQ50 (Rotation). Recorded purchases: MOVALUE, CPSEETF.


### 2026-04-01 — 2026-04

Eligible ETFs: **48**. Ranked target list: **SILVERBEES, GOLDBEES, MONQ50, CPSEETF, MON100, METALIETF**.

Beginning cash ₹63.077582; elapsed interest days 30; credited interest ₹0.259223. Sell proceeds ₹1,090,793.040000; purchase cost ₹1,090,792.980000. Post-exit sizing value ₹3,810,986.236810; one-sixth target ₹635,164.372801.


Existing-position exit checks (priority: SL, Trail, Rotation):

| symbol | trade_id | qty | entry_price | price | peak | sl_threshold | trail_threshold | sl_fired | trail_fired | rotation_fired | rank | action | reason |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| GOLDBEES | 77 | 6714 | 68.95 | 123.37 | 138.32 | 58.6075 | 110.656 | 0 | 0 | 0 | 2 | HOLD | No exit trigger |
| SILVERBEES | 85 | 4586 | 103.42 | 224.81 | 274.65 | 87.907 | 219.72 | 0 | 0 | 0 | 1 | HOLD | No exit trigger |
| PSUBNKBEES | 90 | 5042 | 95.28 | 91.26 | 107.1 | 80.988 | 85.68 | 0 | 0 | 1 | 7 | SELL | Rotation |
| METALIETF | 91 | 56027 | 11.31 | 11.46 | 12.31 | 9.6135 | 9.848 | 0 | 0 | 0 | 6 | HOLD | No exit trigger |
| MOVALUE | 94 | 5812 | 125.18 | 108.51 | 125.18 | 106.403 | 100.144 | 0 | 0 | 1 | 14 | SELL | Rotation |
| CPSEETF | 95 | 2155 | 102.32 | 101.52 | 102.32 | 86.972 | 81.856 | 0 | 0 | 0 | 4 | HOLD | No exit trigger |


Top-six entry checks (desired quantities for ALREADY_HELD are diagnostic only and were not executed):

| rank | symbol | price | dma200 | dma_pass | score | action | reason | trade_id | target_qty | affordable_qty | qty | cash_before | cash_after |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| 1 | SILVERBEES | 224.81 | 169.2606 | 1 | 41.662614 | ALREADY_HELD | No resizing; no DMA exit gate | 85 | 2,825 | 4,852 | 4586 | 1,090,856.37681 | 1,090,856.37681 |
| 2 | GOLDBEES | 123.37 | 103.2542 | 1 | 22.385951 | ALREADY_HELD | No resizing; no DMA exit gate | 77 | 5,148 | 8,842 | 6714 | 1,090,856.37681 | 1,090,856.37681 |
| 3 | MONQ50 | 104.53 | 92.0603 | 1 | 11.824192 | BUY | Full target rounded down | 96 | 6,076 | 10,435 | 6076 | 1,090,856.37681 | 455,732.096805 |
| 4 | CPSEETF | 101.52 | 94.02125 | 1 | 9.780231 | ALREADY_HELD | No resizing; no DMA exit gate | 95 | 6,256 | 4,489 | 2155 | 455,732.096805 | 455,732.096805 |
| 5 | MON100 | 238.57 | 220.1208 | 1 | 9.660725 | BUY | Cash-limited | 97 | 2,662 | 1,910 | 1910 | 455,732.096805 | 63.396805 |
| 6 | METALIETF | 11.46 | 10.4941 | 1 | 8.66807 | ALREADY_HELD | No resizing; no DMA exit gate | 91 | 55,424 | 5 | 56027 | 63.396805 | 63.396805 |


Post-trade holdings (all prices are same-date in this completed run):

| symbol | trade_id | qty | entry_date | entry_price | close | value | weight_pct | peak_monthly | hard_stop | trail_stop | dma200 | below_dma |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| GOLDBEES | 77 | 6714 | 2025-02-01 | 68.95 | 123.37 | 828,306.18 | 21.734694 | 138.32 | 58.6075 | 110.656 | 103.2542 | 0 |
| SILVERBEES | 85 | 4586 | 2025-07-01 | 103.42 | 224.81 | 1,030,978.66 | 27.052805 | 274.65 | 87.907 | 219.72 | 169.2606 | 0 |
| METALIETF | 91 | 56027 | 2026-01-01 | 11.31 | 11.46 | 642,069.42 | 16.847855 | 12.31 | 9.6135 | 9.848 | 10.4941 | 0 |
| CPSEETF | 95 | 2155 | 2026-03-02 | 102.32 | 101.52 | 218,775.6 | 5.740656 | 102.32 | 86.972 | 81.856 | 94.02125 | 0 |
| MONQ50 | 96 | 6076 | 2026-04-01 | 104.53 | 104.53 | 635,124.28 | 16.665615 | 104.53 | 88.8505 | 83.624 | 92.0603 | 0 |
| MON100 | 97 | 1910 | 2026-04-01 | 238.57 | 238.57 | 455,668.7 | 11.956713 | 238.57 | 202.7845 | 190.856 | 220.1208 | 0 |

Ending cash **₹63.396805**; holdings **6**; portfolio **₹3,810,986.236810**. Snapshot return **-12.712675%**, cumulative return **281.098624%**, monthly drawdown **-12.712675%**.

Recorded sales: PSUBNKBEES (Rotation), MOVALUE (Rotation). Recorded purchases: MONQ50, MON100.


### 2026-05-04 — 2026-05

Eligible ETFs: **49**. Ranked target list: **MON100, MONQ50, SILVERBEES, METALIETF, MOCAPITAL, MODEFENCE**.

Beginning cash ₹63.396805; elapsed interest days 33; credited interest ₹0.286588. Sell proceeds ₹1,054,420.870000; purchase cost ₹1,054,432.920000. Post-exit sizing value ₹4,171,712.433390; one-sixth target ₹695,285.405566.


Existing-position exit checks (priority: SL, Trail, Rotation):

| symbol | trade_id | qty | entry_price | price | peak | sl_threshold | trail_threshold | sl_fired | trail_fired | rotation_fired | rank | action | reason |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| GOLDBEES | 77 | 6714 | 68.95 | 122.38 | 138.32 | 58.6075 | 110.656 | 0 | 0 | 1 | 10 | SELL | Rotation |
| SILVERBEES | 85 | 4586 | 103.42 | 230.36 | 274.65 | 87.907 | 219.72 | 0 | 0 | 0 | 3 | HOLD | No exit trigger |
| METALIETF | 91 | 56027 | 11.31 | 13.06 | 13.06 | 9.6135 | 10.448 | 0 | 0 | 0 | 4 | HOLD | No exit trigger |
| CPSEETF | 95 | 2155 | 102.32 | 108.01 | 108.01 | 86.972 | 86.408 | 0 | 0 | 1 | 8 | SELL | Rotation |
| MONQ50 | 96 | 6076 | 104.53 | 123.85 | 123.85 | 88.8505 | 99.08 | 0 | 0 | 0 | 2 | HOLD | No exit trigger |
| MON100 | 97 | 1910 | 238.57 | 301.87 | 301.87 | 202.7845 | 241.496 | 0 | 0 | 0 | 1 | HOLD | No exit trigger |


Top-six entry checks (desired quantities for ALREADY_HELD are diagnostic only and were not executed):

| rank | symbol | price | dma200 | dma_pass | score | action | reason | trade_id | target_qty | affordable_qty | qty | cash_before | cash_after |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| 1 | MON100 | 301.87 | 229.1269 | 1 | 34.31112 | ALREADY_HELD | No resizing; no DMA exit gate | 97 | 2,303 | 3,493 | 1910 | 1,054,484.55339 | 1,054,484.55339 |
| 2 | MONQ50 | 123.85 | 96.5532 | 1 | 30.763219 | ALREADY_HELD | No resizing; no DMA exit gate | 96 | 5,613 | 8,514 | 6076 | 1,054,484.55339 | 1,054,484.55339 |
| 3 | SILVERBEES | 230.36 | 181.822 | 1 | 30.021836 | ALREADY_HELD | No resizing; no DMA exit gate | 85 | 3,018 | 4,577 | 4586 | 1,054,484.55339 | 1,054,484.55339 |
| 4 | METALIETF | 13.06 | 10.81465 | 1 | 20.436831 | ALREADY_HELD | No resizing; no DMA exit gate | 91 | 53,237 | 80,741 | 56027 | 1,054,484.55339 | 1,054,484.55339 |
| 5 | MOCAPITAL | 52.96 | 46.12445 | 1 | 18.447414 | BUY | Full target rounded down | 98 | 13,128 | 19,910 | 13128 | 1,054,484.55339 | 359,225.673393 |
| 6 | MODEFENCE | 98.62 | 87.7529 | 1 | 16.213439 | BUY | Cash-limited | 99 | 7,050 | 3,642 | 3642 | 359,225.673393 | 51.633393 |


Post-trade holdings (all prices are same-date in this completed run):

| symbol | trade_id | qty | entry_date | entry_price | close | value | weight_pct | peak_monthly | hard_stop | trail_stop | dma200 | below_dma |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| SILVERBEES | 85 | 4586 | 2025-07-01 | 103.42 | 230.36 | 1,056,430.96 | 25.323676 | 274.65 | 87.907 | 219.72 | 181.822 | 0 |
| METALIETF | 91 | 56027 | 2026-01-01 | 11.31 | 13.06 | 731,712.62 | 17.539862 | 13.06 | 9.6135 | 10.448 | 10.81465 | 0 |
| MONQ50 | 96 | 6076 | 2026-04-01 | 104.53 | 123.85 | 752,512.6 | 18.038458 | 123.85 | 88.8505 | 99.08 | 96.5532 | 0 |
| MON100 | 97 | 1910 | 2026-04-01 | 238.57 | 301.87 | 576,571.7 | 13.820984 | 301.87 | 202.7845 | 241.496 | 229.1269 | 0 |
| MOCAPITAL | 98 | 13128 | 2026-05-04 | 52.96 | 52.96 | 695,258.88 | 16.666031 | 52.96 | 45.016 | 42.368 | 46.12445 | 0 |
| MODEFENCE | 99 | 3642 | 2026-05-04 | 98.62 | 98.62 | 359,174.04 | 8.609751 | 98.62 | 83.827 | 78.896 | 87.7529 | 0 |

Ending cash **₹51.633393**; holdings **6**; portfolio **₹4,171,712.433390**. Snapshot return **9.465429%**, cumulative return **317.171243%**, monthly drawdown **-4.450555%**.

Recorded sales: GOLDBEES (Rotation), CPSEETF (Rotation). Recorded purchases: MOCAPITAL, MODEFENCE.


### 2026-06-01 — 2026-06

Eligible ETFs: **49**. Ranked target list: **MON100, SILVERBEES, MONQ50, MAFANG, METALIETF, GOLDBEES**.

Beginning cash ₹51.633393; elapsed interest days 28; credited interest ₹0.198046. Sell proceeds ₹1,064,201.820000; purchase cost ₹1,064,193.230000. Post-exit sizing value ₹4,467,736.711440; one-sixth target ₹744,622.785240.


Existing-position exit checks (priority: SL, Trail, Rotation):

| symbol | trade_id | qty | entry_price | price | peak | sl_threshold | trail_threshold | sl_fired | trail_fired | rotation_fired | rank | action | reason |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| SILVERBEES | 85 | 4586 | 103.42 | 249.54 | 274.65 | 87.907 | 219.72 | 0 | 0 | 0 | 2 | HOLD | No exit trigger |
| METALIETF | 91 | 56027 | 11.31 | 13.56 | 13.56 | 9.6135 | 10.848 | 0 | 0 | 0 | 5 | HOLD | No exit trigger |
| MONQ50 | 96 | 6076 | 104.53 | 141.2 | 141.2 | 88.8505 | 112.96 | 0 | 0 | 0 | 3 | HOLD | No exit trigger |
| MON100 | 97 | 1910 | 238.57 | 335.83 | 335.83 | 202.7845 | 268.664 | 0 | 0 | 0 | 1 | HOLD | No exit trigger |
| MOCAPITAL | 98 | 13128 | 52.96 | 53.89 | 53.89 | 45.016 | 43.112 | 0 | 0 | 1 | 7 | SELL | Rotation |
| MODEFENCE | 99 | 3642 | 98.62 | 97.95 | 98.62 | 83.827 | 78.896 | 0 | 0 | 1 | 8 | SELL | Rotation |


Top-six entry checks (desired quantities for ALREADY_HELD are diagnostic only and were not executed):

| rank | symbol | price | dma200 | dma_pass | score | action | reason | trade_id | target_qty | affordable_qty | qty | cash_before | cash_after |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| 1 | MON100 | 335.83 | 241.10175 | 1 | 47.454727 | ALREADY_HELD | No resizing; no DMA exit gate | 97 | 2,217 | 3,169 | 1910 | 1,064,253.65144 | 1,064,253.65144 |
| 2 | SILVERBEES | 249.54 | 195.2345 | 1 | 47.305203 | ALREADY_HELD | No resizing; no DMA exit gate | 85 | 2,983 | 4,264 | 4586 | 1,064,253.65144 | 1,064,253.65144 |
| 3 | MONQ50 | 141.2 | 101.8886 | 1 | 46.737336 | ALREADY_HELD | No resizing; no DMA exit gate | 96 | 5,273 | 7,537 | 6076 | 1,064,253.65144 | 1,064,253.65144 |
| 4 | MAFANG | 201.4 | 168.31325 | 1 | 27.971832 | BUY | Full target rounded down | 100 | 3,697 | 5,284 | 3697 | 1,064,253.65144 | 319,677.851439 |
| 5 | METALIETF | 13.56 | 11.18615 | 1 | 23.156102 | ALREADY_HELD | No resizing; no DMA exit gate | 91 | 54,913 | 23,575 | 56027 | 319,677.851439 | 319,677.851439 |
| 6 | GOLDBEES | 127.49 | 111.83795 | 1 | 16.42123 | BUY | Cash-limited | 101 | 5,840 | 2,507 | 2507 | 319,677.851439 | 60.421439 |


Post-trade holdings (all prices are same-date in this completed run):

| symbol | trade_id | qty | entry_date | entry_price | close | value | weight_pct | peak_monthly | hard_stop | trail_stop | dma200 | below_dma |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| SILVERBEES | 85 | 4586 | 2025-07-01 | 103.42 | 249.54 | 1,144,390.44 | 25.614545 | 274.65 | 87.907 | 219.72 | 195.2345 | 0 |
| METALIETF | 91 | 56027 | 2026-01-01 | 11.31 | 13.56 | 759,726.12 | 17.00472 | 13.56 | 9.6135 | 10.848 | 11.18615 | 0 |
| MONQ50 | 96 | 6076 | 2026-04-01 | 104.53 | 141.2 | 857,931.2 | 19.202815 | 141.2 | 88.8505 | 112.96 | 101.8886 | 0 |
| MON100 | 97 | 1910 | 2026-04-01 | 238.57 | 335.83 | 641,435.3 | 14.357052 | 335.83 | 202.7845 | 268.664 | 241.10175 | 0 |
| MAFANG | 100 | 3697 | 2026-06-01 | 201.4 | 201.4 | 744,575.8 | 16.665615 | 201.4 | 171.19 | 161.12 | 168.31325 | 0 |
| GOLDBEES | 101 | 2507 | 2026-06-01 | 127.49 | 127.49 | 319,617.43 | 7.1539 | 127.49 | 108.3665 | 101.992 | 111.83795 | 0 |

Ending cash **₹60.421439**; holdings **6**; portfolio **₹4,467,736.711440**. Snapshot return **7.095990%**, cumulative return **346.773671%**, monthly drawdown **0.000000%**.

Recorded sales: MOCAPITAL (Rotation), MODEFENCE (Rotation). Recorded purchases: MAFANG, GOLDBEES.


### 2026-07-01 — 2026-07

Eligible ETFs: **49**. Ranked target list: **MONQ50, MON100, MODEFENCE, MOCAPITAL, MAFANG, SILVERBEES**.

Beginning cash ₹60.421439; elapsed interest days 30; credited interest ₹0.248307. Sell proceeds ₹1,955,079.070000; purchase cost ₹1,954,985.740000. Post-exit sizing value ₹4,156,441.229750; one-sixth target ₹692,740.204958.


Existing-position exit checks (priority: SL, Trail, Rotation):

| symbol | trade_id | qty | entry_price | price | peak | sl_threshold | trail_threshold | sl_fired | trail_fired | rotation_fired | rank | action | reason |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| SILVERBEES | 85 | 4586 | 103.42 | 211.34 | 274.65 | 87.907 | 219.72 | 0 | 1 | 0 | 6 | SELL | Trail |
| METALIETF | 91 | 56027 | 11.31 | 12.43 | 13.56 | 9.6135 | 10.848 | 0 | 0 | 1 | 7 | SELL | Rotation |
| MONQ50 | 96 | 6076 | 104.53 | 145.03 | 145.03 | 88.8505 | 116.024 | 0 | 0 | 0 | 1 | HOLD | No exit trigger |
| MON100 | 97 | 1910 | 238.57 | 329.91 | 335.83 | 202.7845 | 268.664 | 0 | 0 | 0 | 2 | HOLD | No exit trigger |
| MAFANG | 100 | 3697 | 201.4 | 186.63 | 201.4 | 171.19 | 161.12 | 0 | 0 | 0 | 5 | HOLD | No exit trigger |
| GOLDBEES | 101 | 2507 | 127.49 | 115.46 | 127.49 | 108.3665 | 101.992 | 0 | 0 | 1 | 26 | SELL | Rotation |


Top-six entry checks (desired quantities for ALREADY_HELD are diagnostic only and were not executed):

| rank | symbol | price | dma200 | dma_pass | score | action | reason | trade_id | target_qty | affordable_qty | qty | cash_before | cash_after |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| 1 | MONQ50 | 145.03 | 108.41505 | 1 | 47.31853 | ALREADY_HELD | No resizing; no DMA exit gate | 96 | 4,776 | 13,480 | 6076 | 1,955,139.73975 | 1,955,139.73975 |
| 2 | MON100 | 329.91 | 254.47415 | 1 | 39.972086 | ALREADY_HELD | No resizing; no DMA exit gate | 97 | 2,099 | 5,926 | 1910 | 1,955,139.73975 | 1,955,139.73975 |
| 3 | MODEFENCE | 104.77 | 90.6362 | 1 | 18.789211 | BUY | Full target rounded down | 102 | 6,612 | 18,661 | 6612 | 1,955,139.73975 | 1,262,400.49975 |
| 4 | MOCAPITAL | 55.7 | 48.20365 | 1 | 18.084457 | BUY | Full target rounded down | 103 | 12,436 | 22,664 | 12436 | 1,262,400.49975 | 569,715.299747 |
| 5 | MAFANG | 186.63 | 172.13325 | 1 | 14.612529 | ALREADY_HELD | No resizing; no DMA exit gate | 100 | 3,711 | 3,052 | 3697 | 569,715.299747 | 569,715.299747 |
| 6 | SILVERBEES | 211.34 | 207.2958 | 1 | 12.85483 | BUY | Cash-limited | 104 | 3,277 | 2,695 | 2695 | 569,715.299747 | 153.999747 |


Post-trade holdings (all prices are same-date in this completed run):

| symbol | trade_id | qty | entry_date | entry_price | close | value | weight_pct | peak_monthly | hard_stop | trail_stop | dma200 | below_dma |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| MONQ50 | 96 | 6076 | 2026-04-01 | 104.53 | 145.03 | 881,202.28 | 21.200884 | 145.03 | 88.8505 | 116.024 | 108.41505 | 0 |
| MON100 | 97 | 1910 | 2026-04-01 | 238.57 | 329.91 | 630,128.1 | 15.160279 | 335.83 | 202.7845 | 268.664 | 254.47415 | 0 |
| MAFANG | 100 | 3697 | 2026-06-01 | 201.4 | 186.63 | 689,971.11 | 16.600045 | 201.4 | 171.19 | 161.12 | 172.13325 | 0 |
| MODEFENCE | 102 | 6612 | 2026-07-01 | 104.77 | 104.77 | 692,739.24 | 16.666643 | 104.77 | 89.0545 | 83.816 | 90.6362 | 0 |
| MOCAPITAL | 103 | 12436 | 2026-07-01 | 55.7 | 55.7 | 692,685.2 | 16.665343 | 55.7 | 47.345 | 44.56 | 48.20365 | 0 |
| SILVERBEES | 104 | 2695 | 2026-07-01 | 211.34 | 211.34 | 569,561.3 | 13.7031 | 211.34 | 179.639 | 169.072 | 207.2958 | 0 |

Ending cash **₹153.999747**; holdings **6**; portfolio **₹4,156,441.229750**. Snapshot return **-6.967633%**, cumulative return **315.644123%**, monthly drawdown **-6.967633%**.

Recorded sales: SILVERBEES (Trail), METALIETF (Rotation), GOLDBEES (Rotation). Recorded purchases: MODEFENCE, MOCAPITAL, SILVERBEES.


### 2026-08-03 — 2026-08

Eligible ETFs: **51**. Ranked target list: **MONQ50, MON100, PHARMABEES, AUTOBEES, MAFANG, EVINDIA**.

Beginning cash ₹153.999747; elapsed interest days 33; credited interest ₹0.696163. Sell proceeds ₹1,893,409.870000; purchase cost ₹1,893,557.810000. Post-exit sizing value ₹4,056,909.085910; one-sixth target ₹676,151.514318.


Existing-position exit checks (priority: SL, Trail, Rotation):

| symbol | trade_id | qty | entry_price | price | peak | sl_threshold | trail_threshold | sl_fired | trail_fired | rotation_fired | rank | action | reason |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| MONQ50 | 96 | 6076 | 104.53 | 140.56 | 145.03 | 88.8505 | 116.024 | 0 | 0 | 0 | 1 | HOLD | No exit trigger |
| MON100 | 97 | 1910 | 238.57 | 315.45 | 335.83 | 202.7845 | 268.664 | 0 | 0 | 0 | 2 | HOLD | No exit trigger |
| MAFANG | 100 | 3697 | 201.4 | 191.18 | 201.4 | 171.19 | 161.12 | 0 | 0 | 0 | 5 | HOLD | No exit trigger |
| MODEFENCE | 102 | 6612 | 104.77 | 102.98 | 104.77 | 89.0545 | 83.816 | 0 | 0 | 1 | 12 | SELL | Rotation |
| MOCAPITAL | 103 | 12436 | 55.7 | 52.76 | 55.7 | 47.345 | 44.56 | 0 | 0 | 1 | 21 | SELL | Rotation |
| SILVERBEES | 104 | 2695 | 211.34 | 206.45 | 211.34 | 179.639 | 169.072 | 0 | 0 | 1 | 48 | SELL | Rotation |


Top-six entry checks (desired quantities for ALREADY_HELD are diagnostic only and were not executed):

| rank | symbol | price | dma200 | dma_pass | score | action | reason | trade_id | target_qty | affordable_qty | qty | cash_before | cash_after |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| 1 | MONQ50 | 140.56 | 114.06405 | 1 | 28.875217 | ALREADY_HELD | No resizing; no DMA exit gate | 96 | 4,810 | 13,471 | 6076 | 1,893,564.56591 | 1,893,564.56591 |
| 2 | MON100 | 315.45 | 266.7133 | 1 | 19.809779 | ALREADY_HELD | No resizing; no DMA exit gate | 97 | 2,143 | 6,002 | 1910 | 1,893,564.56591 | 1,893,564.56591 |
| 3 | PHARMABEES | 27.23 | 23.88555 | 1 | 15.123329 | BUY | Full target rounded down | 105 | 24,831 | 69,539 | 24831 | 1,893,564.56591 | 1,217,416.43591 |
| 4 | AUTOBEES | 299.32 | 276.55635 | 1 | 11.917373 | BUY | Full target rounded down | 106 | 2,258 | 4,067 | 2258 | 1,217,416.43591 | 541,551.87591 |
| 5 | MAFANG | 191.18 | 175.08875 | 1 | 10.615441 | ALREADY_HELD | No resizing; no DMA exit gate | 100 | 3,536 | 2,832 | 3697 | 541,551.87591 | 541,551.87591 |
| 6 | EVINDIA | 33.12 | 30.56765 | 1 | 9.954973 | BUY | Cash-limited | 107 | 20,415 | 16,351 | 16351 | 541,551.87591 | 6.75591 |


Post-trade holdings (all prices are same-date in this completed run):

| symbol | trade_id | qty | entry_date | entry_price | close | value | weight_pct | peak_monthly | hard_stop | trail_stop | dma200 | below_dma |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| MONQ50 | 96 | 6076 | 2026-04-01 | 104.53 | 140.56 | 854,042.56 | 21.051558 | 145.03 | 88.8505 | 116.024 | 114.06405 | 0 |
| MON100 | 97 | 1910 | 2026-04-01 | 238.57 | 315.45 | 602,509.5 | 14.851442 | 335.83 | 202.7845 | 268.664 | 266.7133 | 0 |
| MAFANG | 100 | 3697 | 2026-06-01 | 201.4 | 191.18 | 706,792.46 | 17.421945 | 201.4 | 171.19 | 161.12 | 175.08875 | 0 |
| PHARMABEES | 105 | 24831 | 2026-08-03 | 27.23 | 27.23 | 676,148.13 | 16.666583 | 27.23 | 23.1455 | 21.784 | 23.88555 | 0 |
| AUTOBEES | 106 | 2258 | 2026-08-03 | 299.32 | 299.32 | 675,864.56 | 16.659593 | 299.32 | 254.422 | 239.456 | 276.55635 | 0 |
| EVINDIA | 107 | 16351 | 2026-08-03 | 33.12 | 33.12 | 541,545.12 | 13.348712 | 33.12 | 28.152 | 26.496 | 30.56765 | 0 |

Ending cash **₹6.755910**; holdings **6**; portfolio **₹4,056,909.085910**. Snapshot return **-2.394648%**, cumulative return **305.690909%**, monthly drawdown **-9.195431%**.

Recorded sales: MODEFENCE (Rotation), MOCAPITAL (Rotation), SILVERBEES (Rotation). Recorded purchases: PHARMABEES, AUTOBEES, EVINDIA.


## Appendix E — Every purchase and every closed trade

Entry IDs are assigned at purchase, including episodes still open at the end. There are 107 IDs. The 101 closed IDs therefore have gaps where an episode remains open; closed-trade row order is not the trade-ID sequence. Re-entry assigns a new ID and resets entry cost/peak. Quantities do not change within an episode.


### All 107 entries

| trade_id | symbol | category | entry_date | entry_price | qty | cost | rank | momentum_score | dma200 | price_date | target_allocation | target_qty | affordable_qty | cash_limited | cash_before | cash_after |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| 1 | BANKBEES | Banking_Finance | 2021-01-01 | 313.65 | 531 | 166,548.15 | 1 | 28.338408 | 232.28315 | 2021-01-01 | 166,666.666667 | 531 | 3188 | 0 | 1,000,000 | 833,451.85 |
| 2 | MID150BEES | Broad_Equity | 2021-01-01 | 80.37 | 2073 | 166,607.01 | 2 | 24.701078 | 61.0684 | 2021-01-01 | 166,666.666667 | 2073 | 10370 | 0 | 833,451.85 | 666,844.84 |
| 3 | MOM100 | Broad_Equity | 2021-01-01 | 21.95 | 7593 | 166,666.35 | 3 | 24.128282 | 16.7647 | 2021-01-01 | 166,666.666667 | 7593 | 30380 | 0 | 666,844.84 | 500,178.49 |
| 4 | NIFTYBEES | Broad_Equity | 2021-01-01 | 149.57 | 1114 | 166,620.98 | 4 | 21.826057 | 117.3011 | 2021-01-01 | 166,666.666667 | 1114 | 3344 | 0 | 500,178.49 | 333,557.51 |
| 5 | MOM50 | Factor | 2021-01-01 | 136.58 | 1220 | 166,627.6 | 5 | 20.879237 | 108.1371 | 2021-01-01 | 166,666.666667 | 1220 | 2442 | 0 | 333,557.51 | 166,929.91 |
| 6 | PSUBNKBEES | Banking_Finance | 2021-01-01 | 19.89 | 8379 | 166,658.31 | 6 | 20.612037 | 15.55035 | 2021-01-01 | 166,666.666667 | 8379 | 8392 | 0 | 166,929.91 | 271.6 |
| 7 | ICICIB22 | Sector | 2021-02-01 | 33.9 | 5018 | 170,110.2 | 4 | 25.913672 | 26.8724 | 2021-02-01 | 173,061.903895 | 5105 | 5018 | 1 | 170,133.35337 | 23.15337 |
| 8 | CPSEETF | Sector | 2021-03-01 | 24.15 | 7289 | 176,029.35 | 5 | 27.521989 | 18.56655 | 2021-03-01 | 191,667.288696 | 7936 | 7289 | 1 | 176,046.382177 | 17.032177 |
| 9 | DIVOPPBEES | Thematic | 2021-04-01 | 37.99 | 4392 | 166,852.08 | 6 | 28.375863 | 31.2121 | 2021-04-01 | 186,160.684084 | 4900 | 4392 | 1 | 166,862.314506 | 10.234506 |
| 10 | CPSEETF | Sector | 2021-05-03 | 23.13 | 7491 | 173,266.83 | 4 | 24.622041 | 19.66 | 2021-05-03 | 181,317.881562 | 7839 | 7491 | 1 | 173,286.199369 | 19.369369 |
| 11 | SELECTIPO | Thematic | 2021-06-01 | 197.55 | 846 | 167,127.3 | 4 | 23.892507 | 164.5005 | 2021-06-01 | 196,781.589386 | 996 | 846 | 1 | 167,178.966316 | 51.666316 |
| 12 | ITBEES | Sector | 2021-08-02 | 31.33 | 6218 | 194,809.94 | 5 | 26.366588 | 25.7364 | 2021-08-02 | 210,193.062676 | 6709 | 6218 | 1 | 194,818.106057 | 8.166057 |
| 13 | DIVOPPBEES | Thematic | 2021-09-01 | 44.03 | 4805 | 211,564.15 | 3 | 19.714037 | 37.17485 | 2021-09-01 | 211,573.546603 | 4805 | 13620 | 0 | 599,714.509616 | 388,150.359616 |
| 14 | MOM50 | Factor | 2021-09-01 | 169.99 | 1244 | 211,467.56 | 5 | 17.677415 | 146.3732 | 2021-09-01 | 211,573.546603 | 1244 | 2283 | 0 | 388,150.359616 | 176,682.799616 |
| 15 | JUNIORBEES | Broad_Equity | 2021-09-01 | 438.14 | 403 | 176,570.42 | 6 | 17.656834 | 371.6105 | 2021-09-01 | 211,573.546603 | 482 | 403 | 1 | 176,682.799616 | 112.379616 |
| 16 | CPSEETF | Sector | 2021-10-01 | 30.58 | 7171 | 219,289.18 | 1 | 32.651358 | 24.15645 | 2021-10-01 | 219,319.486908 | 7171 | 20075 | 0 | 613,896.76145 | 394,607.58145 |
| 17 | ICICIB22 | Sector | 2021-10-01 | 45.41 | 4829 | 219,284.89 | 3 | 28.588432 | 37.787 | 2021-10-01 | 219,319.486908 | 4829 | 8689 | 0 | 394,607.58145 | 175,322.69145 |
| 18 | SELECTIPO | Thematic | 2021-10-01 | 244.25 | 717 | 175,127.25 | 4 | 27.836467 | 193.62375 | 2021-10-01 | 219,319.486908 | 897 | 717 | 1 | 175,322.69145 | 195.44145 |
| 19 | PSUBNKBEES | Banking_Finance | 2021-11-01 | 31.26 | 7180 | 224,446.8 | 1 | 38.92459 | 25.5066 | 2021-11-01 | 224,458.336901 | 7180 | 7751 | 0 | 242,322.671407 | 17,875.871407 |
| 20 | MON100 | International | 2021-12-01 | 120.9 | 1790 | 216,411 | 5 | 16.39142 | 105.6401 | 2021-12-01 | 216,521.197315 | 1790 | 1894 | 0 | 229,073.213892 | 12,662.213892 |
| 21 | MID150BEES | Broad_Equity | 2022-01-03 | 118.59 | 1823 | 216,189.57 | 3 | 13.587959 | 106.39315 | 2022-01-03 | 222,773.487339 | 1878 | 1823 | 1 | 216,200.654037 | 11.084037 |
| 22 | PSUBNKBEES | Banking_Finance | 2022-02-01 | 32.39 | 6866 | 222,389.74 | 3 | 19.599249 | 27.3733 | 2022-02-01 | 222,401.364678 | 6866 | 20599 | 0 | 667,205.238069 | 444,815.498069 |
| 23 | ICICIB22 | Sector | 2022-02-01 | 48.3 | 4604 | 222,373.2 | 4 | 16.693167 | 42.3634 | 2022-02-01 | 222,401.364678 | 4604 | 9209 | 0 | 444,815.498069 | 222,442.298069 |
| 24 | DIVOPPBEES | Thematic | 2022-02-01 | 45.92 | 4843 | 222,390.56 | 6 | 9.857861 | 42.74595 | 2022-02-01 | 222,401.364678 | 4843 | 4844 | 0 | 222,442.298069 | 51.738069 |
| 25 | GOLDBEES | Gold_Silver | 2022-03-02 | 44.39 | 4435 | 196,869.65 | 4 | 8.073034 | 41.51365 | 2022-03-02 | 209,852.098934 | 4727 | 4435 | 1 | 196,881.253604 | 11.603604 |
| 26 | JUNIORBEES | Broad_Equity | 2022-05-02 | 446.39 | 485 | 216,499.15 | 4 | 5.982428 | 437.96305 | 2022-05-02 | 216,932.621795 | 485 | 943 | 0 | 421,286.960768 | 204,787.810768 |
| 27 | CONSUMBEES | Sector | 2022-05-02 | 76.7 | 2669 | 204,712.3 | 6 | 5.406315 | 75.235 | 2022-05-02 | 216,932.621795 | 2828 | 2669 | 1 | 204,787.810768 | 75.510768 |
| 28 | PSUBNKBEES | Banking_Finance | 2022-08-01 | 31.48 | 6750 | 212,490 | 3 | 8.84298 | 29.48645 | 2022-08-01 | 212,519.890103 | 6750 | 18113 | 0 | 570,204.820619 | 357,714.820619 |
| 29 | BANKBEES | Banking_Finance | 2022-08-01 | 382.53 | 555 | 212,304.15 | 5 | 6.632444 | 366.88065 | 2022-08-01 | 212,519.890103 | 555 | 935 | 0 | 357,714.820619 | 145,410.670619 |
| 30 | MOM100 | Broad_Equity | 2022-08-01 | 32.02 | 4541 | 145,402.82 | 6 | 5.786058 | 31.10515 | 2022-08-01 | 212,519.890103 | 6637 | 4541 | 1 | 145,410.670619 | 7.850619 |
| 31 | SELECTIPO | Thematic | 2022-09-01 | 305.85 | 729 | 222,964.65 | 1 | 19.150571 | 275.83925 | 2022-09-01 | 223,014.167326 | 729 | 1217 | 0 | 372,401.283958 | 149,436.633958 |
| 32 | FMCGIETF | Sector | 2022-09-01 | 44.27 | 3375 | 149,411.25 | 5 | 14.704247 | 38.6468 | 2022-09-01 | 223,014.167326 | 5037 | 3375 | 1 | 149,436.633958 | 25.383958 |
| 33 | BANKBEES | Banking_Finance | 2022-11-01 | 417.4 | 556 | 232,074.4 | 5 | 10.227209 | 373.39815 | 2022-11-01 | 240,340.527752 | 575 | 556 | 1 | 232,442.116512 | 367.716512 |
| 34 | NIFTYBEES | Broad_Equity | 2022-12-01 | 205.54 | 1122 | 230,615.88 | 6 | 8.960739 | 185.70795 | 2022-12-01 | 245,942.232946 | 1196 | 1122 | 1 | 230,733.227676 | 117.347676 |
| 35 | GOLDBEES | Gold_Silver | 2023-01-02 | 47.17 | 5252 | 247,736.84 | 5 | 8.480234 | 44.27185 | 2023-01-02 | 247,747.412013 | 5252 | 7977 | 0 | 376,293.592077 | 128,556.752077 |
| 36 | MOM100 | Broad_Equity | 2023-01-02 | 33.77 | 3806 | 128,528.62 | 6 | 8.177599 | 31.70915 | 2023-01-02 | 247,747.412013 | 7336 | 3806 | 1 | 128,556.752077 | 28.132077 |
| 37 | HNGSNGBEES | International | 2023-02-01 | 317.83 | 747 | 237,419.01 | 1 | 19.694691 | 281.56985 | 2023-02-01 | 237,476.211281 | 747 | 1954 | 0 | 621,300.367688 | 383,881.357688 |
| 38 | DIVOPPBEES | Thematic | 2023-02-01 | 49.48 | 4799 | 237,454.52 | 4 | 6.967406 | 45.5422 | 2023-02-01 | 237,476.211281 | 4799 | 7758 | 0 | 383,881.357688 | 146,426.837688 |
| 39 | FMCGIETF | Sector | 2023-02-01 | 45.85 | 3193 | 146,399.05 | 5 | 6.545955 | 42.91575 | 2023-02-01 | 237,476.211281 | 5179 | 3193 | 1 | 146,426.837688 | 27.787688 |
| 40 | MAFANG | International | 2023-03-01 | 45.39 | 5149 | 233,713.11 | 2 | 8.873151 | 40.3777 | 2023-03-01 | 233,756.149045 | 5149 | 9977 | 0 | 452,889.754271 | 219,176.644271 |
| 41 | CPSEETF | Sector | 2023-03-01 | 39.5 | 5548 | 219,146 | 4 | 8.003577 | 36.34495 | 2023-03-01 | 233,756.149045 | 5917 | 5548 | 1 | 219,176.644271 | 30.644271 |
| 42 | SILVERBEES | Gold_Silver | 2023-04-03 | 70.39 | 3432 | 241,578.48 | 2 | 12.440317 | 61.17655 | 2023-04-03 | 241,613.885467 | 3432 | 5978 | 0 | 420,816.2528 | 179,237.7728 |
| 43 | MON100 | International | 2023-04-03 | 104.68 | 1712 | 179,212.16 | 4 | 10.750938 | 95.002 | 2023-04-03 | 241,613.885467 | 2308 | 1712 | 1 | 179,237.7728 | 25.6128 |
| 44 | ICICIB22 | Sector | 2023-05-02 | 62.89 | 3979 | 250,239.31 | 4 | 12.663236 | 55.7479 | 2023-05-02 | 250,246.412425 | 3979 | 7146 | 0 | 449,454.154549 | 199,214.844549 |
| 45 | FMCGIETF | Sector | 2023-05-02 | 49.12 | 4055 | 199,181.6 | 5 | 11.908258 | 45.38825 | 2023-05-02 | 250,246.412425 | 5094 | 4055 | 1 | 199,214.844549 | 33.244549 |
| 46 | MON100 | International | 2023-06-01 | 114 | 2256 | 257,184 | 2 | 16.725224 | 97.33775 | 2023-06-01 | 257,215.445195 | 2256 | 4147 | 0 | 472,765.541171 | 215,581.541171 |
| 47 | AUTOBEES | Sector | 2023-06-01 | 144.05 | 1496 | 215,498.8 | 5 | 12.684588 | 131.14435 | 2023-06-01 | 257,215.445195 | 1785 | 1496 | 1 | 215,581.541171 | 82.741171 |
| 48 | MOM100 | Broad_Equity | 2023-07-03 | 38.11 | 5781 | 220,313.91 | 6 | 19.709395 | 33.5819 | 2023-07-03 | 271,973.743979 | 7136 | 5781 | 1 | 220,350.703872 | 36.793872 |
| 49 | CPSEETF | Sector | 2023-08-01 | 47.95 | 4966 | 238,119.7 | 3 | 20.448019 | 40.30055 | 2023-08-01 | 287,015.93834 | 5985 | 4966 | 1 | 238,125.340039 | 5.640039 |
| 50 | MID150BEES | Broad_Equity | 2023-09-01 | 151.19 | 1902 | 287,563.38 | 4 | 20.593927 | 126.9156 | 2023-09-01 | 287,597.647332 | 1902 | 3743 | 0 | 565,959.87399 | 278,396.49399 |
| 51 | PHARMABEES | Sector | 2023-09-01 | 15.25 | 18255 | 278,388.75 | 6 | 17.749296 | 13.16545 | 2023-09-01 | 287,597.647332 | 18858 | 18255 | 1 | 278,396.49399 | 7.74399 |
| 52 | MOVALUE | Factor | 2023-10-03 | 64.39 | 4692 | 302,117.88 | 3 | 23.986867 | 52.83495 | 2023-10-03 | 302,144.149656 | 4692 | 9340 | 0 | 601,407.187936 | 299,289.307936 |
| 53 | ICICIB22 | Sector | 2023-10-03 | 75.73 | 3952 | 299,284.96 | 5 | 23.055818 | 63.6924 | 2023-10-03 | 302,144.149656 | 3989 | 3952 | 1 | 299,289.307936 | 4.347936 |
| 54 | MAFANG | International | 2023-11-01 | 60.59 | 4678 | 283,440.02 | 4 | 12.231013 | 55.40275 | 2023-11-01 | 290,681.042535 | 4797 | 4678 | 1 | 283,440.405209 | 0.385209 |
| 55 | MID150BEES | Broad_Equity | 2023-12-01 | 165.08 | 1945 | 321,080.6 | 6 | 19.24256 | 137.22575 | 2023-12-01 | 321,229.689465 | 1945 | 2333 | 0 | 385,155.386792 | 64,074.786792 |
| 56 | PSUBNKBEES | Banking_Finance | 2024-01-01 | 64.02 | 5483 | 351,021.66 | 5 | 26.714073 | 50.624 | 2024-01-01 | 351,055.122534 | 5483 | 6337 | 0 | 405,752.735202 | 54,731.075202 |
| 57 | DIVOPPBEES | Thematic | 2024-02-01 | 71.72 | 5240 | 375,812.8 | 6 | 26.706288 | 57.8346 | 2024-02-01 | 375,815.984139 | 5240 | 5636 | 0 | 404,222.974836 | 28,410.174836 |
| 58 | MAFANG | International | 2024-03-01 | 83.45 | 4788 | 399,558.6 | 5 | 32.83809 | 66.6557 | 2024-03-01 | 399,587.891196 | 4788 | 8613 | 0 | 718,779.427174 | 319,220.827174 |
| 59 | JUNIORBEES | Broad_Equity | 2024-03-01 | 632.47 | 504 | 318,764.88 | 6 | 28.949736 | 505.92185 | 2024-03-01 | 399,587.891196 | 631 | 504 | 1 | 319,220.827174 | 455.947174 |
| 60 | AUTOBEES | Sector | 2024-04-01 | 217.5 | 1860 | 404,550 | 5 | 27.738546 | 175.5677 | 2024-04-01 | 404,609.012231 | 1860 | 1861 | 0 | 404,984.603388 | 434.603388 |
| 61 | ICICIB22 | Sector | 2024-06-03 | 115.85 | 3913 | 453,321.05 | 5 | 33.356052 | 89.78815 | 2024-06-03 | 461,594.138694 | 3984 | 3913 | 1 | 453,431.042165 | 109.992165 |
| 62 | SELECTIPO | Thematic | 2024-07-01 | 322.5 | 1399 | 451,177.5 | 1 | 47.158495 | 241.182 | 2024-07-01 | 451,409.634009 | 1399 | 2739 | 0 | 883,580.444053 | 432,402.944053 |
| 63 | HDFCSML250 | Broad_Equity | 2024-07-01 | 174.56 | 2477 | 432,385.12 | 6 | 28.226466 | 143.45455 | 2024-07-01 | 451,409.634009 | 2585 | 2477 | 1 | 432,402.944053 | 17.824053 |
| 64 | ICICIB22 | Sector | 2024-08-01 | 121.11 | 3660 | 443,262.6 | 6 | 24.537255 | 98.0832 | 2024-08-01 | 477,990.018291 | 3946 | 3660 | 1 | 443,351.359744 | 88.759744 |
| 65 | PHARMABEES | Sector | 2024-09-02 | 23.5 | 19955 | 468,942.5 | 2 | 24.589336 | 19.2224 | 2024-09-02 | 468,946.501471 | 19955 | 39581 | 0 | 930,156.348828 | 461,213.848828 |
| 66 | ITBEES | Sector | 2024-09-02 | 45.98 | 10030 | 461,179.4 | 3 | 24.518326 | 38.30095 | 2024-09-02 | 468,946.501471 | 10198 | 10030 | 1 | 461,213.848828 | 34.448828 |
| 67 | HNGSNGBEES | International | 2024-10-01 | 380.77 | 1250 | 475,962.5 | 1 | 37.860058 | 273.7071 | 2024-10-01 | 476,186.110947 | 1250 | 2557 | 0 | 973,979.20568 | 498,016.70568 |
| 68 | CONSUMBEES | Sector | 2024-10-01 | 141.51 | 3365 | 476,181.15 | 5 | 22.836896 | 117.6018 | 2024-10-01 | 476,186.110947 | 3365 | 3519 | 0 | 498,016.70568 | 21,835.55568 |
| 69 | SILVERBEES | Gold_Silver | 2024-11-01 | 92.93 | 4700 | 436,771 | 1 | 16.186432 | 81.1844 | 2024-11-01 | 436,834.970335 | 4700 | 18712 | 0 | 1,738,961.02201 | 1,302,190.02201 |
| 70 | MON100 | International | 2024-11-01 | 165.97 | 2632 | 436,833.04 | 3 | 14.460856 | 153.28035 | 2024-11-01 | 436,834.970335 | 2632 | 7845 | 0 | 1,302,190.02201 | 865,356.982012 |
| 71 | ITBEES | Sector | 2024-11-01 | 43.74 | 9987 | 436,831.38 | 4 | 13.458578 | 40.34485 | 2024-11-01 | 436,834.970335 | 9987 | 19784 | 0 | 865,356.982012 | 428,525.602012 |
| 72 | GOLDBEES | Gold_Silver | 2024-11-01 | 66.62 | 6432 | 428,499.84 | 6 | 12.604573 | 59.45655 | 2024-11-01 | 436,834.970335 | 6557 | 6432 | 1 | 428,525.602012 | 25.762012 |
| 73 | MONQ50 | Factor | 2024-12-02 | 78.02 | 5600 | 436,912 | 1 | 25.963173 | 63.91705 | 2024-12-02 | 436,977.063569 | 5600 | 16304 | 0 | 1,272,086.34141 | 835,174.341412 |
| 74 | MAFANG | International | 2024-12-02 | 113.69 | 3843 | 436,910.67 | 2 | 25.841035 | 94.66415 | 2024-12-02 | 436,977.063569 | 3843 | 7346 | 0 | 835,174.341412 | 398,263.671412 |
| 75 | SELECTIPO | Thematic | 2024-12-02 | 322.2 | 1236 | 398,239.2 | 6 | 11.306818 | 290.624 | 2024-12-02 | 436,977.063569 | 1356 | 1236 | 1 | 398,263.671412 | 24.471412 |
| 76 | PHARMABEES | Sector | 2025-01-01 | 23.87 | 14595 | 348,382.65 | 4 | 12.623798 | 21.5402 | 2025-01-01 | 466,234.628663 | 19532 | 14595 | 1 | 348,391.17198 | 8.52198 |
| 77 | GOLDBEES | Gold_Silver | 2025-02-01 | 68.95 | 6714 | 462,930.3 | 5 | 11.425465 | 62.679 | 2025-02-01 | 462,965.166362 | 6714 | 11184 | 0 | 771,205.298169 | 308,274.998169 |
| 78 | SILVERBEES | Gold_Silver | 2025-02-01 | 90.11 | 3421 | 308,266.31 | 6 | 6.576167 | 86.06745 | 2025-02-01 | 462,965.166362 | 5137 | 3421 | 1 | 308,274.998169 | 8.688169 |
| 79 | LTGILTBEES | Bonds | 2025-04-01 | 28.27 | 15865 | 448,503.55 | 5 | 5.102338 | 26.9164 | 2025-04-01 | 448,528.749755 | 15865 | 31887 | 0 | 901,449.71853 | 452,946.16853 |
| 80 | GILT5YBEES | Bonds | 2025-04-01 | 60.61 | 7400 | 448,514 | 6 | 4.236184 | 58.26525 | 2025-04-01 | 448,528.749755 | 7400 | 7473 | 0 | 452,946.16853 | 4,432.16853 |
| 81 | PVTBANIETF | Banking_Finance | 2025-05-02 | 27.4 | 16410 | 449,634 | 2 | 11.612951 | 25.43685 | 2025-05-02 | 449,660.486678 | 16410 | 44890 | 0 | 1,230,001.61007 | 780,367.610068 |
| 82 | BANKBEES | Banking_Finance | 2025-05-02 | 564.11 | 797 | 449,595.67 | 3 | 11.238078 | 524.7884 | 2025-05-02 | 449,660.486678 | 797 | 1383 | 0 | 780,367.610068 | 330,771.940068 |
| 83 | FINIETF | Banking_Finance | 2025-05-02 | 27.61 | 11980 | 330,767.8 | 5 | 10.105567 | 26.22165 | 2025-05-02 | 449,660.486678 | 16286 | 11980 | 1 | 330,771.940068 | 4.140068 |
| 84 | PSUBNKBEES | Banking_Finance | 2025-06-02 | 79.54 | 5883 | 467,933.82 | 4 | 10.560709 | 72.4686 | 2025-06-02 | 467,933.852942 | 5883 | 5994 | 0 | 476,841.657649 | 8,907.837649 |
| 85 | SILVERBEES | Gold_Silver | 2025-07-01 | 103.42 | 4586 | 474,284.12 | 4 | 13.923264 | 91.6213 | 2025-07-01 | 482,070.627492 | 4661 | 4586 | 1 | 474,330.824949 | 46.704949 |
| 86 | HNGSNGBEES | International | 2025-08-01 | 413.85 | 1164 | 481,721.4 | 3 | 16.523493 | 373.90545 | 2025-08-01 | 481,752.543881 | 1164 | 2181 | 0 | 902,770.473285 | 421,049.073285 |
| 87 | MON100 | International | 2025-08-01 | 204.34 | 2060 | 420,940.4 | 4 | 13.199887 | 186.8261 | 2025-08-01 | 481,752.543881 | 2357 | 2060 | 1 | 421,049.073285 | 108.673285 |
| 88 | AUTOBEES | Sector | 2025-09-01 | 263.37 | 1331 | 350,545.47 | 5 | 11.425062 | 234.91685 | 2025-09-01 | 511,826.154129 | 1943 | 1331 | 1 | 350,763.734775 | 218.264775 |
| 89 | MONQ50 | Factor | 2025-10-01 | 99.5 | 3686 | 366,757 | 4 | 31.039229 | 80.64635 | 2025-10-01 | 565,081.565292 | 5679 | 3686 | 1 | 366,789.871753 | 32.871753 |
| 90 | PSUBNKBEES | Banking_Finance | 2025-12-01 | 95.28 | 5042 | 480,401.76 | 5 | 22.136998 | 77.69175 | 2025-12-01 | 600,377.709501 | 6301 | 5042 | 1 | 480,466.347005 | 64.587005 |
| 91 | METALIETF | Sector | 2026-01-01 | 11.31 | 56027 | 633,665.37 | 3 | 15.929365 | 9.6352 | 2026-01-01 | 633,670.395213 | 56027 | 89754 | 0 | 1,015,126.61128 | 381,461.241279 |
| 92 | AUTOBEES | Sector | 2026-01-01 | 292.8 | 1302 | 381,225.6 | 5 | 12.764261 | 254.61505 | 2026-01-01 | 633,670.395213 | 2164 | 1302 | 1 | 381,461.241279 | 235.641279 |
| 93 | MONQ50 | Factor | 2026-02-01 | 99.36 | 3539 | 351,635.04 | 6 | 9.476202 | 86.8969 | 2026-02-01 | 681,648.706991 | 6860 | 3539 | 1 | 351,724.561947 | 89.521947 |
| 94 | MOVALUE | Factor | 2026-03-02 | 125.18 | 5812 | 727,546.16 | 5 | 18.758662 | 109.46215 | 2026-03-02 | 727,670.79793 | 5812 | 7573 | 0 | 948,108.837582 | 220,562.677582 |
| 95 | CPSEETF | Sector | 2026-03-02 | 102.32 | 2155 | 220,499.6 | 6 | 14.86817 | 93.14255 | 2026-03-02 | 727,670.79793 | 7111 | 2155 | 1 | 220,562.677582 | 63.077582 |
| 96 | MONQ50 | Factor | 2026-04-01 | 104.53 | 6076 | 635,124.28 | 3 | 11.824192 | 92.0603 | 2026-04-01 | 635,164.372801 | 6076 | 10435 | 0 | 1,090,856.37681 | 455,732.096805 |
| 97 | MON100 | International | 2026-04-01 | 238.57 | 1910 | 455,668.7 | 5 | 9.660725 | 220.1208 | 2026-04-01 | 635,164.372801 | 2662 | 1910 | 1 | 455,732.096805 | 63.396805 |
| 98 | MOCAPITAL | Sector | 2026-05-04 | 52.96 | 13128 | 695,258.88 | 5 | 18.447414 | 46.12445 | 2026-05-04 | 695,285.405566 | 13128 | 19910 | 0 | 1,054,484.55339 | 359,225.673393 |
| 99 | MODEFENCE | Sector | 2026-05-04 | 98.62 | 3642 | 359,174.04 | 6 | 16.213439 | 87.7529 | 2026-05-04 | 695,285.405566 | 7050 | 3642 | 1 | 359,225.673393 | 51.633393 |
| 100 | MAFANG | International | 2026-06-01 | 201.4 | 3697 | 744,575.8 | 4 | 27.971832 | 168.31325 | 2026-06-01 | 744,622.78524 | 3697 | 5284 | 0 | 1,064,253.65144 | 319,677.851439 |
| 101 | GOLDBEES | Gold_Silver | 2026-06-01 | 127.49 | 2507 | 319,617.43 | 6 | 16.42123 | 111.83795 | 2026-06-01 | 744,622.78524 | 5840 | 2507 | 1 | 319,677.851439 | 60.421439 |
| 102 | MODEFENCE | Sector | 2026-07-01 | 104.77 | 6612 | 692,739.24 | 3 | 18.789211 | 90.6362 | 2026-07-01 | 692,740.204958 | 6612 | 18661 | 0 | 1,955,139.73975 | 1,262,400.49975 |
| 103 | MOCAPITAL | Sector | 2026-07-01 | 55.7 | 12436 | 692,685.2 | 4 | 18.084457 | 48.20365 | 2026-07-01 | 692,740.204958 | 12436 | 22664 | 0 | 1,262,400.49975 | 569,715.299747 |
| 104 | SILVERBEES | Gold_Silver | 2026-07-01 | 211.34 | 2695 | 569,561.3 | 6 | 12.85483 | 207.2958 | 2026-07-01 | 692,740.204958 | 3277 | 2695 | 1 | 569,715.299747 | 153.999747 |
| 105 | PHARMABEES | Sector | 2026-08-03 | 27.23 | 24831 | 676,148.13 | 3 | 15.123329 | 23.88555 | 2026-08-03 | 676,151.514318 | 24831 | 69539 | 0 | 1,893,564.56591 | 1,217,416.43591 |
| 106 | AUTOBEES | Sector | 2026-08-03 | 299.32 | 2258 | 675,864.56 | 4 | 11.917373 | 276.55635 | 2026-08-03 | 676,151.514318 | 2258 | 4067 | 0 | 1,217,416.43591 | 541,551.87591 |
| 107 | EVINDIA | Thematic | 2026-08-03 | 33.12 | 16351 | 541,545.12 | 6 | 9.954973 | 30.56765 | 2026-08-03 | 676,151.514318 | 20415 | 16351 | 1 | 541,551.87591 | 6.75591 |


### All 101 closed episodes, ordered by exit date then entry ID

| trade_id | symbol | category | entry_date | exit_date | entry_price | exit_price | qty | cost | proceeds | pnl_inr | pnl_pct | hold_days | peak_price | exit_reason | momentum_score_at_entry |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| 5 | MOM50 | Factor | 2021-01-01 | 2021-02-01 | 136.58 | 139.23 | 1220 | 166,627.6 | 169,860.6 | 3,233 | 1.940255 | 31 | 139.23 | Rotation | 20.879237 |
| 4 | NIFTYBEES | Broad_Equity | 2021-01-01 | 2021-03-01 | 149.57 | 158.01 | 1114 | 166,620.98 | 176,023.14 | 9,402.16 | 5.642843 | 59 | 158.01 | Rotation | 21.826057 |
| 8 | CPSEETF | Sector | 2021-03-01 | 2021-04-01 | 24.15 | 22.89 | 7289 | 176,029.35 | 166,845.21 | -9,184.14 | -5.217391 | 31 | 24.15 | Rotation | 27.521989 |
| 1 | BANKBEES | Banking_Finance | 2021-01-01 | 2021-05-03 | 313.65 | 326.32 | 531 | 166,548.15 | 173,275.92 | 6,727.77 | 4.039535 | 122 | 354.96 | Rotation | 28.338408 |
| 9 | DIVOPPBEES | Thematic | 2021-04-01 | 2021-06-01 | 37.99 | 38.06 | 4392 | 166,852.08 | 167,159.52 | 307.44 | 0.184259 | 61 | 38.06 | Rotation | 28.375863 |
| 10 | CPSEETF | Sector | 2021-05-03 | 2021-08-02 | 23.13 | 26 | 7491 | 173,266.83 | 194,766 | 21,499.17 | 12.408128 | 91 | 26.25 | Rotation | 24.622041 |
| 6 | PSUBNKBEES | Banking_Finance | 2021-01-01 | 2021-09-01 | 19.89 | 25.73 | 8379 | 166,658.31 | 215,591.67 | 48,933.36 | 29.361488 | 243 | 27.51 | Rotation | 20.612037 |
| 7 | ICICIB22 | Sector | 2021-02-01 | 2021-09-01 | 33.9 | 41.48 | 5018 | 170,110.2 | 208,146.64 | 38,036.44 | 22.359882 | 212 | 41.48 | Rotation | 25.913672 |
| 11 | SELECTIPO | Thematic | 2021-06-01 | 2021-09-01 | 197.55 | 208 | 846 | 167,127.3 | 175,968 | 8,840.7 | 5.2898 | 92 | 224.5 | Rotation | 23.892507 |
| 13 | DIVOPPBEES | Thematic | 2021-09-01 | 2021-10-01 | 44.03 | 45.43 | 4805 | 211,564.15 | 218,291.15 | 6,727 | 3.17965 | 30 | 45.43 | Rotation | 19.714037 |
| 14 | MOM50 | Factor | 2021-09-01 | 2021-10-01 | 169.99 | 174.23 | 1244 | 211,467.56 | 216,742.12 | 5,274.56 | 2.494264 | 30 | 174.23 | Rotation | 17.677415 |
| 15 | JUNIORBEES | Broad_Equity | 2021-09-01 | 2021-10-01 | 438.14 | 443.55 | 403 | 176,570.42 | 178,750.65 | 2,180.23 | 1.234765 | 30 | 443.55 | Rotation | 17.656834 |
| 2 | MID150BEES | Broad_Equity | 2021-01-01 | 2021-11-01 | 80.37 | 116.8 | 2073 | 166,607.01 | 242,126.4 | 75,519.39 | 45.327859 | 304 | 116.8 | Rotation | 24.701078 |
| 17 | ICICIB22 | Sector | 2021-10-01 | 2021-12-01 | 45.41 | 43.72 | 4829 | 219,284.89 | 211,123.88 | -8,161.01 | -3.721647 | 61 | 45.76 | Rotation | 28.588432 |
| 19 | PSUBNKBEES | Banking_Finance | 2021-11-01 | 2022-01-03 | 31.26 | 28.34 | 7180 | 224,446.8 | 203,481.2 | -20,965.6 | -9.341011 | 63 | 31.26 | Rotation | 38.92459 |
| 3 | MOM100 | Broad_Equity | 2021-01-01 | 2022-02-01 | 21.95 | 32.19 | 7593 | 166,666.35 | 244,418.67 | 77,752.32 | 46.651481 | 396 | 33 | Rotation | 24.128282 |
| 12 | ITBEES | Sector | 2021-08-02 | 2022-02-01 | 31.33 | 36.28 | 6218 | 194,809.94 | 225,589.04 | 30,779.1 | 15.799553 | 183 | 40 | Rotation | 26.366588 |
| 20 | MON100 | International | 2021-12-01 | 2022-02-01 | 120.9 | 110.16 | 1790 | 216,411 | 197,186.4 | -19,224.6 | -8.883375 | 62 | 120.9 | Rotation | 16.39142 |
| 21 | MID150BEES | Broad_Equity | 2022-01-03 | 2022-03-02 | 118.59 | 107.97 | 1823 | 216,189.57 | 196,829.31 | -19,360.26 | -8.955224 | 58 | 118.59 | Rotation | 13.587959 |
| 22 | PSUBNKBEES | Banking_Finance | 2022-02-01 | 2022-05-02 | 32.39 | 29.94 | 6866 | 222,389.74 | 205,568.04 | -16,821.7 | -7.564063 | 90 | 32.39 | Rotation | 19.599249 |
| 24 | DIVOPPBEES | Thematic | 2022-02-01 | 2022-05-02 | 45.92 | 44.54 | 4843 | 222,390.56 | 215,707.22 | -6,683.34 | -3.005226 | 90 | 47.39 | Rotation | 9.857861 |
| 26 | JUNIORBEES | Broad_Equity | 2022-05-02 | 2022-06-01 | 446.39 | 407.65 | 485 | 216,499.15 | 197,710.25 | -18,788.9 | -8.67851 | 30 | 446.39 | Rotation | 5.982428 |
| 18 | SELECTIPO | Thematic | 2021-10-01 | 2022-07-01 | 244.25 | 242.55 | 717 | 175,127.25 | 173,908.35 | -1,218.9 | -0.696008 | 273 | 305 | Trail | 27.836467 |
| 25 | GOLDBEES | Gold_Silver | 2022-03-02 | 2022-08-01 | 44.39 | 44.22 | 4435 | 196,869.65 | 196,115.7 | -753.95 | -0.382969 | 152 | 44.57 | Rotation | 8.073034 |
| 29 | BANKBEES | Banking_Finance | 2022-08-01 | 2022-09-01 | 382.53 | 398.11 | 555 | 212,304.15 | 220,951.05 | 8,646.9 | 4.072883 | 31 | 398.11 | Rotation | 6.632444 |
| 30 | MOM100 | Broad_Equity | 2022-08-01 | 2022-09-01 | 32.02 | 33.35 | 4541 | 145,402.82 | 151,442.35 | 6,039.53 | 4.153654 | 31 | 33.35 | Rotation | 5.786058 |
| 27 | CONSUMBEES | Sector | 2022-05-02 | 2022-11-01 | 76.7 | 87.08 | 2669 | 204,712.3 | 232,416.52 | 27,704.22 | 13.533246 | 183 | 87.08 | Rotation | 5.406315 |
| 31 | SELECTIPO | Thematic | 2022-09-01 | 2022-12-01 | 305.85 | 316 | 729 | 222,964.65 | 230,364 | 7,399.35 | 3.31862 | 91 | 358.15 | Rotation | 19.150571 |
| 32 | FMCGIETF | Sector | 2022-09-01 | 2023-01-02 | 44.27 | 45.19 | 3375 | 149,411.25 | 152,516.25 | 3,105 | 2.078157 | 123 | 46.27 | Rotation | 14.704247 |
| 34 | NIFTYBEES | Broad_Equity | 2022-12-01 | 2023-01-02 | 205.54 | 199.34 | 1122 | 230,615.88 | 223,659.48 | -6,956.4 | -3.016444 | 32 | 205.54 | Rotation | 8.960739 |
| 16 | CPSEETF | Sector | 2021-10-01 | 2023-02-01 | 30.58 | 37.64 | 7171 | 219,289.18 | 269,916.44 | 50,627.26 | 23.086985 | 488 | 38.78 | Rotation | 32.651358 |
| 33 | BANKBEES | Banking_Finance | 2022-11-01 | 2023-02-01 | 417.4 | 410.42 | 556 | 232,074.4 | 228,193.52 | -3,880.88 | -1.672257 | 92 | 437.18 | Rotation | 10.227209 |
| 36 | MOM100 | Broad_Equity | 2023-01-02 | 2023-02-01 | 33.77 | 32.36 | 3806 | 128,528.62 | 123,162.16 | -5,366.46 | -4.175304 | 30 | 33.77 | Rotation | 8.177599 |
| 37 | HNGSNGBEES | International | 2023-02-01 | 2023-03-01 | 317.83 | 293.31 | 747 | 237,419.01 | 219,102.57 | -18,316.44 | -7.714816 | 28 | 317.83 | Rotation | 19.694691 |
| 38 | DIVOPPBEES | Thematic | 2023-02-01 | 2023-03-01 | 49.48 | 48.71 | 4799 | 237,454.52 | 233,759.29 | -3,695.23 | -1.556184 | 28 | 49.48 | Rotation | 6.967406 |
| 23 | ICICIB22 | Sector | 2022-02-01 | 2023-04-03 | 48.3 | 58.89 | 4604 | 222,373.2 | 271,129.56 | 48,756.36 | 21.925466 | 426 | 58.89 | Rotation | 16.693167 |
| 39 | FMCGIETF | Sector | 2023-02-01 | 2023-04-03 | 45.85 | 46.87 | 3193 | 146,399.05 | 149,655.91 | 3,256.86 | 2.224646 | 61 | 46.87 | Rotation | 6.545955 |
| 35 | GOLDBEES | Gold_Silver | 2023-01-02 | 2023-05-02 | 47.17 | 51.31 | 5252 | 247,736.84 | 269,480.12 | 21,743.28 | 8.776765 | 120 | 51.31 | Rotation | 8.480234 |
| 43 | MON100 | International | 2023-04-03 | 2023-05-02 | 104.68 | 105.11 | 1712 | 179,212.16 | 179,948.32 | 736.16 | 0.410776 | 29 | 105.11 | Rotation | 10.750938 |
| 41 | CPSEETF | Sector | 2023-03-01 | 2023-06-01 | 39.5 | 41.72 | 5548 | 219,146 | 231,462.56 | 12,316.56 | 5.620253 | 92 | 42.2 | Rotation | 8.003577 |
| 42 | SILVERBEES | Gold_Silver | 2023-04-03 | 2023-06-01 | 70.39 | 70.3 | 3432 | 241,578.48 | 241,269.6 | -308.88 | -0.127859 | 59 | 72.99 | Rotation | 12.440317 |
| 45 | FMCGIETF | Sector | 2023-05-02 | 2023-07-03 | 49.12 | 54.32 | 4055 | 199,181.6 | 220,267.6 | 21,086 | 10.586319 | 62 | 54.32 | Rotation | 11.908258 |
| 47 | AUTOBEES | Sector | 2023-06-01 | 2023-08-01 | 144.05 | 159.15 | 1496 | 215,498.8 | 238,088.4 | 22,589.6 | 10.482471 | 61 | 159.15 | Rotation | 12.684588 |
| 44 | ICICIB22 | Sector | 2023-05-02 | 2023-09-01 | 62.89 | 71.59 | 3979 | 250,239.31 | 284,856.61 | 34,617.3 | 13.833678 | 122 | 71.59 | Rotation | 12.663236 |
| 46 | MON100 | International | 2023-06-01 | 2023-09-01 | 114 | 124.6 | 2256 | 257,184 | 281,097.6 | 23,913.6 | 9.298246 | 92 | 126.06 | Rotation | 16.725224 |
| 40 | MAFANG | International | 2023-03-01 | 2023-10-03 | 45.39 | 61.74 | 5149 | 233,713.11 | 317,899.26 | 84,186.15 | 36.02115 | 216 | 65.83 | Rotation | 8.873151 |
| 51 | PHARMABEES | Sector | 2023-09-01 | 2023-10-03 | 15.25 | 15.53 | 18255 | 278,388.75 | 283,500.15 | 5,111.4 | 1.836066 | 32 | 15.53 | Rotation | 17.749296 |
| 50 | MID150BEES | Broad_Equity | 2023-09-01 | 2023-11-01 | 151.19 | 149.02 | 1902 | 287,563.38 | 283,436.04 | -4,127.34 | -1.43528 | 61 | 154.95 | Rotation | 20.593927 |
| 28 | PSUBNKBEES | Banking_Finance | 2022-08-01 | 2023-12-01 | 31.48 | 57.06 | 6750 | 212,490 | 385,155 | 172,665 | 81.257942 | 487 | 59.8 | Rotation | 8.84298 |
| 55 | MID150BEES | Broad_Equity | 2023-12-01 | 2024-01-01 | 165.08 | 175.53 | 1945 | 321,080.6 | 341,405.85 | 20,325.25 | 6.330264 | 31 | 175.53 | Rotation | 19.24256 |
| 54 | MAFANG | International | 2023-11-01 | 2024-02-01 | 60.59 | 74.66 | 4678 | 283,440.02 | 349,259.48 | 65,819.46 | 23.221654 | 92 | 74.66 | Rotation | 12.231013 |
| 48 | MOM100 | Broad_Equity | 2023-07-03 | 2024-03-01 | 38.11 | 52.19 | 5781 | 220,313.91 | 301,710.39 | 81,396.48 | 36.945684 | 242 | 52.19 | Rotation | 19.709395 |
| 57 | DIVOPPBEES | Thematic | 2024-02-01 | 2024-03-01 | 71.72 | 74.15 | 5240 | 375,812.8 | 388,546 | 12,733.2 | 3.388176 | 29 | 74.15 | Rotation | 26.706288 |
| 53 | ICICIB22 | Sector | 2023-10-03 | 2024-04-01 | 75.73 | 102.36 | 3952 | 299,284.96 | 404,526.72 | 105,241.76 | 35.1644 | 181 | 102.58 | Rotation | 23.055818 |
| 58 | MAFANG | International | 2024-03-01 | 2024-06-03 | 83.45 | 94.61 | 4788 | 399,558.6 | 452,992.68 | 53,434.08 | 13.373277 | 94 | 96.85 | Rotation | 32.83809 |
| 56 | PSUBNKBEES | Banking_Finance | 2024-01-01 | 2024-07-01 | 64.02 | 81.67 | 5483 | 351,021.66 | 447,796.61 | 96,774.95 | 27.56951 | 182 | 89.71 | Rotation | 26.714073 |
| 61 | ICICIB22 | Sector | 2024-06-03 | 2024-07-01 | 115.85 | 111.34 | 3913 | 453,321.05 | 435,673.42 | -17,647.63 | -3.892965 | 28 | 115.85 | Rotation | 33.356052 |
| 63 | HDFCSML250 | Broad_Equity | 2024-07-01 | 2024-08-01 | 174.56 | 178.98 | 2477 | 432,385.12 | 443,333.46 | 10,948.34 | 2.532081 | 31 | 178.98 | Rotation | 28.226466 |
| 60 | AUTOBEES | Sector | 2024-04-01 | 2024-09-02 | 217.5 | 266.17 | 1860 | 404,550 | 495,076.2 | 90,526.2 | 22.377011 | 154 | 270.25 | Rotation | 27.738546 |
| 64 | ICICIB22 | Sector | 2024-08-01 | 2024-09-02 | 121.11 | 118.85 | 3660 | 443,262.6 | 434,991 | -8,271.6 | -1.866072 | 32 | 121.11 | Rotation | 24.537255 |
| 52 | MOVALUE | Factor | 2023-10-03 | 2024-10-01 | 64.39 | 110.76 | 4692 | 302,117.88 | 519,685.92 | 217,568.04 | 72.014288 | 364 | 111.64 | Rotation | 23.986867 |
| 66 | ITBEES | Sector | 2024-09-02 | 2024-10-01 | 45.98 | 45.29 | 10030 | 461,179.4 | 454,258.7 | -6,920.7 | -1.500652 | 29 | 45.98 | Rotation | 24.518326 |
| 49 | CPSEETF | Sector | 2023-08-01 | 2024-11-01 | 47.95 | 93.5 | 4966 | 238,119.7 | 464,321 | 226,201.3 | 94.994786 | 458 | 106.17 | Rotation | 20.448019 |
| 59 | JUNIORBEES | Broad_Equity | 2024-03-01 | 2024-11-01 | 632.47 | 756.06 | 504 | 318,764.88 | 381,054.24 | 62,289.36 | 19.540848 | 245 | 821.83 | Rotation | 28.949736 |
| 62 | SELECTIPO | Thematic | 2024-07-01 | 2024-11-01 | 322.5 | 314.05 | 1399 | 451,177.5 | 439,355.95 | -11,821.55 | -2.620155 | 123 | 352.35 | Rotation | 47.158495 |
| 68 | CONSUMBEES | Sector | 2024-10-01 | 2024-11-01 | 141.51 | 128.47 | 3365 | 476,181.15 | 432,301.55 | -43,879.6 | -9.214896 | 31 | 141.51 | Rotation | 22.836896 |
| 65 | PHARMABEES | Sector | 2024-09-02 | 2024-12-02 | 23.5 | 22.93 | 19955 | 468,942.5 | 457,568.15 | -11,374.35 | -2.425532 | 91 | 23.79 | Rotation | 24.589336 |
| 69 | SILVERBEES | Gold_Silver | 2024-11-01 | 2024-12-02 | 92.93 | 86.04 | 4700 | 436,771 | 404,388 | -32,383 | -7.414183 | 31 | 92.93 | Rotation | 16.186432 |
| 72 | GOLDBEES | Gold_Silver | 2024-11-01 | 2024-12-02 | 66.62 | 63.76 | 6432 | 428,499.84 | 410,104.32 | -18,395.52 | -4.293005 | 31 | 66.62 | Rotation | 12.604573 |
| 75 | SELECTIPO | Thematic | 2024-12-02 | 2025-01-01 | 322.2 | 281.85 | 1236 | 398,239.2 | 348,366.6 | -49,872.6 | -12.523277 | 30 | 322.2 | Rotation | 11.306818 |
| 71 | ITBEES | Sector | 2024-11-01 | 2025-02-01 | 43.74 | 45.42 | 9987 | 436,831.38 | 453,609.54 | 16,778.16 | 3.840878 | 92 | 46.74 | Rotation | 13.458578 |
| 76 | PHARMABEES | Sector | 2025-01-01 | 2025-02-01 | 23.87 | 21.76 | 14595 | 348,382.65 | 317,587.2 | -30,795.45 | -8.839548 | 31 | 23.87 | Rotation | 12.623798 |
| 70 | MON100 | International | 2024-11-01 | 2025-04-01 | 165.97 | 180.28 | 2632 | 436,833.04 | 474,496.96 | 37,663.92 | 8.62204 | 151 | 212.41 | Rotation | 14.460856 |
| 73 | MONQ50 | Factor | 2024-12-02 | 2025-04-01 | 78.02 | 76.24 | 5600 | 436,912 | 426,944 | -9,968 | -2.281466 | 120 | 89.3 | Rotation | 25.963173 |
| 78 | SILVERBEES | Gold_Silver | 2025-02-01 | 2025-05-02 | 90.11 | 91.67 | 3421 | 308,266.31 | 313,603.07 | 5,336.76 | 1.731217 | 90 | 96.72 | Rotation | 6.576167 |
| 79 | LTGILTBEES | Bonds | 2025-04-01 | 2025-05-02 | 28.27 | 28.67 | 15865 | 448,503.55 | 454,849.55 | 6,346 | 1.414927 | 31 | 28.67 | Rotation | 5.102338 |
| 80 | GILT5YBEES | Bonds | 2025-04-01 | 2025-05-02 | 60.61 | 61.77 | 7400 | 448,514 | 457,098 | 8,584 | 1.913876 | 31 | 61.77 | Rotation | 4.236184 |
| 67 | HNGSNGBEES | International | 2024-10-01 | 2025-06-02 | 380.77 | 381.47 | 1250 | 475,962.5 | 476,837.5 | 875 | 0.183838 | 244 | 431.38 | Rotation | 37.860058 |
| 81 | PVTBANIETF | Banking_Finance | 2025-05-02 | 2025-07-01 | 27.4 | 28.36 | 16410 | 449,634 | 465,387.6 | 15,753.6 | 3.50365 | 60 | 28.36 | Rotation | 11.612951 |
| 82 | BANKBEES | Banking_Finance | 2025-05-02 | 2025-08-01 | 564.11 | 573.73 | 797 | 449,595.67 | 457,262.81 | 7,667.14 | 1.705341 | 91 | 591.16 | Rotation | 11.238078 |
| 84 | PSUBNKBEES | Banking_Finance | 2025-06-02 | 2025-08-01 | 79.54 | 75.72 | 5883 | 467,933.82 | 445,460.76 | -22,473.06 | -4.802615 | 60 | 81.04 | Rotation | 10.560709 |
| 83 | FINIETF | Banking_Finance | 2025-05-02 | 2025-09-01 | 27.61 | 29.27 | 11980 | 330,767.8 | 350,654.6 | 19,886.8 | 6.012314 | 122 | 31.36 | Rotation | 10.105567 |
| 88 | AUTOBEES | Sector | 2025-09-01 | 2025-10-01 | 263.37 | 275.41 | 1331 | 350,545.47 | 366,570.71 | 16,025.24 | 4.571515 | 30 | 275.41 | Rotation | 11.425062 |
| 87 | MON100 | International | 2025-08-01 | 2025-12-01 | 204.34 | 233.22 | 2060 | 420,940.4 | 480,433.2 | 59,492.8 | 14.133307 | 122 | 245.44 | Rotation | 13.199887 |
| 74 | MAFANG | International | 2024-12-02 | 2026-01-01 | 113.69 | 169.11 | 3843 | 436,910.67 | 649,889.73 | 212,979.06 | 48.746592 | 395 | 176.23 | Rotation | 25.841035 |
| 89 | MONQ50 | Factor | 2025-10-01 | 2026-01-01 | 99.5 | 99.07 | 3686 | 366,757 | 365,172.02 | -1,584.98 | -0.432161 | 92 | 100.42 | Rotation | 31.039229 |
| 92 | AUTOBEES | Sector | 2026-01-01 | 2026-02-01 | 292.8 | 269.96 | 1302 | 381,225.6 | 351,487.92 | -29,737.68 | -7.800546 | 31 | 292.8 | Rotation | 12.764261 |
| 86 | HNGSNGBEES | International | 2025-08-01 | 2026-03-02 | 413.85 | 517.83 | 1164 | 481,721.4 | 602,754.12 | 121,032.72 | 25.125045 | 213 | 554.52 | Rotation | 16.523493 |
| 93 | MONQ50 | Factor | 2026-02-01 | 2026-03-02 | 99.36 | 97.56 | 3539 | 351,635.04 | 345,264.84 | -6,370.2 | -1.811594 | 29 | 99.36 | Rotation | 9.476202 |
| 90 | PSUBNKBEES | Banking_Finance | 2025-12-01 | 2026-04-01 | 95.28 | 91.26 | 5042 | 480,401.76 | 460,132.92 | -20,268.84 | -4.219144 | 121 | 107.1 | Rotation | 22.136998 |
| 94 | MOVALUE | Factor | 2026-03-02 | 2026-04-01 | 125.18 | 108.51 | 5812 | 727,546.16 | 630,660.12 | -96,886.04 | -13.316824 | 30 | 125.18 | Rotation | 18.758662 |
| 77 | GOLDBEES | Gold_Silver | 2025-02-01 | 2026-05-04 | 68.95 | 122.38 | 6714 | 462,930.3 | 821,659.32 | 358,729.02 | 77.490935 | 457 | 138.32 | Rotation | 11.425465 |
| 95 | CPSEETF | Sector | 2026-03-02 | 2026-05-04 | 102.32 | 108.01 | 2155 | 220,499.6 | 232,761.55 | 12,261.95 | 5.560985 | 63 | 108.01 | Rotation | 14.86817 |
| 98 | MOCAPITAL | Sector | 2026-05-04 | 2026-06-01 | 52.96 | 53.89 | 13128 | 695,258.88 | 707,467.92 | 12,209.04 | 1.756042 | 28 | 53.89 | Rotation | 18.447414 |
| 99 | MODEFENCE | Sector | 2026-05-04 | 2026-06-01 | 98.62 | 97.95 | 3642 | 359,174.04 | 356,733.9 | -2,440.14 | -0.679375 | 28 | 98.62 | Rotation | 16.213439 |
| 85 | SILVERBEES | Gold_Silver | 2025-07-01 | 2026-07-01 | 103.42 | 211.34 | 4586 | 474,284.12 | 969,205.24 | 494,921.12 | 104.351189 | 365 | 274.65 | Trail | 13.923264 |
| 91 | METALIETF | Sector | 2026-01-01 | 2026-07-01 | 11.31 | 12.43 | 56027 | 633,665.37 | 696,415.61 | 62,750.24 | 9.902741 | 181 | 13.56 | Rotation | 15.929365 |
| 101 | GOLDBEES | Gold_Silver | 2026-06-01 | 2026-07-01 | 127.49 | 115.46 | 2507 | 319,617.43 | 289,458.22 | -30,159.21 | -9.436034 | 30 | 127.49 | Rotation | 16.42123 |
| 102 | MODEFENCE | Sector | 2026-07-01 | 2026-08-03 | 104.77 | 102.98 | 6612 | 692,739.24 | 680,903.76 | -11,835.48 | -1.708504 | 33 | 104.77 | Rotation | 18.789211 |
| 103 | MOCAPITAL | Sector | 2026-07-01 | 2026-08-03 | 55.7 | 52.76 | 12436 | 692,685.2 | 656,123.36 | -36,561.84 | -5.278276 | 33 | 55.7 | Rotation | 18.084457 |
| 104 | SILVERBEES | Gold_Silver | 2026-07-01 | 2026-08-03 | 211.34 | 206.45 | 2695 | 569,561.3 | 556,382.75 | -13,178.55 | -2.313807 | 33 | 211.34 | Rotation | 12.85483 |


### All six final open episodes

| trade_id | symbol | category | entry_date | entry_price | current_price | qty | cost | current_value | unrealised_pnl_inr | unrealised_pnl% | hold_days | weight_pct |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| 96 | MONQ50 | Factor | 2026-04-01 | 104.53 | 148.04 | 6076 | 635,124.28 | 899,491.04 | 264,366.76 | 41.624414 | 152 | 21.328038 |
| 97 | MON100 | International | 2026-04-01 | 238.57 | 332.2 | 1910 | 455,668.7 | 634,502 | 178,833.3 | 39.246343 | 152 | 15.044822 |
| 100 | MAFANG | International | 2026-06-01 | 201.4 | 209.95 | 3697 | 744,575.8 | 776,185.15 | 31,609.35 | 4.245283 | 91 | 18.404303 |
| 105 | PHARMABEES | Sector | 2026-08-03 | 27.23 | 27.6 | 24831 | 676,148.13 | 685,335.6 | 9,187.47 | 1.358795 | 28 | 16.250149 |
| 106 | AUTOBEES | Sector | 2026-08-03 | 299.32 | 298.77 | 2258 | 675,864.56 | 674,622.66 | -1,241.9 | -0.18375 | 28 | 15.996132 |
| 107 | EVINDIA | Thematic | 2026-08-03 | 33.12 | 33.47 | 16351 | 541,545.12 | 547,267.97 | 5,722.85 | 1.056763 | 28 | 12.976396 |


### Category attribution on closed trades only

| category | closed_trades | realised_pnl_inr | mean_trade_pnl_pct | win_rate_pct |
| --- | --- | --- | --- | --- |
| Banking_Finance | 13 | 292,645.44 | 9.994121 | 61.538462 |
| Bonds | 2 | 14,930 | 1.664402 | 100 |
| Broad_Equity | 14 | 291,253.7 | 10.149908 | 64.285714 |
| Factor | 7 | 111,266.38 | 8.372395 | 42.857143 |
| Gold_Silver | 10 | 785,551.07 | 16.838225 | 40 |
| International | 12 | 622,591.91 | 13.544811 | 83.333333 |
| Sector | 33 | 644,669.54 | 8.539327 | 63.636364 |
| Thematic | 10 | -37,283.93 | -0.504035 | 50 |

Category PnL here is realized closed-trade PnL, not total sector performance or time-weighted attribution. Ending open-position profit is excluded. These category names retain the original prescribed labels.


## Appendix F — Liquidity, path and calendar diagnostics


### Every zero-volume fill

| trade_id | date | symbol | side | qty | daily_volume | participation_pct |
| --- | --- | --- | --- | --- | --- | --- |
| 9 | 2021-04-01 | DIVOPPBEES | BUY | 4392 | 0 | — |
| 13 | 2021-09-01 | DIVOPPBEES | BUY | 4805 | 0 | — |
| 24 | 2022-02-01 | DIVOPPBEES | BUY | 4843 | 0 | — |
| 32 | 2022-09-01 | FMCGIETF | BUY | 3375 | 0 | — |
| 39 | 2023-02-01 | FMCGIETF | BUY | 3193 | 0 | — |
| 45 | 2023-05-02 | FMCGIETF | BUY | 4055 | 0 | — |
| 9 | 2021-06-01 | DIVOPPBEES | SELL | 4392 | 0 | — |
| 13 | 2021-10-01 | DIVOPPBEES | SELL | 4805 | 0 | — |
| 24 | 2022-05-02 | DIVOPPBEES | SELL | 4843 | 0 | — |
| 32 | 2023-01-02 | FMCGIETF | SELL | 3375 | 0 | — |
| 39 | 2023-04-03 | FMCGIETF | SELL | 3193 | 0 | — |
| 45 | 2023-07-03 | FMCGIETF | SELL | 4055 | 0 | — |


### Ten largest positive-volume participation ratios

| trade_id | date | symbol | side | qty | daily_volume | participation_pct |
| --- | --- | --- | --- | --- | --- | --- |
| 14 | 2021-09-01 | MOM50 | BUY | 1244 | 821 | 151.522533 |
| 5 | 2021-01-01 | MOM50 | BUY | 1220 | 2,055 | 59.367397 |
| 38 | 2023-02-01 | DIVOPPBEES | BUY | 4799 | 12,323 | 38.943439 |
| 14 | 2021-10-01 | MOM50 | SELL | 1244 | 3,615 | 34.412172 |
| 5 | 2021-02-01 | MOM50 | SELL | 1220 | 4,304 | 28.345725 |
| 38 | 2023-03-01 | DIVOPPBEES | SELL | 4799 | 17,499 | 27.424424 |
| 27 | 2022-05-02 | CONSUMBEES | BUY | 2669 | 11,380 | 23.453427 |
| 3 | 2021-01-01 | MOM100 | BUY | 7593 | 33,260 | 22.829224 |
| 52 | 2023-10-03 | MOVALUE | BUY | 4692 | 26,456 | 17.735107 |
| 27 | 2022-11-01 | CONSUMBEES | SELL | 2669 | 15,786 | 16.907386 |


### Every episode with an observed daily-close hard-stop breach

| trade_id | symbol | entry_date | last_date | status | mae_close_pct | mfe_close_pct | actual_daily_close_peak | stored_monthly_peak | peak_understatement_pct | hard_stop_breach_days | first_daily_hard_stop_breach | daily_peak_trail_breach_days | first_daily_peak_trail_breach |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| 22 | PSUBNKBEES | 2022-02-01 | 2022-05-02 | CLOSED | -16.949676 | 3.303489 | 33.46 | 32.39 | 3.303489 | 2 | 2022-03-07 | 0 | — |
| 67 | HNGSNGBEES | 2024-10-01 | 2025-06-02 | CLOSED | -18.126428 | 17.081178 | 445.81 | 431.38 | 3.345079 | 9 | 2024-10-16 | 14 | 2024-10-15 |
| 94 | MOVALUE | 2026-03-02 | 2026-04-01 | CLOSED | -15.609522 | 0 | 125.18 | 125.18 | 0 | 3 | 2026-03-23 | 0 | — |


### Ten largest daily-versus-monthly peak discrepancies

| trade_id | symbol | entry_date | last_date | status | mae_close_pct | mfe_close_pct | actual_daily_close_peak | stored_monthly_peak | peak_understatement_pct | hard_stop_breach_days | first_daily_hard_stop_breach | daily_peak_trail_breach_days | first_daily_peak_trail_breach |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| 85 | SILVERBEES | 2025-07-01 | 2026-07-01 | CLOSED | -0.69619 | 240.272675 | 351.91 | 274.65 | 28.130348 | 0 | — | 104 | 2025-10-24 |
| 17 | ICICIB22 | 2021-10-01 | 2021-12-01 | CLOSED | -4.624532 | 8.764589 | 49.39 | 45.76 | 7.932692 | 0 | — | 0 | — |
| 1 | BANKBEES | 2021-01-01 | 2021-05-03 | CLOSED | -3.03523 | 20.102025 | 376.7 | 354.96 | 6.124634 | 0 | — | 0 | — |
| 2 | MID150BEES | 2021-01-01 | 2021-11-01 | CLOSED | -0.796317 | 54.124673 | 123.87 | 116.8 | 6.053082 | 0 | — | 0 | — |
| 19 | PSUBNKBEES | 2021-11-01 | 2022-01-03 | CLOSED | -14.171465 | 6.014075 | 33.14 | 31.26 | 6.014075 | 0 | — | 0 | — |
| 77 | GOLDBEES | 2025-02-01 | 2026-05-04 | CLOSED | 0 | 112.516316 | 146.53 | 138.32 | 5.935512 | 0 | — | 2 | 2026-03-23 |
| 71 | ITBEES | 2024-11-01 | 2025-02-01 | CLOSED | -0.685871 | 13.145862 | 49.49 | 46.74 | 5.883611 | 0 | — | 0 | — |
| 3 | MOM100 | 2021-01-01 | 2022-02-01 | CLOSED | 0 | 59.134396 | 34.93 | 33 | 5.848485 | 0 | — | 0 | — |
| 98 | MOCAPITAL | 2026-05-04 | 2026-06-01 | CLOSED | 0 | 7.364048 | 56.86 | 53.89 | 5.511227 | 0 | — | 0 | — |
| 99 | MODEFENCE | 2026-05-04 | 2026-06-01 | CLOSED | -1.044413 | 5.019266 | 103.57 | 98.62 | 5.019266 | 0 | — | 0 | — |

The full path CSV contains all 107 episodes. Hard-stop observations compare raw daily closes with the original entry price; trail diagnostics compare daily closes with their own running daily-close peak. Neither diagnostic inserts any trade into the monthly strategy. All path checks include the exit-date close, and open episodes extend through the final mark. Intraday low/high excursions are not measured.


### Same-date stop/re-entry

| symbol | date | old_trade_id | new_trade_id | exit_reason |
| --- | --- | --- | --- | --- |
| SILVERBEES | 2026-07-01 | 85 | 104 | Trail |


### All raw daily OHLCV checks

| symbol | duplicate_dates | nonfinite_rows | invalid_positive_rows | invalid_ohlc_bounds | zero_volume_rows |
| --- | --- | --- | --- | --- | --- |
| NIFTYBEES | 0 | 0 | 0 | 0 | 0 |
| JUNIORBEES | 0 | 0 | 0 | 0 | 0 |
| MID150BEES | 0 | 0 | 0 | 0 | 0 |
| MIDSELIETF | 0 | 0 | 0 | 0 | 0 |
| MONIFTY500 | 0 | 0 | 0 | 0 | 0 |
| HDFCSML250 | 0 | 0 | 0 | 0 | 0 |
| MOM100 | 0 | 0 | 0 | 0 | 0 |
| BANKBEES | 0 | 0 | 0 | 0 | 0 |
| PSUBNKBEES | 0 | 0 | 0 | 0 | 0 |
| PVTBANIETF | 0 | 0 | 0 | 0 | 0 |
| FINIETF | 0 | 0 | 0 | 0 | 0 |
| ITBEES | 0 | 0 | 0 | 0 | 0 |
| PHARMABEES | 0 | 0 | 0 | 0 | 0 |
| AUTOBEES | 0 | 0 | 0 | 0 | 0 |
| CONSUMBEES | 0 | 0 | 0 | 0 | 0 |
| CONSUMER | 0 | 0 | 0 | 0 | 0 |
| FMCGIETF | 0 | 0 | 0 | 0 | 586 |
| CHEMICAL | 0 | 0 | 0 | 0 | 0 |
| METALIETF | 0 | 0 | 0 | 0 | 0 |
| OILIETF | 0 | 0 | 0 | 0 | 0 |
| COMMOIETF | 0 | 0 | 0 | 0 | 0 |
| INFRAIETF | 0 | 0 | 0 | 0 | 0 |
| CPSEETF | 0 | 0 | 0 | 0 | 0 |
| ICICIB22 | 0 | 0 | 0 | 0 | 0 |
| MOCAPITAL | 0 | 0 | 0 | 0 | 0 |
| MODEFENCE | 0 | 0 | 0 | 0 | 0 |
| MOREALTY | 0 | 0 | 0 | 0 | 0 |
| MOTOUR | 0 | 0 | 0 | 0 | 0 |
| GROWWPOWER | 0 | 0 | 0 | 0 | 0 |
| GROWWRAIL | 0 | 0 | 0 | 0 | 0 |
| GROWWHOSPI | 0 | 0 | 0 | 0 | 0 |
| DIVOPPBEES | 0 | 0 | 0 | 0 | 608 |
| EVINDIA | 0 | 0 | 0 | 0 | 0 |
| INTERNET | 0 | 0 | 0 | 0 | 0 |
| MNC | 0 | 0 | 0 | 0 | 0 |
| SELECTIPO | 0 | 0 | 0 | 0 | 0 |
| TOP10ADD | 0 | 0 | 0 | 0 | 0 |
| LOWVOLIETF | 0 | 0 | 0 | 0 | 0 |
| NV20IETF | 0 | 0 | 0 | 0 | 0 |
| QUAL30IETF | 0 | 0 | 0 | 0 | 0 |
| NIFTYQLITY | 0 | 0 | 0 | 0 | 0 |
| MONQ50 | 0 | 0 | 0 | 0 | 0 |
| HDFCGROWTH | 0 | 0 | 0 | 0 | 0 |
| MOM50 | 0 | 0 | 0 | 0 | 0 |
| MOMENTUM50 | 0 | 0 | 0 | 0 | 0 |
| MOVALUE | 0 | 0 | 0 | 0 | 0 |
| MON100 | 0 | 0 | 0 | 0 | 0 |
| MAFANG | 0 | 0 | 0 | 0 | 0 |
| HNGSNGBEES | 0 | 0 | 0 | 0 | 0 |
| GOLDBEES | 0 | 0 | 0 | 0 | 0 |
| SILVERBEES | 0 | 0 | 0 | 0 | 0 |
| LTGILTBEES | 0 | 0 | 0 | 0 | 0 |
| EBBETF0430 | 0 | 0 | 0 | 0 | 0 |
| GILT5YBEES | 0 | 0 | 0 | 0 | 0 |
| NIFTY500 | 0 | 0 | 0 | 0 | 1678 |


### All observed-session discrepancies

| symbol | date | kind |
| --- | --- | --- |
| NIFTYBEES | 2020-08-10 | Instrument session absent from benchmark |
| JUNIORBEES | 2020-08-10 | Instrument session absent from benchmark |
| MID150BEES | 2020-08-10 | Instrument session absent from benchmark |
| MOM100 | 2020-08-10 | Instrument session absent from benchmark |
| BANKBEES | 2020-08-10 | Instrument session absent from benchmark |
| PSUBNKBEES | 2020-08-10 | Instrument session absent from benchmark |
| ITBEES | 2020-08-10 | Instrument session absent from benchmark |
| CONSUMBEES | 2020-08-10 | Instrument session absent from benchmark |
| CPSEETF | 2020-08-10 | Instrument session absent from benchmark |
| ICICIB22 | 2020-08-10 | Instrument session absent from benchmark |
| DIVOPPBEES | 2020-08-10 | Instrument session absent from benchmark |
| SELECTIPO | 2020-08-10 | Instrument session absent from benchmark |
| MOM50 | 2020-08-10 | Instrument session absent from benchmark |
| MOVALUE | 2023-03-21 | ETF missing benchmark-observed session |
| MOVALUE | 2023-04-06 | ETF missing benchmark-observed session |
| MOVALUE | 2023-07-05 | ETF missing benchmark-observed session |
| MOVALUE | 2023-07-19 | ETF missing benchmark-observed session |
| MON100 | 2020-08-10 | Instrument session absent from benchmark |
| HNGSNGBEES | 2020-03-31 | ETF missing benchmark-observed session |
| HNGSNGBEES | 2020-08-10 | Instrument session absent from benchmark |
| GOLDBEES | 2020-08-10 | Instrument session absent from benchmark |
| EBBETF0430 | 2020-08-10 | Instrument session absent from benchmark |
| GILT5YBEES | 2021-04-09 | ETF missing benchmark-observed session |
| GILT5YBEES | 2021-06-17 | ETF missing benchmark-observed session |
| GILT5YBEES | 2021-07-23 | ETF missing benchmark-observed session |
| GILT5YBEES | 2021-08-03 | ETF missing benchmark-observed session |


## Appendix G — Verification checklist and missing test plan

**75 audit assertions passed; nine existing offline tests passed.** The assertion list below distinguishes calculation reproducibility from market-data/execution validation.

| check | passed | detail |
| --- | --- | --- |
| 68 monthly dates reproduced | True | — |
| Monthly portfolio_value | True | — |
| Monthly cash | True | — |
| Monthly n_held | True | — |
| Monthly monthly_return% | True | — |
| Monthly cumulative_return% | True | — |
| Monthly drawdown% | True | — |
| Monthly holdings | True | — |
| Monthly exits | True | — |
| Monthly entries | True | — |
| Closed trade symbol | True | — |
| Closed trade category | True | — |
| Closed trade entry_date | True | — |
| Closed trade exit_date | True | — |
| Closed trade entry_price | True | — |
| Closed trade exit_price | True | — |
| Closed trade qty | True | — |
| Closed trade cost | True | — |
| Closed trade proceeds | True | — |
| Closed trade pnl_inr | True | — |
| Closed trade pnl_pct | True | — |
| Closed trade hold_days | True | — |
| Closed trade peak_price | True | — |
| Closed trade exit_reason | True | — |
| Closed trade momentum_score_at_entry | True | — |
| All momentum-score keys reproduced | True | — |
| Score momentum_score | True | — |
| Score top_6 | True | — |
| Score held | True | — |
| No negative cash | True | — |
| Integer positive quantities | True | — |
| No more than six holdings | True | — |
| 107 sequential entry IDs | True | — |
| Final daily value reproduced | True | — |
| Daily maximum drawdown reproduced | True | — |
| Open position symbol | True | — |
| Open position category | True | — |
| Open position entry_date | True | — |
| Open position entry_price | True | — |
| Open position current_price | True | — |
| Open position qty | True | — |
| Open position cost | True | — |
| Open position current_value | True | — |
| Open position unrealised_pnl_inr | True | — |
| Open position unrealised_pnl% | True | — |
| Open position hold_days | True | — |
| Final profit decomposition | True | — |
| Summary formula CAGR% | True | — |
| Summary formula MaxDD% | True | — |
| Summary formula Sharpe | True | — |
| Summary formula Sortino | True | — |
| Summary formula Volatility% | True | — |
| Summary formula WinRate_M% | True | — |
| Summary formula BM_CAGR% | True | — |
| Summary formula Final_Value | True | — |
| Summary formula N_Trades | True | — |
| Summary formula Trade_WR% | True | — |
| Summary formula Avg_Hold_Days | True | — |
| Summary formula Avg_PnL% | True | — |
| Summary formula Best_Trade% | True | — |
| Summary formula Worst_Trade% | True | — |
| Summary formula Exit_SL | True | — |
| Summary formula Exit_Trail | True | — |
| Summary formula Exit_Rotation | True | — |
| Summary formula Alpha% | True | — |
| Summary formula Calmar | True | — |
| Annual return 2021 | True | — |
| Annual return 2022 | True | — |
| Annual return 2023 | True | — |
| Annual return 2024 | True | — |
| Annual return 2025 | True | — |
| Annual return 2026 | True | — |
| Original artifact unchanged: ETF_Momentum_Test_1_Results.xlsx | True | — |
| Original artifact unchanged: ETF_Momentum_Test_1_Report.html | True | — |
| Original artifact unchanged: data_coverage.json | True | — |

| Test ID | Purpose | Acceptance target |
| --- | --- | --- |
| T01 | Full replay prefix invariance | Truncate future prices after each checkpoint and compare all earlier scores, orders, quantities, cash and states; distinguish global inclusion from point-in-time eligibility. |
| T02 | Same-close execution alternative | Decide signal timestamp, order timestamp and price; test an explicit next-open or previous-close variant without relabeling it baseline. |
| T03 | Daily stop alternative | Rebuild peak updates and stop execution daily with defined gap handling; compare episodes and cash paths rather than retroactively editing exit labels. |
| T04 | Corporate-action oracle | Match independently verified split/dividend dates, pre/post prices, unit counts and cost bases; document vendor price-adjustment lineage. |
| T05 | Renamed-ticker history | Map ETF identities by reliable identifiers; check older aliases and identical 2023-12-20 start dates; verify duplicate/overlap stitching. |
| T06 | Exchange-calendar oracle | Confirm first sessions, budget/weekend/special sessions and benchmark gaps using an independent exchange schedule. |
| T07 | Missing sessions and halted trading | Remove an eligible trade-day bar, define stale-age/tradability limits and compare raw-observation versus calendar-forward-filled score semantics. |
| T08 | Volume and execution | Validate volume units; verify all zero-volume endpoints and MOM50 151.52% fill; apply feasible participation/spread/impact assumptions. |
| T09 | Threshold boundaries | Test exact SL/trail equality, simultaneous triggers, DMA equality, score ties and target rank 6 versus rank 7. |
| T10 | Cash and entry order | Test multiple new targets with insufficient cash, desired qty zero and scarce cash; verify fixed denominator six, rank-order allocation and no borrowing. |
| T11 | Initial/final dates | Start on holiday/weekend and mid-month; end before a later first monthly session or with missing last data; define cash accrual and CAGR elapsed span. |
| T12 | Metric oracles | Hand-calculate all metrics for short portfolios, constant returns, no downside, one downside observation and alternate conditional/RMS downside definitions. |
| T13 | Artifact skip/transaction | Change parameters with both outputs present; corrupt one/both files; interrupt between writing Excel and HTML; reject mismatched run identities. |
| T14 | Cache refresh and errors | Exercise corrupt ledgers, partial empty windows, vendor repairs, wrong-provider cached rows, nonnumeric prices, repeated timestamps and rate-limit retry exhaustion. |
| T15 | Minute-cache conversion | Test correct aware/naive timestamp rules, each exact minute, duplicates, nonregular sessions, short sessions and differences versus official daily Close. |
| T16 | HTML/browser visual checks | Open offline with network disabled; inspect every plot, empty-state case, year/heatmap label, sorting column, date/numeric sort and wide-table layout. |
| T17 | Comparison consistency | Match starting/ending marks, dividends, fees, fractional versus integer holdings and open/final-liquidated treatment for strategy and benchmark. |


## Appendix H — Audit conclusion

The frozen-input implementation is reproducible: all purchases, sales, quantities, cash, scores, marks and reported formulas match the saved baseline. Material execution and data-quality assumptions remain unresolved, especially same-close fills, zero/reported-insufficient volume, historical ticker coverage and corporate-action parity. The daily risk is materially larger than the monthly KPI. This report preserves those distinctions and supplies a complete evidence trail for QA; it does not declare the backtest market-validated or silently repair it.
