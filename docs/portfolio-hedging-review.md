# Swing and ETF portfolio hedge: review and proposed research

Reviewed 2026-10-03. Source document:
/Users/pranjal007/.gemini/antigravity/brain/10b3cfff-7825-4aee-8348-e447dffc49e5/hedging_strategy.md

This is a proposal, not an implemented or backtested hedge. Existing strategies
and selected baselines remain unchanged. No orders or account changes.

## Main conclusion

Separate insurance from income trading. Start research with purchased puts and
bear put spreads. Do not use short-put income structures as portfolio crash
insurance. No option structure guarantees the entire mixed leveraged portfolio
against every loss. Protection requires matching underlying, quantity, expiry,
funding, and settlement; index hedges leave individual-stock and tracking risks.

## Corrections to the supplied document

1. Call structure +C24300 -2C24600 +C25000 is a defined-risk asymmetric
   butterfly, not downside insurance on the holdings. Below the first strike,
   expiration payoff of the calls is zero; only its initial credit/debit remains.
   It cannot produce increasing crash compensation. Above all strikes its
   intrinsic payoff is -100 points per unit before the opening credit/debit.
   Thus zero loss on the option position, even when true at expiry for a credit,
   does not imply zero portfolio loss or absence of interim mark-to-market risk.
2. +C(ATM+300) -C(ATM+500) is a bull call debit spread. It normally costs a
   premium and can lose that debit in a downturn. It is not guaranteed income
   to fund insurance. It adds bullish exposure to the already long portfolio.
3. A short iron condor sells crash exposure on its put side. Bought wings cap
   that option spread's loss, not the stock/ETF account loss. Rolling shorts
   realizes losses and introduces fresh positions; it does not erase risk.
4. Bear put spreads are genuine but limited protection: below the lower short
   strike their expiration payout stops increasing. A deeper crash keeps hurting
   the portfolio while hedge proceeds plateau. Long puts do not have that cap
   for a matching underlying over the option's lifetime.
5. Reported win rates, bell-curve frequencies, returns, fixed margin figures
   and effortless daily targets have no reproducible evidence in the document.
   Open-to-close statistics omit overnight gaps. Its annual examples are
   illustrative arithmetic, not a backtest. Return-on-margin and portfolio
   return cannot be added without consistent capital denominators.
6. Last-Thursday assumptions are not valid across the whole historical period.
   Use actual dated NSE contracts and historical lot sizes/expiry calendars.
   The document also contradicts itself by banning weekly expiries while using
   weekly call spreads.
7. Do not assume MTF-funded assets can be pledged again for additional usable
   derivatives collateral. Verify actual broker permissions, encumbrances,
   haircuts, cash eligibility and liquidation order. No duplicate collateral.

## Our actual exposure

Real combined starting NAV INR 500,000, INR 250,000 per isolated sleeve.
Virtual references INR 2,500,000 each are sizing limits, NOT hedge notionals.
Hedge actual held quantities times current prices and estimated market beta,
not initial cash, loan balance or virtual reference.

Swing is Indian-stock exposure but index puts cannot insure issuer-specific
news or all Nifty500 stock moves. Individual-stock puts introduce historical
F&O eligibility, lot mismatch, liquidity and physical-settlement obligations.
Short holds around ten sessions also make fixed full-month hedge costs important.

ETF holdings rotate across domestic equity sectors, overseas equity, gold,
silver and fixed income. A single Nifty put is not a matched hedge for all of
them. Classify actual holdings first; estimate domestic-equity beta from only
prior observed data. Treat international/FX/metal/rate risks separately or
reduce those positions. Unknown mappings must not be called insured.

At 4x gross exposure, a hypothetical insurance cost of 1% of gross per month
equals 4% of own equity per month. This is an arithmetic illustration, not a
premium quote. Small option premiums can be large relative to actual capital.

## Two initial candidate policies

### A. Purchased index puts: protection reference

Monthly listed Nifty puts, 30-60 days to expiry, strikes ATM or 3% OTM.
Compare 50% and 100% coverage of measured eligible domestic equity exposure.
Keep purchased puts on while covered exposure exists; do not stop them out
because premium decays. Close or resize when that exposure is removed. Roll
five observed exchange sessions before expiry; use real contract dates.
These parameter ranges are initial research choices, not proven optima.

Compute B = sum(beta_i * market_value_i) over eligible domestic holdings using
prior 60-120 sessions, with insufficient histories explicitly unavailable.
For expiration-notional coverage, lots approximate h*B/(index_spot*lot_size).
For immediate delta sensitivity, lots approximate h*B/
(index_spot*lot_size*abs(put_delta)). These are different objectives, not
interchangeable formulas; dynamic delta sizing can be much larger for OTM puts.
Choose integer lots subject to premium budget and document under/overcoverage.
Zero affordable lots means no hedge, not simulated fractional insurance.

