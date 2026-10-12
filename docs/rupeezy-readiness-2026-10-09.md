# Rupeezy Readiness And Statement Reconciliation

Status: supervised preparation only. Autonomous real-money trading is **not
production-ready or enabled**. No broker orders, cancellations, GTT mutations,
position conversions or fund transfers were sent during this work.

Later update on 9 October: the signal-to-request execution loop, partial-entry
cancel/late-fill/protection scheduling and cancel-before-exit dispatch are now
implemented behind interactive operator arming. The full suite passes **577
tests**. Fee estimates with an explicit positive reserve are accepted; no
additional fee export or MTF activation is requested. Full current-bar delivery,
automatic post-fill cash/loan snapshots and actual GTT identity/expiry evidence
still prevent a launch-ready claim. See [the latest handoff](rupeezy-supervised-execution.md).

## Account Exports

The user supplied `AQ1411-trades.csv` and `ledger.csv` from Downloads. The intake
verifies the expected account, table schema, chronological debit/credit/net
equations, every running balance, and duplicate trade identifiers. Original
exports remain unchanged. Source paths and SHA-256 hashes are stored privately.

| Item | INR | Evidence |
| --- | ---: | --- |
| Opening cash | 0.00 | Cash ledger |
| Cash credits | 100,000.00 | 5,000 + 45,000 + 50,000 deposits |
| Equity settlement debit | 468.72 | Cash ledger |
| One BERGEPAINT buy | 468.15 | Trade export |
| Settlement minus buy notional | 0.57 | Arithmetic difference, not itemized fee certification |
| Closing cash | 99,531.28 | Every ledger balance reconciles |
| Broker available funds | 99,531.28 | Read-only snapshot at 13:30:09 IST on 9 October |
| MTF loan principal | Unknown | Neither CSV certifies borrowing principal |
| Current real NAV | Unknown | Cash is not NAV; reconcile asset ownership and liabilities |

The report date is 9 October; trades cover 2-9 October. The export comparison is
against a timestamped broker snapshot, not a continuously current cash assertion.
The one-share manual DELIVERY holding is not adopted by either strategy or sold.
Holdings and net positions must not be added as if they were two shares.
The INR 0.57 difference does not prove individual STT, brokerage, GST, exchange,
SEBI, stamp-duty or DP charges. Future sells, MTF settlements or other segments
need their own reconciliation; this intake deliberately does not extrapolate
this simple initial-account ledger to them.

Latest report: `runtime/rupeezy/live/statement-intake.local.json`. Timestamped
versions: `runtime/rupeezy/live/statement-intakes/`. Owner-only, Git-ignored.

```sh
.venv/bin/python scripts/rupeezy_statement_intake.py \
  --ledger /Users/pranjal007/Downloads/ledger.csv \
  --trades /Users/pranjal007/Downloads/AQ1411-trades.csv \
  --preflight runtime/rupeezy/preflight/20261009-133009-728349/summary.json
```

This checks cash arithmetic and a snapshot match. Exit code 0 is **not** release
permission. An actual MTF loan/principal statement, including a broker-confirmed
zero balance if applicable, remains required.

## Software Added Or Corrected

| Component | Path | Verified boundary |
| --- | --- | --- |
| Export intake | `nifty_strategy/broker_statements.py`, `scripts/rupeezy_statement_intake.py` | Structured CSV parsing, cash reconciliation, unknown debt retained |
| Protective workflow | `nifty_strategy/protection_supervisor.py` | Restart-safe planning; no broker transport |
| Triggered exit ownership | `nifty_strategy/live_execution.py`, `scripts/rupeezy_live.py` | Explicit reviewed native-child association; real incremental fills deduplicated |
| Isolated live bar cache | `nifty_strategy/live_market_data.py`, `scripts/rupeezy_market_cache.py` | Observed bars, source hashes, overlap checks, calendar/freshness gates |
| Supervised service | `nifty_strategy/live_service.py`, `scripts/rupeezy_service.py` | Continuous GET-only reconciliation and strategy scans; cannot dispatch orders |
| Feed shutdown | `nifty_strategy/rupeezy_marketdata.py` | Wait for peer close; abnormal disconnect halts and requires reconciliation |
| Dashboard | `nifty_strategy/operations_dashboard.py`, `scripts/operations_dashboard/app.js` | Allowlisted cash/service reports; no secrets or trading permission |

