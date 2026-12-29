# The strategy as paper trading runs it now, with one-minute ETF prices

Run 29 December 2026, Rs 1 lakh, after charges and interest, on `canonical-2021-2026-v3` for stocks and one-minute Upstox prices for ETFs. It
follows the final production strategy: quarterly results check on, 15% and 20% ETF stops checked at every daily close.

> **This replaces the earlier version of this page (Rs 20.04 lakh, +1,904%), which was wrong.** NSE's daily files hold ETF opening prints that no
> real order could fill at, such as NIFTYBEES at 132.00 on 20 April 2021 between closes of 154.09 and 153.29. The backtest bought and sold at
> them. The daily open is more than 1% away from the average price of 9:15 to 9:59 on 38% of ETF days.

ETF orders now fill at the average traded price of 9:15 to 9:59, plus 0.1% or 0.5% on buys. Minute prices run from 3 January 2022 to 13 November
2026. Other days, with about 17% of ETF trades, use daily opens held within 1% of the nearby closes, so they stay estimates.

## Full period, 1 April 2021 to 28 December 2026

Final balance in Rs lakh over four buying orders (rank order and three random ones). The Nifty 500 made 1.90 with a worst fall of 19%, without
charges or dividends.

| Version | Buys at 0.1% | Buys at 0.5% | Worst falls |
|---|---:|---:|---:|
| **Paper trading now** | 2.83 to 3.46 | 0.62 to 1.00 | -63% to -74% |
| Stops checked monthly (rule until 29 December) | 2.86 to 3.62 | 0.66 to 1.02 | -57% to -74% |
| Skip ETFs whose SMA40 exit is already on | 2.14 to 3.90 | 1.07 to 1.69 | -65% to -73% |
| Buy the next-ranked ETF instead | 2.52 to 3.94 | 0.90 to 1.64 | -65% to -76% |

- In the rank-order run, one silver trade (October 2025 to February 2026) made Rs 2.04 lakh of the Rs 2.46 lakh profit.
- In that run 226 of 497 ETF trades were sold one session after buying, because the SMA40 exit was already on. They lost Rs 0.32 lakh.
- Interest took Rs 4.47 lakh and charges Rs 1.41 lakh.

## Ranking and buying on Monday at 2 PM

Pranjal asked for this on 29 December. The review runs at 14:00 on the week's first session, on prices known by then. ETFs that left the top
six are sold and new ones bought at the average price of 14:00 to 14:14, plus the cost on buys. SMA40 exits and stops still wait for the close
and sell at the next open. Only 3 January 2022 to 13 November 2026, where minute prices exist. The Nifty 500 made 1.56 (-19%).

| Version, Rs lakh over four buying orders | Buys at 0.1% | Buys at 0.5% |
|---|---:|---:|
| Tuesday morning (now) | 1.23 to 2.05 | 0.30 to 0.93 |
| Monday 2 PM | 2.15 to 3.42 | 0.75 to 1.33 |
| Monday 3 PM | 2.02 to 2.98 | 0.41 to 1.02 |
| Tuesday morning, skip ETFs whose SMA40 exit is on | 1.63 to 2.63 | 0.86 to 1.62 |
| Monday 2 PM, skip | 3.59 to 4.89 | 2.08 to 2.82 |
| Monday 3 PM, skip | 3.62 to 4.57 | 2.25 to 3.00 |

- Same-day buying beat Tuesday in all 32 pairs, and skipping beat buying in all 16 same-day pairs. The pairs share one market history, so they
  are not independent proofs.
- The 2 PM top six cost 0.22% more the next morning on average (median 0.25%, standard deviation 0.89% over 254 weeks).
- The 2 PM top six equalled the closing one in 84% of weeks, the 3 PM one in 88%.
- Falls stay between 60% and 78%. Without skipping, 2 PM led in only two of four orders at the end of 2025.

## Stop placed with every ETF buy

Full period, rank order, with the other stops checked monthly. Final balance in Rs lakh (worst fall) and stop exits:

| ETF stop | Buys at 0.1% | Buys at 0.5% | Stop exits |
|---|---:|---:|---:|
| None added | 3.62 (-62%) | 1.00 (-74%) | |
| 15% below entry | 3.69 (-60%) | 0.97 (-74%) | 2 |
| 10% below entry | 3.54 (-61%) | 0.87 (-75%) | 5 |
| 5% below entry | 3.03 (-61%) | 0.88 (-74%) | 46 |
| 15% below the highest price | 3.22 (-63%) | 0.95 (-77%) | 14 |

No added stop clearly helped. The heavy losses first reported for tight stops came from false lows in the daily files. Stops use each day's
lowest minute close, so a real stop can trigger on shorter dips.

## Limits

- The buying cost is assumed. Real paper fills are needed to know which column is closer.
- The rules were chosen on part of this period, and today's Nifty 500 list, margins and charges are applied to past years.
- Paper trading never forces a sale when margin runs short. A broker would. Income tax is not deducted.
- This is a test of past data, not a forecast.

Files: `research/minute_etf_2026-12-29/`, `run.sh` there for the commands. The run list shown on the dashboard is in `dashboard-*.json`.
