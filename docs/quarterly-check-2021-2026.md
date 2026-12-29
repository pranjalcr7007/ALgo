# The full history with the quarterly results check on

> **Correction, 29 December 2026:** the ETF results below are inflated. NSE's daily files have odd ETF opening prints that no real order could
> fill at (NIFTYBEES at 132.00 on 20 April 2021 between closes of 154.09 and 153.29). With opens held within 1% of the nearby closes, ETFs alone
> under the current rules make about +165% at 0.1% buying cost and -42% at 0.5%, instead of +1,834% and +456%. Corrected results: docs/current-strategy-2021-2026.md.

Run 29 December 2026, 1 April 2021 to 28 December 2026, after charges and interest, on `canonical-2021-2026-v3` (gap-filled prices).
The check uses company results from NSE filings, each from its real publication time. It is part of the strategy's rules, but the file was
lost, so `full-history-2021-2026.md` and paper trading ran without it. It blocks a stock unless quarterly sales and profit grew from a
year earlier, the last four quarters were profitable and the price is 15-40% below its one-year high. Stocks without enough results pass.

**Result: the check stops swing trades from hurting the account. They still add nothing clear beyond ETFs alone.**

| Return (worst fall) | Check on | Check off | ETFs alone |
|---|---:|---:|---:|
| Rs 1 lakh, forced margin sales | +859% (-55%) | +225% (-51%) | +727% (-55%) |
| Same, four random signal orders | +618% to +650% | +24% to +225% | |
| Rs 1 lakh, paper trading margin rule | +826% (-55%) | +64% (-64%) | +821% (-55%) |
| Same, four random signal orders | +802% to +812% | +24% to +121% | |
| Rs 1 lakh, no margin | +229% (-22%) | +75% (-25%) | +200% (-19%) |
| Swing alone, Rs 1 lakh | +20% (-53%) | -99% (-99%) | |
| Rs 5 lakh, production settings | +381% (-26%) | +260% (-44%) | +360% (-26%) |
| October settings, Rs 5 lakh | +654% (-42%) | +397% (-55%) | |

The Nifty 500 made +90% (-19%).

| Balance, Rs lakh | 2021 | 2022 | 2023 | 2024 | 2025 | 28 Dec 2026 |
|---|---:|---:|---:|---:|---:|---:|
| Check on | 1.61 | 2.11 | 3.61 | 7.78 | 12.21 | 9.59 |
| Check off | 0.98 | 1.03 | 1.26 | 2.62 | 4.11 | 3.25 |

## Reading it

- The +859% is lucky. It takes same-minute signals in name order; every random order tried ended lower, and below ETFs alone.
- With the check, 459 stocks gave 150 signals from 73 stocks. Without it, 644 signals from 189 stocks.
- On v2 prices the run without the check gave +52% instead of +225%. That run is as sensitive to which stocks qualify as to signal order.
- The check was chosen on May 2023-August 2026 with the other rules, and today's Nifty 500 list is applied to past years. Both flatter results.
- Results are the standalone company figures, as in October. In 2021-2024 about one evaluation in ten lacked enough history.

Commands and runs: `research/quarterly_check_2026-12-29/run.sh`.

## Checked against the production rules of 29 December 2026

These runs follow every line of the final production strategy, so nothing was rerun. The list leaves out the quarterly check, so "check off" is
the list as written. Checked in the code and on the trades of the run with the check on:

- Swing: the largest position was 40% of Rs 20 lakh and the largest planned loss 2.4% of it. Targets and stops filled at 6% less 0.05% slippage.
- ETFs: orders went in on the second trading day of the week. Of 491 purchases, 62% reached at least 95% of 4 x NAV / 6 and the median reached
  99.6% (NAV taken from the previous close). The rest stopped short because margin or the volume limit ran out; 16% got under a quarter.
- ETF purchases here fill at once, at the day's open plus 0.1%. Paper trading now works each order until 10:00, so its prices will differ.
- The 15% and 20% ETF stops are reviewed monthly, as configured. The Rs 20 lakh rule was on but never triggered: the account peaked at Rs 19.49 lakh.
- Two entry filters are in the configuration but not in the list: hourly turnover above Rs 100 crore, and only stocks and ETFs that allow margin.
