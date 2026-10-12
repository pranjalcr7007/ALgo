# Risk balance research: swing, ETF and funded puts

Research date: 2026-10-03. Research only, not a replacement of either finalized strategy.

## Objective and common assumptions

Reduce drawdowns, financing drag and dependence on forced liquidation, while retaining reasonable net growth. No claim of crash-proof returns or an optimal strategy.

- Main comparison: 2023-05-02 through 2026-08-31, the aligned available replay period, not January 2023 onward.
- Initial real capital: INR500,000, with separate INR250,000 swing and ETF accounts; no transfers or duplicated collateral.
- Virtual sizing reference: INR2,500,000 per sleeve. This is a sizing ceiling/reference, not cash or funding.
- Financing: 14% annual interest on actual modeled borrowing, accrued daily including calendar gaps.
- Swing entries, fundamental veto, frozen support exits, 6% stop, 6% target and 10-session timeout unchanged.
- Swing virtual position/risk limits remain 40% and 2.4%; the additional aggregate planned-stop-risk limit is measured against real marked equity.
- ETF monthly entry/ranking rules, universe and completed-close signals unchanged. Earlier exits change later capital availability, so realized trades are not identical.
- Trading friction: swing 5bps slippage plus 12bps fees per side; ETF 10bps slippage plus 12bps fees per side. These are approximations, not certified broker/statutory charges.
- ETF fills, drawdowns and maintenance checks use daily proxies, not verified intraday execution. Combined portfolio drawdowns use aligned daily marks.
- Previously inspected history is research data. Training is May 2023-December 2025; the 2026 segment is separately reported, but is NOT pristine out-of-sample.

## Experiments

1. Sixteen ETF variants: leverage 1/2/3/4, each with monthly exits or an additional daily SMA30/40/60 exit. Exit after two consecutive completed closes below the SMA, at the next session open. Reentry waits for a later monthly signal.
2. One full swing replay: funding ceiling 2x, aggregate planned-stop-risk budget 5% of real swing equity instead of 10%. All other rules and 500 cached symbol preparations reused.
3. Four conservative-swing combinations with ETF 1x monthly, 1x SMA30, 1x SMA40, and 2x SMA40.
4. Official NSE monthly 2024 put histories: ATM, approximately 3% OTM and 5% OTM puts. Cash-funded ETF hedge experiment and a conservatively cash-secured ATM/5%-OTM debit put spread.

The ETF leverage input controls both purchase sizing and the modeled maintenance ceiling. Funding exits in a 2x run are therefore 2x policy-limit liquidations, NOT proof that an actual 4x broker would demand liquidation. Do not compare these counts as verified real broker margin calls.

## ETF grid with original swing

All figures below include modeled financing and transaction friction. Initial total capital INR500,000; drawdown is daily peak-to-trough.

| ETF policy | Final combined INR | CAGR | Drawdown | Total interest INR |
|---|---:|---:|---:|---:|
| 4x monthly baseline | 2,238,807 | 56.82% | -49.82% | 884,073 |
| 4x SMA40 | 2,029,220 | 52.26% | -27.90% | 342,079 |
| 2x SMA40 | 1,440,150 | 37.37% | -20.12% | 86,698 |
| 1x monthly | 1,238,292 | 31.28% | -23.76% | 29,162 |
| 1x SMA60 | 1,202,790 | 30.14% | -20.61% | 29,162 |
| 1x SMA40 | 1,173,281 | 29.17% | -18.28% | 29,162 |
| 1x SMA30 | 1,073,822 | 25.79% | -17.41% | 29,162 |

The remaining interest in 1x ETF variants is entirely from the original swing sleeve. The training-only Calmar screen favors 1x monthly, not SMA40. Choosing SMA40 for lower full-period drawdown is a discretionary research trade-off using already observed history, not a hidden out-of-sample selection.

## Completed conservative swing comparison

The reduced-risk swing replay finished: 137 closed trades, INR404,776 final swing equity from INR250,000, 15.56% swing CAGR, -21.61% MINUTE-mark drawdown, INR481 financing and zero modeled funding-limit liquidations. Its average gross exposure was 39.75% of own equity; its worst closed trade lost INR20,741, before allocating financing. Original swing minute drawdown was -34.89% and its worst trade lost INR48,040.

| Combined policy | Final INR | CAGR | Daily drawdown | Worst day | Interest INR | Fees INR |
|---|---:|---:|---:|---:|---:|---:|
| Original swing + ETF 4x monthly | 2,238,807 | 56.82% | -49.82% | -20.02% | 884,073 | 164,078 |
| Original swing + ETF 1x SMA40 | 1,173,281 | 29.17% | -18.28% | -8.41% | 29,162 | 100,559 |
| Reduced-risk swing + ETF 1x monthly | 1,013,479 | 23.62% | -22.83% | -7.07% | 481 | 52,621 |
| Reduced-risk swing + ETF 1x SMA40 | 948,468 | 21.19% | -16.01% | -6.54% | 481 | 59,446 |
| Reduced-risk swing + ETF 1x SMA30 | 849,009 | 17.22% | -14.58% | -6.62% | 481 | 59,251 |
| Reduced-risk swing + ETF 2x SMA40 | 1,215,337 | 30.55% | -18.54% | -11.74% | 58,017 | 85,862 |

