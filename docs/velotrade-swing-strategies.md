# Velotrade article: six swing setups on Nifty 500 stocks

Tested 25 December 2026. Source: https://velotrade.com/blog/swing-trading-strategies

**Result: none is worth adding.** No setup beat simply holding the Nifty 500 in both periods. The nearest
candidates are the EMA pullback and Fibonacci entries with a plain 2R target. This is separate research; the preferred
swing and ETF strategy and the paper trading setup are unchanged.

## Results

Rs 5 lakh cash, no margin, Rupeezy Trader delivery charges and 5 bps slippage included. Each cell is the median
total return when simultaneous signals are chosen in random order. The range is lowest to highest.

| Setup | May 2023-Aug 2026, article target | same, 2R target | Jan 2015-Apr 2023, article target | same, 2R target |
|---|---:|---:|---:|---:|
| EMA pullback | +25% (+1 to +47) | +59% (+24 to +81) | -37% (-43 to -30) | +15% (-15 to +39) |
| Fibonacci retracement | -3% (-12 to +20) | +35% (+23 to +68) | +25% (+13 to +50) | +71% (+65 to +109) |
| Flag | -4% (-17 to +8) | 0% (-10 to +6) | -19% (-25 to +1) | -24% (-26 to -5) |
| RSI divergence | -3% (-5 to -2) | -4% (-5 to -2) | -1% (-2 to -1) | -1% (-2 to -1) |
| Range bounce | -12% (-17 to -10) | -15% (-16 to -12) | +5% (+4 to +6) | -2% (-3 to -1) |
| Breakout and retest | -14% (-28 to +2) | -44% (-46 to -42) | -66% (-74 to -60) | -75% (-84 to -70) |
| Nifty 500 index, dividends excluded | +53% | +53% | +124% | +124% |

Runs per cell, left to right: 15, 5, 5, 3. RSI divergence's article target is already 2R, so its two columns differ
only in run count.

- Order of selection matters: the default alphabetical order gave EMA pullback +39%, against +1% to +47% at random.
- Every setup's average signal lagged an equal-weight basket of the same stocks over the same days, in both periods.
  That basket has no costs, rebalances daily and starts at the signal close, so it is a demanding comparison.
- Costs take about 0.63% per round trip on a Rs 50,000 position. The average article-target signal earns between
  -1.4% and +0.7% after that.
- `research/velotrade_swing_2026-12-25/comparison.csv` has drawdown, win rate, profit factor and per-signal figures.

## Rules

Long only: overnight shorts are not available in cash equity, so bearish RSI divergence is not tested. Signals use
completed daily bars and enter at the next session's open. Exits are the stop, the target, or 60 sessions (our addition).
If a day touches both stop and target, the stop is assumed first. Risk is 1% of capital per trade (0.5% for RSI
divergence), with at most 10% of capital per position and 10 positions. The position cap often makes actual risk lower.

The article leaves most thresholds open. These were fixed before seeing results and were not tuned:

| Setup | Our reading |
|---|---|
| EMA pullback | Rising EMA20, price above SMA50, last two swing highs and lows rising. Low touches EMA20 within 5 bars, then the first bullish close above the prior high. Target: nearer of 2R and the 20-day high |
| Breakout and retest | 30-day base no taller than 6 ATR. Close above it, then a bullish return within 0.25 ATR of the level inside 10 sessions. Target: base height |
| Range bounce | 60-day range at least 4 ATR tall, two touches of each side, ADX below 25. Hammer or bullish engulfing at support. Sell half at the midpoint, the rest near resistance |
| Fibonacci | Leg of at least 5 ATR within 40 sessions. Hammer or engulfing in the 38.2%-61.8% zone, no close below 61.8%. Stop under 78.6%, target the prior high |
| RSI divergence | Lower low with higher RSI(14), first low below RSI 30, near an earlier swing low. Enter on a close above the high between the two lows |
| Flag | Pole of at least 5 ATR in 10 sessions, 3-15 session flag on lighter volume that gives back at most half. Close above the flag line |

Stops sit 0.1 ATR beyond the level (0.25 ATR for the range bounce). Exact logic: `nifty_strategy/article_swing.py`.

## Limits

- **Survivorship bias:** today's Nifty 500 list is applied to the past, which flatters returns, most of all in 2015-2023.
- **Yahoo daily prices,** adjusted for splits but not dividends, not the canonical minute archive on the Mac. History
  before any overnight jump above 35% is discarded. Stocks with under 250 bars are skipped: 481 were used in 2023-2026.
- **Price check:** 119 of 122 entry prices from the earlier Strategy 2 test fall inside Yahoo's range for that day. The
  other three are BOSCHLTD and VEDL on a different price scale, probably later corporate actions. VEDL was not used.
- **Not comparable with the current strategy:** its published results use margin and 15-minute signals. A fair
  comparison needs both run on the Mac's archive with the same capital and no margin.
- Another reading of the article's wording could give different results.

## Repeat

```sh
.venv/bin/python scripts/download_yahoo_daily.py --out data/yahoo_daily --start 2014-01-01
.venv/bin/python scripts/research_article_swing.py --daily data/yahoo_daily --priority-seeds 15 --out reports/velotrade-article
.venv/bin/python scripts/research_article_swing.py --daily data/yahoo_daily --priority-seeds 5 --target two_r --out reports/velotrade-2r
```

Omit `--daily` to read `data/canonical` on the Mac; that path has not been run yet. Add
`--start 2015-01-01 --end 2023-04-28` for the earlier period.