### B. Bear put spread: lower-cost bounded protection

Same contract expiry; buy ATM or 3% OTM put and sell put 8-10% below current
spot, equal whole-lot quantity. Buy protective leg before selling lower strike;
when closing, close short leg before protective leg. No temporary naked shorts.
Compare same exposure coverage as A, but report the residual loss past the
short strike. Do not label this catastrophic-loss insurance.

At expiry, net hedge proceeds per unit are:
max(K_long-S,0) - max(K_short-S,0) - initial_net_debit - charges.
Maximum proceeds before debit/charges are K_long-K_short. Real interim values
must use option marks; intrinsic expiry payoff is not an MTM backtest.

Defer collars and short futures until puts/spreads have a clean benchmark.
A collar on a genuinely matched holding trades upside for cheaper protection;
a short index call against a mixed portfolio is not automatically covered.
Short futures can reduce beta without a put premium, but bring daily variation
margin, basis/roll costs and losses on rallies; they are not free insurance.

## Account and risk constraints

Reserve hedge premium and margin from the SAME real account before sizing
stock/ETF entries. Compare a research reserve of 5% versus 10% of own NAV,
including a no-hedge portfolio with the same reserve, to isolate the hedge
effect from simply lowering investment exposure. These amounts may not fund
even one contract; affordability must be checked with actual quotes.
Reduce entries when the reserve is needed, rather than funding options with
fictional extra capital. MTF does not itself fund options at m.Stock.

Do not assume put gains are immediately credited as usable MTF collateral.
Simulate premium cash debits, settlement delays, margin eligibility, broker
liquidation order, weekend financing, multi-leg fill failures and gap moves.
Portfolio equity includes debt and OPTION marks, with no collateral duplication.
Keep existing stock stops; insurance does not justify removing them.

## Data and implementation requirements

Local cache: daily ETF prices, stock minute candles, limited April-June 2026
Nifty/BankNifty futures and index candles. No usable historical option-chain
cache found. Thus no credible 2023-August 2026 option P&L backtest yet.

Need dated contract master (underlying, symbol, strike, type, expiry, lot size,
tick), synchronized bid/ask or documented executable price proxies, traded
volume/OI, underlying index series, settlement prices, corporate actions,
historical expiry/lot changes, date-effective fees and broker margin/cash rules.
Need actual position/execution streams for both sleeves to reconstruct eligible
exposure at each decision timestamp. The dashboard trade table alone is not
sufficient for intraday exposure and collateral accounting.

Implement separately after data audit: hedge policy module, whole-contract
sizing, shared-real-cash ledger integrated with entries, dated charges,
exposure attribution and dashboard hedge-cost section. Start with daily
research if only daily option prices are available and explicitly forbid any
claim of intraday margin protection. Black-Scholes/assumed IV scenarios may
illustrate payoff sensitivities, but must not be presented as historical fills.

## Evaluation

Compare unhedged, same-cash-reserve control, puts and put spreads over identical
dates with identical entry rules. Realized trades can differ due to budget
constraints. Report net CAGR, drawdown, worst day/week, expected shortfall,
margin calls, net premium bleed, spread/slippage/fees, MTF interest, coverage,
capital utilization, turnover and scenario losses. Include correlated crashes,
issuer-only drops, overseas declines without an Indian decline, slow bear
markets, rallies and sharp reversals. Cost drag matters even when a hedge
usually expires worthless. Do not optimize only on the worst known crash.
Use limited predeclared candidates, chronological tests, no future beta/IV,
and fresh paper-trading or uninspected data for final evaluation.

## Sources

Established strategy mechanics, not evidence of profitability of our system:
- OIC protective put: https://www.optionseducation.org/strategies/all-strategies/protective-put-married-put
- OIC bear put spread: https://www.optionseducation.org/strategies/all-strategies/bear-put-spread
- Fidelity/Cboe bull call spread: https://www.fidelity.com/learning-center/investment-products/options/options-strategy-guide/bull-call-spread
- OIC iron condor discussion: https://prd-web.optionseducation.org/news/october-webinar-key-takeaways
- OIC collar: https://prd-web.optionseducation.org/strategies/all-strategies/collar-protective-collar

Indian contract/account considerations (date-specific validation still needed):
- NSE revised expiry circular: https://nsearchives.nseindia.com/content/circulars/FAOP68747.pdf
- NSE settlement definitions: https://www.nseindia.com/static/products-services/equity-derivatives-settlement-price
- m.Stock MTF versus pledge: https://www.mstock.com/articles/pledge-shares-vs-pay-later-mtf

Recommendation: research purchased puts as the protection reference and put
spreads as the cost-saving alternative; do not implement the supplied income
strategies under an insurance label. No guarantee of improved net returns or
maximum portfolio loss. Data and real funding feasibility come first.
