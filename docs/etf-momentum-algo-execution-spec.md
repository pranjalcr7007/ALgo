# C54 ETF Momentum Rotation — Executable Algo Specification

Version: **C54-MONTHLY-NEXTSESSION-v1.0**. Written 3 October 2026. Venue: NSE cash-market ETFs. Intended broker adapter: FYERS. Mode at implementation: **paper trading** until this exact execution model is retested and the adapter passes reconciliation tests.

This is an implementation-ready candidate based on the original monthly strategy. It is not the exact same simulation that reported 28.94% CAGR. That simulation used the same close for signal and fill, assumed unlimited liquidity, charged no transaction costs and credited hypothetical cash interest. This version separates signal and execution, sizes to real buying power, handles fees and partial fills, and imposes explicit execution limits. Its performance has not been backtested. The execution limits below are design defaults, not optimized or validated thresholds.

No part of this document authorizes placing live orders. It specifies how an implementation should behave.

## 1. Strategy purpose and boundaries

Own up to six of the original C54 ETFs with the strongest weighted momentum. Rank on daily closes, enter only above a 200-observation moving average, retain existing quantities while ranks remain favorable, and exit on monthly stop or rotation conditions. Use long-only delivery holdings. No leverage, borrowing, short selling, derivatives, intraday product, averaging down, profit target, sector cap, volatility scaling, pyramiding or lower-rank substitution.

There are two separate systems:

- **Signal engine:** determines the monthly target list and required full exits from finalized daily data.
- **Execution engine:** attempts those decisions using real quotes, available funds and confirmed fills. It can leave cash or residual holdings when execution fails; it cannot pretend a requested order filled.

Monthly risk checks are intentionally retained. This is not a continuously protected portfolio. A 15% monthly stop condition is not a guarantee that losses stay below 15% between checks or during gaps. A daily-stop variant must have a separate version and backtest. The owner chose the daily check on 29 December 2026 after a backtest (`docs/current-strategy-2021-2026.md` in PR 1): paper trading applies both stops at every close, with a daily-observed peak. Where this document says monthly for stops or the peak, read daily.

## 2. Immutable economic parameters

| Parameter | Exact value |
| --- | --- |
| Maximum distinct ETF symbols | 6 |
| Target denominator | Always 6 |
| Momentum observations | 21, 63, 126, 252 |
| Momentum weights | 0.15, 0.40, 0.30, 0.15 |
| Entry DMA | Last 200 completed available Close observations, including signal-date Close |
| Minimum history | 262 valid completed daily observations through signal date |
| Hard stop | 15% below corporate-action-adjusted execution entry price |
| Trail stop | 20% below corporate-action-adjusted stored monthly-observed peak |
| Signal frequency | Once per calendar month |
| Signal date | First actual NSE cash trading session in that calendar month |
| Execution date | Next actual NSE cash trading session after signal date |
| Same-cycle stop re-entry | Allowed only after old position is fully sold, symbol remains target, and entry gate/execution checks pass |
| Position units | Whole units, respecting current exchange lot size |
| Rebalance existing retained positions | Never |
| Entry-gate comparison | Strict greater-than |
| Stop comparisons | Less-than-or-equal |
| Momentum positivity requirement | None |
| Cash-interest assumption in live accounting | None; credit actual income only |
| Benchmark | Nifty 500 index; comparison only |
| Performance risk-free convention | 6% annual for reporting; does not generate cash |

Initial portfolio capital is a user input, not a strategy signal. Use the actual approved and reconciled strategy allocation. ₹1,000,000 is the research example. Do not import unrelated account holdings or collateral into portfolio sizing.

## 3. Exact universe and mappings

Retain these labels for baseline compatibility. They do not constrain trading. Identity must also be verified against current exchange symbol and ISIN. Category labels require separate exposure review: MOM50 is described in the saved provider master as a Nifty 50 ETF and MONQ50 as a NASDAQ Q50 ETF, although both were labelled Factor in the prompt.

| NSE ticker | FYERS symbol | Category |
| --- | --- | --- |
| NIFTYBEES | NSE:NIFTYBEES-EQ | Broad_Equity |
| JUNIORBEES | NSE:JUNIORBEES-EQ | Broad_Equity |
| MID150BEES | NSE:MID150BEES-EQ | Broad_Equity |
| MIDSELIETF | NSE:MIDSELIETF-EQ | Broad_Equity |
| MONIFTY500 | NSE:MONIFTY500-EQ | Broad_Equity |
| HDFCSML250 | NSE:HDFCSML250-EQ | Broad_Equity |
| MOM100 | NSE:MOM100-EQ | Broad_Equity |
| BANKBEES | NSE:BANKBEES-EQ | Banking_Finance |
| PSUBNKBEES | NSE:PSUBNKBEES-EQ | Banking_Finance |
| PVTBANIETF | NSE:PVTBANIETF-EQ | Banking_Finance |
| FINIETF | NSE:FINIETF-EQ | Banking_Finance |
| ITBEES | NSE:ITBEES-EQ | Sector |
| PHARMABEES | NSE:PHARMABEES-EQ | Sector |
| AUTOBEES | NSE:AUTOBEES-EQ | Sector |
| CONSUMBEES | NSE:CONSUMBEES-EQ | Sector |
| CONSUMER | NSE:CONSUMER-EQ | Sector |
| FMCGIETF | NSE:FMCGIETF-EQ | Sector |
| CHEMICAL | NSE:CHEMICAL-EQ | Sector |
| METALIETF | NSE:METALIETF-EQ | Sector |
| OILIETF | NSE:OILIETF-EQ | Sector |
| COMMOIETF | NSE:COMMOIETF-EQ | Sector |
| INFRAIETF | NSE:INFRAIETF-EQ | Sector |
| CPSEETF | NSE:CPSEETF-EQ | Sector |
| ICICIB22 | NSE:ICICIB22-EQ | Sector |
| MOCAPITAL | NSE:MOCAPITAL-EQ | Sector |
| MODEFENCE | NSE:MODEFENCE-EQ | Sector |
| MOREALTY | NSE:MOREALTY-EQ | Sector |
| MOTOUR | NSE:MOTOUR-EQ | Sector |
| GROWWPOWER | NSE:GROWWPOWER-EQ | Sector |
| GROWWRAIL | NSE:GROWWRAIL-EQ | Sector |
| GROWWHOSPI | NSE:GROWWHOSPI-EQ | Sector |
| DIVOPPBEES | NSE:DIVOPPBEES-EQ | Thematic |
| EVINDIA | NSE:EVINDIA-EQ | Thematic |
| INTERNET | NSE:INTERNET-EQ | Thematic |
| MNC | NSE:MNC-EQ | Thematic |
| SELECTIPO | NSE:SELECTIPO-EQ | Thematic |
| TOP10ADD | NSE:TOP10ADD-EQ | Thematic |
| LOWVOLIETF | NSE:LOWVOLIETF-EQ | Factor |
| NV20IETF | NSE:NV20IETF-EQ | Factor |
| QUAL30IETF | NSE:QUAL30IETF-EQ | Factor |
| NIFTYQLITY | NSE:NIFTYQLITY-EQ | Factor |
| MONQ50 | NSE:MONQ50-EQ | Factor |
| HDFCGROWTH | NSE:HDFCGROWTH-EQ | Factor |
| MOM50 | NSE:MOM50-EQ | Factor |
| MOMENTUM50 | NSE:MOMENTUM50-EQ | Factor |
| MOVALUE | NSE:MOVALUE-EQ | Factor |
| MON100 | NSE:MON100-EQ | International |
| MAFANG | NSE:MAFANG-EQ | International |
| HNGSNGBEES | NSE:HNGSNGBEES-EQ | International |
| GOLDBEES | NSE:GOLDBEES-EQ | Gold_Silver |
| SILVERBEES | NSE:SILVERBEES-EQ | Gold_Silver |
| LTGILTBEES | NSE:LTGILTBEES-EQ | Bonds |
| EBBETF0430 | NSE:EBBETF0430-EQ | Bonds |
| GILT5YBEES | NSE:GILT5YBEES-EQ | Bonds |

