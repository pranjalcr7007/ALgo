# Rupeezy Supervised Execution Handoff

For the 11 October implementation and current combined launch command, see
[Rupeezy Operator Launch](rupeezy-launch.md). The historical gap list below
predates the available-data policy, instrument builder and GTT recovery work.

Updated 9 October 2026. The execution loop is implemented and offline-tested.
It has NOT been launched with real mutation permissions. The remaining live
data and broker lifecycle gaps mean the full strategy is NOT launch-ready.
This is a software/data integration limitation, not a request to reactivate MTF
or supply another fee export.

## Implemented In This Update

| Component | File | Behavior |
| --- | --- | --- |
| User-armed executor | `nifty_strategy/live_executor.py` | Connects persisted causal signals to the owned request journal and injected transport |
| Continuous service | `nifty_strategy/live_service.py`, `scripts/rupeezy_service.py` | Default read-only; separate interactive session arming for real requests |
| Partial-fill handling | Executor and `nifty_strategy/protection_supervisor.py` | Cancel remaining BUY, reconcile late fills and terminal cancellation, then protect exact filled swing quantity |
| Strategy exits | Executor and `nifty_strategy/live_execution.py` | Cancel verified owned GTT, wait for confirmed cancellation and absence of competing sells, then submit owned SELL |
| Fresh pretrade context | `scripts/rupeezy_live.py` | Re-read full-quantity margin, account evidence and executable quotes before each dispatch |
| Fee estimates | `nifty_strategy/live_pretrade.py` | Explicitly accepted positive reserve reduces usable cash and sizing NAV; no fabricated actual fee records |
| Dashboard status | `nifty_strategy/operations_dashboard.py`, `scripts/operations_dashboard/app.js` | Allowlisted execution state and dispatch-attempt count; no browser order endpoint |

At most one mutation attempt per cycle. Broker acknowledgement is not a fill.
Timeouts, ambiguous ownership, native child identity gaps and eDIS responses
block entries and are not automatically retried. Manual BERGEPAINT is never
adopted or sold. A pre-existing unsubmitted manual preview requires separate
operator review; a daemon cannot silently consume it.

Protection and executable exits run before an expensive whole-universe scan.
Missing entry data or a financial snapshot does not turn off owned protective
recovery. If current protection quotes are invalid, however, the software must
stop that request rather than invent a price. Rejected or ambiguously identified
GTTs require operator attention; this is not an unattended failover guarantee.

## Strategy Preserved

- INR 100,000 intended real capital; INR 2,000,000 virtual sizing reference.
- Swing: 2.4% virtual-risk / 40% virtual-position ceilings; aggregate planned
  stop risk <=10% of reconciled shared real NAV; maximum 2 ATR entry stretch.
- Original technical entries and fundamental veto; missing/incomplete/stale
  fundamentals skip the veto. Six-percent stop/target, frozen support break
  and ten-session holding limit remain unchanged.
- ETF: Monday-week reviews, next-session execution, two completed closes below
  SMA40, original monthly stops. New-holding target `4 * shared real NAV / 6`.
- At INR 20 lakh real NAV, permanently size new ETFs `real NAV / 6`, DELIVERY;
  grandfather existing MTF until their normal exits.
- Current symbol-specific broker margin constrains each order. No new daily
  loss cutoff. Gaps can exceed planned stop loss.

Partial-fill cancellation, the 30-second unfilled-entry timeout, quote/depth
checks and bounded shutdown drain are operational safeguards, not separately
backtested alpha changes. Protection is not guaranteed to fill through a gap.

## User-Only Launch

Only AFTER the input/data gaps below are resolved, the operator can run from
the ALgo directory:

```sh
.venv/bin/python scripts/rupeezy_service.py \
  --execute --enable-broker-mutations \
  --duration 21600 --interval 5
```

The command rejects noninteractive execution and `--once`. It prints the frozen
configuration and requires `START SUPERVISED <account-hash-prefix>` typed exactly
in the terminal. No persistent live flag is changed. It shares the global
mutation-process lease with the single-request operator CLI.

Without both execution flags, the command remains read-only. The quote bridge
and qualified current-bar publisher are separate processes and must already
be supplying reviewed, current inputs; this command does not start them.

An `ENTRY_HALT` file under `runtime/rupeezy/live/` disables new entries while
leaving owned exits/protection available. Ctrl-C / SIGTERM / duration expiry
start a bounded 30-second drain: cancel reconciled remaining entries and
install necessary swing protection. Existing verified GTTs remain at the
broker; stopping does NOT close positions. Unknown outcomes can outlast that
drain and need broker/journal inspection. The operator must remain present.

