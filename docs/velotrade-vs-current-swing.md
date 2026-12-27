# Article setups against the current swing strategy, on minute bars

Run 27 December 2026. Companion to `docs/velotrade-swing-strategies.md`.

**Result: without margin, neither the current swing-stock strategy nor any article setup beat holding the Nifty 500**
(+56%, or 18.2% a year, dividends excluded) between 2 May 2023 and 31 December 2025.

Same 459 stocks, Rs 5 lakh cash, no margin, Rupeezy Trader delivery charges and 5 bps slippage for every row.

| Strategy | Total return | Range, random signal order | Max daily drawdown | Average capital used | Profit factor |
|---|---:|---:|---:|---:|---:|
| Nifty 500 index | +56% | | -19% | 100% | |
| EMA pullback, 2R target | +40% | +20 to +70 | -15% | 82% | 1.31 |
| Fibonacci, 2R target | +39% | +21 to +56 | -22% | 79% | 1.24 |
| EMA pullback, article target | +25% | +4 to +55 | -15% | 74% | 1.17 |
| **Current swing, same sizing as the article** | **+9%** | +9 to +9 | -11% | 31% | 1.15 |
| **Current swing, own sizing (2.4% risk, 40% cap)** | **+9%** | +4 to +13 | -20% | 57% | 1.10 |
| Flag, 2R target | +5% | -13 to +17 | -33% | 73% | 0.99 |
| Flag, article target | +1% | -10 to +11 | -33% | 72% | 1.00 |
| Fibonacci, article target | -1% | -13 to +6 | -30% | 72% | 0.86 |
| Range bounce, 2R / article target | -5% / -8% | | -19% / -20% | 31% / 34% | 0.96 |
| RSI divergence | -10% | -11 to -8 | -14% | 21% | 0.62 |
| Breakout and retest, article / 2R target | -18% / -33% | | -35% / -39% | 72% / 68% | 0.94 / 0.83 |

Total return is the median of 15 random orders for simultaneous signals. Drawdown, capital used and profit factor come
from the single alphabetical run. Full figures: `research/velotrade_swing_2026-12-25/minute-comparison.csv`.

## What it says about the current strategy

- It produced 334 signals averaging +0.39% each after costs. The standard error is about 0.26%, so this sample cannot
  rule out an edge of zero. By signal year: -0.16% (2023), +0.63% (2024), +0.26% (2025).
- The published 67% to 93% a year came from the whole system with margin and the ETF sleeve. ETFs are not tested here.
- `docs/swing-trading-current-findings.md` reports 9% to 13% a year for an earlier cash-only version. That run covered
  October 2022 to August 2026 and assumed 0.24% charges per round trip. Rupeezy's delivery charges are about 0.53%,
  which by rough estimate explains most of the gap.
- It holds cash most of the time, and idle cash earns nothing here.

## How it was run

- Article signals use completed daily bars built from the minute data and enter at the next session's first minute.
  The current strategy uses its own 15-minute signals, 2 ATR stretch filter, 6% stop and target, support exit and
  10-session limit, with the live 30-second entry expiry.
- Exits are resolved minute by minute. If one minute touches both stop and target, the stop comes first.
- Sale proceeds can be reused from the next session. No rule was tuned.
- Check: on RELIANCE, TATAPOWER, SBIN and HAL to December 2024, all 20 trades matched the exit time, price and reason
  given by the project's own `simulate_sr`.

## Limits

- **The quarterly-results veto is off.** Its data file was lost. Earlier notes say it rejected only 11 entries in a
  full run, but its effect on this result is unknown.
- **Different price source** from earlier backtests: the IndianMarkets archive, see `docs/indianmarkets-canonical.md`
  (PR 2). It ends in December 2025.
- 465 stocks were available. Six failed the checks (over 3 missing sessions, under 98% of minutes, or an unexplained
  overnight jump above 25%): ABFRL, IFCI, PERSISTENT, PTCIL, TECHNOE, WELSPUNLIV.
- Today's Nifty 500 list is applied to the past, which flatters every stock strategy but not the index.
- The 2R variants were a planned second reading, but choosing them now because they did best would be hindsight.

## Repeat

Build the minute data as described in PR 2, then:

```sh
.venv/bin/python scripts/download_yahoo_daily.py --out data/yahoo_daily --symbols ^CRSLDX
.venv/bin/python scripts/compare_swing_minute.py prepare --out reports/minute-2023-2025
.venv/bin/python scripts/compare_swing_minute.py report --out reports/minute-2023-2025 --index 'data/yahoo_daily/^CRSLDX.parquet'
```
