# Final Strategy 2: 49-ETF monthly momentum

Saved at the user's request on 3 October 2026. "Final" means selected research baseline, not verified live execution or guaranteed profitability.

Machine-readable baseline: `config/final-strategy-2-etf.json`.

Keep original C54 order minus MOVALUE, HNGSNGBEES, GILT5YBEES, FMCGIETF and DIVOPPBEES. Require 262 valid observations. At the first session's finalized monthly close, rank 0.15/0.40/0.30/0.15-weighted 21/63/126/252-observation returns. Freeze top six; negative scores allowed. New entries need close strictly above the 200-close average. No rank-seven substitution.

Ratchet peaks only at monthly signal closes. Exit priority: close at/below entry times 0.85, then monthly peak times 0.80, then outside top six. Retain quantities without rebalancing. Same-cycle stopped target re-entry is permitted after full sale and entry validation.

Baseline executes next session using a disclosed daily-open proxy, sales first. Freeze post-exit NAV/6 for new positions, whole units, charges/reserve and 1% prior-20-session median-volume limit. No leverage, cash yield, profit target, or daily-stop strategy. End holdings remain marked, not forcibly sold.

Reference research: 1 January 2021 through 31 August 2026, initial INR 500000, final INR 1656718.955809636, CAGR 23.5639%, daily max drawdown 25.1449%, 90 closed trades. Explicit approximate costs: 12 bps per side and 10 bps adverse slippage. Retrospective exclusions introduce selection bias. These are unvalidated daily-proxy results.

Any 4x/14%-interest version is a separately identified financing variant, not a replacement for this preserved unleveraged baseline. Capital shared with Strategy 1 must be allocated once, in isolated subledgers, with no reuse of the ETF allocation as swing collateral. Combining independent fixed-allocation sleeves is not a live shared-margin broker simulation.
