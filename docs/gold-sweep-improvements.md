# Improving the gold sweep: more setups and position sizing

Tested 29 December 2026, following [gold-liquidity-sweep.md](gold-liquidity-sweep.md). Research
only; not part of the production strategy.

**Result: no version is reliably profitable after Mudrex's costs.** Of 462 combinations, none was
clearly profitable (t above 2, at least 30 trades) in any of the four data sets. Two were slightly
positive in both long periods. The better one is the only version worth watching on paper.

## How it was tested

- Every combination was ranked on spot gold from October 2004 to 2014 only. The winner of each setup
  was then checked on 2015 to January 2026, and on the 2026 XAU and XAUT perpetuals.
- 2005-2026 had already been used for the first test, so the later data is not completely unseen.
- Costs are the same as before: 0.05% market and 0.02% limit fees, 18% GST, 0.01% slippage.
- Buys on spot data also pay 5% a year in funding, and sells receive nothing. That is an assumption.
  In 2026, buys actually paid about 5% a year on XAUT and 11% on XAU (Binance).
- 1R is the amount risked on one trade.

## Setups

| Setup | Source | My reading |
|---|---|---|
| Yesterday's or last week's high/low | First video, slower | 5-minute to 4-hour candles, optional trend and 70% ATR filters |
| Outer swing sweep | English video ("external liquidity") | High/low of the last 50 or 100 candles, ignoring the newest five |
| Trend-side sweep | Hindi video, 6:51 to 10:47 | A one- or two-day move of at least one ATR. Price must not close past its 50% or 60% pullback line. Trade the sweep of the newest swing inside the pullback, with the move only. Targets 2.5R and 4R |
| Value area sweep | Hindi video, 11:11 to 13:12, and the 11:30 screenshot | Edges of the band holding 70% of volume. Main version: previous session plus today up to 4 PM IST, traded after 4 PM. Targets 2R, 3R or the other edge |

Each was run with the plain sweep stop and with stops widened to at least 0.25%, 0.5% or 1% of price
(not every width for every setup).

## Results

The winner of each setup, average R per trade after costs:

| Setup and winning settings | Chosen on 2005-14 | Check 2015-26 | XAU Feb-Dec 2026 | XAUT 2026 |
|---|---:|---:|---:|---:|
| Last week's high/low: 1-hour, trend filter, 1% stop, 3R | +0.04 (114 trades) | **-0.18** (113) | +1.58 (6) | +0.93 (4) |
| Outer swing: 1-hour, 100 candles, trend filter, 1% stop, 2R | +0.01 (224) | **-0.20** (236) | +0.19 (44) | +0.24 (29) |
| Trend-side: 1-hour, two-day move, 60% line, 1% stop, 4R | +0.02 (247) | **+0.13** (218) | +0.14 (39) | -0.14 (30) |
| Value area: 5-minute, two sessions to 4 PM, 0.5% stop, 3R | -0.12 (1,125) | **-0.32** (1,025) | -0.45 (90) | -0.30 (78) |

- **Wider stops help the most**, because the same fees become a smaller part of the risk. For the
  trend-side sweep on 2005-14, the average loss shrank from about -0.79R with the plain stop to about
  -0.08R with a 1% stop. It approaches break-even without giving a real profit.
- **The trend-side sweep is the only idea that held up at all.** Before costs it made +0.19R and +0.33R
  in the two long periods. After costs, +0.13R in 2015-26 is still within luck (t = 0.9), and it lost
  on XAUT in 2026.
- **The value area setup lost in all 54 versions on both long periods.** The video says it wins more
  than 60-65% of the time. At 1:2 it won 34-37% on the long history and 23-34% on the 2026 perpetuals.

### Volume used for the value area

The video uses COMEX futures volume. The long tests use spot tick counts, and the 2026 tests use Binance's
own contract volume, so both are stand-ins. Real futures volume was available only for the last 60 days
(Yahoo, `GC=F`, 5-minute candles). On it, the two-session version with a 0.25% stop and 2R target won
48% of 27 trades and made +0.11R after costs. That is better, but 27 trades prove little.

## Position sizing

Sizing changes how fast an edge or a loss compounds. It can't turn a losing rule into a winning one.

For the trend-side winner, spot gold 2015 to January 2026:

| Risk per trade | Leverage cap | Return a year | Worst drop | Chance of a 50% drop |
|---:|---:|---:|---:|---:|
| 0.25% | 3x | 0.6% | -9% | 0% |
| 0.5% | 3x | 1.2% | -17% | 0% |
| 1% | 3x | 2.2% | -32% | 1% |
| 2% | 3x | 3.5% | -54% | 31% |
| 5% | 3x | 4.3% | -70% | 72% |

This is its best long period. In 2005-14 it made about 0% a year at 0.25-1% risk, and lost at 2% and
above with a 3x cap. Holding gold returned about 14% a year in 2015-26 with a worst drop of 21% (daily
closes). Chances come from reshuffling the trades 1,000 times.

**If this is ever paper traded:** risk 0.5% of the account per trade and cap the position at 1x the
account. Size = (account x 0.5%) / stop distance. With a 1% stop, that is a position of half the account.

## Not tested

Order-flow tools (Bookmap, gamma levels), fair value gaps and order blocks. Stops and targets were not
moved during a trade, although the Hindi video sometimes holds past 2.5R.

## Checks

- Tests confirm that later prices never change earlier trades, in the old and new setups.
- The value area window is checked against a separate calculation of the same two sessions.
- A trade still open when the data ends now blocks later trades. This changed a few first-test variants
  slightly; the largest was the IST-day plain rule, from 210 to 206 trades.

## Rerun

```bash
bash scripts/download_gold_1m.sh /tmp/gold 2026-11 28
python3 scripts/gold_sweep_improve.py /tmp/gold --out /tmp/gold-results
```
