# Rupeezy Offline Integration Handoff

Updated October 10, 2026 (Asia/Kolkata). No real orders were sent.
This is an implementation handoff, not certification to trade unattended.
Final offline run: 624 passed, zero failed/skipped; report at
`runtime/rupeezy/offline-acceptance/20261009T201543666317Z/summary.json`.
The artifact directory uses UTC; the run occurred on October 10 in India.

## Implemented And Offline-Tested

| Area | Implementation | Verification |
| --- | --- | --- |
| Local candles | `nifty_strategy/live_bar_store.py` | Restart persistence; incomplete minutes; duplicate/out-of-order ticks; provider revisions; availability cutoff |
| Strategy cache bridge | `nifty_strategy/live_data_pipeline.py` | History-verified minutes reach the existing manifest reader; ETF daily candles require all 375 session minutes |
| Concurrent cache access | `nifty_strategy/live_market_data.py` | Exclusive catalog lock and disk reload prevent publishers losing each other's entries; source hashes and overlap checks remain enforced |
| Service publication | `scripts/rupeezy_service.py --refresh-local-manifest` | Runs full-universe QA locally before scanning; does not declare stale/missing bars current |
| Opening-day rollover | `nifty_strategy/live_finance.py`, `scripts/rupeezy_finance.py rollover` | New source documents required; old fills retained but excluded from new opening cash; replay-safe; unresolved orders and omitted owned inventory rejected |
| Native protection identities | `nifty_strategy/live_execution.py`, `nifty_strategy/protection_supervisor.py` | Explicit broker leg-to-order link validated and audited separately from operator association; no match by symbol/price alone |
| Offline acceptance | `scripts/rupeezy_offline_acceptance.py` | Full pytest suite plus code/config digest; skipped/failed tests or changed source cannot pass; never grants live release |

Existing tests also cover partial-fill cancellation, exact remaining protection,
cancel-before-exit ordering, unknown submission outcomes, duplicate prevention,
entry halt, stale quotes, and supervised shutdown. Those fixtures simulate broker
responses; they are not evidence of actual broker order acceptance.

The production strategy configuration was not edited. The 2 GiB local disk
reserve applies to the candle recorder, market cache and quote bridge.

## Read-Only Data Workflow

Run commands from `/Users/pranjal007/Documents/ChatGPT/ALgo` using its `.venv`.

1. Seed the existing cache with verified canonical warmup using
   `scripts/rupeezy_market_cache.py seed`. Its bounded symbol budget defaults
   to one; `--category stocks|etfs`, `--symbols` and `--max-symbols` control intake.
2. Capture websocket observations with `scripts/rupeezy_live_data.py record`.
   Streaming quote-derived candles remain provisional, not history-verified.
3. Reconcile completed provider candles with `scripts/rupeezy_live_data.py repair`.
   This uses 120-minute request windows and reports missing timestamps. Empty
   provider responses stay gaps. No prices or volumes are synthesized.
4. Promote verified rows with `scripts/rupeezy_live_data.py promote`. Example:

```sh
.venv/bin/python scripts/rupeezy_live_data.py promote \
  --date 2026-10-09 --symbols RELIANCE NIFTYBEES
```

5. Run the read-only service with local manifest refresh:

```sh
.venv/bin/python scripts/rupeezy_service.py --once --refresh-local-manifest
```

The quote bridge is a separate read-only process and still requires qualified
instrument specs. Each command's `--help` describes its inputs. The recorder
and repair commands default to today's instrument master; an explicit dated
`--master` can be used for historical diagnostics, not to certify current mapping.

Promotion is not a readiness override. October 9 examples were promoted locally
(360 RELIANCE minutes and one complete NIFTYBEES daily candle), but the full
manifest remains blocked. The actual cache does not yet have the full required
warmup/current coverage. Canonical-vs-provider overlap conflicts stop the merge.

