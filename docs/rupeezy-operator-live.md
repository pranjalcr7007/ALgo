# Rupeezy Operator Execution Setup

Latest 9 October update: the continuous service now has an explicitly user-armed
execution loop and automatic partial-entry cancellation / protective-request
scheduling. Default operation is still GET-only. See
[the execution handoff](rupeezy-supervised-execution.md) for the current boundary,
remaining integration gaps and user-only launch command. Older descriptions of
missing execution code below are historical, not the current implementation.
The loop is offline-tested, not broker-certified; current runtime inputs are
still unpopulated/unverified. No broker mutations were sent by Codex.

Status on 8 October 2026: operator request/fill software is implemented and
offline-tested. Autonomous execution of the complete strategy is NOT certified
or enabled. No real orders, GTT creations or cancellations were sent by Codex.
The dashboard remains read-only for real broker operations.

## What Exists

| Component | Path | Boundary |
| --- | --- | --- |
| Frozen configuration | `config/rupeezy-production.json` | Shared INR 20 lakh virtual sizing, INR 1 lakh intended pilot |
| Causal signals | `nifty_strategy/live_signals.py` | Completed bars; whole frozen ETF universe; no future candles |
| Strategy coordinator | `nifty_strategy/live_coordinator.py`, `scripts/rupeezy_strategy.py` | Whole-universe scans and sized operator previews, no mutation transport |
| Night-before check | `scripts/rupeezy_go_live_check.py` | Fresh GET-only account checks and explicit prerequisite failures |
| Paper runtime | `scripts/rupeezy_runtime.py` | Synthetic/replay and bounded forward-paper operation only |
| Exact operator requests | `scripts/rupeezy_live.py` | Separate user-run, per-request interactive broker opt-in |
| Durable ownership journal | `nifty_strategy/live_execution.py` | Real order/fill evidence; never adopts manual holdings |
| Pretrade checks | `nifty_strategy/live_pretrade.py` | Reconciled statement, fresh quotes, real margin and original risk ratios |
| Read-only quote bridge | `scripts/rupeezy_quote_bridge.py` | Full websocket books with reviewed price-band units |
| Read-only schema probe | `scripts/rupeezy_live_probe.py` | Actual account/report shapes, not an execution certificate |
| Local dashboard | `scripts/operations_dashboard.py` | Port 8767, no order/cancel endpoint |

The operator CLI is a supervised execution/pilot tool, not a replacement for the
strategy scanner. A manually entered intent is not proof that the strategy
signalled a trade. Do not copy quantities from a paper ledger into this tool.
The coordinator now links causal signals to owned request previews and retains
their frozen support. The whole-universe fresh-data publisher and continuous
automatic execution/protection deployment remain outstanding; the existing
bounded runtime and scan command are not that deployment.

## Preserved Strategy

- Intended starting equity INR 100,000; actual reconciled broker equity is used
  for risk checks. Virtual INR 2,000,000 is not spendable cash.
- Swing ceilings: 2.4% of virtual capital risk per trade; 40% of virtual capital
  position value; combined planned swing stop risk <=10% of real shared NAV.
- Swing: existing technical/fundamental-veto and maximum 2 ATR stretch, frozen
  support-break exits, 6% stop, 6% target and 10-session holding limit.
- ETF: first open session of each Monday week reviewed after close, next-session
  execution; two completed daily closes below SMA40; monthly percentage exits.
- New ETF target `4 * real NAV / 6`; permanent switch to `real NAV / 6` cash
  purchases after the first reconciled INR 20 lakh NAV observation. Existing
  MTF holdings keep their original product until their normal exit.
- No extra daily-loss cutoff was added. Planned stop risk is not a guaranteed
  maximum loss, especially with overnight gaps or failed stop-limit fills.
- Broker margin is checked for the full requested quantity. An advertised
  leverage maximum is not substituted for current symbol-specific margins.

