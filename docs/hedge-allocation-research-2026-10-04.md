# Put hedge allocation, timing and exit research

## Executive finding

The supplied seven trades are not proof that a larger hedge allocation is better. Their INR 18,905 net gain depended heavily on one INR 43,269 profit. Extending the research produced 198 funded policy/profile variants plus two controls, not 200 independent experiments. Most parameter changes produce the same one-lot trades. Several apparently attractive policies deteriorate sharply under higher trading costs or when protection is rolled.

The test covers 2023-05-02 through 2026-08-31. The original underlying swing and ETF ledgers are unchanged. No policy has been deployed. The recommended conditional candidate below is a hypothesis for further validation, not a universal optimal allocation or crash insurance guarantee.

## Portfolio and funding

Initial real capital is INR 500,000. Swing starts with INR 250,000, ETF with INR 225,000, and options with a separately funded INR 25,000 reserve. The control has identical equity accounts and holds that reserve idle. Virtual sizing references are not spendable cash.

The original profile retains the existing 4x funding rules and 14% MTF interest. A second profile uses the previously researched lower-risk swing and unleveraged ETF ledgers. Equity financing and charges are already deducted; they are not charged twice by the hedge simulation.

The reserve is neither borrowed nor replenished from equity accounts. Profits may fund later purchases after next-observed-session settlement. Annual gross hedge debits, including entry fees, are capped at 5% of real portfolio NAV known at the opening of that year, using the previous completed session's marked equity. This is an explicit experiment assumption, not a researched optimum.

No test spends extra reserve without deducting it from initial equity funding. Increasing the initial reserve above INR 25,000 would require another equity replay and a matching cash-reserve control. This phase varies premium budgets, not the initial reserve allocation.

## Definitions and denominators

- `N`: real marked portfolio NAV after borrowing liabilities and accrued financing, including the funded reserve. Not virtual capital, and not gross positions.
- `E`: current long domestic-equity gross notional eligible for a NIFTY hedge. Foreign, metal and bond exposures are excluded. There are no short-equity positions to subtract in these ledgers; this is not a universal net-beta exposure measure.
- `R`: sum of positive entry cost minus modeled net proceeds at each held position's existing stop boundary, frozen at the hedge signal. Includes all positions, including those not perfectly hedgeable by NIFTY. This is planned initial-principal stop risk, not current floating loss.
- `D`: positive decline in the identical unhedged control portfolio NAV from the hedge signal to the current completed close. It includes financing and subsequent underlying trades. It is not the maximum possible stop-loss loss.
- `P`: total entry debit for the hedge, including modeled entry fees. For staged purchases it increases when the second purchase occurs.
- Net hedge profit: prior realized hedge profit plus estimated net liquidation proceeds minus remaining entry debit. Neither gross sale proceeds nor option percentage return alone is the offset amount.

An ETF monthly stop is not an executable continuous guarantee. Gaps, circuits, spreads, correlation changes and delayed selling can make actual losses exceed `R` substantially.

## What was tested

### Contracts

Actual monthly NIFTY puts nearest ATM, 3% OTM and 5% OTM. Moneyness is the strike discount relative to signal-day NIFTY close. Choose the nearest actually listed monthly expiry meeting a minimum of 14, 30 or 60 calendar days to expiry, with a maximum of 90 days.

These are minimum-DTE buckets, not exact maturities. Sometimes the 14- and 30-day choices are the same contract. Unlisted longer maturities remain unavailable; prices are not invented. ITM puts, weekly expiries, individual-stock puts and option spreads were not tested here.

Historical contract lot sizes come from the actual downloaded rows. A fixed contemporary lot size is not applied retrospectively.

### Budget and lots

Per-purchase premium-debit ceilings tested:

| Budget basis | Fractions of that denominator |
| --- | --- |
| Real portfolio NAV `N` | 0.5%, 1%, 2%, 5% |
| Frozen planned stop risk `R` | 5%, 10%, 20%, 40% |
| Candidate combined ceiling | Smaller of 2% of `N` and 10% of `R` |

Each ceiling is also limited by remaining reserve cash and the annual 5%-of-opening-NAV debit cap. Sale receipts do not erase earlier gross spending from the annual cap.

