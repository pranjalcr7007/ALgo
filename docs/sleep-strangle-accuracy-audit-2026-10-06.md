# Sleep Strategy: Accuracy Audit

## Status

August 2026 research pilot improved and rerun. Not live-ready, not a verified capital-backed account simulation, and not a reproduction of the advertised August 2023-February 2026 Stockmock results. Preferred swing/ETF code and allocation are unchanged. All downloads were read-only; no orders were placed.

Source strategy: `/Users/pranjal007/.gemini/antigravity/brain/716d9f25-f13c-4764-9da7-60f90dad5602/sleep_strategy_documentation.md`.

## Downloaded Data

| Dataset | Location | Findings |
|---|---|---|
| FYERS expired option minute OHLCV and OI | `/Users/pranjal007/Documents/ChatGPT/ALgo/data/external/sleep-strangle-fyers-aug2026` | Scanned all 3,278 discovered contracts over eight August expiries. 1,634 returned candles, totaling 4,733,184 rows; 1,644 returned explicit no-data responses. No-data is not silently treated as a download failure or executable quote. |
| FYERS index minutes | Same directory | Used to identify observed sessions and historical expiry-adjacent dates. |
| NSE dated contract masters | `/Users/pranjal007/Documents/ChatGPT/ALgo/data/external/sleep-strangle-reference-aug2026` | 17 dated masters including July 31, with contract IDs, lot sizes and tick sizes; filtered parquet copies retained. |
| NSE Clearing historical SPAN | Same reference directory | 96 snapshots, six per date; original ZIPs retained with creation timestamps and hashes. |
| NSE official F&O bhavcopies | Same reference directory | 16 daily files for independent contract/price/volume checks. |
| Fees and broker policy | Same reference directory | March 2026 NSE fee circular and February 2026 Rupeezy RMS policy downloaded. |

Option data occupies approximately 72 MB; reference files approximately 885 MB. These new files are local; the external HDD is not required for this pilot. Free local disk space was approximately 3.6 GiB after downloads.

## Corrections Made

1. Replaced sampled monotonic strike search with exhaustive selection from every discovered contract. Selection uses the last completed minute close, never the entry minute's later close or high/low.
2. Choose the nearest premium first, then apply the explicit prior-minute 1% volume-participation check. Do not silently switch to a farther-premium contract to pass liquidity.
3. Retained target premiums of INR 75 Nifty and INR 225 Sensex. The fixed-premium variant permits inverted strikes; the separately tested non-inverted variant rejects them. The source does not settle this ambiguity.
4. Applied adverse INR 0.05 tick rounding to fills and stops. Selected Nifty contracts match dated masters at lot 65 and tick INR 0.05. Sensex lot 20/tick INR 0.05 remain assumptions without dated contract verification.
5. Corrected NSE IPFT to INR 0.01/crore from March 2026. Exchange charge is INR 3,552.99/crore of premium, making the combined exchange/IPFT amount INR 3,553/crore; option-sale STT is 0.15% in August 2026. Modeled brokerage is INR 20 per executed order, with GST, SEBI and buy-side stamp duty. No MTF interest or fictional fund returns are added.
6. Preserved 50% premium stop per leg, survivor stop moved to actual entry fill, independent setups at 09:22 and 09:29, and 15:15 square-off. Gaps fill worse than the stop where required.
7. Kept both next-minute and same-minute stop-adjustment sensitivities. These are not certified bounds on actual execution.
8. Corrected independent daily reconciliation to include 09:15-15:39: derivatives trading extended to 15:40 in August 2026. This does not change the strategy's 15:15 exit.

## Results

All figures below include modeled fees and adverse slippage. One lot per leg per setup, without capital-based compounding. Maximum drawdown is measured on combined minute-close marked P&L, not a percentage of verified account equity.