The execution tool additionally requires spread <=30 bps, requested quantity
<=10% of displayed ask size and <=1% of observed session volume for new entries.
These are conservative pilot execution safeguards, not newly backtested alpha
rules. Automatic child scheduling and the strategy's median-volume checks are
not implemented in this manual CLI; do not infer them from a passed check.

## Private Inputs

### Coordinator And Night-Before Checks

```sh
.venv/bin/python scripts/rupeezy_go_live_check.py
.venv/bin/python scripts/rupeezy_strategy.py status
```

The first command refreshes account reads and reports unmet prerequisites; exit
code 2 means production is blocked, not that it placed an order. User-reported
MTF/DDPI activation and desired Trader plan are recorded separately from broker
verification. The INR 99,531.85 available-funds observation is not silently
copied into a settled cash/loan ledger. The user reduced the disk target to 2 GiB
on 10 October; cache intake retains a projected-write guard. This is an operational
headroom requirement for whole-universe caching, not a strategy risk rule.

After a reviewed calendar and qualified fresh sources are available, scans use
a private manifest with `as_of`, `qa_status: passed`, `stocks` and `etfs` maps.
Each symbol maps to `path`, `sha256` and timezone-aware `available_at`. Stock
files are indexed timezone-aware minute Parquet; ETFs are daily OHLCV CSVs.
An assertion of `qa_status` does not itself certify exchange data quality.

```sh
.venv/bin/python scripts/rupeezy_strategy.py scan --manifest RECONCILED_MANIFEST
.venv/bin/python scripts/rupeezy_strategy.py prepare-next
```

The coordinator requires the entire frozen stock and ETF universes, computes
causal exits/entries, persists signals idempotently, updates monthly ETF peaks,
and prepares one operator request using real reviewed finance and current broker
unit margins. Full-quantity margins and signal expiry are rechecked by the
separate operator `check`/`execute` commands. Entries expire 30 seconds after
their scheduled execution time; a five-minute operator packet cannot extend
that signal window. Priority remains exits, ETF entries, then swing entries.
Existing native protection must cancel/reconcile before a discretionary SELL.

The scan command has no broker mutation transport and is not a continuous
low-latency scheduler. It cannot refresh missing files by inventing candles.
Automatic protection installation/triggered-child handling remains a deployment
gap even though the coordinator now produces explicit protection safety steps.

The following harmless command was run to create inert, owner-only templates:

```sh
.venv/bin/python scripts/rupeezy_live.py init-inputs
```

Location: `runtime/rupeezy/live/`. Existing files are never overwritten.
Defaults intentionally contain nulls, empty calendars and false permissions.
Do not turn these into passing values without their underlying evidence.

1. `review.local.json`: confirmed static-IP/algo/network permissions and actual
   MTF/DDPI terms; reviewed calendar/instrument/statement and quote-file paths.
2. `calendar.local.json`: `verified: true`, primary-source provenance in `source`
   and ordered exchange session dates in `sessions`. Include the warmup and
   holding periods. No generated weekdays, guessed holidays or special-session
   times. Current engine models only ordinary 09:15-15:30 IST sessions.
3. `instruments.local.json`: map symbols to reviewed `exchange: NSE_EQ`, integer
   `token`, `series: EQ`, `instrument_name: EQUITIES`, `isin`, `lot_size`, INR
   `tick_inr`, websocket `price_band_scale`, positive `fee_reserve_inr`, and
   `verified: true`. Raw master tick/DPR integers are not presumed INR.
4. `financial-statement.local.json`: source
   `operator_reviewed_broker_cash_and_loan_statement`; matching account hash;
   timezone-aware `as_of`; actual `cash_balance` and `loan_principal`;
   `unreconciled_fees: false`; full `positions` with symbol/product/integer
   quantity; broker `source_document` path and SHA256. Statement must be from
   this session and reconciled after the most recent owned fill.
5. `intent.local.json`: explicit human-selected ID, strategy, symbol, BUY/SELL,
   quantity, exact-tick limit and MTF/DELIVERY product. Templates choose no stock.