Desired model-delta coverage tested is 25%, 50% or 100% of `E`. Let `S` be signal-day index close, `L` historical lot size, and `d` absolute put delta inferred from the prior completed option close:

```text
desired lots = ceil(coverage_fraction * E / (d * S * L))
funded lots = min(desired lots,
                  floor(nominal_cap_multiple * E / (S * L)),
                  floor(E / (d * S * L)),
                  floor(min(remaining_cash, budget) / (entry_debit_per_lot + exit_brokerage_reserve)),
                  floor(1% of prior-day traded units / L))
```

The main nominal cap is 100% of `E`. Additional tests allow put nominal notional up to 200% or 400% of `E`, while estimated delta exposure cannot exceed 100% of `E`. These larger nominal caps are hedge-sizing sensitivities, not permission to borrow option premiums.

**Delta caveat:** this is a European Black-Scholes estimate obtained by solving for IV from observed option close, with an illustrative constant 6% annual rate and zero dividend yield. It is not downloaded historical Greek data. Portfolio beta is assumed to be one for this calculation. Delta, gamma and IV change; this is only a local first-order sensitivity, not a guaranteed protected amount. A gap between signal and entry can materially alter actual entry delta.

### Timing

- Immediate: signal when domestic holdings first appear; buy next observed session open. This is one initial purchase, not continuous insurance or a hedge of every new stock purchase.
- Monthly opportunity: signal on the first portfolio session of each month; next-open purchase if funded. With recovery enabled this is a tactical monthly policy, not an always-on put-protection index.
- On strength: monthly opportunity only if two completed closes are above SMA20. It does not wait indefinitely within the month for strength.
- Fast weakness: two consecutive closes below SMA20 with five-session return below -2%.
- Support break: completed close below the preceding 20-session low and below SMA50.
- Sustained bear: two consecutive closes below SMA200, SMA50 falling versus five sessions earlier, and no active two-close SMA50 recovery.
- VIX confirmation: close below SMA20, five-session return below -2%, VIX above its prior 60-session 75th percentile.
- Event: four pre-announced Union Budget dates, purchasing at the preceding portfolio session open from the previous close's signal. Exit after two completed portfolio sessions starting at the event, at the following open. Known event dates do not imply knowledge of the announcement's market reaction.

Bullish recovery means two completed closes above SMA50 for the sustained-bear policy; other policies use SMA20. Neutral means neither this SMA50 bullish state nor sustained-bear state. These are deliberately limited mechanical definitions, not institutional consensus or a crash prediction model.

Gradual purchasing buys half the admissible whole-lot position, rounded up, then tries to add the remainder at a later next open if the completed bear signal remains active. All additions must still fit the original episode budget, reserve, annual cap and current exposure. No fractional lots are manufactured.

### Exits and adjustments

Profit thresholds tested:

| Threshold basis | Net hedge profit as fraction of denominator |
| --- | --- |
| Frozen planned stop risk `R` | 25%, 50%, 75% |
| Hedge entry debit `P` | 50%, 100%, 200% |
| Actual portfolio decline since signal `D` | 25%, 50%, 100% |

At the first threshold, sell 25%, 50% or 100% of currently held whole lots. Fractional sales round down. If only one lot exists, 25% or 50% means no first-stage sale. At twice the threshold, remaining lots are sold. If a rounding-limited first stage cannot execute, the second-stage full exit is still possible; this is recorded in `missed_fractional_sales`.

Targets use completed closes and execute at the next observed open. Consequently realized profit can be below the triggering offset after a gap. Bullish recovery, absent domestic exposure or pre-expiry exits may override a partial profit exit.

Management variants disable recovery, reduce lots as domestic nominal exposure contracts, or roll before expiry when the bear condition persists. Rolling requires a new point-in-time listed contract and funded cash, and does not reuse unsettled proceeds at the same open.

All policies exit two observed trading sessions before expiry. Expiry exercise/settlement is **not** tested: the historical execution/settlement and date-specific exercise-tax inputs needed for a reliable expiry comparison are not reconstructed. An expiring out-of-money put can lose its entire premium; we do not hide that possibility by calling an untested expiry policy safe.

## Main results

