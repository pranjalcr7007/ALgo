# The system on every date we have, after all charges

> **Correction, 29 December 2026:** the ETF results below are inflated. NSE's daily files have odd ETF opening prints that no real order could
> fill at (NIFTYBEES at 132.00 on 20 April 2021 between closes of 154.09 and 153.29). With opens held within 1% of the nearby closes, ETFs alone
> under the current rules make about +165% at 0.1% buying cost and -42% at 0.5%, instead of +1,834% and +456%. Corrected results: docs/current-strategy-2021-2026.md.

Run 28 December 2026 on `data/canonical-2021-2026-v2` (PR 2). Swing stocks and ETFs share one account from 1 April 2021 to
28 December 2026. January to March 2021 only warms up the indicators. All figures are after brokerage, STT, stamp duty, exchange, DP and
pledge charges, GST, slippage and margin interest. Income tax is not included.

This run is without the quarterly results check, whose file was lost. `quarterly-check-2021-2026.md` has it on.

**Result: Rs 1 lakh became Rs 1.52 lakh, +52% or 7.5% a year, with a 52% fall on the way. The Nifty 500 made +90%.
ETFs alone did far better in every version.**

| Rs 1 lakh, Apr 2021-28 Dec 2026 | Swing + ETFs | ETFs alone |
|---|---:|---:|
| Margin, sold as soon as margin runs short (original script) | +52% (fall -52%) | +727% (-55%) |
| Margin, no forced sales (paper trading today) | +58% (-64%) | +821% (-55%) |
| No margin | +67% (-24%) | +200% (-19%) |

Four random orders for same-minute signals gave +30% to +173% with forced sales and +20% to +73% without, so the exact full-system
figure is loose. Swing trades alone with margin lost almost everything.

| Year | Swing + ETFs | ETFs alone | Swing + ETFs, paper margin rule |
|---|---:|---:|---:|
| 2021 from April | -3% | +54% | -13% |
| 2022 | +3% | +37% | +15% |
| 2023 | +6% | +76% | +11% |
| 2024 | +54% | +74% | +68% |
| 2025 | -1% | +52% | +47% |
| 2026 to 28 Dec | -7% | -15% | -43% |

The largest losses of 2026 were in MONQ50, bought while its price was far above its asset value.

## Why this differs from the run to December 2025

The first run, on 465 stocks, gave +103% to 31 December 2025. This one gives +63% to the same date. ETF results barely moved, so the
change comes from which stocks qualify: 26 were added and 33 dropped out, which changes which signals get the shared margin.
That is the same sensitivity as the random orders show.

## What charges took

Profit before charges was Rs 5.26 lakh. Trading charges took Rs 1.97 lakh and margin interest Rs 2.78 lakh. Rs 0.52 lakh was left.

## Compared with the last saved results

The original output files are lost. Its totals survive in the repository's documents:

| Rs 5 lakh start, after charges | Return | Worst fall |
|---|---:|---:|
| Saved 6 Oct 2026, weekly ETF review, May 2023-Aug 2026 | +751% | -37% |
| Same settings and dates on the new data | +457% | -41% |
| Saved 5 Oct 2026, Zerodha, Jan 2021-Aug 2026, marked compromised by bad prices | -21% | -84% |

The new run uses a different price source and stock list and has no quarterly results check, because that file is lost. Minor
execution details also follow the current production rules. The missing quarterly check explains most of the gap: see `october-replication.md`.

## Days without 15:15 to 15:29 prices

Since NSE's closing auction began in August 2026, many days lack these minutes and the strategy ignores those days when it works out
support. Counting any day with at least 300 minutes changed no trades and no returns, with or without forced sales. From August to
28 December 2026, 1 of 33 swing exits was a support break with forced sales and 0 of 30 under the paper margin rule.

## ETFs alone, March 2019 to 28 December 2026

+1,671% with margin (fall -45%) and +279% without (-19%), against +163% (-38%) for the Nifty 500.

## Limits

- 449 of 500 stocks passed the quality checks. 1 to 3 June 2026 is missing for almost all stocks, and VEDL and ICICIPRULI end in December 2025.
- The stock list is today's Nifty 500 and the rules were chosen on May 2023-August 2026, which flatters results.
- Rupeezy's October 2026 charges and margins are applied to all years.

## Which script

`scripts/backtest_qa_stretch.py`, the original, cannot run: its price archive, universe and quarterly files are lost and its dates are fixed.
`scripts/backtest_full_system.py` calls the same simulator, ETF, cost and sizing code. On every run the trades, open positions and interest
add up to the final balance, and itemised charges match the fees. Run `prepare`, then `research/full_history_2026-12-28/run-2026.sh`.
Results are in that folder; `scripts/export_backtest_dashboard.py` writes the dashboard.
