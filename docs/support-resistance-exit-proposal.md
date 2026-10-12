# Support and resistance exit research proposal

Research date: 2026-09-28. Status: proposal for discussion, not an implemented or validated strategy. No strategy code or configuration changes accompany this document.

## Recommendation and verified baseline

Start with support/resistance exits that cannot widen the existing percentage stop. Test profit-taking with a partial breakout runner separately. Treat waiting below the percentage stop as a higher-risk hypothesis requiring smaller initial sizing and an explicit deadline. Do not add averaging down to the first experiment.

The selected reference is [exit-candidate-rank-44.json](/Users/pranjal007/Documents/ChatGPT/ALgo/config/exit-candidate-rank-44.json), configuration ID `61ad28a83fe66570`, not an assertion that rank 44 is the globally best exit policy.

| Baseline component | Actual setting |
| --- | --- |
| Stop | 6% below executed entry price, enabled |
| Target | 6% above executed entry price, enabled |
| Trailing stop | Disabled; the stored 7% value is inactive |
| Trend/indicator exit | Disabled; the stored hourly Supertrend exit setting is inactive |
| Time exit | End of the tenth subsequent observed trading session; entry session is not counted |
| Other liquidation | End of available data; overnight positions permitted |
| Risk and capacity | 0.5% NAV planned risk per trade, at most 10% NAV allocation and 10 positions |
| Execution assumptions | 5 bps slippage plus 12 bps fees per side; entry participation capped at 1% of prior-minute volume; exits currently assume fills |

Keep the existing RSI/Supertrend/turnover/weekday entry conditions unchanged. The [saved portfolio result](/Users/pranjal007/Documents/ChatGPT/ALgo/reports/nifty50-exit-candidate-rank-44-v1/summary.json) reports 7.87% total return, 3.87% CAGR, -4.32% maximum drawdown, 120 trades, 59.17% win rate and 1.58 profit factor over September 2024 to September 2026.

These are historical results, not established live performance. The exit grid alone contained 2,880 settings, following earlier entry-rule exploration. A later period repeatedly inspected during selection is no longer a fresh holdout, even if a script sorts only by training performance. Corporate-action verification, current-universe survivorship bias and exit-fill assumptions remain unresolved.

## What the evidence supports

