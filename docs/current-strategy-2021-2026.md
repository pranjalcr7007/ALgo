# The strategy as paper trading runs it now

> **Correction, 29 December 2026:** the ETF results below are inflated. NSE's daily files have odd ETF opening prints that no real order could
> fill at (NIFTYBEES at 132.00 on 20 April 2021 between closes of 154.09 and 153.29). With opens held within 1% of the nearby closes, ETFs alone
> under the current rules make about +165% at 0.1% buying cost and -42% at 0.5%, instead of +1,834% and +456%. Corrected runs are pending.

Run 29 December 2026, 1 April 2021 to 28 December 2026, Rs 1 lakh, after charges and interest, on `canonical-2021-2026-v3`. It follows the
final production strategy with the quarterly results check on, and paper trading's code of that morning (PR 5).

**Result: +1,904%, but it depends on cheap ETF fills. At 0.5% above the open for each ETF buy, the most paper trading may pay above its first
quote, it is +455% with a 65% fall.**

| Version | Final balance, Rs lakh | Return | Worst fall |
|---|---:|---:|---:|
| Current strategy, ETF buys at the open plus 0.1% | 20.04 | +1,904% | -39% |
| ETF buys at the open plus 0.5% | 5.55 | +455% | -65% |
| Same-minute signals and ETF buys in random order (11 runs) | 16.57 to 28.55, middle 18.50 | +1,557% to +2,755% | -34% to -48% |
| Forced sales when margin runs short | 19.30 | +1,830% | -37% |
| ETFs alone | 19.34 | +1,834% | -37% |
| With MOM100 and MOM50 | 19.80 | +1,880% | -43% |
| Without the Rs 20 lakh cash-only rule | 14.98 | +1,398% | -51% |
| Yesterday's paper rules (alphabetical ETF buys) | 9.19 | +819% | -55% |

## What changed from the earlier +826%

- ETF buys go in rank order. Before, the backtest and the live queue took them alphabetically, which was an unlucky order.
- MOM100 and MOM50 are left out, because paper trading has no price source for them.
- Days with 300 or more minutes count towards the check's one-year high: 149 signals from 73 stocks instead of 150. This moved the
  yesterday's-rules run only from +826% to +819%.
- The account crossed Rs 20 lakh on 14 January 2026, so new ETF buys were paid in cash through the 2026 fall. The earlier run peaked at Rs 19.49
  lakh and kept borrowing. This is one well-timed event.

## Buying cost decides the result

ETFs alone, eight buying orders at each cost (`etf-only-buy-cost.csv`):

| ETF buys above the open | Middle return | Middle worst fall | Runs that reached Rs 20 lakh |
|---:|---:|---:|---:|
| 0.1% | +1,867% | -34% | 8 of 8 |
| 0.2% | +1,172% | -48% | 4 of 8 |
| 0.3% | +770% | -57% | 3 of 8 |
| 0.4% | +597% | -59% | 1 of 8 |
| 0.5% | +442% | -61% | 0 of 8 |

Higher cost hurts twice: about 480 ETF trades are made with borrowed money, and the account then misses the switch to cash.

## A stop loss placed with every ETF buy

Pranjal asked on 29 December for a stop that is live from the moment of entry, at 15%, 10% and 5%. Following the highest price was added
because a stop below the entry price could not have caught silver's fall in January 2026 (bought at Rs 104, fell from Rs 352 to Rs 220). The
usual exits stay on in every run: SMA40 daily, and the 15% and 20% stops at each month's first close.

Full strategy, rank order, final balance in Rs lakh (worst fall):

| ETF stop | Buys at 0.1% above the open | Buys at 0.5% above | Stop exits |
|---|---:|---:|---:|
| None added | 20.04 (-39%) | 5.55 (-65%) | 1 and 1 |
| 15% below entry | 19.79 (-49%) | 6.76 (-57%) | 5 and 4 |
| 10% below entry | 7.05 (-62%) | 3.58 (-58%) | 18 and 15 |
| 5% below entry | 1.97 (-77%) | 0.43 (-83%) | 83 and 79 |
| 15% below the highest price | 2.49 (-77%) | 0.75 (-81%) | 49 and 45 |
| 10% below the highest price | 1.22 (-79%) | 0.16 (-88%) | 122 and 117 |
| 5% below the highest price | wiped out | wiped out | 183 and 178 |
| Usual 15% and 20% stops, checked daily | 20.57 (-39%) | 6.32 (-66%) | 4 and 4 |
| Usual stops, checked each Monday | 19.17 (-39%) | 5.36 (-67%) | 3 and 3 |

ETFs alone, eight buying orders each, middle return at 0.1% and 0.5%: none +1,867% and +442%, daily check +2,000% and +537%, Monday check
+1,819% and +430%, 15% below entry +1,272% and +566%, 10% +704% and +294%, 5% -16% and -44%, 15% below the highest price +91% and -36%.
The daily check beat the monthly one in all 16 pairs, but through only four stop exits, so it rests on a few events.

Tight stops lose because they sell on short dips: in the ETF-only run, 68 of 81 sales by the 5% stop closed the same day above the sale price.

A stop fills at its level, or at the open if that is lower, plus the usual selling cost. Only daily prices were available, so the day's low
stands in for a continuous check, and a new high moves a following stop only from the next day. Some lows are brief spikes that a real order
may or may not have met, and a real stop can fill lower in a fast fall. A stopped ETF can be bought again at the next Monday review.

## Limits

- Only daily ETF prices were available, so each ETF buy fills at once at the open. Paper trading works it until 10:00.
- Swing trades add little over ETFs alone (Rs 0.70 lakh), far less than the spread between random orders.
- The account lost 23% on 4 June 2024 in every version, and paper trading never forces a sale.
- The rules were chosen on part of this period, and today's Nifty 500 list is applied to past years. This is not a forecast.
- The list of stocks on an older price scale (`config/price-scale-starts.json` in PR 5) is for Rupeezy's history and was not applied here,
  because these prices are already adjusted for splits.

Commands: `research/paper_now_2026-12-29/run.sh`.
