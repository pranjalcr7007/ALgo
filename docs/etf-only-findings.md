# The ETF part on its own

> **Correction, 29 December 2026:** the ETF results below are inflated. NSE's daily files have odd ETF opening prints that no real order could
> fill at (NIFTYBEES at 132.00 on 20 April 2021 between closes of 154.09 and 153.29). With opens held within 1% of the nearby closes, ETFs alone
> under the current rules make about +165% at 0.1% buying cost and -42% at 0.5%, instead of +1,834% and +456%. Corrected results: docs/current-strategy-2021-2026.md.

Run 27 December 2026 with the production rules and `SharedETF` class: weekly top six of 43 ETFs, exit after two closes
below the 40-day average, monthly 15% stop and 20% trailing stop. No rule was changed. Rs 5 lakh start, no swing trades.

**Result: the ETF part drove most of the earlier returns, and it also does well without margin.** The first four months
after the rules were chosen went badly with margin, because of one ETF.

| Period | ETF, no margin | ETF, production margin | Nifty 500 index |
|---|---:|---:|---:|
| Mar 2019-Apr 2023 | +73% (fall -7%) | +137% (-27%) | +68% (-38%) |
| May 2023-Dec 2025 | +109% (-8%) | +412% (-32%) | +56% (-19%) |
| May 2023-Aug 2026, the period used to choose the rules | +139% (-19%) | +501% (-32%) | +53% (-19%) |
| **1 Sep-24 Dec 2026, after the rules were chosen** | **-5% (-11%)** | **-30% (-40%)** | **+1% (-8%)** |
| May 2023-24 Dec 2026 without a break | +127% (-19%) | +471% (-32%) | +55% (-19%) |

Falls are the worst drop from a peak on daily closes. The index excludes dividends. "Production" uses Rupeezy's
per-ETF margin, 4x sizing and 14.99% interest plus GST, and buys with cash only once the account reaches Rs 20 lakh.
Each period starts fresh with Rs 5 lakh except where stated.

- In May 2023-Aug 2026 the whole system with weekly reviews was reported at +751%
  (`docs/weekly-etf-exit-sma-comparison-2026-10-06.md`). ETFs alone give +501% here. The two shared one cash pool in the
  old run, so the difference is not a clean measure of what the swing part added.
- In 2019-2023 without margin it only matched the index's return, but with a far smaller fall. It held 53% in ETFs on average.
- With margin, the worst single days were -23% (4 June 2024), -17% (2 February 2026) and -15% (30 January 2026).

## The September 2026 loss: MONQ50

Overseas-investment limits stopped new units being created, so MONQ50's price separated from its assets. It closed at
Rs 396.30 on 18 September against a NAV of about Rs 118, then hit the lower circuit twice
([INDmoney](https://www.indmoney.com/blog/mutual-funds/why-motilal-oswal-nasdaq-q50-etf-premium-is-unwinding)).
The rules saw only momentum, bought at Rs 317 on 22 September and sold at Rs 198 on 5 October: -Rs 1.34 lakh on Rs 5 lakh.
**Neither the production rules nor the paper trading runner checks price against NAV,** and MONQ50 is still in the list.

Leaving MONQ50 out turns September-December into +10% with margin and +3% without. That is hindsight, not a forecast.

## How much depends on a few ETFs

May 2023-24 December 2026:

| ETFs left out | No margin | Production margin |
|---|---:|---:|
| None | +127% | +471% |
| MONQ50 | +140% | +470% |
| US: MONQ50, MON100, MAFANG | +98% | +255% |
| Gold and silver | +95% | +283% |
| MON100, MAFANG, gold and silver | +55% | +52% |

Without those last four, margin added risk (a 56% fall) and no return, and the result only matched the index.

## Prices and checks

- Prices and volumes are NSE's official daily files. ETFs are followed through renames by ISIN, and five splits are
  adjusted. All 43 match Yahoo closes from June 2022 onward, apart from isolated days.
- Every run reconciles profit, open positions and interest to the final balance.
- Same-day use of sale proceeds, which the project does not assume, adds about 1.5 points a year without margin.

## Limits

- Fills use the daily open with 0.1% slippage. MONQ50 opened at its lower circuit on the day it was bought.
- Margin checks happen only at the open and close, and today's margin rates and charges are applied to the past.
- The 43 ETFs were chosen recently, so the list itself has hindsight. Few of them existed before 2022.
- The final period is under four months: enough to show a weakness, too short to judge the strategy.

## Repeat

```sh
.venv/bin/python scripts/download_nse_bhavcopy.py --end 2026-12-24
.venv/bin/python scripts/backtest_etf_only.py --out reports/etf-only --index 'data/yahoo_daily/^CRSLDX.parquet' \
  --periods before:2019-03-01:2023-04-28 chosen:2023-05-02:2026-08-31 unseen:2026-09-01:2026-12-24
```

Add `--exclude MONQ50` for the sensitivity runs. Tables: `research/etf_only_2026-12-27/`.
