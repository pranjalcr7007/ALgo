# The full system on 1-minute data

> **Correction, 29 December 2026:** the ETF results below are inflated. NSE's daily files have odd ETF opening prints that no real order could
> fill at (NIFTYBEES at 132.00 on 20 April 2021 between closes of 154.09 and 153.29). With opens held within 1% of the nearby closes, ETFs alone
> under the current rules make about +165% at 0.1% buying cost and -42% at 0.5%, instead of +1,834% and +456%. Corrected results: docs/current-strategy-2021-2026.md.

Run 28 December 2026: swing stocks and ETFs sharing one account, 2 May 2023 to 31 December 2025, starting with Rs 1 lakh.
An extended run to 28 December 2026 is in `full-history-2021-2026.md`.
Settings come from `config/rupeezy-production.json`, which paper trading also uses. No strategy rule was changed.

**Result: the full system beat the Nifty 500, but the ETF part alone did better in every version. Adding swing trades
lowered the return and usually made the falls deeper.**

| Rs 1 lakh start | Full system | ETFs alone |
|---|---:|---:|
| Margin, no forced sales (paper trading today) | +203% (fall -56%) | +464% (-37%) |
| Margin, positions sold as soon as margin runs short | +120% (-39%) | +279% (-39%) |
| No margin | +79% (-19%) | +104% (-11%) |

The Nifty 500 made +56% (-19%), without dividends. Falls are the worst drop from a peak on daily closes. Swing trades alone,
with margin, lost 37% (-64%). From Rs 5 lakh with forced sales: full system +278% (-43%), ETFs alone +412% (-32%).

## Which margin row to believe

The simulator normally sells the largest position the moment the account is below its initial margin. The paper trading
runner has no such step: it only blocks new purchases. The real broker would act somewhere between the two, so treat the
two margin rows as a range. `forced_sale_level` in `simulate_sr` switches between them; its default keeps the old behaviour.
**Paper trading will look better than a real account in a sharp fall because of this.**

## Why swing trades hurt

- They compete with the ETFs for the same margin. In the paper version the ETFs earned Rs 3.6 lakh before interest with swing
  trades alongside and Rs 7.2 lakh without them. The swing trades themselves earned Rs 0.68 lakh.
- Swing charges were Rs 73,000 on a Rs 1 lakh account over 189 trades. Interest for the whole account was Rs 2.24 lakh.
- With forced sales, 84 of 218 swing trades were closed by a margin shortfall, losing Rs 0.99 lakh.
- Several stocks can signal in the same minute, and the order they are taken in matters. Six random orders gave +184% to +292%
  (paper version) and +91% to +169% (forced sales). All were below ETFs alone, and in all of them the fall was deeper.

| Year, paper version | Full system | ETFs alone | Nifty 500 |
|---|---:|---:|---:|
| 2023 from 2 May | +60% | +96% | +27% |
| 2024 | +54% | +81% | +15% |
| 2025 | +24% | +59% | +7% |

The worst day was 4 June 2024 (election results): -30% for the full system and -25% for ETFs alone.

## Limits

- 459 stocks were used: 465 have minute data and 6 failed quality checks. 35 Nifty 500 stocks and all of 2026 are missing.
- **2026 matters.** ETFs alone lost 30% with margin from September to 24 December 2026 (`etf-only-findings.md`).
- These years were used to choose the rules, and the stock list is today's Nifty 500, so results are flattering.
- The quarterly results check is off because its file was lost. Paper trading runs without it too.
- Margins are Rupeezy's October 2026 percentages applied to all years. AEGISLOG, HFCL and WELCORP have none listed, so margin runs skip them.
- A stock may miss up to 3 sessions and 2% of its minutes. ETFs trade at official daily opens. No bid-ask or market depth is modelled.
- The earlier +751% covered May 2023 to August 2026 with Rs 5 lakh, Rs 50 lakh sizing, more stocks and the quarterly check.
  It is not a like-for-like comparison, and its data is lost.

## Checks

Every run's trades, open positions and interest add up to its final balance. The ETF-only run from Rs 5 lakh gives +412%, the
same as the separate ETF script. Tables: `research/full_system_2026-12-28/`.

```bash
python scripts/backtest_full_system.py prepare --data MINUTE_ROOT --etf-prices NSE_DAILY.parquet --out reports/full-system
python scripts/backtest_full_system.py run --etf-prices NSE_DAILY.parquet --index NIFTY500.parquet --out reports/full-system --seeds 6
```