Do not carry forward the research run's permanent exclusions as live exclusions. CHEMICAL and GROWWHOSPI may later reach sufficient history. Re-evaluate the 262-observation condition at each new signal date. A confirmed instrument suspension/delisting is a trading exception, not a license to substitute another ETF. A newly available ETF cannot be scored using future rows.

Maintain a reviewed identity table with current ticker, provider symbol, ISIN, exchange, lot size, tick size, first verified availability and effective dates of name changes. Older aliases may be stitched only after fund identity, adjustment basis, overlap and duplicates are reconciled. Do not assume first returned data equals inception.

## 4. Price data and corporate actions

### 4.1 Three distinct data meanings

1. **Signal Close:** verified provider-adjusted daily Close for return/DMA calculation. Preserve the exact adjustment policy, vendor and as-of snapshot in metadata. Use a consistent basis for all four lookbacks and DMA within one symbol. Fyers says its historical price and volume data are corporate-action adjusted; that statement does not independently certify the previously cached files or every action. Do not apply a second split adjustment blindly.
2. **Execution prices:** actual exchange/broker fill prices in current tradable units. Never use a back-adjusted historical Close as a fictitious order fill.
3. **Portfolio marks and stop references:** current-unit actual market prices and actual position cost references, adjusted for verified changes in units. Do not recompute entry price from a subsequently back-adjusted chart.

The signal-date latest Close must reconcile with that date's official/current-unit close. If vendor adjustment has changed that endpoint or its policy is uncertain, block the cycle until reconciled. EMA/volatility/total-return substitutions are not permitted.

Scoring retains the original positional-observation convention. Missing exchange dates are not silently manufactured as extra historical observations. They must be identified. An unexplained missing bar in any potentially eligible symbol or ambiguous action basis blocks the monthly plan, because quietly removing the symbol could change everyone else's ranks.

### 4.2 Mandatory validation before committing signals

- Use completed daily candles only; no forming candle.
- Sort local dates, reject duplicates, require finite positive OHLC, consistent high/low bounds and nonnegative volume.
- Confirm the signal date against an official exchange session calendar, including special/weekend sessions.
- Require an actual signal-date bar for every scored ETF and every held ETF. This execution version does not allow a stale price to justify a new monthly order.
- Validate earlier gaps, ticker aliases and adjustment lineage. A verified listing/coverage boundary is distinguished from an unexplained vendor omission.
- Require at least 262 valid observations through the signal date. Insufficient verified history is a normal ineligibility state, not a data failure.
- A held ETF with broken identity, missing current close or unexplained action has an exception status; do not assume it is automatically a rotational sell at a fabricated price.
- Store the complete data snapshot and content hashes before planning orders.

Known bad zero-volume histories from the audit cannot pass as verified execution liquidity. Unknown or untrusted volume blocks new entries for that symbol under the liquidity rule; it must not alter the score rank or trigger substitution.

### 4.3 Splits, bonuses and distributions

For a verified split/bonus with ratio `k = new_units / old_units`, transform strategy units and price references consistently:

- quantity becomes `old_quantity × k`, subject to confirmed broker credit and any fractional entitlement;
- stop-reference entry price becomes `old_entry_reference / k`;
- stored peak becomes `old_peak / k`;
- aggregate cost basis remains unchanged, except separately documented action entitlements/cash components.

Do not send sell orders for quantities not actually credited and sellable. Track fractional cash entitlement as a receivable until paid. The original execution VWAP and original quantity remain in the historical ledger; transformed current references are separate fields.

Cash distributions do not mechanically change strategy unit quantity. Record actual dividend/distribution receipts or verified receivables separately. Signal-adjusted history can incorporate them for ranking, but portfolio profit is calculated from raw/current-unit holdings plus actual cash/distributions, not by adding distributions again to a total-return-adjusted portfolio series. Do not lower the price-based hard-stop reference for a cash dividend unless a separately specified version requires it.

Mergers, demergers and unsupported fund actions halt automated action for the affected holding until the identity/cost/units are explicitly reconciled. No arbitrary proportional allocation is allowed.

## 5. Schedule and timing

Let `S` be the first actual NSE cash session of the calendar month. Let `E` be the next actual NSE cash session after S. Use the published exchange calendar and actual session times. NSE's normal equity session is 09:15–15:30 IST; special sessions must use their notified schedule, not a weekday-only test.

**Signal preparation:** after S is complete and its official daily bars are finalized. Set a local readiness check at S's notified close plus 30 minutes. If publication/reconciliation is incomplete then, wait and retry without sending orders. Commit the plan only when validated before E's execution window. Do not assume publication by a particular minute.

**Execution on E:**

