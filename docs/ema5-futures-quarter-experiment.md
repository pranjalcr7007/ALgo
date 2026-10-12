# EMA5 expired-futures baseline: April-June 2026

Run from the repository root:

```bash
.venv/bin/python scripts/backtest_ema5_futures.py
```

Script: `scripts/backtest_ema5_futures.py`.
Tests: `tests/test_ema5_futures_experiment.py`.
Raw contract cache: `data/fyers/ema5-expired-futures/`.
Results: `reports/ema5-futures-apr-jun2026-v1/`.

## Frozen rules

Actual expired Nifty and Bank Nifty front-month futures, not synthetic
continuous futures or option premiums. Front contract switches on the
session following expiry; there are no overnight positions. FYERS expiry
and underlying-symbol endpoints determine actual identifiers. Downloads
begin March 25 for EMA warmup, but trading starts April 1 and ends June 30.
EMA carries between sessions within the same contract, not across rollovers.

Five-minute candles, EMA5 calculated from completed closes. A long alert has
high strictly below EMA; a short alert has low strictly above EMA. Only the
immediately following five-minute candle can trigger a strict break of the
alert high/low. Entry is at the trigger or worse opening price for a gap,
plus adverse slippage. Stop is the alert opposite extreme. Targets use
actual slipped entry-to-stop distance, independently tested at 2R and 3R.
One open position per index. No re-entry in the same five-minute block as
an exit. New qualifying alerts may trigger in subsequent blocks.
No entry at or after 15:20; existing positions exit at that minute's open.

One-minute stop/target collisions prioritize the stop. Entry-minute stops
are conservatively treated as post-entry even though the actual order is
unknown. Entry-minute targets are not credited. These assumptions are not
tick-accurate; reported ambiguity counts concern exit-minute collisions.

Each trade uses one lot: Nifty 65, Bank Nifty 30. This is a fixed-quantity
strategy experiment, NOT a capital-constrained portfolio backtest. Losses
can exceed an assumed starting balance because no such balance is supplied.
Do not interpret its P&L as feasible performance on a Rs200,000 account.
No MTF borrowing, leverage multiplier, compounding, historical margin
model, daily three-stop rule, resistance filter or discretionary context
filter is applied. It implements the user's supplied mechanical rules,
not every decision in the original video.

## Costs and data quality

Adverse slippage: 1bp per fill. Estimated brokerage Rs20 per order;
exchange transaction charge 0.00173% and SEBI charge 0.0001% of turnover;
GST 18% on brokerage plus these charges; stamp duty 0.002% on buys.
STT 0.05% on sell notional, effective April 1, 2026. Estimates need
reconciliation with the user's actual broker contract notes.

Tax source: https://www.nseindia.com/static/products-services/equity-derivatives-securities-transaction-tax
Lot source: https://nsearchives.nseindia.com/content/circulars/FAOP70616.pdf
FYERS endpoints: https://github.com/FyersDev/fyers-c-sdk#expired-fo-historical-data

Raw candles are retained. Any observed session containing invalid OHLCV,
or fewer/more than 375 regular minutes, is excluded in full, with dates in
the cache audit. Duplicate timestamps abort the run. This avoids silently
fixing prices. Counts alone do not detect wholly absent exchange sessions;
this result is preliminary until checked against an exchange calendar.
Bar data does not establish executable depth or historical bid/ask spreads.

## First results

| Index | Target | Trades | Net P&L, rupees | Net win rate |
| --- | --- | --- | --- | --- |
| Nifty | 2R | 344 | -476,021 | 26.16% |
| Nifty | 3R | 302 | -387,112 | 21.85% |
| Bank Nifty | 2R | 344 | -376,327 | 31.40% |
| Bank Nifty | 3R | 293 | -427,755 | 21.50% |

All gross P&L totals after slippage and before charges are negative too.
Costs significantly worsen losses. Drawdown in comparison.csv is CLOSED
daily P&L drawdown in rupees, not intraday mark-to-market account drawdown.
No variant was selected or deployed. These findings do not establish how
the discretionary trader performs, nor demonstrate an options variant.