These are operator-reviewed assertions backed by a document hash, not automatic
independent broker certification. They must not be supplied with assumed zero
debt or guessed fees. Available funds, collateral and trading power are not NAV.
Read `status` to obtain the journal's account-binding hash; do not use an account
number or callback token as the hash. A first successful fill does not reconcile
the cash/debt statement automatically.

## Read-Only Checks

```sh
.venv/bin/python scripts/rupeezy_live_probe.py
.venv/bin/python scripts/rupeezy_live.py status
```

The 20:29 IST probe on 8 October returned funds, positions, holdings, orders,
trades, GTT, equity/MTF trade reports and turnover-summary data. GTT and MTF
trade lists were empty; the interest payload was null. This does not validate
MTF interest calculations. The turnover summary omitted complete taxes/DP costs.

Actual REST quotes lacked DPR price bands. Therefore the execution checks now
require a fresh independently unit-reviewed websocket snapshot instead of
pretending that missing REST bands are usable. References:
[broker live-feed documentation](https://vortex.rupeezy.in/docs/latest/feed/) and
[backoffice report documentation](https://vortex.rupeezy.in/docs/latest/reports/).

Update, 14 October 2026: the operator approved a bounded limit-order fallback
for optional DPR fields absent from both quote feeds. Missing limits remain
explicitly unknown, with broker/exchange enforcement instead of invented bands.
See [the fallback rules](rupeezy-quote-band-fallback.md). Freshness, identity,
tick, spread, depth, sizing and protection requirements remain in force.

After input verification, run a separate read-only supervised quote process.
Watch the intended security and every account holding used for NAV marks:

```sh
.venv/bin/python scripts/rupeezy_quote_bridge.py \
  --symbols RELIANCE NIFTYBEES BERGEPAINT --duration 300
```

The symbols above are an observation example, not an instruction to buy them.
The bridge matches reviewed identities to the current master, validates source
timestamps/depth/bands, and publishes an atomic private snapshot no more often
than every 100 ms. This interval is not a latency guarantee. Individual source
quotes and the snapshot expire after two seconds. Invalid/late quotes are not
manufactured. Up to 1,000 explicitly listed symbols are supported, but a complete
market-hours whole-universe run is still needed. After shutdown, snapshots go
stale; the execution tool cannot inherit their freshness.

## Per-Request Operator Workflow

From the repository root, for a reviewed entry intent:

```sh
.venv/bin/python scripts/rupeezy_live.py prepare \
  --intent runtime/rupeezy/live/intent.local.json
.venv/bin/python scripts/rupeezy_live.py check --action ACTION_ID
```

`prepare` writes an immutable five-minute packet. `check` does read-only broker
reads and a margin calculation. It does not submit an order. Fresh current books
must confirm the protection of every owned swing holding. Cash/position and
GTT evidence has a separate ten-second age limit; later quotes cannot reset it.

ONLY the human operator can run the following real mutation command. The
terminal must be interactive, the digest must match, and the operator must type
`SEND <full digest>` after reviewing the packet. Never paste a callback/token:

```sh
.venv/bin/python scripts/rupeezy_live.py execute \
  --action ACTION_ID --digest EXACT_DIGEST --enable-broker-mutations
.venv/bin/python scripts/rupeezy_live.py reconcile --action ACTION_ID
```

A sent action is consumed durably BEFORE HTTP. A timeout/crash/missing response
becomes unknown and cannot be automatically retried. Acknowledgement is not a
fill. Reconciliation uses the unique order ID and incremental broker trade IDs;
duplicate trades cannot add shares twice. Manual BERGEPAINT remains unassigned.
If broker history no longer resolves an uncertain action, stop and get broker
evidence; do not delete the journal or create another buy to bypass it.

Unsubmitted previews can be withdrawn without touching the broker:

```sh
.venv/bin/python scripts/rupeezy_live.py abandon-preview --action ACTION_ID
```

## Filled Quantity And Protection

After reconciling an actual swing fill, prepare/review protection for the exact
owned quantity, then run the same interactive `execute` and `reconcile` steps:

```sh
.venv/bin/python scripts/rupeezy_live.py prepare-protection \
  --position-id POSITION_ID --valid-until REVIEWED_ISO_TIMESTAMP
```

This is NOT automatic partial-fill protection. While the operator completes
these steps, the position can be unprotected; do not call the full strategy live
ready. A subsequent partial fill changes quantity and invalidates the previous
protection certification. Cancel/reconcile the old group before replacing it.
The tool will block further entries while protection is missing/uncertain.

Protection becomes locally confirmed only after matching active broker OCO legs,
current quantity, trigger/limit prices and validity. Broker create-response IDs
and GTT group IDs may differ. In that case the exact newly-created group needs
explicit operator association during `reconcile --gtt-group GROUP_ID`; the tool
will not adopt a similarly priced pre-existing manual group.

For a discretionary exit, cancel the identified protection first:

```sh
.venv/bin/python scripts/rupeezy_live.py prepare-cancel --action PROTECTION_ACTION_ID
```

Execute and reconcile that cancellation before preparing an owned SELL intent
with `prepare --position-id POSITION_ID`. The same cancellation process applies
to remaining entry quantity. Cancellation acknowledgement alone is insufficient;
late fills during cancellation are retained. Unknown potential triggered SELLs
block a competing exit instead of risking an accidental short position.
Broker-confirmed mapping of native triggered child orders remains a required
pilot integration test, not an assumed property of symbol/side matches.

GTTs submit stop-limit orders and do not guarantee gap execution. Account/DDPI
rules and corporate actions can affect validity. See
[regular orders](https://vortex.rupeezy.in/docs/latest/regular-order/),
[GTT orders](https://vortex.rupeezy.in/docs/latest/gtt-order/) and
[broker GTT policy](https://static.rupeezy.in/cms/file_resource/2025/06/11/GTT_Policy.pdf).

## Charges And Recovery

Actual fill fees and separate interest/GST/DP/pledge debits can be imported with
broker-source document hashes, idempotently. A source revision is not silently
overwritten. Modeled paper costs never become actual charges:

```sh
.venv/bin/python scripts/rupeezy_live.py import-fee \
  --fill-id FILL_ID --fee-amount ACTUAL_INR --fee-source BROKER_DOCUMENT
.venv/bin/python scripts/rupeezy_live.py import-fee \
  --charge-id UNIQUE_CHARGE_ID --charge-category interest \
  --fee-amount ACTUAL_INR --fee-source BROKER_DOCUMENT
```

Stop the process on stale quotes, uncertain ownership, unknown debt, failed
storage or conflicting fills. Do not delete SQLite/WAL files to reset a block.
Local process locks, immutable packet hashes, account/config binding, disabled
HTTP retries and fixed broker endpoints are safeguards, not broker uptime or
execution guarantees. Stopping the Mac software does not sell holdings.

## Acceptance Still Required

The following cannot be certified using fake responses or after-hours checks:

- Fresh whole-universe candles/calendar/ETF publication, historical-current
  adjustment continuity and a complete market-hours forward-paper cycle.
- Actual tick/DPR units, tariff/DDPI/static-IP permissions, statement cash/debt
  semantics, full contract-note taxes and interest/debt repayment reconciliation.
- Human-run small pilot: order acceptance, incremental fills, native protection
  of partial fills, triggered-child mapping, gap behavior, cancel/fill race and
  restart recovery. Remaining unprotected intervals must be addressed before
  continuous live operation.
- The automatic continuous full-strategy service linking this real journal,
  sizing, data publisher and protective lifecycle is not deployed or certified.

Unit/integration tests validate software contracts, not profitability or exchange
fills. Keep `config/rupeezy-production.json` in paper mode; the separate operator
tool requires its own explicit per-request opt-in. Merely flipping `live_enabled`
does not produce a working autonomous deployment.