All rows below use the same originally leveraged underlying ledgers and INR 25,000 funded reserve. Rupee hedge P&L is after modeled option fees and slippage. Daily-close drawdown is not intraday drawdown. Closed-trade counts become closed-leg counts where partial exits occur.

| Policy | Net hedge P&L | Final real equity | Daily max drawdown | Closed hedge legs |
| --- | ---: | ---: | ---: | ---: |
| Identical cash-reserve control | 0 | INR 1,983,505 | 48.62% | 0 |
| Sustained bear, 3% OTM, original 50%-of-`R` target | +18,905 | INR 2,002,410 | 45.76% | 7 |
| Candidate minimum budget, sell at 50% of `D` | +31,391 | INR 2,014,896 | 45.76% | 7 |
| Monthly ATM opportunities with bullish recovery | +53,596 | INR 2,037,101 | 44.52% | 9 |
| Support-break ATM | +41,815 | INR 2,025,321 | 44.93% | 7 |
| Monthly strength-only ATM | -2,348 | INR 1,981,157 | 48.61% | 5 |
| Bear, 5% OTM, minimum 14 DTE | +8,191 | INR 1,991,697 | 46.51% | 7 |
| Bear, 3% OTM, minimum 30 DTE | -21,931 | INR 1,961,574 | 48.77% | 5 |
| Bear, 3% OTM, minimum 60 DTE | 0 | INR 1,983,505 | 48.62% | 0 |
| Bear, staged buying, no roll | +18,101 | INR 2,001,606 | 45.77% | 7 |
| Bear, roll while still bearish | -12,316 | INR 1,971,189 | 45.76% | 9 |
| Monthly ATM, hold to pre-expiry without recovery | -19,543 | INR 1,963,962 | 48.95% | 2 |
| Monthly ATM with 4% rather than 2% slippage each side | +2,300 | INR 1,985,805 | 48.37% | 8 |

Sixty-day 3% OTM protection's zero P&L represents no funded entries, not evidence that that maturity is economically ineffective. Costs can change subsequent affordability and therefore the trade sequence; the slippage stress is a full funded replay, not a subtraction from unchanged trades.

Budgets of 1%-5% of NAV and 10%-40% of stop risk often produce identical trades because reserve, nominal-cap and lot constraints dominate. Smaller budgets are not automatically better: 0.5%-of-NAV and 5%-of-stop-risk variants missed important protection and lost INR 14,252 and INR 16,806 respectively. This does not prove that 1% or 10% is an optimum.

Budget-event variants generated approximately -INR 19,910 to +INR 298, with one to four funded trades. Four events cannot establish a general event-hedging edge. Buying the higher 200%-400% nominal cap generally worsened original-profile results; increasing quantity also consumes the finite reserve earlier.

The lower-risk profile needs a separate conclusion. Most conservative conditional variants made no purchases. Its cash-reserve control finished at INR 918,922, daily drawdown 15.72%. Monthly 3% OTM with a 200%-of-domestic-notional cap added INR 15,458 and reduced drawdown to 15.47%, while the 400% cap lost INR 2,123. Its applicability is therefore not robust across profiles or sizes.

## Stability and market conditions

The annual figures are continuous-account attribution with no fresh annual reserve injection. They are not fresh out-of-sample tests; these historical periods have already informed earlier research.

| Net hedge P&L | 2023 partial | 2024 | 2025 | 2026 through August |
| --- | ---: | ---: | ---: | ---: |
| Sustained bear reference | 0 | -3,758 | +3,962 | +18,702 |
| 50%-of-portfolio-decline exit | 0 | -3,758 | +3,962 | +31,188 |
| Monthly ATM recovery | -5,958 | -905 | +25,154 | +35,304 |
| Support-break ATM | 0 | -13,730 | +8,101 | +47,444 |
| Bear rollover | 0 | -3,758 | +3,962 | -12,520 |

Market-condition analysis uses completed-close labels for attribution, not hindsight trading inputs. Bullish and neutral/trend labels can overlap with the sharp/gap event labels; rows must not be added as mutually exclusive regimes. Gradually bearish means the sustained-bear state with five-session return above -5%; sharply bearish means five-session return at or below -5%; gap-down means index opening at least 2% below the preceding portfolio session close.

