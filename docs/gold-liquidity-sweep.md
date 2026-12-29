# Gold liquidity sweep (YouTube rule): backtest

Tested 29 December 2026. Research only; not part of the production strategy.

**Result: it loses money after Mudrex's fees.** On XAUT/USDT from 27 March to 28 December
2026, the plain rule made 229 trades, won 36%, and lost 0.58R per trade after costs. (1R is the
amount risked on one trade.) Before costs it made +0.09R, which is not clearly different from
zero. The stop is typically only 0.23% away, about $10, so one round trip of fees and slippage
costs about 0.67R. At that cost, a 1:2 trade must win about 56% of the time to break even.

Follow-up with slower candles, wider stops, two more videos and position sizing:
[gold-sweep-improvements.md](gold-sweep-improvements.md).

## Rule tested

From the screenshot and transcript: a 5-minute candle trades beyond yesterday's high or low and
closes back inside. Enter in the reversal direction, stop past the sweep, target 1:2.

The video leaves these open, so they are my choices:

| Question | Choice |
|---|---|
| Day boundary | 00:00 UTC (5:30 AM IST), the usual crypto daily candle. IST midnight also tested. Spot gold uses its broker's day. |
| Weekends | Included for XAUT, which trades all week; "weekdays only" also tested |
| Sweep spans several candles | Enter when one closes back inside; stop uses the whole sweep's extreme |
| Entry | Open of the next minute after the signal candle |
| Stop | 0.05% past the extreme (about $2 at $4,300) |
| Repeat sweeps | First per side per day; one position at a time |
| Exit | Stop or target only, with no time limit; stop first if one minute touches both |
| ATR rule | Day's range so far is at least 70% of the 14-day ATR of earlier days |
| Trend | Yesterday's close against its 20-day EMA; a 50-hour EMA also tested |
| Round numbers | A stop within $3 of a $10 level goes $3 past it |

**Costs:** Mudrex's published base fees of 0.05% for market orders and 0.02% for limit orders,
plus 18% GST. Entries and stops pay the market fee, targets the limit fee. Slippage of 0.01% per
market order is my assumption. The two 2026 perpetual tests include Binance's actual funding
through November; the spot tests include none.

## Data

Signals use 5-minute candles; exits are followed on 1-minute candles.

| Data | Period | Note |
|---|---|---|
| XAUT/USDT perpetual, Binance | 26 Mar - 28 Dec 2026 | Mudrex's own candles were not available; prices may differ slightly |
| XAU/USDT perpetual, Binance | 20 Dec 2025 - 28 Dec 2026 | First days after listing left out (broken candles) |
| Spot gold, Kaggle (novandraanugrah) | Oct 2004 - 30 Jan 2026 | Wicks over 2.5% past the candle body trimmed |

XAUT had no missing minutes and no 5-minute wick over 1%.

## Results

Average R per trade. "Before costs" shows whether the idea predicts anything.

| Data | Rule | Trades | Wins | Before costs | After Mudrex costs | Alpha 6 fees |
|---|---|---:|---:|---:|---:|---:|
| XAUT 2026 | Plain | 229 | 36% | +0.09 | **-0.58** | -0.35 |
| XAUT 2026 | ATR 70% + trend + round-number stop | 48 | 42% | +0.25 | **-0.06** | +0.05 |
| XAUT 2026, IST day | Plain | 206 | 40% | +0.19 | **-0.47** | -0.24 |
| XAUT 2026, IST day | All three | 49 | 47% | +0.41 | **+0.07** | +0.19 |
| XAU perpetual 2026 | Plain | 236 | 33% | -0.02 | **-0.70** | -0.46 |
| XAU perpetual 2026 | All three | 71 | 34% | +0.01 | **-0.33** | -0.20 |
| Spot 2005-2014 | Plain | 1,724 | 37% | +0.09 | **-0.57** | -0.35 |
| Spot 2005-2014 | All three | 371 | 36% | +0.06 | **-0.22** | -0.13 |
| Spot 2015-Jan 2026 | Plain | 2,085 | 34% | +0.03 | **-0.77** | -0.49 |
| Spot 2015-Jan 2026 | All three | 486 | 39% | +0.16 | **-0.23** | -0.09 |

The one positive Mudrex result (+0.07R) is 49 trades and well within luck; it turns negative when
the day starts at 5:30 AM IST instead of midnight. About 100 combinations were run, so a few good
ones are expected by chance.

## The video's claims

- **"At 1:2, four wins in ten is profitable."** True only without costs.
- **ATR 70% rule.** It cuts losses mainly by widening stops and trading less. Before costs it helped
  on spot gold since 2015 (+0.15R against +0.03R), but not in 2005-2014 or in 2026.
- **Trend filter.** Helped before costs on XAUT in 2026, not consistently elsewhere.
- **Stop past round numbers.** Slightly worse before costs in every data set. Slightly better after costs,
  only because the stop is wider.
- **Tightening a $21 stop to $12.** Bad after costs: the loss per trade roughly doubles, because the
  same fees are spread over a smaller risk.
- **"A pullback gives a better entry 5 to 7 times in 10."** The count is fair: an order halfway back to
  the stop filled 60-68% of the time within two hours. Results after costs were still worse.
- **Today's high/low instead of yesterday's.** No edge before costs overall, and worse after costs.

Not tested: fair value gaps, order blocks, volume profile and candle patterns, which the video does
not define precisely.

## Checks

- Random entries with the same sides and stop sizes average about zero before costs (-0.05R to
  +0.01R), so the simulator is not biased for or against the strategy in any meaningful way.
- A separate, simpler program reproduced all 229 plain XAUT trades with the same results.
- Tests confirm that later prices never change earlier trades.

## Rerun

```bash
pip install pandas numba
bash scripts/download_gold_1m.sh /tmp/gold 2026-11 28
python3 scripts/gold_liquidity_sweep.py /tmp/gold --out /tmp/gold-results
```