Partial entry fills first produce a residual-entry cancellation plan; a cancel
acknowledgment alone is not sufficient. Actual terminal order/trade evidence
freezes the quantity before preparing exact-quantity OCO protection. Unknown
submissions are reconciled, not resubmitted after restart.

A GTT trigger is not a fill. Broker child association is explicit, backed by a
reviewed mapping document and exact group/leg/order identities; symbol and price
similarity never confer ownership. A partially filled native exit can prepare
cancellation of its owned residual. Even a zero-share holding keeps an entry halt
while protective SELL execution is uncertain. Retiring a triggered OCO group
requires terminal owned children and an inactive sibling; a missing group or an
unowned sell does not prove safety. Remaining holdings require new protection.

These workflows are tested using synthetic broker books. Automatic broker-side
installation and child association are **not exchange-certified**. There remains
an unprotected interval between a fill and confirmed protective installation.
The read-only service reports these requirements; it does not resolve them by
sending a mutation. Operator execution retains its separate human-reviewed CLI.

## Live Data And Timing

The cache lives separately at `runtime/rupeezy/market-cache/`. It never updates
`data/canonical/`, changes the frozen universe, synthesizes absent minutes or
constructs minute OHLCV from sampled price messages. Forming bars are excluded.
Conflicting overlapping prices or volumes stop intake for explicit repair.
Publication checks the prior complete stock session, all current completed
minutes, and ETF active daily windows against an explicitly reviewed calendar.
Insufficient ETF history remains subject to the existing strategy eligibility
rules, not a replacement from rank seven. Corporate actions are not independently
certified by structural QA or file hashing.

The frozen configuration currently has 501 stock rows and 43 ETFs. Current
master reconciliation found 499 unambiguous stock mappings and two missing
mappings. No silent exclusions were made to enable a launch.