| Daily condition | Observations | Reference net hedge P&L on days | Monthly ATM net hedge P&L on days |
| --- | ---: | ---: | ---: |
| Bullish SMA50 state | 520 | -1,135 | -175 |
| Neither bullish nor sustained bear | 186 | -11,847 | -14,660 |
| Gradually bearish | 120 | +7,645 | +37,556 |
| Sharply bearish | 3 | +24,242 | +30,875 |
| Gap-down at least 2% | 4 | +57,239 | +69,271 |

On the four gap-labelled observations, hedge contribution divided by the sum of the control's losing-day monetary losses is approximately 18.25% for the reference and 22.08% for monthly ATM. On the three sharply bearish observations, it is approximately 8.85% and 11.27%. These are marked daily attributions, not realized insurance reimbursements or guaranteed crash coverage. Few observations and event overlap make inference weak.

Across all losing portfolio days, net hedge change offset only about 1.70% of aggregate daily losses for the reference and 2.32% for monthly ATM. The higher gap-day ratio must not be presented as year-round protection.

Bullish upside retained is computed as one plus aggregate hedge monetary change on bullish days with positive control P&L, divided by the control's positive monetary gains on those days. It was approximately 99.996% for the reference and 99.978% for monthly ATM. This conditional metric is not total upside retention; it omits hedge drag in other regimes and the opportunity cost of reserving capital.

Worst daily returns were approximately -18.65% for the reference and -18.74% for monthly ATM, versus -19.21% for the control. Average worst-5%-daily returns were around -6.50% and -6.41%. Both retain substantial tail risk despite positive cumulative hedge results.

## Worked example: actual March 2026 contract

At the 2026-03-02 signal:

- Real portfolio control NAV `N`: INR 2,488,363.
- Eligible domestic positions `E`: INR 2,975,090.
- Frozen principal stop risk `R`: INR 415,240. The alternative marked-value-to-stop measure is much larger, about INR 995,843; the two measures must not be conflated.
- Index close `S`: 24,865.7; selected strike 24,100; expiry 2026-03-30; historical lot `L`: 65.
- Prior completed put premium: INR 168.4; fitted model IV about 18.01%, absolute delta about 0.2284.

One lot has nominal underlying value `S * L` of INR 1,616,271, but only about INR 369,097 of estimated initial local delta sensitivity. That is about 12.4% of `E`, not 100% protection of INR 1.62 million.

For a desired 25%-of-`E` delta hedge, desired lots are `ceil(743,773 / 369,097) = 3`. A 50%-of-`E` target wants five lots. The conservative nominal cap permits only `floor(2,975,090 / 1,616,271) = 1` lot. Budget and cash must constrain it further.

The combined candidate budget is smaller of 2% of `N` (INR 49,767) and 10% of `R` (INR 41,524), further limited by actual remaining reserve cash. At next executable opening on 2026-03-04, raw premium was INR 316.1. One-lot entry debit was:

```text
316.1 * 1.02 adverse fill * 65 * 1.0012 fee factor + 20 brokerage
= INR 21,002.58
```

Reserve another INR 20 for exit brokerage. Two lots would need over INR 42,045, unavailable in this account. The resulting purchase is one lot, despite much higher desired delta coverage.

The original reference sold on 2026-03-25 for net profit INR 43,269. That is about 10.4% of `R`, far below its 50%-of-`R` target of INR 207,620. The excellent 206% put return does not mean the equity portfolio was 206% protected.

The opening index on entry was 24,388.8, not the earlier 24,865.7 signal close. Re-fitting the model to that opening premium implies absolute delta around 0.365 rather than 0.228. This illustrates overnight gap/delta sizing uncertainty; exact synchronous live Greeks are required before execution.

## Illustrative shock and poor-stop-fill example

These are model stress scenarios, **not historical fills or forecasts**. Starting from the actual March 4 index open and raw put price above, calibrate IV about 18.92%, then mark the one-lot option five calendar days later using the same 6% rate/zero-dividend assumptions. Deduct both-side modeled costs.

| Index shock | Assumed IV change | Approximate one-lot net put gain |
| --- | --- | ---: |
| -5% | unchanged | INR 41,202 |
| -5% | +10 percentage points | INR 52,904 |
| -10% | unchanged | INR 111,079 |
| -10% | +10 percentage points | INR 115,121 |

