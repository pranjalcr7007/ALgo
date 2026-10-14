# Rupeezy Missing Circuit-Limit Fallback

Enabled by the operator on 14 October 2026 in the private review file:

```json
"missing_price_bands_policy": "broker_enforced_limit_only"
```

Rupeezy full websocket packets sampled during market hours contained current
prices, depth, volume and timestamps, but both DPR fields were zero. REST full
quotes omitted circuit limits. The official feed schema describes DPR fields
as optional: https://vortex.rupeezy.in/docs/2.1/feed/

## Behavior

- Without this explicit policy, missing circuit limits remain rejected.
- With the policy, both unavailable limits are represented by JSON null.
  No circuit boundaries are invented or derived from previous closes.
- A single missing limit, malformed limit, or provided limit inconsistent with
  the book still causes rejection. Known limits retain their range checks.
- Missing-limit books require reviewed identity/tick units, positive bid/ask
  depth, ordered finite prices on the tick grid, observed volume and the existing
  two-second freshness checks. Quotes record their source and fallback policy.
- Ordinary entry and exit requests must have positive tick-aligned limit prices
  within the current bid/ask envelope. Market orders and ordinary stop-triggered
  requests cannot use this fallback. Prices moving beyond the envelope block
  dispatch instead of silently widening the limit.
- Protective GTT orders retain the strategy's frozen stop/target triggers,
  exact filled quantities, tick-rounded limit legs and native reconciliation.
  Their future trigger prices are not forced into today's bid/ask envelope.
- Existing entry spread, depth, volume, margin, NAV risk, ownership and
  duplicate-order checks remain unchanged.
- Dispatch evidence records `circuit_limits_verified: false` when limits are
  unavailable. Circuit-limit enforcement then belongs to broker/exchange RMS,
  not an independently verified client-side circuit check. Rejections, gaps,
  circuit locks and unavailable exit liquidity remain possible.

## Apply

The already-running Python processes do not reload this code. Stop the launcher
with Ctrl+C, then manually restart and complete its arming confirmation:

```sh
.venv/bin/python scripts/rupeezy_start.py --execute
```

Stopping does not close broker positions or remove verified protective GTTs.
No orders are sent by tests or recorded-packet validation. Do not interpret a
passing code test as proof that the next live service cycle can trade.

Validation on 14 October: 290 focused tests passed; 295 recorded market packets
across 213 symbols passed at their original receipt times. A separate 15-second
read-only websocket probe accepted 21 fallback ticks and produced valid quotes
for two of three requested symbols; one invalid book was rejected. Its snapshot
was isolated under `runtime/rupeezy/quote-bridge/fallback-validation`, not
published to the armed service's production quote file. Broker orders sent: 0.

## Restore Strict Behavior

Remove `missing_price_bands_policy` from the private review file (or set it to
`require_broker_bands`), stop the launcher and restart. Missing circuit limits
will again be rejected.