[Rupeezy history documentation](https://vortex.rupeezy.in/docs/latest/historical/)
states a one-request/second historical-data limit. Serial refresh of all 501
stocks therefore cannot guarantee the unchanged 30-second entry window. Whole
scans and file reads can also outlast that window. Expired signals are not delayed
to a later price. A proven candidate-bar acquisition/incremental scheduling
solution or suitable complete-bar source is still needed; this bounded cache
tool is not that latency certification. Illiquid missing minutes cannot be
filled simply to pass the gate.

The user reduced the operating disk floor from 10 GiB to **5 GiB** on 9 October.
Cache intake checks the encoded file size plus metadata allowance before writing,
and stops intake if that write would consume the reserve. Other processes can
also consume space; this is not a guarantee against system-wide disk exhaustion.
It does not authorize unbounded downloads or change strategy risk percentages.

After verified inputs and at least 5 GiB free space are available:

```sh
# Bounded warmup intake. Subset intake does NOT qualify a subset strategy.
.venv/bin/python scripts/rupeezy_market_cache.py seed --symbols RELIANCE
.venv/bin/python scripts/rupeezy_market_cache.py seed --category etfs --symbols NIFTYBEES

# GET-only provider refresh. All frozen competitors still require qualification.
.venv/bin/python scripts/rupeezy_market_cache.py refresh --symbols RELIANCE
.venv/bin/python scripts/rupeezy_market_cache.py publish

# Does not place, cancel or modify an order.
.venv/bin/python scripts/rupeezy_service.py --once
.venv/bin/python scripts/rupeezy_service.py --duration 3600
```

Do not set review booleans merely to get these commands to run. Calendar, current
identity, tick/band units and sources require actual evidence. The service is
bounded to six supervised hours and cannot authorize entries. Quote exit checks
and fill reconciliation continue when market source QA blocks new scans. Freshness
is checked again after full scans; stale input never becomes current by relabeling
its timestamp. Read-only service readiness does not certify its execution path.

## Verification Performed

- Full local automated suite: **552 passed**. Includes ownership, unknown sends,
  partial/cancel/late-fill recovery, zero-quantity protective uncertainty, cache
  gaps, future data, source revisions, freshness, disk reserve and dashboard
  isolation. These tests are not a historical performance claim or an actual
  exchange order acceptance test.
- GET-only broker funds, holdings, positions, orders, trades and GTT reads worked.
- A 15-second, two-symbol feed check at 14:20 IST captured 30 updates, written
  without drops, malformed messages or reconnects. Peer shutdown returned code
  1000. Report: `runtime/rupeezy/integration/live-shadow-20261009-142053-974587/result.json`.
- Broker timestamp age: median about 0.636 s, p95 about 0.989 s. This includes
  timestamp granularity, source staleness and clock skew; it is not wire latency.
- Zero executable books were certified in that run: independently reviewed
  price-band/tick specifications were not supplied. Capture success must not be
  described as an execution-ready quote feed or a whole-strategy paper session.
- The actual service one-cycle attempt refused missing reviewed inputs; no
  broker order was sent. The latest offline readiness check remained blocked.
- Dashboard restarted on http://127.0.0.1:8767/ and its API shows the cash export,
  unknown borrowing, blocked service, `live_enabled: false` and no order transport.

## Remaining Release Requirements

| Requirement | Current gap | Responsibility |
| --- | --- | --- |
| Runtime disk headroom | User-selected 5 GiB floor; projected cache-write guard retained | Intake stops before consuming the reserve |
| Actual debt/charges | Cash/principal and post-fill finance bridge remain missing; explicitly accepted fee reserve allowed | Broker evidence/software bridge; estimates not actual charges |
| Calendar/instrument inputs | Templates remain unreviewed; special sessions and INR tick/DPR units require evidence | Software/source validation, not guessed values |
| Whole-universe timely bars | Two current stock mapping gaps; current candles and timely scheduling not certified | Further data/software work |
| Broker protection lifecycle | Real partial fills, native association, expiry/cancellation/trigger behavior not validated | Supervised small operator-run pilot |
| Strategy forward acceptance | Complete market-hours whole-universe forward-paper session not completed | Further testing before release |

The user may provide exports and free space, but those steps alone do not complete
the remaining software/execution certification work. Do not run unsupervised or
claim that toggling live mode is the only remaining step.

The [regular-order documentation](https://vortex.rupeezy.in/docs/latest/regular-order/)
states attached GTTs are created only after the entry is fully executed; that
cannot establish partial-fill protection. The
[GTT documentation](https://vortex.rupeezy.in/docs/latest/gtt-order/) does not by
itself establish the observed regular-child ownership link. These are why actual
broker lifecycle evidence is required rather than accepting successful mocks.

## Strategy Unchanged

Intended INR 1 lakh real pilot; INR 20 lakh shared virtual sizing; swing 2.4%
virtual risk / 40% virtual position ceilings with 10% shared-real-NAV aggregate
planned stop-risk cap; original technical and missing-data-skipping fundamental
veto; 2 ATR stretch; 6% stop/target; entry-frozen support break and ten-session
limit. ETF Monday-week review, two daily closes below SMA40, monthly percentage
exits, four times shared NAV divided by six new-holding sizing and permanent
cash-only new-ETF latch at INR 20 lakh real NAV remain unchanged. Actual margins,
available funds, liquidity checks and gaps can restrict fills or exceed planned
losses. No extra daily-loss cutoff or new strategy optimization was introduced.