The current strict verified-history path does NOT yet demonstrate a 501-stock
refresh inside the 30-second entry deadline. The broker's one-request-per-second
history route cannot establish that guarantee. A market-hours feed qualification
and timing run is required before any claim of full-universe live readiness;
provisional data is not silently promoted to solve the timing issue.

## Opening-Day Account Workflow

`config/rupeezy-opening-statement.example.json` is deliberately invalid until
actual broker evidence is supplied. Create a private file under runtime with
the account fingerprint, new day's midnight opening timestamp, actual cash and
MTF loan principal, and all opening inventory. Do not substitute available
margin for cash or zero for unknown debt. The template's INR 500 reserve is an
estimate, not a verified fee statement.

Each inventory record needs `symbol`, `product` (`DELIVERY` or `MTF`), integer
`quantity`, `average_price`, and preferably timezone-aware `entry_at` for holding
charges. Source documents need absolute `path` and SHA-256 `sha256`. New-session
evidence must differ from the prior anchor; old statements cannot be relabelled.
Set reconciliation flags only after checking the statements and inventory.

```sh
.venv/bin/python scripts/rupeezy_finance.py rollover \
  --opening-statement runtime/rupeezy/live/opening-statement.local.json
```

This reads current broker books, preserves the old anchor and fill events, and
records a new accounting epoch. A failed subsequent broker reconciliation does
not provide a usable sizing snapshot. Repeating the same rollover is idempotent.
On that day, `reconcile` and entry pretrade collection update the fill ledger.
Bank movements, unsupported account products and ambiguous statements stop
sizing. Automatic download/interpretation of arbitrary broker opening statements
is not implemented; this is an explicit statement-import workflow.

## Offline Acceptance Command

```sh
.venv/bin/python scripts/rupeezy_offline_acceptance.py
```

The command writes private JUnit, pytest log and summary files under
`runtime/rupeezy/offline-acceptance/`. It authenticates no broker, arms no transport
and grants no live permission. Its tests need permission to bind a local loopback
port for the dashboard HTTP test. Reports are valid only for their source hash.

## Still Needs Evidence

**Source/account inputs, which do not inherently require an open market:**

- Full completed-session coverage. The October 10 audit seeded 499 stock and
  42 ETF sources into the separate runtime cache, but none covers the entire
  requested warmup through October 9. See the dated report linked below.
- Current price-band-unit evidence and unresolved identities. Independent
  master comparison matched 542 of 544 identities and tick sizes. MNC's ETF/index
  collision is fixed; DUMMYHEG has no match and HFCL is BE, not the required EQ
  series. The universe has not been silently changed. Instrument specs remain
  unverified until price bands are also evidenced.
- Full-universe computation throughput. A ten-stock historical benchmark
  averaged 0.251 seconds per stock, implying about 126 seconds for a serial
  501-stock scan. This extrapolation is not a measured full scan, but exceeds
  the 30-second decision window and requires optimization and retesting.
- A current opening cash/borrowing/inventory statement for each new accounting
  day. Unknown funded principal is still not invented from margin estimates.

**Live market / user-operated broker acceptance:**

- Fresh depth/bands and quote-to-candle latency across the complete universe;
  verify decision deadlines and reconnect recovery with actual market traffic.
- A user-executed small-order lifecycle: partial fills, exact protective GTT
  group/child IDs, triggering, cancellation and duplicate-free recovery.
- Forward-paper behavior across entry, exit and session boundaries, followed
  by a supervised user-armed pilot. Offline tests do not replace this evidence.

The agent has not enabled live execution or changed the strategy's risk ratios.

October 10 evidence and exact artifact locations:
[Offline preparation report](rupeezy-offline-preparation-2026-10-10.md).

Reference: [Rupeezy live-feed documentation](https://vortex.rupeezy.in/docs/latest/feed/)
describes day-level OHLC and cumulative volume fields, not a finalized-minute
candle stream. That is why the publisher does not relabel sampled quote candles
as history-verified data.