**Empirical evidence, with limits.** Osler's Federal Reserve Bank of New York study found that published support/resistance levels predicted intraday FX trend interruptions better than arbitrary levels. Results varied by currency and provider. Notably, providers' published strength ratings did not reliably predict stronger reactions. This supports testing objectively defined levels, not trusting a subjective strength label or assuming a profitable Nifty 50 swing strategy. [Osler, Support for Resistance, 2000](https://www.newyorkfed.org/medialibrary/media/research/epr/00v06n2/0007osle.pdf).

Chung and Bellotti's 2021 author manuscript finds higher re-bounce probabilities after more prior bounces, and declining effects with age, using 2018 minute data for EUR/USD, Lloyds shares and Brent. That is narrow, mostly intraday evidence; a bounce need not recover a losing trade or cover costs. Its zone-width calculation uses full-series average increments, so we should not copy that calibration into a point-in-time test. Our proposed widths instead use lagged ATR. [Author manuscript](https://arxiv.org/html/2101.07410v1).

A relevant counterweight is Zapranis and Tsinaslanidis' US equity study: its published abstract reports useful trend-interruption prediction, particularly at support, but no excess returns over buy-and-hold from the tested approach. I could inspect the author abstract reproduced by RePEc, not the publisher's full paper; this is an abstract-level conclusion, not a replication. [Published study and author abstract](https://ideas.repec.org/a/taf/apfiec/v22y2012i19p1571-1585.html), [publisher DOI](https://doi.org/10.1080/09603107.2012.663469).

**A plausible mechanism, not a guarantee.** Osler's bank-order research documents clustering of FX stop-loss and take-profit orders. It offers a mechanism for both reactions near levels and acceleration after breaks. It also explains why waiting at failed support could worsen a loss. Equity candle volume does not reveal those outstanding orders or establish institutional buying. [Currency Orders and Exchange-Rate Dynamics](https://www.newyorkfed.org/medialibrary/media/research/staff_reports/sr125.html).

**Practitioner references, not strategy validation.** CME and StockCharts describe prior highs/lows, zones and support/resistance role reversal. These provide useful operational vocabulary, not controlled evidence that confluence improves net returns. ATR supplies a volatility scale, not a probability that support will hold. [CME education](https://www.cmegroup.com/education/courses/technical-analysis/support-and-resistance), [StockCharts reference](https://chartschool.stockcharts.com/table-of-contents/chart-analysis/support-and-resistance), [Fidelity ATR guide](https://www.fidelity.com/learning-center/trading-investing/technical-analysis/technical-indicator-guide/atr).

The defensible conclusion is limited: reactions at some levels are measurable. None of these sources establishes the optimal stop extension, target, zone width or confirmation rule for our entries, Indian equities and ten-session holding period. All numerical choices below are proposed research parameters, not literature-proven settings.

## A point-in-time level engine

Use daily bars for swing structure, completed hourly bars for break confirmation, and minute bars for execution. Align all bars to NSE sessions, including the shortened final hourly interval. A bar becomes usable only at its actual close. Missing sessions and incomplete bars must be flagged rather than silently treated as valid observations.

1. **Detect pivots.** A daily swing low is strictly below the lows of the two preceding and two following sessions; reverse for highs. It is available only after the second following session closes. Equal-price plateaus produce no pivot in the first implementation. Retain 120 completed sessions of candidate pivots, with separate pivot-date and availability timestamps.
2. **Create zones.** At each daily update let `A` be ATR(14) calculated through that completed session. Cluster same-side pivot prices with a deterministic complete-linkage distance threshold of `0.5*A`; this prevents a chain of nearby prices becoming one huge zone. Set each center to the median pivot price and its boundaries to `center +/- 0.25*A`. Version each zone whenever its membership or boundaries change. Only subsequent sessions can use this version.
3. **Count independent reactions.** For support, a touch from above must be followed by a completed close at least `1*A` above the upper boundary within five sessions, without a confirmed break first. Reverse for resistance. Count only after the reaction is observable. Separate episodes by at least three sessions and require price to have left the zone before a new touch. Historical episodes can be assessed at a new zone's creation using already completed data, but never backdated as tradable signals. Freeze that zone's width while measuring an episode; no recentering while price falls.
4. **Define strong.** At least two completed independent reactions, at least one within the previous 60 sessions, and no subsequent confirmed break. This is an eligibility definition to test, not a calibrated confidence score. Rank eligible zones by reaction count capped at three, then recency. For trade selection, proximity takes precedence: use the nearest eligible zone on the relevant side of price; rank only breaks ties. Do not leap over nearby resistance to a more attractive distant target.
5. **Define near.** Distance from price to the nearest zone boundary is at most `0.25*A`; distance is zero inside the zone. Freeze `A` when assigning a zone to a trade so rising volatility cannot enlarge its permitted loss.
6. **Define a confirmed break.** A completed hourly close below `support_lower - 0.1*A`, or above `resistance_upper + 0.1*A`. The resulting discretionary exit is executable only from the next minute open. A pre-existing hard stop still acts intrabar. Requiring two 15-minute closes instead is an alternative to test, not an additional filter.
7. **Update and invalidate.** Refresh the discovery registry daily; invalidate levels on the first qualifying hourly break and expire stale levels under the recency rule. Retain historical versions for auditing. A broken level does not automatically acquire the opposite role: require a subsequent retest and completed reaction before eligibility in its new role. For an open trade, freeze its assigned support and initial resistance. Never substitute a lower support to justify an expanding loss. A newly confirmed higher support may tighten a runner stop, never loosen it.

Assign normal support as the nearest strong zone entirely below entry. Assign resistance as the nearest strong zone entirely above entry. If no qualifying zone exists, use the baseline rules. The extension candidate below deliberately selects a different support, near the original percentage stop, and must identify it at entry.

| Possible enhancement | Objective implementation | Assessment |
| --- | --- | --- |
| Repeated reactions | Independent episodes and completion timestamps above | Include as the core hypothesis; do not count adjacent candles as separate evidence |
| Volatility-adjusted zones | Lagged ATR; widths frozen for trade decisions | Include to normalize prices across stocks, not as another bullish indicator |
| Volume confirmation | Completed hourly volume / median corresponding interval volume over previous 20 sessions; threshold 1.2 or 1.5 | Optional one-at-a-time test; high volume on a decline may signal failure rather than accumulation |
| Volume profile | Fixed trailing 60-session window with lagged bins; minute-close volume allocation explicitly labelled an approximation | Defer; OHLCV does not give true executed volume at every price, and binning adds choices |
| Weekly agreement | Two-left/two-right confirmed weekly pivots, usable after confirmation; daily zone within 0.5 daily ATR of weekly pivot | Optional ablation; these are correlated views of the same prices, not independent votes |
| Round numbers, Fibonacci, trendlines | Can be encoded, but introduce additional definitions and searches | Exclude from the initial study; no demonstrated incremental value for this strategy |

A visible-chart volume profile can incorporate bars that were future data at an earlier decision. Any later implementation must explicitly constrain the window and availability timestamps. [StockCharts Volume-by-Price reference](https://chartschool.stockcharts.com/table-of-contents/technical-indicators-and-overlays/technical-overlays/volume-by-price).

## Three candidate exit policies

Let `E` be executed entry price, `S0 = 0.94*E`, `T0 = 1.06*E`, and `A` the frozen lagged daily ATR. Retain the baseline ten-session deadline and original entry rules throughout. Percentages below refer to stock price, not portfolio drawdown.

### A. Structure-aware exits without extra downside permission

- Keep the 6% hard stop continuously active. Exit sooner at the next minute open after a confirmed break of the assigned support. Nearness or a possible bounce cannot cancel the hard stop.
- Define `F = resistance_lower - 0.1*A`, a profit-taking price just before resistance. If the nearest eligible resistance gives `F >= 1.02*E` and `F < T0`, sell the entire position at `F`; otherwise retain `T0`. Do not skip a too-close zone to select a farther one. The 2% hurdle avoids changing this into an unplanned scalping strategy and must still pass a net-cost check.
- Resistance above the target does not postpone the target. A subsequent breakout after an early sale is intentionally missed. That opportunity cost is part of the test, not a reason to rewrite the historical exit.

Test default settings first, then front-running buffer 0.05/0.10/0.20 ATR and minimum early-profit threshold 1.5%/2%/3%, one parameter at a time. Also compare support-break-only and resistance-exit-only ablations to identify which component helps or hurts.

### B. Partial resistance profit with a conditional breakout runner

- Use A's loss exits and its eligible early-profit price `F`. With no eligible early resistance, behave exactly like the baseline on the profit side.
- At `F`, sell 50%; the remaining position still has a standing target at `T0`. From the next minute, raise its stop to at least a cost-adjusted break-even trigger, computed from actual fills and expected closing costs. This is an approximate protection level, not a guaranteed net-zero outcome.
- Cancel the remaining `T0` target only if an hourly close confirms a breakout above the assigned resistance **before the standing target fills**. Cancellation takes effect next minute. If price reaches `T0` first, exit the remainder there. Never use a later confirmation to undo that fill.
- After the partial sale, an hourly close below `resistance_lower - 0.1*A` exits the remainder next minute, including a failed breakout. If neither breakout nor rejection occurs within 120 trading minutes after the partial sale, exit the remainder; this confirmation window cannot run overnight.
- For a confirmed breakout, target the front edge of the next nearest strong resistance above the confirming close, using only zones available at that time. Skip already crossed zones; no further partials. If no higher zone exists, use the runner stop and time exit rather than inventing a projected resistance.
- Ratchet the runner stop to the maximum of its previous stop, cost-adjusted break-even, and `broken_resistance_lower - 0.1*A`. Subsequently use confirmed hourly swing lows with two bars on each side, minus `0.1*A`, only when they tighten the stop. Changes activate the following minute; if a newly computed stop is already above executable price, exit rather than assuming a fill at that stale price.

Test partial fraction 1/3 or 1/2, confirmation buffer 0.1 or 0.2 ATR, and confirmation window 60 or 120 trading minutes separately. Do not start with a Cartesian product of all options. This policy can increase costs and sell winners too early; it is not automatically superior to a full target exit.

### C. One bounded support-grace episode

This isolates the user's question about holding around a 6-7% loss. Keep the baseline 6% profit target, with no resistance runner or averaging down.

- Before entry, identify the nearest strong support to `S0`, with distance from `S0` to the zone at most `0.25*A`. Freeze it. If absent, there is no permission to extend the stop.
- The emergency trigger is `H = max(0.925*E, support_lower - 0.1*A)`. Extension is eligible only if `H < S0`. Thus the nominal maximum adverse price move is 7.5%, potentially less because of the structural boundary. Never reset the percentage anchor to a lower price.
- Size eligible positions at entry for the full 7.5% contingency plus costs, even though the ordinary stop remains 6%. Preserve the 0.5% NAV planned-risk budget and existing position/cash caps. At the current cost approximation, risk-only allocation falls from roughly 7.9% to 6.4% NAV; liquidity may reduce it further.
- While price is still above `S0`, a completed 15-minute candle must touch the support zone, close above its upper edge, and close above the preceding 15-minute high. That measurable rejection arms a single grace permission from the next minute for up to 60 trading minutes. It must already be armed before the first 6% stop crossing. No confirmation means the ordinary 6% exit; a bounce observed after stopping out cannot rescue that trade retrospectively.
- While armed, replace the ordinary trigger with `H`; the first crossing of `S0` starts a 120-trading-minute grace clock. Expiry without a crossing restores `S0` without granting a later re-arm. No grace permission survives the session close.
- During grace, exit immediately on `H`, or next minute after a confirmed support break. Exit at the deadline unless a completed 15-minute close has recovered above both `S0` and the zone upper edge. Upon that recovery, restore the original 6% stop from the next minute. Only one grace episode is allowed; the ten-session clock never resets. If the deadline is the session close, liquidate there rather than carrying unresolved grace overnight.

Test maximum trigger losses of 7% and 7.5%, and grace windows of 60 and 120 trading minutes, separately. Do not expand beyond 7.5% just because a still lower support appears. This variant may affect very few trades; an inconclusive result is acceptable.

**Important execution limitation:** a hard percentage is a trigger and planned risk bound, not a guaranteed realized maximum loss. An overnight gap, circuit restriction, thin book or order failure can produce a worse fill. NSE distinguishes stop activation from subsequent execution, and a limit order may remain unfilled. [NSE trading-system documentation](https://www.nseindia.com/static/products-services/equity-market-trading-system). No unhedged cash-equity stop can promise an absolute 7.5% loss ceiling.

## Averaging down: separate optional variant D

Do not combine this with C. The hypothesis is a staged entry after a confirmed recovery, not buying every decline. There is no evidence here that it produces loss-free exits.

- Allocate only two-thirds of the otherwise planned initial quantity. Reserve the rest; at most one addition, no larger than half the initial quantity, and never exceed the originally planned total quantity. Compare against an identically reduced-size no-add control as well as the full-size baseline.
- Keep the stop anchored at `0.94*E` using the original entry price. Support must lie above that trigger; no adding at or below the stop, after a support failure, or during a gap through it.
- Require a support touch, a completed 15-minute close above its upper boundary and prior candle high, and a subsequent higher 15-minute swing low confirmed by two following bars. Add at the next minute open only while price is above support and the stop but still below original entry. If it has already recovered above entry, do not chase an averaging-down signal.
- Recheck cash, entry participation and the 10% NAV position cap. At the add, require `sum(q_i * (entry_i - hard_stop)) + estimated total costs + gap reserve <= 0.005 * entry_NAV`. Test a reserve of 0.5% or 1% of total position notional; neither reserve is a guaranteed bound on gaps. Reduce the add or skip it if the budget fails.
- Retain the original target/time clock and A's support/resistance exits. No second addition, no stop widening, and no target chosen merely to reach average-cost break-even.

Successful reclaims might improve entry cost; failed ones increase shares exposed to the same adverse event. Test incremental net expectancy, worst losses and capital occupation, not the visual improvement in average price.

## Worked scenarios

Illustrations only, not observed trades. Assume `E=100`, `A=2`, baseline stop 94 and target 106; ignore costs in displayed prices. Strong support is 93.5-94.5; resistance is 104.5-105.5, so its front-running exit is 104.3. C's emergency trigger is `max(92.5, 93.3) = 93.3`. Every confirmation below is assumed to be available before the action it authorizes.

| Scenario | A: no extra downside | B: partial/runner | C: bounded grace |
| --- | --- | --- | --- |
| Support bounce: prior qualifying reclaim to 94.8, then 93.8, then 95.2 within the window | Exits at 94 despite the later bounce | Same hard-stop exit | If previously armed, holds above 93.3; restores 94 stop after confirmed recovery; still not yet a profitable trade |
| Failed support: price continues down through 93.3 | Already stopped at 94 | Already stopped at 94 | Exits at 93.3, or earlier on a qualifying close; does not migrate to another support |
| Resistance rejection: price reaches 104.3, trades into the zone, then an hourly close is 104.2 | Full profit exit at 104.3 | Half at 104.3; rejection exits remainder next minute | No resistance override; still pursues 106 subject to stop/time rules, so can give back this unrealized gain |
| Resistance breakout: half-sale price reached, hourly close 105.8 occurs before any 106 fill; next resistance is 109.5-110.5 | Sold at 104.3, missing extension | Cancels remainder's 106 target next minute; next target 109.3, with raised stop and unchanged time cap | Sells at 106; no runner |

If the next open gaps to 91, none of these stops guarantees a 94 or 93.3 fill. If a minute reaches 106 before the 105.8 hourly confirmation becomes available, B's remaining target fills and there is no runner.

For D, use a different support above the unchanged stop, for example 95-96. A confirmed reclaim and higher low may permit one add at 96.5. A later recovery can improve the combined result; failure still closes all shares at the original 94 trigger subject to execution. Resistance rejection and breakout follow A, not B. The reserved cash and reduced initial size can also reduce profits when price rises immediately without offering an add.

## How to compare fairly

**First separate the exit effect from portfolio capacity.** Reuse the same complete entry-signal stream, entry timestamps and entry fill model. A paired diagnostic can replay every identical entry under each exit policy, recording all counterfactual outcomes; it is not a tradable portfolio because opportunities can overlap. Then run the actual shared-cash portfolio with the unchanged ranking, risk budget and position limits. Different holding periods legitimately change later executable entries: report these differences rather than claiming identical executed trades.

Keep A and B's initial quantities matched to baseline for the diagnostic. Compare C both with the published baseline and a baseline using C's smaller initial sizing; otherwise reduced exposure could masquerade as superior exits. Similarly use a reserved-capital/no-add control for D. Do not retune entries, exclude losing stocks, or tune thresholds per stock during this phase.

**Execution and data requirements.** Retain the current 12 bps fees and 5 bps slippage per side as a reproducibility scenario, approximately 34 bps round trip before compounding. Also use actual applicable brokerage, exchange/statutory and delivery charges where available, charging each partial/add correctly. Stress slippage at 10 and 20 bps per side and fees above the baseline. These are sensitivity scenarios, not statements of current Indian tax rates.

Use next-minute fills for completed-bar decisions, adverse opening prices for gapped stops, tick-size-aware targets and explicit order precedence. Stops take precedence when minute OHLC cannot establish which barrier was hit first. For partial targets and stop ratchets, enumerate ambiguous same-minute paths or use the adverse feasible path; never use the minute high to install a higher stop and assume it was available before that minute's low. Model exit participation/partial fills and delayed liquidation rather than unlimited exit liquidity. Reconcile corporate actions, exchange sessions, missing bars and historical membership before interpreting results as deployable.

**Validation and search budget.** Pre-register A, B and C defaults, then a short list of one-factor sensitivities. Defer D and volume/weekly filters until the core study is understood. Log every tried configuration and rejected result. Our existing 2024-26 data is development/robustness data, not an untouched holdout. Use chronological walk-forward folds, fit any choices only inside each training fold, and purge training trades whose outcome windows overlap validation; apply a ten-session boundary buffer for this fixed holding horizon. Indicator warm-up from genuinely prior data is allowed. Confirm the final frozen choice on data not previously inspected for selection, ideally forward paper trading or a reserved new period. [Bailey et al., The Probability of Backtest Overfitting](https://www.davidhbailey.com/dhbpapers/backtest-prob.pdf).

Use paired confidence intervals with resampling blocks of dates so concurrent stocks and serially overlapping trades are not treated as independent. Report sensitivity to block length. There are only 120 baseline trades and fewer relevant support encounters, so tail and subgroup estimates will be noisy. A positive point estimate or a higher win rate is insufficient.

| Evaluation area | Required reporting |
| --- | --- |
| Profitability | Net portfolio return/CAGR; mean and median net trade P&L; expectancy in currency, percentage and initial-risk units; profit factor |
| Risk | Mark-to-market drawdown; worst trade and session; worst-5% mean loss with sample count; stop overshoot; correlated simultaneous losses |
| Time and capital | Mean/median/95th-percentile holding time; average/peak gross exposure; capital-days; cash utilization; rejected/missed entries; turnover |
| Stability | Results by chronological fold, market regime and stock; concentration in best stocks; sensitivity to nearby thresholds and execution costs |
| Mechanism | Support holds saved versus extra losses from failed holds; resistance profits protected versus breakout gains forfeited; partial/add fees; confirmation timeouts |

Record the point-in-time zone version, pivot confirmation dates, previous reactions, age, ATR, distance, break/arming timestamps, original and active stops, every order/fill, exit reason, realized costs, maximum favorable/adverse excursion and paired baseline outcome. For C, compare incremental P&L conditional on the stop encounter: the value of saved bounces must exceed extra failures, execution costs and capital tied up.

Prefer a simple policy showing positive incremental net expectancy across chronological folds, acceptable tail losses and drawdown, and reasonable capital usage under cost stress. If confidence intervals remain wide or an apparent improvement disappears under nearby parameters, retain the baseline and call the result inconclusive. Do not select solely by maximum historical return or win rate.

## Decision for discussion

My proposed first study is baseline versus A, A's two component ablations, and B. Include C only as an explicitly separate risk-normalized experiment; do not make it the default because support looks convincing on a chart. Defer averaging down.

The evidence justifies measuring reactions and breakout behavior. It does not justify assuming that delayed loss exits, more confirmation filters, or partial profits improve this strategy. The unanswered questions are whether our point-in-time levels add information after the existing entry filters, whether the benefit survives costs and exposure matching, and whether it persists on genuinely new data. Agree on the policy definitions and risk boundaries before implementation.
