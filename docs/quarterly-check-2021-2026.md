# The full history with the quarterly results check on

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