The 2x SMA40 variant had nine policy-limit funding exits. All the 1x ETF combinations above had zero modeled funding-limit exits. Fees and interest are ALREADY deducted from reported final equity.

For reduced-risk swing + ETF 1x SMA40, the average of the worst approximately 5% daily returns was -1.93%, versus -6.97% for the original combined baseline. The previously inspected January-August 2026 segment returned +11.73%, with -16.01% segment drawdown; it is not independent validation. There were 243 total closed trades, with remaining ETF holdings marked rather than forcibly liquidated.

The original swing + ETF 4x SMA40 combination had lower full-period drawdown than the original monthly baseline but a WORSE individual day: -23.87% on June 4, 2024. An early-exit rule is not gap insurance.

### Recommended research candidate

For the stated priority of materially reducing drawdown while retaining reasonable net growth, prefer **reduced-risk swing + unleveraged ETF SMA40** as the next paper-trading/validation candidate:

- Initial total real capital INR500,000, split INR250,000 each.
- Same INR2,500,000 virtual reference per sleeve; swing 2.4% virtual risk and 40% virtual position limits unchanged.
- Swing maximum funding ceiling 2x; TOTAL open planned-stop-risk budget 5% of real marked swing equity, including modeled friction, checked when admitting new entries. It is not a continuously enforced loss ceiling and is NOT a 5% per-trade loss guarantee.
- Same original swing entry and exit logic; missing fundamentals still skip the veto rather than blocking entry.
- ETF no borrowing; new holding target own real NAV / 6. Original monthly entries, ranking and exits retained.
- Additional ETF exit: two completed daily closes below own SMA40, sell at next observed session open; reentry only at a later monthly signal.
- Keep the 14% financing model for any actual swing borrowing. The nearly zero interest is a RESULT of lower exposure, not a waived interest charge.
- No permanent put premium program added to the selected candidate. The tested small-reserve monthly programs did not improve sustained risk balance.

This is a discretionary choice from an observed return/drawdown frontier, not the highest training-Calmar pick or an optimal parameter claim. SMA30 is the lower-drawdown alternative; original swing + ETF 1x SMA40 offers more growth with more stock risk. Both remain research alternatives, not new finalized/deployed strategies.

At the recommended candidate's maximum observed DAILY gross/equity ratio of 1.0802, simultaneous adverse repricing of all holdings by 10% or 20% implies approximately 10.80% or 21.60% equity loss before additional costs. This deliberately assumes no executable exits or hedge benefit. It demonstrates why a historical 16.01% drawdown is not a guaranteed crash-loss ceiling; minute exposure can be greater.

Next validation should freeze these rules before new data arrives, verify actual tradable prices/corporate actions and security-specific broker margins, and run a small paper-trading account. Longer-dated/dynamically monetized hedges remain candidates for later research with a sustainable funded premium budget and complete matched option history; none has been shown superior here.

## Funded option experiment

ETF capital was replayed at INR225,000, rather than pretending premiums were available in the original funded account. INR25,000 was kept in a separate cash hedge reserve. Combined ETF-plus-reserve initial capital still equals INR250,000. The reserve cannot collateralize or finance ETF purchases; there are no additional deposits, transfers or option loans. Trading entries and MTF interest therefore correctly reflect the smaller ETF trading account.

Options are chosen using the actual first observed regular session's listed contracts and spot close, then purchased at the next observed regular session's open. Expiry is the actual dated monthly contract in the same YEAR and MONTH. Lot sizes come from historical NSE records, not today's lots.

Hedge size is the floor of signal-time domestic ETF market value divided by spot times historical market lot. This is a beta-one notional proxy, not estimated beta/delta protection. Gold, silver, bonds and overseas ETFs are excluded from Nifty hedge exposure. No overhedging when exposure is smaller than one lot.

Premium is paid in cash, with 2% adverse option-price slippage, INR20 per lot per leg per side, and 12bps estimated charges. Entry/exit quantity cannot exceed 1% of observed daily traded quantity. Positive valid OHLCV and all required holding-session marks are required. No forward-fill of option quotes. Missing future coverage can block a retrospectively audited window, which is a remaining coverage-selection bias.

Positions are sold at the last observed regular session close before expiry. The put spread reserves FULL strike-width collateral plus its premium; this is deliberately conservative and does not assume unverified broker spread-margin relief. No cash from a hedge exit is recycled into the ETF account.