Private cycle report: `runtime/rupeezy/service/status.local.json`. Durable
ownership: `runtime/rupeezy/live/owned-orders.sqlite3`. Monitor the dashboard
at [127.0.0.1:8767](http://127.0.0.1:8767/), not only process liveness.

## Accepted Fee Estimates

The fee-itemization requirement can now be relaxed explicitly in the private
financial snapshot, with a conservative positive cash reserve:

```json
{
  "unreconciled_fees": true,
  "estimated_fees_accepted": true,
  "unreconciled_fee_reserve_inr": 500
}
```

INR 500 is an illustrative reserve, NOT a verified total of future charges.
Choose a reserve appropriate to the outstanding charges and update it as
contract notes arrive. The reserve is deducted from cash and NAV used for
sizing; it is not added to the actual fee journal. When fees are actually
reconciled, `unreconciled_fees: false` removes this additional reserve.

Acceptance of estimated fees does not fill in unknown borrowing, invent real
NAV or authorize stale quantities. The opening financial snapshot still needs
actual cash/principal and the full account quantities. The account-wide fill
ledger now reconciles current-day fills and inventory before entries. It uses
net cash plus marked securities for NAV, with a conservative charge reserve;
it never calls estimated funding confirmed loan principal. New-session cash
movements and settlement reconciliation remain a separate requirement.
Protective and exit requests do not require that refreshed entry snapshot.

## Local Data And Account Ledger

Historical warmup is local. The streaming recorder persists provisional
one-minute bars in `runtime/rupeezy/live-data/bars.sqlite3`, plus bounded raw
captures under `runtime/rupeezy/live-data/captures/`. Broker quotes are not an
exchange trade tape: cumulative-volume transitions, reconnects and missing
minutes are marked, never filled with invented candles. Only history-verified
bars are returned by the store's default verified reader. The October 10
`promote` command connects these to the strategy cache; full-universe coverage
and live timing remain unqualified. See `docs/rupeezy-offline-handoff.md` for
the current implementation and acceptance workflow.

Read-only commands from the repository root:

```sh
.venv/bin/python scripts/rupeezy_live_data.py calendar
.venv/bin/python scripts/rupeezy_live_data.py record --duration 300
.venv/bin/python scripts/rupeezy_live_data.py status
.venv/bin/python scripts/rupeezy_live_data.py repair --date 2026-10-09 --symbols BERGEPAINT
.venv/bin/python scripts/rupeezy_finance.py reconcile
```

As requested on October 10, the recorder, repair command and readiness check
now preserve 2 GiB free (previously 5 GiB). Projected-write guards remain active.
The October 9 recorder
attempt stopped with `disk_reserve_reached` at about 4.8 GiB free, before feed
validation under the old floor; the October 10 retry below succeeded. The cited
ordinary-session calendar covers 2025-2026, including budget sessions; special
Muhurat sessions are excluded. It is not a guarantee against future calendar
amendments.

October 10 follow-up: after lowering the floor to 2 GiB, the bounded two-symbol
feed capture succeeded with clean shutdown and zero dropped messages. Because
it was outside market hours, stale snapshots did not produce executable bars.
History replay confirmed 375/375 minutes for NIFTYBEES and 360/375 for RELIANCE
on October 9. Requests split into 120-minute windows still returned no data for
RELIANCE at 15:15-15:29 IST. The gap remains explicitly reported; no synthetic
candles were inserted. The downloader now uses bounded windows and reports
missing timestamps separately from successful storage/reconciliation.

The account ledger records manual trades separately from strategy ownership.
The October 9 BERGEPAINT sale reconciled to zero inventory, not a short. Its
net cash before estimated charges was INR 100001.08; estimated charges/reserve
were INR 534.80. These are timestamped reconciliation results, not current
broker-confirmed available funds or an audited fee statement.

## Remaining Technical Gaps

1. Calendar and opening financial evidence are populated. Execution instrument
   tick and DPR units still need verification. Current master mapping lacks
   DUMMYHEG and HFCL from the frozen stock universe; no substitution was made.
2. The full 501-stock / 43-ETF current-bar pipeline is not demonstrated.
   The history endpoint is documented at one request/second: a serial full
   refresh cannot be presented as a 30-second whole-universe signal feed.
   Source batching/incremental scheduling and QA need real validation.
3. Current-day account fills now reconcile automatically before entry sizing.
   New-session opening reconciliation now has a tested explicit statement-import
   path; statement acquisition and reconciliation are not automated. Actual loan principal
   remains unknown after funded trades; the estimated upper bound is separate.
4. Real GTT acknowledgement-to-group and triggered-child identity/expiry behavior
   remain unvalidated. Differing IDs require exact broker evidence/operator
   association; matching price, token and size alone is not enough.

These prevent a claim that only pressing Start remains. Fee itemization and
another MTF activation are not being added as fresh blockers.

## Verification And Sources

Full automated suite: **624 passed** after the local recorder, account ledger
and dashboard additions. Broker mutations were
mocked. Coverage includes partial/late fills, cancellation races, precise OCO
quantity, exit ordering, restart/unknown outcomes, stale quotes, entry halts,
private dashboard projection and human-only arming. No real broker orders,
cancellations or GTT creations were sent during development.
Dashboard browser checks passed at 1440x1000, 390x844 and 320x844: navigation,
confirmation cancellation, no horizontal overflow or JavaScript errors, and
the browser's live-start button remained disabled.

Primary broker docs:
[regular orders](https://vortex.rupeezy.in/docs/latest/regular-order/),
[GTT](https://vortex.rupeezy.in/docs/latest/gtt-order/),
[historical data](https://vortex.rupeezy.in/docs/latest/historical/), and
[backoffice reports](https://vortex.rupeezy.in/docs/latest/reports/).
Attached GTT after full entry fill is not partial-fill protection. Published
response examples are not proof of actual account order acceptance.
