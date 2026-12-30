# Liquidity sweep buys on Nifty 50 stocks

Tested 29-30 December 2026 at Pranjal's request, after the gold tests
([rule](gold-liquidity-sweep.md), [improvements](gold-sweep-improvements.md)). Research only; not part
of the production strategy.

**Result: delivery made some money but less than simply holding the stocks, and MTF lost money.**
Rs 1 lakh from January 2021 to 28 December 2026, using the version that did best in 2021-23:

| | Ends at | A year | Worst drop | Range over signal orders |
|---|---:|---:|---:|---:|
| Sweep buys, delivery | Rs 1.45 lakh | 6.4% | -27% | 1.20 to 1.75 lakh |
| Sweep buys, MTF at 2x | Rs 0.90 lakh | -1.8% | -57% | 0.57 to 1.45 lakh |
| Sweep buys, MTF at 4x | Rs 0.33 lakh | -17.1% | -87% | 0.10 to 1.00 lakh |
| Holding the same stocks | Rs 2.18 lakh | about 14% | - | - |
| Nifty 50 index | Rs 1.81 lakh | 10.4% | -17% | - |

Dividends are left out everywhere. "Range" is the lowest and highest of 10 random orders for signals
arriving at the same minute; "Ends at" is the middle one.

## How it was tested

- **Stocks:** the Nifty 50 members of January 2021, so none is picked for how it did later. HDFC has no
  data after its merger, which leaves 49. Tata Motors stops before its October 2025 demerger; its
  passenger car successor TMPV is used for 2026.
- **Buys only:** delivery and MTF can't sell short, so sweeps of highs are left out.
- **Prices:** minute candles for 2021-2025 (`docs/indianmarkets-canonical.md`), and Yahoo hourly candles for
  2026. Within an hour, a stop is assumed to come before a target. 15-minute versions can't be checked on 2026.
- **300 combinations**, chosen on 2021-23 and checked on 2024-25 and 2026: lows of yesterday or last week,
  outer swing lows, trend-side sweeps and the previous session's value area. Candles are 15 minutes to one
  day. Stops are the sweep's own or at least 2% or 4%, and targets 2R to 5R.
- **Gaps:** a stock opening below the stop is sold at that open.
- **Charges:** Rupeezy trader plan from `nifty_strategy/rupeezy_costs.py` (brokerage, STT, stamp, exchange,
  depository, pledge, GST), with MTF interest at 14.99% plus GST. Slippage of 0.05% per market order is
  an assumption. Income tax is not included.
- **Account:** Rs 1 lakh in five equal slots, whole shares only. MTF at 4x is close to Rupeezy's published
  limits for these stocks (3.8x to 5x in October 2026). Broker margin calls are not simulated.

## Per trade

Best version of each setup on 2021-23; average profit after all charges, as a share of your own money.
All four picks use stops of at least 4%.

| Setup | Way | 2021-23 | 2024-25 | 2026 |
|---|---|---:|---:|---:|
| Outer swing low: daily candles, 50-day low, 5R | Delivery | +3.8% | +1.2% | +0.2% |
| | MTF 4x | +6.3% | -2.2% | -4.9% |
| Yesterday's low: 1-hour, 70% ATR filter, 5R | Delivery | +1.7% | +0.6% | -0.4% |
| | MTF 4x | +1.2% | -3.9% | -6.4% |
| Value area low: 1-hour, previous session, 3R | Delivery | +0.7% | +0.2% | -0.9% |
| | MTF 4x | -0.1% | -3.1% | -6.5% |
| Trend-side: 1-hour, 10-day move, 50% line, 4R | Delivery | +1.6% | -0.3% | -2.0% |
| | MTF 4x | +1.3% | -5.5% | -11.2% |

Across all versions with at least 30 trades, delivery was profitable in 116 of 284 in 2021-23, 72 of 284 in
2024-25 and 2 of 173 in 2026. With MTF it was 37, 9 and 0.

- **Why MTF loses:** the best version holds a trade for about two months. At 4x, interest over 55 days costs
  about 8% of your own money, more than the trades earn.
- **The one encouraging sign:** the 50-day low version beat random entries in the same stocks before costs in
  all three periods. The edge shrank each time (+0.98R, +0.41R, +0.21R), and only 2021-23 is clearly
  above zero after charges.
- **Stronger stocks don't rescue it.** With today's Nifty 50, which flatters the result because those stocks
  are known to have done well, delivery ended at Rs 1.48 lakh and MTF 4x at Rs 0.35 lakh. Holding those
  stocks made Rs 2.64 lakh.

## Rerun

```bash
python3 scripts/download_indianmarkets_parquet.py --universe config/nifty500.csv --out /tmp/n50/raw
python3 scripts/build_indianmarkets_canonical.py --source /tmp/n50/raw --out /tmp/n50/canon --symbols <the 49 stocks>
python3 scripts/download_nifty50_hourly.py /tmp/n50
python3 scripts/nifty50_sweeps.py /tmp/n50 --out /tmp/n50/out
```

TATAMOTORS is no longer in `config/nifty500.csv`; add it to a universe file of your own.
