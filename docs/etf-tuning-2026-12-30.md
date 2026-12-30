# Tuning the ETF rotation

Pranjal asked on 29 December 2026 to tweak the ETF strategy, with margin first, and to try it without borrowing if nothing worked. The aim was
smaller falls and less reliance on single trades, not only a higher return. All runs use one-minute ETF prices from 3 January 2022 to 13 November
2026, Rs 1 lakh, after charges and interest, and start from "review and buy on Monday at 2 PM, skip ETFs whose SMA40 exit is on"
(`docs/current-strategy-2021-2026.md`). Paper trading is unchanged.

## Method

182 versions ran on the ETF part alone, with four buying orders and both buying costs, on January 2022 to June 2024 only. The chosen ones were
then run on July 2024 to 13 November 2026. The first set was fixed before that look. A second set (trimming winners, a cap on total exposure)
was tuned on the early period afterwards, so for it the later period is no longer fully unseen.

| Tweak | Early period | Later period |
|---|---|---|
| Sell after two closes below the 100-day average instead of 40 | better at every borrowing level; 80 to 200 days similar | better at every borrowing level |
| Pay with idle cash before borrowing | better below 3x | kept |
| Trim an ETF to its size when 25% above it | slightly better | kept |
| Less or no buying while the Nifty 500 is below its 50-day average | best of all | clearly worse, dropped |
| Fewer or more places, volatility sizing, correlation limit, account brake, other ranking periods, larger ETFs only | no better or worse | not run |

Across the 98 combinations of round two, the order of return over fall in the early period barely matched the later one (rank correlation 0.18).
Falls did repeat (0.89), and they mostly follow the borrowing level.

## Whole period, with the swing trades

Rs lakh over four buying orders. "Without" subtracts one MONQ50 trade, bought 30 March 2026 and sold 22 September after a price spike to about
four times its earlier level, far above other Nasdaq funds.

| Version | Buys at 0.1% | Buys at 0.5% | Without, 0.1% | Without, 0.5% | Worst falls |
|---|---:|---:|---:|---:|---:|
| Own money only | 2.87 to 3.29 | 2.57 to 2.79 | 2.33 to 2.65 | 2.07 to 2.23 | -15% to -24% |
| Up to 2x | 4.16 to 5.48 | 3.54 to 4.14 | 3.13 to 4.15 | 2.65 to 3.10 | -49% to -55% |
| Up to 3x | 6.26 to 7.22 | 4.88 to 5.74 | 4.83 to 5.79 | 3.45 to 4.31 | -56% to -61% |
| Up to 4x | 7.03 to 8.71 | 4.99 to 6.20 | 5.60 to 7.27 | 3.56 to 4.77 | -59% to -63% |
| Monday 2 PM and skip, untuned, 4x | 3.59 to 4.89 | 2.08 to 2.82 | | | -62% to -73% |

The Nifty 500 made 1.56 with a 19% fall. All tuned versions use the 100-day exit. The borrowing ones also use idle cash first and trim weekly.

## Weak points, ETFs alone

Middle result over orders and costs, Rs lakh (middle fall), from `robustness.csv`:

| Version | All ETFs | Without MONQ50 | Without overseas ETFs |
|---|---:|---:|---:|
| Own money only | 2.94 (-20%) | 2.39 (-22%) | 1.86 (-23%) |
| Up to 2x | 4.49 (-35%) | 2.95 (-36%) | 1.55 (-43%) |
| Up to 3x | 5.39 (-45%) | 3.38 (-45%) | 1.44 (-55%) |
| Up to 4x | 5.43 (-51%) | 4.17 (-50%) | 1.31 (-62%) |
| Untuned, 4x | 3.22 (-49%) | 2.30 (-51%) | 0.77 (-62%) |

- Most of the profit comes from overseas ETFs, whose Indian prices can rise far above the value of what they hold.
- Borrowing adds little once those are left out, because interest costs about 17.7% a year.
- Swing trades on margin deepen the 2x version's fall from about 35% to 52% without a clear gain in profit.
- Leaving out buys at a price that did not move from 14:00 to 14:14 at the day's high changed almost nothing.
- Margin shortfalls never force a sale here. A real broker could, and falls of 50% are when that happens.
- The versions were picked from many tries on one market history. Expect weaker results. This is not a forecast.

Code: `scripts/tune_etf.py`, `nifty_strategy/tweaked_etf.py`, and the `tuned_*` runs of `scripts/backtest_full_system.py`. The versions tried are
in `research/etf_tuning_2026-12-30/`.
