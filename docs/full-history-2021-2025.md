# The system on every date we have, after all charges

Run 28 December 2026. Swing stocks and ETFs share one account from 1 April 2021 to 31 December 2025. Minute data starts in
January 2021; its first three months only warm up the indicators. The ETF part alone also runs March 2019 to 24 December 2026.
All figures are after brokerage, STT, stamp duty, exchange, DP and pledge charges, GST, slippage and margin interest. Income tax is not included.

**Result: Rs 1 lakh became Rs 2.03 lakh, +103% or 16% a year, with a 52% fall on the way. The Nifty 500 made +91% (15% a year)
with a 19% fall. ETFs alone did far better again.**

| Rs 1 lakh, Apr 2021-Dec 2025 | Swing + ETFs | ETFs alone |
|---|---:|---:|
| Margin, sold as soon as margin runs short (original script) | +103% (fall -52%) | +877% (-34%) |
| Margin, no forced sales (paper trading today) | +111% (-62%) | +1,014% (-33%) |
| No margin | +96% (-19%) | +179% (-10%) |

Swing trades alone with margin lost 92%. Four random orders for same-minute signals gave +96% to +278% with forced sales and
+63% to +131% without, so treat the exact full-system figure as loose. All stayed far below ETFs alone.

## What charges took

Profit before charges was Rs 4.57 lakh. Trading charges took Rs 1.49 lakh (STT Rs 48,000, pledge Rs 35,000, brokerage Rs 32,000,
the rest DP, GST, stamp and exchange fees) and margin interest Rs 2.06 lakh. Rs 1.03 lakh was left.

## Compared with the last saved results

The original output files are lost. Its totals survive in the repository's documents:

| Saved | Period | Start | After charges |
|---|---|---:|---:|
| 6 Oct 2026, weekly ETF review | May 2023-Aug 2026 | Rs 5 lakh | +751% (fall -37%) |
| Same, ETFs in cash after Rs 20 lakh | May 2023-Aug 2026 | Rs 5 lakh | +744% (-35%) |
| 5 Oct 2026, Zerodha, marked compromised by bad prices | Jan 2021-Aug 2026 | Rs 5 lakh | -21% (-84%) |

With the 6 October settings (Rs 5 lakh start, Rs 50 lakh sizing) the new data gives +432% (-41%) from May 2023 to December 2025.
The saved run first reached Rs 20 lakh on 12 September 2025 and the new one on 6 October 2025, so the two roughly agree. The last
eight months cannot be repeated until 2026 minute data arrives. The same settings from April 2021 give +484% (-47%).

## ETFs alone, March 2019 to 24 December 2026

+1,674% with margin (fall -45%) and +280% without (-19%), against +162% (-38%) for the Nifty 500.

## Limits

- 456 stocks used; 9 of 465 failed quality checks. 2026 and 35 stocks are missing, and the stock list is today's Nifty 500, which flatters results.
- The rules were chosen on May 2023-August 2026. April 2021-April 2023 was much weaker for the full system: the account was below its start at the end of April 2023.
- Rupeezy's current charges and margins are applied to all years. The quarterly results check is off because its file is lost.

## Which script

`scripts/backtest_qa_stretch.py`, the original, cannot run: its price archive, universe and quarterly files are lost and its dates are fixed.
`scripts/backtest_full_system.py` calls the same simulator, ETF, cost and sizing code. Itemised charges match the fees on every run.
Tables are in `research/full_history_2026-12-28/`. Each run's folder also opens in `scripts/backtest_dashboard.py`, and
`scripts/export_backtest_dashboard.py` writes the same dashboard as a static page.