| Whole-chain policy | Setups | Traded days | Net P&L | Fees | Winning days | Maximum P&L drawdown |
|---|---:|---:|---:|---:|---:|---:|
| Fixed premium, permitting inverted strikes; next-minute cost stop | 32 | 16 | INR -5,577.28 | INR 3,706.28 | 43.75% | INR -16,769.93 |
| Reject inverted strikes; next-minute cost stop | 13 | 7 | INR -3,374.71 | INR 1,498.71 | 28.57% | INR -13,548.16 |

The fixed-premium variant's same-minute sensitivity was INR -5,414.21; the non-inverted sensitivity was INR -3,211.64. Fixed-premium worst day: INR -5,888.08; best day: INR 9,480.20. Nifty contributed INR 3,606.31 and Sensex INR -9,183.58; these are not equal-risk comparisons.

Fixed-premium geometry: 19 inverted setups, eight strangles and five equal-strike straddles. All 32 scheduled setups passed the selected-leg execution-minute checks. The non-inverted policy excluded those 19 by definition.

The earlier sampled v3 result of INR +845.96 is not confirmed by exhaustive selection. Both selection and tick/fee modeling changed; do not attribute the difference solely to market performance or one isolated correction. The old result is retained for audit, not selected as the winner.

### Execution Sensitivity

Adverse slippage percentages use option premium per side as their denominator, not account NAV or underlying notional. Entries are held fixed; changed fills can change subsequent stop triggers.

| Premium slippage per side | Next-minute net P&L | Same-minute net P&L |
|---|---:|---:|
| 0.4% | INR -3,972.86 | INR -4,040.88 |
| 0.8% | INR -5,577.28 | INR -5,414.21 |
| 1.6% | INR -12,314.84 | INR -12,349.86 |

These percentages are illustrative stresses, not historically calibrated bid/ask costs. They do not model failed stop-limit orders, exchange price-protection bands, broker outages or margin liquidation.

## Independent QA And Capital Audit

Seventeen unique selected Nifty contract-days were matched to official bhavcopies. Daily open/high/low matched for all seventeen. Three volume totals matched exactly; fourteen retain differences, with maximum absolute discrepancy approximately 0.039% after converting exchange contracts to units. Last-trade/closing-price differences are reported separately, not overwritten. This supports the broad daily data but cannot prove every minute or an executable spread.

Twenty-five selected Sensex contract-days lack an independently downloaded BSE reference. Public probes for BSE masters, bhavcopies and risk ZIPs returned HTTP errors or HTML instead of usable data. Such responses were not accepted as valid archives.

`capital-audit` replays Nifty positions against dated NSE risk arrays at entry/exit events, plus a single-leg staging sensitivity. Contract matching uses the latest strictly earlier master, with exact expiry validation using the exchange's 1980 epoch. This avoids expiry-day masters that have already dropped expiring contracts. All 32 Nifty leg entries match prior dated lot/tick/expiry evidence.

Maximum calculated Nifty exchange margin across the sampled events was INR 572,185.12. This is a partial requirement estimate, not total capital used, minimum safe account equity or certified Rupeezy margin. It exceeds INR 5 lakh before adding any loss/cash buffer; the INR 8.3 lakh illustration still cannot be declared sufficient for the entire strategy.

XML creation timezone and actual publication latency are not verified; the audit conservatively treats creation timestamps as UTC. This is a conservative availability assumption, not a guarantee that computed margins are conservative. It does not reconstruct every intraday RMS update.

NSE SPAN files also contain Sensex portfolio labels. That does not establish the broker's historical clearing route, matched BSE contract master or applicable ICCL margin. They have not been silently substituted as verified Sensex broker margins. `margin_verified` and `full_portfolio_capital_known` remain false.

## Still Missing: Exact Requirements

