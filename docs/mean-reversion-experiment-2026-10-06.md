# Hourly Bollinger Mean Reversion Experiment

## Result

Standalone long-only Indian-stock translation of the supplied Freqtrade/NEAR perpetual strategy. Period: 2 May 2023 through 31 August 2026. Current preferred swing/ETF configuration unchanged.

| Metric | Result |
|---|---:|
| Initial real capital | INR 500,000 |
| Final equity | INR 75,179.65 |
| Net return | -84.96% |
| CAGR | -43.37% |
| Maximum sampled minute drawdown | 89.04% |
| Maximum daily drawdown | 88.58% |
| Closed trades | 1,360 |
| Win rate before financing | 40.88% |
| Profit factor before financing | 0.7951 |
| Trading P&L after fees, before financing | INR -284,007.44 |
| Transaction charges | INR 310,254.31 |
| Financing including GST | INR 140,812.91 |
| Mean holding calendar days | 6.97 |
| Simulated margin liquidations | 0 |

Trading charges are already deducted from trading P&L and must not be subtracted again. Pre-fee trading P&L on these recorded fills was only about INR 26,246.87; slippage remains embedded. This arithmetic attribution is not a zero-cost portfolio rerun.

## Rules and Explicit Assumptions

- Long only, with no ETFs. Overnight stock shorts via MTF are not a substitute for crypto perpetual shorts.
- Use full session-anchored one-hour bars and full four-hour bars. NSE's 135-minute final remainder is not treated as a four-hour candle; the 15-minute final remainder is not treated as an hourly candle. Four-hour closes occur at 13:15 IST.
- Bollinger center: SMA20; bands: plus/minus two population standard deviations. Population standard deviation is an explicit convention because the source document does not specify it.
- Wilder RSI14 and ADX14 on four-hour bars; ADX14 and ATR14 on hourly bars. Period 14 is an explicit assumption where unspecified.
- Buy when completed hourly close is below its lower band, hourly ADX >20, last available four-hour ADX >25 and four-hour RSI >55.
- Enter at the next observed executable minute open, with modeled slippage and funding/liquidity constraints.
- Freeze the stop at signal close minus 4.5 times hourly ATR. This follows the source's numerical formula, not its conflicting descriptive wording about the signal low. Invalid stop references block entry.
- Stop at observed gap open if worse than the stop; otherwise minute-low touch fills at stop with modeled slippage.
- Exit at the next executable minute open after an hourly close above the upper band. No fixed percentage target, partial profit or practical holding cap. Positions remaining at the end are closed for accounting.
- No existing fundamental veto, EMA stretch filter, support zones, ETF rotation or hyperparameter optimization.

## Funding and Data

Same comparison profile: INR 5 lakh real capital, INR 50 lakh virtual sizing reference, 2.4% virtual-reference risk, 40% virtual-reference position cap, 10 positions maximum, aggregate planned stop risk capped at 10% of real NAV. Actual per-share risk uses the frozen ATR stop plus modeled friction. Current Rupeezy Trader per-symbol margins and fees, interest 14.99% plus modeled 18% GST, funded-lot accounting. Virtual money is not actual cash.

Reuse FYERS raw candles plus validated repairs for the 484 QA-qualified stocks. 15,147 candidate signals across 481 stocks; signals are not all executed. Source hashes saved. Approximately 270 MB of compact execution caches preserve every potential entry-to-next-exit interval plus final marks; a daily clock preserves financing dates. Readers close before yielding to avoid too many open files.

## Interpretation

The long-only translation failed before financing and deteriorated further after interest. Stop/gap-stop trades lost approximately INR 12.82 lakh in aggregate, whereas opposite-band exits earned approximately INR 10.03 lakh net before financing. It is not evidence that every mean-reversion strategy fails, nor a verified reproduction of the source's crypto long/short result.

This is development evidence, not an untouched test. Survivorship bias, unverified price adjustments, current broker tariffs applied retrospectively, simplified RMS/settlement, and absent bid/ask/circuit/exit-liquidity modeling remain. No live readiness claim.

## Files and Verification

- Input document: `/Users/pranjal007/.gemini/antigravity/brain/c8339600-5392-4b89-a0bf-7cd2f26e4ab9/MeanReversionStrategy.md`
- Features: `nifty_strategy/mean_reversion.py`
- Runner: `scripts/research_mean_reversion.py`
- Execution: isolated `mean_reversion` mode in `nifty_strategy/sr_backtest.py`
- Results: `reports/mean-reversion-rupeezy-trader-484stocks-2023-2026-v1`
- Full suite: 281 tests passed. Feature prefix invariance, full-bar duration, compact candidate windows and ATR-stop/next-open exits tested. Fee totals match fill totals; ledger error below INR 0.001.

Run into a new output directory:

```sh
.venv/bin/python scripts/research_mean_reversion.py --out reports/mean-reversion-rupeezy-trader-484stocks-2023-2026-v2
```