- Readiness and account reconciliation: before the notified regular-session open.
- Exit window: session open +5 minutes through open +20 minutes.
- Entry window: begins only after all planned exits have reached final broker states and all required exit quantities are fully sold; it ends at the market close (changed by the owner on 29 December 2026; it was open +45 minutes). Entries may start before +20 if exits are already reconciled.
- Do not submit orders at or beyond the applicable window cutoff.
- At cutoffs, request cancellation of remaining working children and continue reconciliation until each is terminal. A cancellation request is not proof of cancellation.

For a normal session these are sell attempts from 09:20 to 09:35 and an entry deadline of 15:30 IST. If a special session is too short to accommodate these windows, mark the cycle `UNEXECUTABLE_SESSION`, do not improvise a different schedule, and require a separately recorded operational decision. No automatic postponement to a different session.

If the process misses E, mark the cycle missed. Do not execute a stale plan several sessions later automatically. Existing exposure remains and is reported. The following month's normally scheduled plan is independent; an authorized manual recovery must be explicitly logged.

The target list and signal gates are frozen from S. Quote changes on E affect execution/sizing but do not re-rank ETFs or add an intraday DMA gate. Stops are not reevaluated during E. A price falling through a stop on another day has no strategy trade effect under this monthly version.

## 6. Momentum and ranking

For each eligible ETF, create `history = Close observations dated <= S`. Require `len(history) >= 262`. If today's available Close is the last observation, calculate:

`ret_k_pct = (history[-1] / history[-1-k] - 1) × 100`.

`Score = 0.15×ret_21 + 0.40×ret_63 + 0.30×ret_126 + 0.15×ret_252`.

Use at least double precision for signal statistics. Do not round before ranking. Use the full-precision score. Equal scores break by the exact original universe insertion order shown above. Keep this order in a versioned registry. Near-equal values are not ties unless they are numerically equal in the deterministic calculation.

Take the first six eligible ranks. If fewer than six ETFs have verified sufficient history, target only those available ranks; keep denominator six for sizing. There is no score-above-zero filter. Neither Nifty 500 momentum nor its DMA is a trading filter.

Calculate `DMA200 = arithmetic mean of the last 200 signal Close observations, including S`. For a not-held target, `Close[S] > DMA200` is required. Equality fails. Gate failure leaves the slot empty. The seventh-ranked ETF may not enter in its place.

Save all eligible scores and all four return components, not just the winners. Save ineligible symbols with explicit reasons rather than assigning zero scores.

## 7. Monthly exit decision

For each currently held strategy episode, after corporate-action reconciliation, obtain its current-unit signal-date closing price `P_S`.

Update the monthly-observed peak first:

`peak_ref = max(existing_peak_ref, P_S)`.

Then test in this exact priority:

1. If `P_S <= entry_stop_ref × 0.85`, plan to sell all strategy-held units, reason `SL`.
2. Else if `P_S <= peak_ref × 0.80`, plan to sell all strategy-held units, reason `Trail`.
3. Else if ticker is absent from target top six, plan to sell all strategy-held units, reason `Rotation`.
4. Otherwise retain the episode unchanged.

The peak is sampled monthly, not updated using daily or intraday highs. A retained position below its DMA stays held if none of these exits fires. No take-profit exit or maximum holding period exists.

If multiple conditions are true, record all boolean conditions for QA but only the first reason as the strategy exit reason. Freeze the reason and full quantity in the plan. Execution on E uses actual tradable quotes; a rebound on E does not cancel an S-generated exit. Failed sells are not marked closed.

## 8. Portfolio valuation, cash and sizing

Use a dedicated strategy ledger. Unrelated holdings and margin collateral are excluded. No deposits/withdrawals are allowed between plan commitment and cycle completion; unexpected flows suspend new entries and require reconciliation.

`LedgerCash` is trade-date strategy cash after confirmed fills and booked/estimated charges, including separately identified unsettled cash/receivables where applicable. `BrokerCashBuyingPower` is the broker-confirmed cash capacity valid for CNC ETF purchases; it is not arbitrary derivative margin, pledged collateral or an assumed credit from an unfilled sell.

After all required sells are fully confirmed, take one synchronized quote/funds snapshot for the remaining holdings. Mark remaining units at the contemporaneous midquote for sizing. Require valid quotes under the execution freshness rule. Calculate once:

`V_size = remaining_position_midquote_value + LedgerCash`.

Exclude separate unpaid corporate-action receivables/distributions held outside trading cash from deployable sizing until they are credited to the strategy cash ledger. Report them separately in total economic wealth.

`target_allocation = V_size / 6`.

Freeze V_size and target allocation for this entry batch. Do not recalculate a decreasing one-sixth allocation after every purchase. Existing retained positions are not resized.

**Funding/fee reserve design default:** keep at least `max(₹500, 0.001 × V_size)` free in the strategy cash ledger during entry allocation. Additionally reserve conservative charges for each proposed child order using the current broker/exchange fee schedule. This reserve is not a trading fee or promised loss; unused funds stay cash. The estimated charge must never be silently assumed to be zero when it is unknown.

At each target entry, define:

`spendable = max(0, min(LedgerCash - already_reserved_cash - fixed_reserve, BrokerCashBuyingPower - this_algo_outstanding_order_reserves))`.

Avoid double subtraction: the adapter must document whether reported broker funds already reflect outstanding broker orders. Its normalized cash-capacity output is net of those orders exactly once. If the cash-capacity mapping is not verified, no live purchase is permitted.

For a proposed buy limit `L`, lot size `u` and a conservative charge function `estimated_charges(q,L)`, desired quantity is the largest whole multiple of u satisfying:

- `q × L + estimated_charges(q,L) <= target_allocation`;
- `q × L + estimated_charges(q,L) <= spendable`.

Apply liquidity limits below as additional caps. Compute with integer paise/Decimal arithmetic for monetary commitments and an exact lot/tick representation. Signal statistics remain floating-point. Final affordability must be rechecked at submission, not only at plan creation.

The resulting quantity can be below target, or zero. There is no borrowing, forced sale of a retained winner, or substitute ETF. A partially filled entry is one episode with actual filled quantity and actual weighted-average fill price. Do not top it up on future days or future months merely because it remains held.

The 5% liquid-interest proxy is removed from live cash accounting. Idle broker cash is not credited with imaginary interest. Buying a liquid ETF or liquid fund would add a separate cash-management strategy, orders, redemption timings and settlement rules; it is not silently included here.

## 9. Exact execution defaults — additions requiring a new backtest

These defaults make the execution behavior deterministic. They are conservative design choices, not proven best values:

| Execution parameter | Value |
| --- | --- |
| Order product | CNC/delivery |
| Order type | Limit |
| Order validity | DAY |
| Latest quote age | <=2 seconds measured from exchange/feed timestamp |
| Maximum entry spread | 25 basis points of midquote |
| Maximum entry ask gap above S close | 2% |
| Entry price collar | S close plus 2% (the extra cap of 0.50% above the initial midquote ended with the all-day window) |
| Exit price collar | Initial valid execution midquote minus 1% |
| New-entry total liquidity cap | 1% of median daily unit volume over last 20 completed verified sessions |
| Every child liquidity cap | 5% of verified cumulative traded units so far on E minus this algo's already filled units in that symbol/side that day |
| Child depth cap | 10% of displayed quantity at the executable best opposite quote |
| Maximum live child age | 30 seconds before cancellation request |
| Minimum interval between submitting successive children | 10 seconds per symbol |
| Concurrent outstanding children | At most one per symbol and one submission/reconciliation worker per account |
| Broker order-operation limiter | At most one place/modify/cancel operation per second across this algo; honor stricter broker rejection/backoff instructions |
| Buy failure after window | Keep actual partial quantity; skip remainder until next independent monthly plan |
| Incomplete planned exit | Freeze all new buys for this cycle; retain residual quantity and raise an execution exception |
| Unacknowledged/unknown order | Reconcile; never blindly retry placement |

A chosen limit does not guarantee execution. A sell price collar may leave a stop exit unfilled after a gap. Do not advertise it as guaranteed protection. The deterministic response is an explicit unresolved exit, suspended new buys and operator notification, not a fictitious sale or automatic unbounded market order.

### 9.1 Quote validity

Require current best bid and ask, both positive, bid <= ask, and current exchange timestamps. Midquote `M=(bid+ask)/2`. Reject crossed/absent/stale books. If no opposite-side quote exists, do not submit a child. An invalid quote does not count as traded volume. No LTP-only fallback may imply liquidity.

Entry spread is `10000 × (ask-bid)/M`; require <=25. Entry gap is `ask / signal_close - 1`; require <=0.02. Downward gaps have no additional symmetric gap exclusion, but all other gates, freshness, spread and liquidity checks still apply. The DMA gate remains the S-derived gate.

Capture the initial valid execution M separately for each intended exit when first evaluated inside its execution window. Freeze that reference for the cycle; repeated retries may not reset the collar and gradually chase the market without bounds.

### 9.2 Buy limit and tick rounding

Define `buy_ceiling = signal_close×1.02`. Convert the ceiling down to the nearest valid tick. A buy child is eligible only if best ask <= that rounded ceiling. Choose its limit as the smallest valid tick >= current ask, provided it does not exceed the ceiling or current exchange price band. Never round a limit past the ceiling. Respect current exchange lot size.

The total entry episode's committed unit count cannot exceed its desired affordable quantity or its fixed 1%-of-20-session-median-volume cap. The per-child dynamic cumulative-volume and best-ask-depth caps also apply. Fees and pending reservations count before the next child is submitted. Rank order is fixed; a later target is processed only when the earlier target's entry attempt has reached its final batch state or window deadline.

### 9.3 Sell limit and tick rounding

Define `sell_floor = initial_M×0.99`. Round the floor up to the nearest tick. A sell child is eligible only if the best bid is >= this floor and valid within exchange bands. Choose the largest valid tick <= current bid while remaining >= floor. That makes it marketable at the current best bid without permitting a price below the floor. Do not apply the entry spread gate to an exit; wide-spread exits still require a valid book and the floor/depth/volume limits.

Sell children must not exceed confirmed sellable strategy units minus outstanding sell reservations. Child caps based on verified cumulative volume and displayed best-bid depth apply. The 20-session 1% cap applies to buying, not to the total required liquidation of an existing position. If volume/depth is untrusted or absent, automatic exits remain unresolved rather than fabricated; escalation is required.

### 9.4 Partial fills and cancellation races

After submission, record broker order ID and status. Acknowledged means accepted, not filled. Update positions/cash only from unique confirmed trade fills. Deduplicate by broker/exchange trade ID. Poll/reconcile with the order book and trade book even when using WebSocket updates.

After 30 seconds or window cutoff, request cancellation of the unfilled remainder. Keep its reserve until terminal status or unambiguous final order/trade reconciliation. Late fills while canceling are booked exactly once. Submit a new child only when no previous child for that symbol is unresolved. Remaining quantity is recomputed from cumulative fills, not the original request.

Order rejection for bad instrument/lot/tick/product/auth/funds is not retried by identical blind placement. Correctable technical failures require refreshed validation; unknown submission outcomes require order-book reconciliation. If terminal state cannot be determined, freeze the account worker's new orders until resolved.

## 10. Sell-first and re-entry workflow

Order exits in ascending original episode ID. Sell the entire planned quantity via children within the exit window. No new entries begin until every planned exit is fully sold and all order states are reconciled. Partial liquidation leaves the same episode open with reduced quantity and realized partial proceeds. Its original entry/stop reference and monthly peak remain for remaining units.

If any required exit is incomplete at the exit-window cutoff, cancel outstanding children, reconcile final fills, mark the cycle `EXIT_EXCEPTION`, and skip every new entry in that cycle. This strict rule avoids accidental seventh holdings and funding assumptions. It differs from the idealized simultaneous successful sells in the backtest.

After successful exits, evaluate target list in descending frozen score rank. Already-held symbols are retained with no new order. DMA-failed targets stay cash. Eligible new targets receive cash/fee/liquidity-limited attempts.

For a stopped symbol still in the targets: first fully close the old episode. Only then create a fresh entry episode if the S-derived gate and E execution limits pass. The new entry reference and initial peak are the actual new entry VWAP, not the old entry, old peak, or S's close. Multiple child fills of the same new episode update VWAP while the entry batch is active. At batch completion set the initial peak/reference to final entry VWAP. Future rebalances ratchet from that point using monthly closes.

Once an episode has been finalized, no additional units are added in later sessions/months while it remains held. A same-cycle fully unfilled attempt creates an attempted-entry record, not a fake open episode.

## 11. Persistent state, recovery and account isolation

Store these durable records transactionally:

- Strategy ID/version, approved capital allocation, universe/identity/calendar versions.
- Cycle ID: strategy ID + YYYY-MM of S + signal snapshot hash; S/E timestamps and status.
- Frozen signal components, DMA, ranks, gate decisions and exit reason flags.
- Episode ID, identity, corporate-action history, actual quantity, entry fills/VWAP, stop-reference price, monthly peak and current reservations.
- Each order intent, request ID, child number, broker ID, symbol/side/lot/limit, intended quantity, timestamps and all status changes.
- Each unique fill, charges, net cash movement, cost basis and realized profit.
- Funding snapshot, strategy cash, settlement receivables, broker CNC buying power and reserved cash.
- Exceptions, manual actions, cancellations, deposits/withdrawals and reconciliations.

Single-account execution requires a durable process lock. Cycle planning and order intent creation must be idempotent. An order tag is a correlation aid, not assumed broker-enforced idempotency. Before submitting an intent, durably save it; after a crash, resolve whether it already reached the broker before any resend. Never duplicate a submitted intent simply because a local response timed out.

On restart: acquire lock; read local durable state; fetch broker holdings, day positions, all relevant orders and trade fills; deduplicate fills; reconcile units, reservations and cash; apply actions already credited; then resume only a valid current execution window. If the window passed, perform reconciliation/cancellation only, not new entries from the old plan.

Any manual trade or transfer in a strategy-held symbol must be recorded and reconciled. If unrelated account holdings share the same symbol and cannot be segregated reliably, automated sells must be disabled until a verified allocation ledger is established. Do not sell all account holdings when the strategy owns only part.

## 12. Broker integration requirements as of 3 October 2026

The existing Fyers history login is not proof of trading authorization. Fyers documents that old API apps become data-only and the trading app requires activation, permissions and a whitelisted static IP. Its retail-algo notice also describes daily 2FA, an order-operation limit and market-order restrictions. This design therefore uses explicit limit orders and a low operation rate, with deployment authorization checked separately from data access.

Fyers regular-order semantics for this implementation are: symbol from reviewed registry; positive qty; type Limit; side buy/sell; product CNC; validity DAY; current tick-correct limit; no offline order; no bracket/cover/embedded stop/target. Broker adapter values must be verified against current documentation before deployment; do not reuse an intraday sample unchanged.

The adapter must normalize and test:

- Order placement acknowledgement versus confirmed fills.
- Broker statuses including pending/partial/cancelled/rejected/filled and unknown outcomes.
- Trade-book unique-fill identity and charge attribution.
- Available sellable CNC holdings versus pending/pledged/uncredited units.
- Cash buying power for delivery orders, existing reservations and settlement-credit treatment.
- Valid tick/lot/price bands and active instrument identity.
- Quote timestamps, unit-volume semantics, current book depth and feed disconnects.
- Authentication renewal and broker rate-limit backoff.

The specification does not guess unverified field names or assume that a numerical funds response is cash usable for ETF purchases. Mapping is a broker-adapter acceptance test, not an economic rule that can be omitted.

## 13. Accounting and performance records

Gross entry VWAP is `sum(fill_qty×fill_price)/sum(fill_qty)`. Net cost adds confirmed buy charges. A partial sale realizes proceeds minus allocated remaining cost and sell charges. Use a consistent average-cost allocation per episode. Keep gross price return separate from net INR profit. Taxes on investment profits are not deducted inside NAV unless an explicitly separate after-tax report is requested; transaction-level statutory/broker charges are included when applicable.

Daily portfolio NAV for risk uses actual marked units plus strategy cash and separately disclosed verified receivables. Daily closing marks are current-unit closes; no fictional intraday execution. Include all exchange valuation dates, including verified special sessions. Cash/distribution movements are credited when real and reconciled.

Record daily peak-to-trough drawdown prominently. Monthly stop sampling remains monthly even though risk measurement is daily. Calendar-month/year returns use complete matching NAV endpoints; include initial/final partial periods with labels. Report actual gross/net returns, fees, slippage versus benchmark quote, liquidity skips, residual exits, held counts, exposure weights, concentration and benchmark comparison.

Do not reuse the research run's monthly MaxDD, Sharpe or CAGR as live-performance claims. The live candidate uses different execution and cash rules. Deposits/withdrawals need external-flow-adjusted returns; they are not profit. An unpaid distribution outside broker cash is not cash available for orders.

## 14. Full deterministic cycle pseudocode

1. Resolve S and E from reviewed exchange calendar; obtain exclusive strategy/account lock.
2. Finalize S bars; reconcile actions, identities, data gaps, account quantities and stale/unresolved orders.
3. If data is invalid: commit `DATA_EXCEPTION`; do not construct a partial ranking or submit strategy orders.
4. Build every eligible history through S; compute four returns, weighted score and DMA; sort stably; freeze six targets.
5. Ratchet each existing episode's peak with current-unit S close; determine full exit quantities/reasons in priority SL, Trail, Rotation.
6. Save immutable plan/snapshot hashes, including no-action plan. Repeated scheduler triggers return the same committed plan.
7. On E, validate trading app/session/account and wait for execution start.
8. Process exit episodes in ID order with valid quote, frozen price floor, verified volume/depth and confirmed sellable quantity.
9. Record every acknowledged order and unique fill; cancel stale/cutoff children; reconcile terminal states.
10. If any planned exit remains unsold: commit `EXIT_EXCEPTION`, skip new buys, report residual risk.
11. Otherwise freeze post-exit sizing NAV and target NAV/6; validate cash capacity, fee schedule and reserves.
12. For each frozen target in rank order: retain existing position; otherwise require S DMA gate, verified liquidity, fresh quotes, spread/gap/price collar and available distinct-symbol capacity.
13. Determine affordable whole-lot quantity with charges/reserves and liquidity caps; execute children sequentially and book actual fills only.
14. At entry deadline cancel working remainders, reconcile all terminal orders, finalize actual episodes/VWAP, and release unused reserves only after reconciliation.
15. Reconcile local units/cash with broker, save actual post-cycle state and every reason for divergence from intended plan.
16. Mark cycle completed, partial-entry completed, or exception. Do not retry the whole cycle on another scheduler event.
17. Between cycles maintain data, accounting, corporate-action and broker-state reconciliation and daily marks. Do not perform unrequested daily stop trades.

## 15. Required acceptance scenarios

The implementation is not accepted merely because it can send an order. Test all of these with simulated broker responses before activation:

- Exact 21/63/126/252 offset arithmetic; no future data; 261 versus 262 observations.
- Exact score ties and deterministic universe order.
- Price equal to DMA fails entry; existing below-DMA holding remains if no exit.
- SL/trail equality triggers; simultaneous SL+Trail records SL; rotation only after stops fail.
- Daily intramonth crash changes NAV but causes no trade under this monthly version.
- Monthly signal close and next-session execution quote/fill are different; no lookahead fill.
- Fixed denominator six; rank-seven never substituted; fewer eligible ranks stay partly cash.
- Multiple entries with insufficient cash and costs; no negative cash or derivative-margin use.
- Desired qty below one lot; lot/tick/collar rounding cannot cross limits.
- Zero/untrusted volume, no depth, spread >25bp, stale >2s, upward ask gap >2% and exchange bands.
- Per-day cumulative-volume cap subtracts actual algo fills exactly once; child-depth caps and total-entry-volume caps cannot be exceeded by retries.
- Submitted versus filled; partial fill; order rejected; response lost; late fill after cancel request; repeated fill event; unknown status.
- Partial failed sell freezes all buys; no seventh symbol; residual cost basis and peak persist.
- Same-cycle stop re-entry only after full old closure; new VWAP/peak reset; failed fresh entry leaves cash.
- Crash before submit, after submit before acknowledgement and after fill before local commit; no duplicate order/fill/cash record.
- Missed execution day, changed holidays, special short sessions and authentication failure.
- Split/bonus, uncredited units, fractional entitlements, distribution paid outside broker balance, ambiguous fund identity and merged holdings.
- Manual trades/deposits/withdrawals and unrelated holdings cannot be silently absorbed into strategy NAV or sell quantities.
- Fees/settlement reservations and broker cash power mapping match real adapter behavior.
- Daily drawdown uses daily NAV; monthly stop samples do not masquerade as continuous protection.

The new backtest must model the above timing and changed conditions. Daily OHLCV alone cannot prove exact intraday quote-depth/spread/cumulative-volume fills. Use suitable timestamped quote/trade data for execution validation; where unavailable, state a conservative proxy explicitly and do not claim full fill fidelity.

## 16. Differences from the completed research backtest

| Topic | Completed backtest | This candidate |
| --- | --- | --- |
| Signals | First monthly session Close | Same monthly signal session, finalized after session |
| Fills | Assumed at that same Close | Next session, bounded limit orders and confirmed fills |
| Peak/stops | Monthly sampling | Monthly sampling retained |
| Sizing | Snapshot NAV/6; integer cash cap | Confirmed post-exit marked NAV/6 with real cash/fees/reserve and execution limits |
| Data fallback | Stale available Close permitted | Current signal bars required; unexplained gaps suspend plan |
| Liquidity | Ignored | Volume, spread, depth, freshness and collar checks |
| Failed orders | Not modeled | Partial, rejected, unknown and cancelled states reconciled |
| Settlement | Immediate proceeds usable | Broker-confirmed CNC capacity only |
| Cash yield | Hypothetical 5% | Actual income only |
| Fees | None | Estimated reserve then actual reconciled charges |
| Identity/actions | Source prices, no independent reconciliation | Identity/action validation and current-unit state transformation |
| Score/category/universe | Original C54 | Original C54 and labels retained, with verified tradable identity |
| Existing weighting | Drift | Drift retained |
| No substitution | Yes | Yes |
| Performance | 28.94% research CAGR | Unknown until this version is independently tested |

## 17. Primary references checked for implementation context

These references support current broker/exchange facts, not the strategy's profitability or the chosen execution parameters:

- [NSE market timings and holidays](https://www.nseindia.com/resources/exchange-communication-holidays): normal equity session and exchange-notified schedules.
- [FYERS trading-app activation](https://support.fyers.in/portal/en/kb/articles/how-do-i-activate-the-new-app-for-api-trading-after-april-1-2026): data-only legacy apps versus activated order-enabled app, static IP and permissions.
- [FYERS retail-algo changes](https://fyers.in/community/t/sebis-new-algo-trading-rules-kick-in-on-april-1-here-is-what-changes-for-you/12267): daily authentication, order-rate and market-order constraints. Confirm any later broker changes at deployment.
- [FYERS official order reference](https://github.com/FyersDev/fyers-skills/blob/master/skills/fyers-trading/references/orders.md): order semantics, CNC, limit orders, acknowledgement/reconciliation and funds/margin checks.
- [FYERS matching/partial fills](https://support.fyers.in/portal/en/kb/articles/what-happens-if-there-are-no-buyers-or-sellers): counterparties, partial fills and order validity.
- [FYERS price/volume adjustment explanation](https://fyers.in/community/t/are-stocks-price-and-volume-adjusted-for-corp-actions-like-splits-bonuses-dividends-etc-in-daily-and-1-min-timeframe-sourced-via-historical-api/22387): provider-adjusted data; validate cache lineage rather than double-adjusting blindly.
- [FYERS corporate-action holdings guidance](https://support.fyers.in/portal/en/kb/articles/how-are-bonus-shares-adjusted-in-my-fyers-holdings): quantity/average changes and demat credit timing.

The execution parameters in section 9 are authored choices for this candidate and do not come from these references. They must be frozen under this version and evaluated rather than treated as broker-recommended thresholds or evidence of profitability.

## 18. Cached market data available in this workspace

Inventory checked 3 October 2026. Availability means files exist and their recorded endpoints were inspected. It does not certify complete sessions, adjustment correctness or executable prices. The inventories exclude authentication files.

### 18.1 Cache roles and permissible use

| Cache | Contents currently present | Observed coverage | Use in this ETF algo |
| --- | --- | --- | --- |
| `data/fyers/etf_momentum_daily/SYMBOL/daily.csv` | All 54 C54 ETFs plus NIFTY500; 55 OHLCV files | Instrument-specific starts; every file ends 2026-08-31 | Primary existing input for research signals, Close/DMA/momentum, daily historical marks, and volume diagnostics after validation |
| `data/fyers/etf_momentum_daily/SYMBOL/requests.json` | Successful requested date windows and row counts | Warmup/run download windows | Download-resumption/provenance evidence; not proof of complete history |
| `data/fyers/etf_momentum_daily/NSE_CM.csv` | Saved exchange/provider instrument descriptions and symbols | Snapshot obtained during the earlier run | Starting identity/tick/lot mapping reference; refresh and verify before current trading |
| `data/fyers/candles/SYMBOL/YYYY-MM.parquet` | 500 constituent-stock symbol folders, minute OHLCV | Earliest overall 2023-05-02; latest overall 2026-09-25; each stock varies | Available for separate stock research or diagnostics. None of the 54 C54 ETF folders is present; cannot supply ETF fills or momentum prices |
| `data/fyers/ema5-indices/SYMBOL/YYYY-MM.parquet` | NIFTY50 and BANKNIFTY, minute OHLCV | 2026-03-02 to 2026-06-30 | Optional independent index diagnostics. Neither is the Nifty 500 benchmark; neither is a strategy trade/filter |
| `data/indianmarkets/candles/SYMBOL/YYYY-MM.parquet` | 424 constituent-stock symbol folders, minute OHLCV | Earliest overall 2023-11-01; latest overall 2024-11-29; each varies | Potential alternate-provider stock cross-checks after quality/source review. No C54 ETF folder matches |
| `data/indianmarkets/sample-candles/SYMBOL/YYYY-MM.parquet` | RELIANCE and TCS samples, minute OHLCV | 2023-11-01 to 2024-11-29 overall | Workflow/sample testing; not ETF universe data |
| `data/fyers/ema5-expired-futures` | Six April/May/June 2026 Nifty/BankNifty futures Parquet files plus separate invalid-bar files/audit | Contract-specific, not audited for this strategy | Futures research only. Futures prices, expiry/rolls and contract volumes cannot substitute for ETF cash prices |
| `data/fundamentals/corporate_actions.csv` | 1,543 rows with symbol/ISIN/type/ex-date/details/source | Stock action ledger; no C54 ticker match | Useful stock-reference infrastructure, not complete ETF action validation. It also contains non-price-changing OTHER events |
| `data/fundamentals/index_membership.csv` | 528 membership/reference rows | Mixed confidence/effective-date records | Separate stock-universe research; not verified historical C54 membership or a replacement for the hardcoded ETF registry |
| `data/fundamentals/quarterly_filings.csv` | 38,385 filing/reference rows, some financial values absent | Stock filing dataset | Not required by this momentum strategy. No fundamental score or growth filter may be silently added |
| `ETF_Momentum_Output/QA` | Reconstructed historical ledgers, daily equity/holdings, score components, gaps, liquidity checks, manifests and frozen evidence bundle | Original research period ending 2026-08-31 | QA/reproduction reference. These outputs are derived data, not a substitute for current prices or broker state |

For minute-cache endpoints, metadata timestamps were UTC; they correspond to approximately 09:15 through 15:29 IST on normal session dates. The stated first/last dates do not prove every intervening minute/session exists.

The stock cache represents 500 constituent stock symbols. It does **not** represent an executable Nifty 500 index portfolio or the Nifty 500 index candle series. The existing actual index candle series for this strategy is `data/fyers/etf_momentum_daily/NIFTY500/daily.csv`.

### 18.2 Exact cached daily ETF/index coverage

The following table is generated directly from current CSVs. The “262 rows by cache end” flag is full-file sufficiency through 31 August 2026, not permission to trade before a point-in-time history gate passes. GROWWPOWER reached sufficient full-file history after the original run's final rebalance, so it was loaded but never scored at a rebalance in that run.

| Instrument | Daily rows | First cached date | Last cached date | 262 rows by cache end |
| --- | ---: | --- | --- | --- |
| AUTOBEES | 1,140 | 2022-01-25 | 2026-08-31 | Yes |
| BANKBEES | 1,679 | 2019-11-28 | 2026-08-31 | Yes |
| CHEMICAL | 194 | 2025-11-19 | 2026-08-31 | No |
| COMMOIETF | 669 | 2023-12-20 | 2026-08-31 | Yes |
| CONSUMBEES | 1,679 | 2019-11-28 | 2026-08-31 | Yes |
| CONSUMER | 413 | 2025-01-01 | 2026-08-31 | Yes |
| CPSEETF | 1,679 | 2019-11-28 | 2026-08-31 | Yes |
| DIVOPPBEES | 1,679 | 2019-11-28 | 2026-08-31 | Yes |
| EBBETF0430 | 1,655 | 2020-01-02 | 2026-08-31 | Yes |
| EVINDIA | 528 | 2024-07-16 | 2026-08-31 | Yes |
| FINIETF | 669 | 2023-12-20 | 2026-08-31 | Yes |
| FMCGIETF | 1,255 | 2021-08-10 | 2026-08-31 | Yes |
| GILT5YBEES | 1,335 | 2021-04-08 | 2026-08-31 | Yes |
| GOLDBEES | 1,679 | 2019-11-28 | 2026-08-31 | Yes |
| GROWWHOSPI | 121 | 2026-03-05 | 2026-08-31 | No |
| GROWWPOWER | 263 | 2025-08-07 | 2026-08-31 | Yes |
| GROWWRAIL | 385 | 2025-02-07 | 2026-08-31 | Yes |
| HDFCGROWTH | 972 | 2022-09-29 | 2026-08-31 | Yes |
| HDFCSML250 | 873 | 2023-02-21 | 2026-08-31 | Yes |
| HNGSNGBEES | 1,678 | 2019-11-28 | 2026-08-31 | Yes |
| ICICIB22 | 1,679 | 2019-11-28 | 2026-08-31 | Yes |
| INFRAIETF | 669 | 2023-12-20 | 2026-08-31 | Yes |
| INTERNET | 285 | 2025-07-08 | 2026-08-31 | Yes |
| ITBEES | 1,533 | 2020-07-01 | 2026-08-31 | Yes |
| JUNIORBEES | 1,679 | 2019-11-28 | 2026-08-31 | Yes |
| LOWVOLIETF | 669 | 2023-12-20 | 2026-08-31 | Yes |
| LTGILTBEES | 1,071 | 2022-05-10 | 2026-08-31 | Yes |
| MAFANG | 1,316 | 2021-05-14 | 2026-08-31 | Yes |
| METALIETF | 505 | 2024-08-20 | 2026-08-31 | Yes |
| MID150BEES | 1,679 | 2019-11-28 | 2026-08-31 | Yes |
| MIDSELIETF | 669 | 2023-12-20 | 2026-08-31 | Yes |
| MNC | 606 | 2024-03-20 | 2026-08-31 | Yes |
| MOCAPITAL | 362 | 2025-03-13 | 2026-08-31 | Yes |
| MODEFENCE | 500 | 2024-08-27 | 2026-08-31 | Yes |
| MOM100 | 1,679 | 2019-11-28 | 2026-08-31 | Yes |
| MOM50 | 1,679 | 2019-11-28 | 2026-08-31 | Yes |
| MOMENTUM50 | 476 | 2024-09-30 | 2026-08-31 | Yes |
| MON100 | 1,679 | 2019-11-28 | 2026-08-31 | Yes |
| MONIFTY500 | 720 | 2023-10-06 | 2026-08-31 | Yes |
| MONQ50 | 1,159 | 2021-12-29 | 2026-08-31 | Yes |
| MOREALTY | 605 | 2024-03-21 | 2026-08-31 | Yes |
| MOTOUR | 303 | 2025-06-12 | 2026-08-31 | Yes |
| MOVALUE | 991 | 2022-08-26 | 2026-08-31 | Yes |
| NIFTY500 | 1,678 | 2019-11-28 | 2026-08-31 | Yes |
| NIFTYBEES | 1,679 | 2019-11-28 | 2026-08-31 | Yes |
| NIFTYQLITY | 1,000 | 2022-08-19 | 2026-08-31 | Yes |
| NV20IETF | 669 | 2023-12-20 | 2026-08-31 | Yes |
| OILIETF | 523 | 2024-07-24 | 2026-08-31 | Yes |
| PHARMABEES | 1,278 | 2021-07-07 | 2026-08-31 | Yes |
| PSUBNKBEES | 1,679 | 2019-11-28 | 2026-08-31 | Yes |
| PVTBANIETF | 669 | 2023-12-20 | 2026-08-31 | Yes |
| QUAL30IETF | 669 | 2023-12-20 | 2026-08-31 | Yes |
| SELECTIPO | 1,679 | 2019-11-28 | 2026-08-31 | Yes |
| SILVERBEES | 1,132 | 2022-02-07 | 2026-08-31 | Yes |
| TOP10ADD | 489 | 2024-09-11 | 2026-08-31 | Yes |

### 18.3 Which cached columns do what

Daily CSV columns are `date, open, high, low, close, volume`. Use `close` for the signal engine; open/high/low for quality/gap/path diagnostics; volume for verified historical unit-volume diagnostics and the 20-session median cap. The cache does not contain bid, ask, spread, book depth, exchange trade IDs or broker fills. Its daily volume cannot establish the current cumulative volume at 09:20, and its OHLC cannot establish the order in which intraday prices occurred.

Minute Parquet columns in the inspected caches are `open, high, low, close, volume, timestamp`. Load timezone-aware timestamp data correctly, sort, reject duplicates and validate session completeness. When aggregating:

- daily open = first valid session open;
- daily high = maximum session high;
- daily low = minimum session low;
- daily close proxy = last valid session close;
- daily volume = sum of session unit volume, only after confirming it is per-minute incremental volume rather than cumulative feed volume.

A last-minute close is a close proxy, not automatically the official daily close. Do not mix the two without an explicit reconciliation policy. Require actual complete/session-correct minute data before evaluating an intraday execution proxy. None of the C54 ETFs currently has such minute data in the inspected roots.

### 18.4 Cache-first loading and refresh policy for the new candidate

1. Read the exact C54 symbol's daily cache, not a similarly named stock, index or futures contract.
2. Verify identity, schema, dates, price basis, duplicates, gaps and content hash. Preserve the baseline raw files and original QA bundle as immutable research evidence.
3. Select the history through S only. Validate at least the full history window used in that cycle, including the lookback/DMA observations and history-buffer requirement. Gaps outside the active calculation window remain in the audit but do not automatically invalidate an otherwise verified current window.
4. Download missing recent observations from Fyers into a **new versioned snapshot**, e.g. `data/fyers/etf_momentum_live/snapshots/SIGNAL_DATE/SYMBOL/daily.csv`. Do not overwrite the frozen baseline CSVs merely to operate the new algo.
5. Refresh the last 15 completed exchange sessions as an overlap check, even when a request ledger says they were previously requested. This 15-session overlap is a data-quality design default. If values differ, record old/new hashes and differences and reconcile the revision; do not silently prefer one unexplained value.
6. When an action changes older prices/units or its effect is uncertain, refresh/reconcile the entire required signal window, not only the newest rows. If insufficient older verified history remains, fetch earlier windows until the 262-observation condition is met or a verified availability boundary is reached. Do not count duplicate/forward-filled rows as extra real observations.
7. Compare expected exchange sessions with actual returned bars. A successful empty/incomplete provider window is not proof that the instrument did not trade and must not permanently suppress repair checks.
8. Fetch the current identity/tick/lot/session information and current E quotes/funds/order state separately. A cached security master or cached close cannot authorize today's order.
9. Freeze each validated S snapshot and plan hash. Later vendor changes are logged for later cycles; they cannot retrospectively rewrite a committed plan or a past fill.
10. Keep distinct raw-provider, validated-signal and actual execution/accounting datasets. Never backfill an assumed price into the fill ledger.

### 18.5 What is still missing for current operation

The ETF/index daily cache ends **31 August 2026**. It is not current through September or October. A new October signal requires fresh verified prices through the appropriate completed first-session signal date; do not reuse the August snapshot or old report as a current trade plan.

Still required for this execution candidate:

- New daily ETF/index observations after 2026-08-31 and any necessary alias/action repairs.
- A verified current NSE trading calendar and special-session schedule.
- Current ETF/ISIN/tick/lot/price-band mappings.
- Current live quote timestamps, bid/ask, displayed depth and cumulative unit volume on E.
- ETF-specific corporate-action/distribution/renaming coverage; the cached stock-action table has no C54 matches.
- Confirmed current broker CNC holdings, sellable quantities, funds, order/trade state, account trading permissions and authentication.
- Current charge schedules and a tested normalization of broker buying power/reservations.
- Timestamped ETF quote/trade data for validating the new intraday execution model. Daily-only history can support signal testing and a disclosed proxy, but cannot prove the proposed quote/depth/volume fills.

No new market history was downloaded while preparing this specification. No live strategy or order engine was activated. The inventory is a record of reusable local inputs and remaining requirements.

### 18.6 Machine-readable inventories

- [All 55 cached daily instruments, coverage, schema and SHA-256](/Users/pranjal007/Documents/ChatGPT/ALgo/docs/etf-momentum-cached-daily-inventory.csv)
- [All inspected minute-cache folders and endpoint metadata](/Users/pranjal007/Documents/ChatGPT/ALgo/docs/etf-momentum-cached-minute-inventory.csv)
- [Original QA report and complete episode/decision evidence](/Users/pranjal007/Documents/ChatGPT/ALgo/ETF_Momentum_Output/QA/ETF_Momentum_Test_1_QA_Report.html)

These inventories can seed a data loader's validation plan. They are not a blanket approval of the caches for live execution.