- Original video/Stockmock preset and per-trade export: exact lot counts, entry times, premium tolerance, allowed strike geometry, stop order type and any discretionary exclusions.
- Starting account cash confirmation: INR 8.3 lakh from the document or the usual INR 5 lakh. Current results use fixed units, not either account allocation.
- Dated Sensex contract masters and applicable clearing-house risk files, including lot/tick evidence and historical exposure/additional margins.
- Historical Rupeezy margin/RMS records or an independent margin reconciliation, including basket staging, broker buffers, crystallized losses and cash-obligation treatment.
- Exact mutual-fund scheme names/ISINs, units, pledged dates, historical NAVs, approved haircuts and cash-equivalent classification. Debt mutual funds are not automatically cash collateral; the source's 6%/20% haircuts and assumed yields are unverified.
- Historical tick or quote/BBO data and recorded fills to measure spread, cross-leg trigger ordering, latency, partial fills and rejected stops. FYERS minute candles cannot supply this missing information.

Do not compute a verified ROI or declare the document's INR 6.13 lakh estimated margin adequate until these inputs are resolved. Naked short-call risk is not capped by a stop order. Collateral value is not spendable settlement cash. A one-month development sample cannot validate a durable strategy.

## Scripts And Outputs

- Engine: `/Users/pranjal007/Documents/ChatGPT/ALgo/nifty_strategy/sleep_strangle.py`
- Download/backtest: `/Users/pranjal007/Documents/ChatGPT/ALgo/scripts/research_sleep_strangle.py`
- Reference downloader: `/Users/pranjal007/Documents/ChatGPT/ALgo/scripts/download_sleep_references.py`
- Partial exchange-margin audit: `/Users/pranjal007/Documents/ChatGPT/ALgo/scripts/audit_sleep_capital.py`
- Independent daily reconciliation: `/Users/pranjal007/Documents/ChatGPT/ALgo/scripts/reconcile_sleep_options.py`
- Execution sensitivity: `/Users/pranjal007/Documents/ChatGPT/ALgo/scripts/stress_sleep_execution.py`
- Main report: `/Users/pranjal007/Documents/ChatGPT/ALgo/reports/sleep-strangle-accuracy-aug2026-v2`
- Non-inverted comparison: `/Users/pranjal007/Documents/ChatGPT/ALgo/reports/sleep-strangle-accuracy-noninverted-aug2026-v2`

Reports include source hashes, download coverage, opportunity QA, trades, itemized charges, daily/minute P&L, execution stresses, independent candle reconciliation and the partial capital audit. Intermediate v1 outputs are retained for provenance; v2 incorporates the exact INR 3,552.99 exchange component and supersedes v1. The difference is a few paise and does not change the verdict.

## Sources

- [FYERS expired F&O API](https://github.com/FyersDev/fyers-c-sdk#expired-fo-historical-data).
- [NSE March 2026 fee circular](https://nsearchives.nseindia.com/content/circulars/FA73061.pdf).
- [NSE STT rates](https://www.nseindia.com/static/products-services/equity-derivatives-securities-transaction-tax).
- [NSE session timings and CAS references](https://www.nseindia.com/static/products-services/closing-auction-session). A guessed direct PDF URL returned 404; the official page was verified instead.
- [NSE Clearing margin rules](https://www.nseclearing.in/risk-management/equity-derivatives/margins).
- [Rupeezy pricing](https://rupeezy.in/pricing) and [Rupeezy RMS policy](https://static.rupeezy.in/cms/file_resource/2026/02/26/RMS_POLICY_2602026.pdf).
- [Rupeezy collateral eligibility](https://support.rupeezy.in/support/solutions/articles/21000004957-which-stocks-and-mutual-funds-can-i-pledge-with-rupeezy-for-collateral-margin-). Current public guidance is not proof of historical scheme eligibility.
- [Marginism calculator](https://github.com/marketcalls/marginism), pinned to 0.1.1. It is not an exchange- or broker-certified margin reconciliation.

Verification: all 298 repository tests passed. Margin and reconciliation scripts also ran against actual downloaded files. Remaining gaps above are explicit, not silently filled with assumptions.
