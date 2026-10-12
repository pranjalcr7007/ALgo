# Chain Ki Nind: Intraday Option-Selling Pilot

## Scope

Source document: `/Users/pranjal007/.gemini/antigravity/brain/716d9f25-f13c-4764-9da7-60f90dad5602/sleep_strategy_documentation.md`.

This is a separate August 2026 market-data pilot. It does not change the preferred swing-plus-ETF portfolio, deploy live orders, or reproduce the document's August 2023-February 2026 Stockmock capital returns. Original lot counts, original trade exports, named mutual funds and historical margin schedules were not supplied.

FYERS authenticated historical expiry discovery and expired option minute downloads worked for Nifty and Sensex. The previous local daily-option archive was insufficient for this intraday strategy. New raw data is stored under `data/external/sleep-strangle-fyers-aug2026` and can be reused.

Official API reference: [FYERS expired F&O history](https://github.com/FyersDev/fyers-c-sdk#expired-fo-historical-data).

## Trading Rules Tested

1. Discover actual historical option expiry dates and contract symbols from FYERS rather than projecting today's expiry weekdays into older periods.
2. Trade expiry day and the preceding observed index session, Monday-Thursday only. For August 2026, Nifty expiries were 4, 11, 18 and 25 August; Sensex expiries were 6, 13, 20 and 27 August.
3. Two independent short CE+PE setups, at 09:22 and 09:29 IST.
4. Target Nifty premiums of INR 75 per leg and Sensex premiums of INR 225 per leg. Choose nearest observed premiums using the last completed minute close, not the entry minute close or future high/low. Fill at the next minute open.
5. Strike search is bounded to plus/minus 5% of the known underlying price. Adaptive monotonic premium search checks adjacent strikes. It is not certified whole-chain exhaustive selection.
6. The source does not explicitly mandate OTM legs. The final pilot therefore searches both sides of spot. CE strike must be at least PE strike; equal-strike straddles are allowed and explicitly flagged. Inverted strikes are rejected. This clarification is needed before claiming an exact reproduction of a strategy called a strangle.
7. One lot per leg per setup: Nifty 65 units, Sensex 20 units, as frozen August pilot quantities. No capital-based compounding, additional leverage or shared allocation. Original video quantities are unknown.
8. Require prior completed minute volume to support at most 1% participation for the pilot quantity. No exit-liquidity model is present.
9. Initial buyback stop for each short leg is 150% of its actual entry fill price, equivalent to a 50% premium increase.
10. When one leg stops, reduce the remaining leg's stop to its own entry fill price. Each setup manages its own two legs independently; no cross-setup stop adjustment.
11. Close all surviving legs at the 15:15 minute open. No overnight positions, re-entry within a setup, profit target or discretionary trend filter.
12. Apply 0.8% adverse slippage to option premium on each entry and exit. Gap-stop buybacks fill at the observed open if above the stop, not at a fictitious guaranteed stop price.

## Stop-Timing Sensitivity

One-minute OHLC cannot reveal which leg hit its stop first or whether the surviving leg's high occurred before the first stop. Report both:

- `next_bar`: tighten the surviving stop beginning with the next minute; never retroactively use the earlier bar's high.
- `same_bar_conservative`: if the surviving leg's high also crossed its entry price in the first stop's minute, treat it as an immediate cost-stop exit and flag the ambiguity.

These are timing sensitivity scenarios, not mathematically proven bounds on actual fill outcomes. The next minute may itself gap, so earlier exit is not always worse economically.

## Costs

The pilot applies frozen current Rupeezy option brokerage of INR 20 per executed order, exchange charges, SEBI, an explicitly approximated IPFT component, stamp duty and GST. August 2026 option sale STT is modeled at 0.15% of premium. No MTF interest, DP fee, mutual-fund yield or personal income tax is added.

Sources: [Rupeezy option brokerage](https://support.rupeezy.in/support/solutions/articles/2100044909-what-s-the-brokerage-for-options-trades-), [Rupeezy pricing](https://rupeezy.in/pricing), [NSE option STT rates](https://www.nseindia.com/static/products-services/equity-derivatives-securities-transaction-tax).

Current tariff modeling is not historical contract-note reconciliation. Fractional modeled fills are not tick-rounded, and no bid/ask spread, order rejection, execution latency or circuit handling is simulated.

## Data Quality And Selection

Exact one-minute timestamps, finite positive OHLC prices, nonnegative volume, unique timestamps and valid candle bounds are required for both selected legs from entry through 15:15. Missing candles are never forward-filled to manufacture tradable prices. No-data contracts are explicitly cached as no-data, distinct from API failures.

Rejecting a setup based on full-day data completeness is a retrospective coverage restriction, not information that a trader would know at entry. It can introduce complete-case selection bias. The pilot records excluded opportunities rather than declaring complete coverage. Market-data candles also do not certify executable quotes or adequate depth.

Premium-target deviations and equal-strike geometry must be inspected. The first exploratory attempt aborted on an unquoted far-OTM contract; v2 also imposed OTM-only and 15% premium-tolerance restrictions that were not in the source. Use v3 for final nearest-premium pilot findings, not those earlier exploratory outputs.

## Important Risk Corrections

The source's assertion that trailing the other leg to cost guarantees a maximum daily loss is incorrect. A cost stop can gap, slip, fail to execute or still incur fees. Short calls have unbounded price risk. Intraday-only trading removes overnight exposure but not intraday jumps, gamma risk, trading halts or reversals.

The claims that markets are sideways 70% of the time and the reported Stockmock performance are unverified here. The document also reports INR 477,785 total profit, INR 23,467 drawdown and a return/MDD ratio of 8.18; simple division of those first two values is approximately 20.36, so the ratio definition or underlying inputs need clarification.

No portfolio return percentage is reported: historical SPAN/exposure/expiry-day margins, broker peak-margin rules, pledged-fund eligibility, haircuts, cash-equivalent classification and collateral NAV paths are not modeled. The INR 8.3 lakh illustration and assumed 12%/6% fund yields must not be treated as guaranteed additional returns. Funding cash for actual option losses is distinct from available collateral margin.

## Files And Repeat

- Engine: `nifty_strategy/sleep_strangle.py`
- Download/research runner: `scripts/research_sleep_strangle.py`
- Tests: `tests/test_sleep_strangle.py`
- Raw expired options and index minutes: `data/external/sleep-strangle-fyers-aug2026`
- Final pilot output: `reports/sleep-strangle-fyers-aug2026-v3`

```sh
.venv/bin/python scripts/research_sleep_strangle.py \
  --out reports/sleep-strangle-fyers-aug2026-v4
```

The runner reuses cached files and requires a new report directory. FYERS credentials remain local and are never included in reports. All API calls are read-only market-data calls.

Outputs: strategy metadata and data hashes, opportunity/data-quality audit, per-leg trades and fees, daily P&L, combined minute-mark P&L and timing-sensitivity comparison. Four focused tests cover fee reconciliation, cost-stop causality, loss beyond the nominal stop in a gap and missing-minute rejection; all 296 repository tests passed before the final selection clarification.

## Completed Pilot Findings

| Metric | Next-minute cost stop | Same-minute sensitivity |
|---|---:|---:|
| Net trading P&L, after fees/slippage | INR 845.96 | INR 1,009.32 |
| Modeled transaction fees | INR 2,253.91 | INR 2,253.84 |
| Completed setups | 20 | 20 |
| Option-leg trades | 40 | 40 |
| Traded days | 11 | 11 |
| Winning-day percentage | 45.45% | 45.45% |
| Worst day | INR -4,729.75 | INR -4,729.75 |
| Best day | INR 5,280.02 | INR 5,280.02 |
| Minute-closing-mark maximum P&L drawdown | INR -13,540.37 | INR -13,377.01 |

The primary next-minute scenario generated INR 7,145.34 net from five Nifty setups and INR -6,299.38 from fifteen Sensex setups. These are different lot quantities and different numbers of trades, not a risk-normalized comparison proving Nifty is intrinsically superior.

There were 32 scheduled opportunities. Twenty executed and twelve were excluded because independently selected fixed-premium CE/PE strikes were inverted (eleven Nifty, one Sensex). Ten accepted setups were strangles; ten were equal-strike straddles. No accepted setup was rejected for missing execution minutes. This is not a full unconditional schedule backtest, and the excluded opportunities must not be hidden.

Selected completed-minute premiums ranged from INR 63.70-81.35 for Nifty CE and INR 66.30-77.00 for Nifty PE; Sensex CE ranged INR 153.40-243.15 and PE INR 98.55-237.85. Some Sensex target deviations are substantial: adaptive search and the prior-volume filter do not certify that these were the closest whole-chain executable quotes. This is an implementation/data-selection limitation, not faithful evidence about an exact INR 225 policy. A full test needs an exhaustive chain or quote-availability audit plus a clearly specified premium-deviation rule.

Twenty leg exits were time exits, nineteen stop exits and one a gap-stop exit. A remaining Sensex call on 6 August exited above its cost stop after the other leg stopped, illustrating why the advertised loss guarantee is unsafe.

The result is marginally positive and most modeled pre-fee P&L was consumed by fees. It does not establish durable alpha, reproduce the claimed annual returns, or justify deployment. August 2026 is only a small development pilot. Next prerequisites are clarifying inverted/equal-strike treatment, exact original quantities, acceptable premium deviation, and historical margin/collateral rules, then extending to multiple market regimes without tuning against net profit.

The new discovery is useful independently: authenticated FYERS expired-minute data works for both exchanges. Cache and API adapter can support a larger options research dataset, which earlier daily files could not.