IV change is an assumption, not an India VIX-to-contract-IV identity. Time value can decay even when the equity risk remains; the scenarios are nonlinear repricings, not delta multiplied by the entire shock.

Suppose stop execution adds a further 2%-of-`E` monetary shortfall to planned `R`: INR 415,240 + INR 59,502 = INR 474,742. The approximately INR 41,202 model gain in the first scenario covers about 8.7% of that stressed loss, not half. This deliberately simple extra-gap scenario is not an all-stock execution replay and can still underestimate circuit/basis risk.

## Recommended research candidate

Do not select the monthly-ATM policy merely because it tops this sample. Its gain nearly disappeared under 4%-each-side slippage, it has few trades, and its early bullish exits are structurally different from always-on protection. No tested approach is consistently superior across both portfolio profiles and all regimes.

For the originally leveraged portfolio, retain this **conditional validation candidate**:

1. Keep equity entries, stops and exits intact. Hedge only existing eligible domestic exposure, using separately funded cash.
2. Buy a listed approximately 3%-OTM monthly NIFTY put on the sustained-bear signal defined above. Require at least 14 calendar DTE and actual executable quotes. Use next-open timing in research; do not buy because a future crash is visible on a chart.
3. Ceiling per hedge: smaller of 2% of real marked NAV `N`, 10% of frozen planned stop risk `R`, remaining hedge cash, and remaining 5%-of-year-opening-NAV annual allowance. These percentages refer to entry debit, not protected exposure.
4. Start with desired 25%-of-`E` model-delta coverage, but enforce the cash, volume, 100%-of-`E` nominal and 100%-of-`E` delta caps. If no whole lot fits, record insufficient protection and do not force an oversized order. This is a conservative research setting, not a proven optimal percentage.
5. Sell the whole hedge after a completed close shows net profit covering 50% of the control portfolio decline `D` since hedge signal; execute next open. Exit on two completed closes above SMA50 even at a loss. This changes the profit denominator from the original 50%-of-`R` idea and requires your approval before replacing that rule in the finalized strategy.
6. Exit two observed trading sessions before expiry. Do not routinely roll: the tested roll variant worsened net results. Take a new hedge only on a fresh bearish transition after recovery. Do not increase size because a losing option needs to recover its cost.
7. Partial exits are a separate candidate only where at least two lots fit. Retaining a protective remainder may help if weakness continues, but one-lot holdings cannot implement a half-sale. No fractional-lot workaround.

This exact combined-budget/full-loss-offset candidate was tested: final INR 2,014,896, CAGR about 51.94%, daily drawdown 45.76%, seven closed trades, hedge net gain INR 31,391. It made no funded purchases in the conservative lower-risk profile. It is therefore not a universal recommendation or proof of robust crash protection.

The retained drawdown is still large. Reducing underlying leverage has a much stronger established effect in our existing portfolio research. A put reserve of this size cannot plausibly insure half of a substantially leveraged portfolio's stop scenario under every gap and correlation change.

## Evidence versus assumptions

