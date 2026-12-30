# Replicating the October 2026 backtests

> **Correction, 29 December 2026:** the ETF results below are inflated. NSE's daily files have odd ETF opening prints that no real order could
> fill at (NIFTYBEES at 132.00 on 20 April 2021 between closes of 154.09 and 153.29). With opens held within 1% of the nearby closes, ETFs alone
> under the current rules make about +165% at 0.1% buying cost and -42% at 0.5%, instead of +1,834% and +456%. Corrected results: docs/current-strategy-2021-2026.md.

Run 28-29 December 2026. October's price files, quarterly results and trade lists are lost, so these are reruns of the written rules on
rebuilt data, compared with the totals in the October documents. Rs 5 lakh start, 2 May 2023 to 31 August 2026, after charges and interest.

**Result: the monthly versions largely reproduce. The weekly ones end about 23% lower than October's.**

| Run | October report | No quarterly check | Rebuilt check, v2 prices | Rebuilt check, v3 prices | Final balance vs October (v3) |
|---|---:|---:|---:|---:|---:|
| Rupeezy costs, monthly ETF review | +625% (fall -35%) | +441% | +590% | +598% (-35%) | 4% lower |
| Same 4x margin at 14%, monthly | +873% (-36%) | +459% | +737% | +762% (-36%) | 11% lower |
| Rupeezy costs, weekly ETF review | +751% (-37%) | +491% | +572% | +559% (-38%) | 23% lower |
| Weekly, new ETFs in cash after Rs 20 lakh | +744% (-35%) | +484% | +563% | +551% (-36%) | 23% lower |

| | October | v3 rerun |
|---|---:|---:|
| Same 4x: swing / ETF trades | 188 / 103 | 196 / 102 |
| Same 4x: win rate, forced margin sales | 57.7%, 10 | 56.0%, 13 |
| Rupeezy monthly: swing / ETF trades | 185 / 105 | 193 / 103 |
| Rupeezy monthly: win rate, forced margin sales | 56.2%, 9 | 56.4%, 9 |
| Rupeezy weekly: ETF trades, forced margin sales | 248, 21 | 257, 26 |

## What explains the gap

- **The quarterly check, mostly.** It lets a stock through only if quarterly sales and profit grew from a year earlier, the last four
  quarters were profitable and the price is 15-40% below its one-year high. Stocks without enough results pass. The file covered about
  13 quarters, so it rejected nothing before mid-2024. Without it there are about twice as many swing trades.
- **Not ETF prices, where they can be checked.** All seven ETF fill prices quoted in `legacy-vs-zerodha-trade-comparison.md` match the
  NSE files exactly.
- **Not the order of same-minute signals.** Four random orders on v2 gave +720% to +741% for the same-4x run and +475% to +582% for weekly.
- **Not missing minutes.** Filling the gaps (v3) changed the results by 1 to 3 percent of the final balance.
- **Not separated:** stock price differences between FYERS and today's sources, the rebuilt quarterly file (Screener may have restated
  figures, and June 2023 was filled from NSE) and the stock list (473 accepted, October 484).

## Limits

- The October documents say the rules were chosen on this same period, so matching them is not evidence about the future.
- The +873% version assumes 4x margin on everything and is not available from a broker.
- This rerun allows up to 3 missing sessions and 98% minute coverage. October required none missing and 99%.

## Commands

    python scripts/backtest_full_system.py prepare --october-rules --quarters QUARTERS.csv --data CANONICAL --sessions research/full_history_2026-12-28/sessions.csv --out OUT --start 2023-05-02 --end 2026-08-31
    python scripts/backtest_full_system.py run --etf-prices research/full_history_2026-12-28/etf-prices.parquet --out OUT --start 2023-05-02 --end 2026-08-31 --only october_uniform october_monthly october_weekly october_weekly_cash20l