| 2024 ETF + reserve policy | 2024 return | 2024 drawdown | Hedge net P&L INR | Hedge activity |
|---|---:|---:|---:|---:|
| Same reduced ETF account + idle reserve | 81.47% | -34.72% | 0 | 0 |
| ATM put | 76.70% | -35.52% | -23,453 | 3 monthly trades |
| 3% OTM put | 76.42% | -35.57% | -24,816 | 6 monthly trades |
| 5% OTM put | 76.40% | -35.66% | -24,925 | 7 monthly trades |
| ATM/5% put spread | Same as control | Same as control | 0 | 0; insufficient conservative collateral |

The spread has NOT been tested economically: zero fills is a funding limitation, not evidence it is unprofitable. Long puts depleted the small fixed reserve, leaving later months unprotected. These are 2024 ETF-sleeve results only, not a full-history combined swing-plus-ETF hedged backtest.

The 2024 return denominator is continuing December 29, 2023 NAV of INR491,488.70, including the reserve, not a reset INR250,000 deposit.

The June 4, 2024 completed-day loss was -23.05% for the reserve control versus -18.81% with the 5%-OTM hedge. That illustrates temporary crash protection. It did NOT imply a better full-year result: gains were not systematically monetized during the crash, and subsequent premiums eroded the reserve. We did not choose a profit-taking rule after observing June 4 to manufacture a successful hedge.

## Empirical evidence versus mechanics

- [Cboe's PPUT/CLL/CLLZ benchmark discussion](https://www.cboe.com/insights/posts/benchmark-indices-series-hedging-downside-exposure-with-pput-cll-and-cllz-indices/) provides established examples of monthly put protection and cheaper put-spread collars. This is U.S. benchmark evidence, not a performance forecast for India or our portfolio.
- [OIC protective-put reference](https://prd-web.optionseducation.org/strategies/all-strategies/protective-put-married-put) explains protection, premium loss and time decay for a matched underlying. A Nifty put does not set a guaranteed floor on unrelated stocks or foreign/commodity ETFs.
- [AQR: Tail Risk Hedging, Contrasting Put and Trend Strategies](https://www.aqr.com/insights/research/white-papers/tail-risk-hedging-contrasting-put-and-trend-strategies), published in the Journal of Systematic Investing, empirically compares hedge cost and effectiveness. Its preference for indirect trend approaches is useful context, not proof that our simple SMA exit is equivalent to diversified managed futures.
- [NSE MTF FAQ](https://www.nseindia.com/static/trade/members-faqs-margin-trading-facility) specifies Group I equity shares/equity ETFs and security-specific VaR/ELM margins. It also prohibits counting excess MTF collateral toward non-MTF margins. A flat 4x assumption across every ETF is not verified eligibility, and separate premium cash is essential.

## Outstanding live-trading risks

Historical broker eligibility/margins, price adjustments, ETF identity, point-in-time universe, corporate actions, real fundamental publication/restatement timestamps, spreads/depth, price bands, settlement availability, DP/pledge charges and intraday liquidation remain incompletely modeled. Special-session/calendar omissions can hide intermediate drawdowns. Interest and costs are already in net NAV and must not be deducted again.

A percentage stop or completed-close exit cannot guarantee a percentage loss during gaps, illiquidity or exchange price limits. A lower daily historical drawdown does not establish a hard future loss limit. No 2008/2020 crash replay was performed with complete matched data.

Instantaneous 10% and 20% stress figures in the risk comparison assume all held assets reprice adversely together at the maximum OBSERVED gross exposure/equity ratio. They do not assume fills or correlation relief and are not historical backtests.

## Files and reproduction

- `scripts/research_risk_balance.py`: ETF grid with original swing; cached outputs reused.
- `scripts/download_nse_hedge_year.py`: official NSE dated discovery archives and option history, 2024; raw source URL/hash retained for discovery archives.
- `scripts/research_funded_hedges.py`: funded premium/collateral accounting, 2024.
- `scripts/summarize_risk_balance.py`: conservative swing combinations, returns/tail-loss/exposure diagnostics.
- `tests/test_funded_hedges.py`: affordability and cash-collateral safeguards.
- `reports/risk-balance-research-v1/risk-grid.csv`: all 16 ETF comparisons.
- `reports/risk-balance-research-v1/balance-comparison.csv`: combined candidates including conservative swing.
- `reports/risk-balance-research-v1/funded-hedges/comparison-2024.csv`, `dq.csv`, `audit.json`: hedge performance, per-window DQ/funding and assumptions.
- `data/external/nse-hedge-2024/`: 12 monthly contract discovery/history downloads.

Finalized strategy configs and previous reports were not overwritten. Existing dashboard discovery can display the newly generated combined candidate reports; the hedge experiment stays explicitly segregated from standard portfolio replays.