[Cboe's PPUT/collar benchmark discussion](https://www.cboe.com/insights/posts/benchmark-indices-series-hedging-downside-exposure-with-pput-cll-and-cllz-indices/) provides long-history US benchmark evidence of reduced downside with paid protective puts, at the cost of premium drag and some foregone gains. Its monthly 5%-OTM SPX benchmark is not our NIFTY timing policy and does not establish optimal Indian percentages.

[AQR's tail-risk hedge comparison](https://www.aqr.com/insights/research/white-papers/tail-risk-hedging-contrasting-put-and-trend-strategies) provides empirical context for comparing cost, crisis payoff and alternative risk mitigation rather than evaluating only a few winning puts. It does not validate our particular signal or reserve size.

[OIC's time-decay and Greeks explanation](https://prd-web.optionseducation.org/news/april-office-hours-faqs-options-strategy-time-decay-and-market-mechanics) is practitioner education: shorter-dated options have changing theta/gamma, and realized movement relative to implied volatility matters. Our actual historical premiums capture their combined realized effect, but do not separately identify causal theta versus IV contributions.

[NSE India VIX definition](https://www.nseindia.com/static/products-services/indices-indiavix-index) describes expected near-term volatility, not bearish direction. VIX is a confirmation variable, not a substitute for contract-specific IV or a forecast of a crash.

Point-in-time event dates were verified from advance public sources: [January 29, 2024 PIB notice](https://www.pib.gov.in/PressReleasePage.aspx?PRID=2000336&lang=2&reg=48), [July 6, 2024 PIB announcement](https://www.pib.gov.in/Pressreleaseshare.aspx?PRID=2031304&lang=2&reg=48), [January 29, 2025 public-broadcaster notice](https://www.newsonair.gov.in/mcx-nse-bse-to-remain-open-on-union-budget-day/), and [January 27, 2026 PIB notice](https://www.pib.gov.in/PressReleaseIframePage.aspx?PRID=2219158&lang=2&reg=48). The event rule is our assumption, not a trading recommendation from those sources.

## Data and remaining requirements

The expanded research downloaded dated official NSE histories and reused equity execution caches. Raw audit: 269 unique option files, 14,979 rows, 2,230 unpriced/untraded rows and 72 duplicate dates, mainly duplicate empty historical rows. Raw records remain intact. They are not interpolated into tradable prices. An unavailable prior/entry quote skips the order; a missing, duplicate or invalid held quote invalidates the policy rather than hiding a bad trade. All 200 output rows completed without a held-position pricing failure, but that does not make every raw file clean or every fill executable.

Still essential for live-grade conclusions:

- Historical synchronized option bid/ask, depth and intraday trades, with contract-specific IV/delta or inputs including correct rate/dividend assumptions.
- Rolling constituent/sector beta and concentration exposure; a NIFTY hedge cannot insure stock-specific news, foreign equities, commodities or a changing basket.
- Date-specific broker/statutory charges, MTF eligibility/haircuts, collateral rules, margin-call liquidation and settlement-credit timing. Long puts may not satisfy a cash margin call before their sale proceeds settle.
- Full point-in-time macro/event calendar to extend beyond four Budgets without selecting events retrospectively.
- Actual expiry settlement and exercise charges before testing hold-to-expiry or expired intrinsic payoffs.
- Fresh unseen validation and a funded larger-reserve replay before claiming stable optimal allocation.

Cost assumptions are 2% adverse option slippage each side, premium fees of 0.12% each side and INR 20 per lot each side. These are approximations; slippage is embedded in fills, not included again as fees. The 4% sensitivity is not a substitute for bid/ask data. Daily marks omit intraday peak drawdowns. No stops are removed, no debt is forgiven, no option reserve is invented and no losses are credited as recovered until the corresponding marked or realized hedge contribution is measured.

## Reproduction and files

```sh
.venv/bin/python scripts/research_hedge_allocation.py
.venv/bin/python -m pytest tests/test_hedge_allocation.py tests/test_tactical_hedges.py tests/test_funded_hedges.py tests/test_backtest_dashboard.py -q
```

- `scripts/research_hedge_allocation.py`: funded screens, candidate, annual and market-condition attribution.
- `nifty_strategy/hedge_allocation.py`: explicit budgets, whole-lot sizing and labelled model IV/delta.
- `scripts/download_tactical_puts.py`: extended point-in-time strike/maturity discovery and official history download, retaining default legacy behavior.
- `tests/test_hedge_allocation.py`: model inversion, cash/delta/notional caps, whole-lot partials, causality and accounting reconciliation.
- `reports/hedge-allocation-research-v1/comparison.csv`: all 198 variant/profile results and two controls.
- `reports/hedge-allocation-research-v1/regimes.csv`: marked monetary hedge contributions and offsets by condition.
- `reports/hedge-allocation-research-v1/annual-stability.csv`: continuing-account annual attribution.
- `reports/hedge-allocation-research-v1/data-quality.json`: per-file row validation, duplicate counts and hashes.
- `reports/hedge-allocation-research-v1/{profile}/{policy}/`: daily equity, hedge trades, skipped decisions, configuration and audit.
- `data/external/tactical-hedge-2024/`: raw cached contracts, discovery snapshots, source URLs/hashes and extended/management/event manifests. The directory name is historical; coverage extends through August 2026.

Verification: 31 focused tests passed. Finalized strategy configuration is unchanged.
