# Rupeezy production migration

Status: integrated paper runtime, operator previews and an offline-tested,
explicitly user-armed supervised execution loop. NOT broker-certified or
currently launch-ready with the present runtime inputs. No live API orders
were sent by Codex. See [the current execution handoff](rupeezy-supervised-execution.md).

Current 9 October implementation, export reconciliation and remaining blockers:
[Rupeezy readiness](rupeezy-readiness-2026-10-09.md). Cash is INR 99,531.28 in the
dated export and matching broker snapshot; loan principal remains unknown.
The supervised service defaults to GET-only; its new user-only execution mode
does not bypass reviewed input, ownership or risk checks.

Update on 8 October: the user explicitly retained the backtested risk proportions
without adding a daily loss cutoff. `config/rupeezy-rollout.json` now records
`baseline_without_added_daily_cutoff`; the earlier pending daily-budget language
below is superseded. The optional PAPER daily-loss guard is not applied to this
selected baseline. The local [operator dashboard](operations-dashboard.md) is
available at http://127.0.0.1:8767/ with read-only and paper-only controls.

## Production Release Work

On 7 October the user requested production migration. This starts the release
workflow; it does not turn a paper protection acknowledgment into an installed
broker order. Both execution configuration and order transport remain disabled.
No automatic buy, sell, cancellation, loan or portfolio conversion is launched.

The new `scripts/rupeezy_release_check.py` independently refreshes actual account
observations and evaluates the latest preflight. Run a fresh preflight first:

```sh
.venv/bin/python scripts/rupeezy_preflight.py
.venv/bin/python scripts/rupeezy_release_check.py \
  --preflight runtime/rupeezy/preflight/<FRESH_RUN>/summary.json
```

The preflight must be at most five minutes old. The subsequent account reads
must be tightly bounded and current; a later failed read cannot inherit the
earlier successful check. Exit code **2** deliberately means release blocked,
not an invitation to change `live_enabled`. This command cannot start trading.
Private release reports are written to `runtime/rupeezy/release/<RUN>/`.

`nifty_strategy/broker_observations.py` now stores actual read-only broker trade
observations in a separate private `runtime/rupeezy/broker-observations.sqlite3`.
It binds the database to the verified account/application, deduplicates unique
incremental trades across restarts, and persistently quarantines conflicting
trade IDs. These observations never alter synthetic paper cash or debt. Unknown
contract-note fees remain null. Available funds do not establish NAV, and
trading power does not establish loan principal.

Holdings, unsettled quantities, collateral quantities and net positions are
kept separate; they can describe overlapping assets and must not simply be
added. Holdings/positions/orders/protection are UNASSIGNED until ownership is
reconciled. A terminal order status does not create a fill without the trade
record. Current GTT records are evidence to inspect, not certification that a
particular swing holding is protected. Endpoint/schema failure means unknown,
not empty. See the official [holdings](https://vortex.rupeezy.in/docs/latest/holdings/)
and [positions](https://vortex.rupeezy.in/docs/latest/positions/) definitions.

`config/rupeezy-rollout.json` records pending deployment and daily-loss-control
decisions independently from the unchanged research strategy. Host/network,
account tariff, calendar, price units, real NAV/debt reconciliation, real order
transport, installed protection and forward validation all remain blockers.
Software capability blockers are in code, not user-editable approval booleans.
No report can currently return entry permission by toggling configuration.

The 22:46 IST preflight on 7 October still reported INR 50,000 net available
versus the intended INR 100,000 start, no open net positions and no nonterminal
orders. The holdings endpoint still rejected the read. Current tariff/interest,
tick units and after-hours quote freshness were not certified. No inference of
an empty account, capital deposit or trading permission was made.

Release sequence:

1. Resolve holdings access and reconcile account ownership and real funds/debt.
2. Confirm hosting/network and broker/account algo permissions, tariff and fees.
3. Wire fresh whole-universe candles and certify signals during market hours.
4. Implement and verify broker order/fill/cancel/protection behavior, including
   partial fills, expiry, rejected stops, disconnects and manual activity.
5. Review the proposed daily loss control and complete the forward pilot checks.
6. Present a specific operator-reviewed live pilot; do not launch an autonomous
   real-money strategy from this release-check command.

The existing 2.4%/40% sizing, INR 2 million virtual reference, Monday ETF review,
SMA40 exit and INR 2 million real-NAV cash-only ETF latch are unchanged.

### Holdings Diagnostic

A subsequent read-only probe on 7 October returned HTTP 200 with a broker
message containing `No Data Found`, not a successful `data: []` response.
Funds succeeded with the same saved session. The endpoint and headers match
the official API/SDK. An empty-account response is the leading explanation,
not a verified absence of holdings or a confirmed permission fault.

The client now classifies this specific error shape as
`holdings_no_data_response_unconfirmed`; more explicit no-holdings messages use
`holdings_empty_response_unconfirmed`. Neither converts arbitrary errors to
an empty list or grant entry permission. Check the Rupeezy app's holdings.
If holdings exist there, report an API/backend discrepancy. If the app is empty,
ask Rupeezy to confirm its empty-holdings response contract or provide a
successful empty-list response before accepting it for reconciliation. Do not
buy a security to make this read pass, and do not regenerate working API keys.
Support channel: [Rupeezy ticket instructions](https://support.rupeezy.in/support/solutions/articles/21000001732-how-to-raise-a-complaint-).

Update on 8 October: the user's manual one-share BERGEPAINT delivery purchase
was visible in positions. Holdings returned a list with `status: "Success"`,
which our client incorrectly rejected because it expected lowercase `success`.
The client now accepts case variants of that success marker, while continuing
to reject error/failure markers. The holdings adapter also accepts the observed
omission of `t1_quantity` without substituting zero. Field presence is labelled
`settlement_quantity_reported`, not certification that settlement occurred.

The actual trade book returned only order ID, trade number, quantity, price
and execution timestamp, unlike the fuller documented example. Missing symbol,
exchange, product and side are now resolved only through an exact, unique
order-book ID match; conflicts, ambiguous matches or fills exceeding the
order book's reported filled quantity are rejected. Prices/quantities are
still taken from incremental trade records, and missing fees remain null.
The audit/release paths use this join. These are compatibility corrections,
not new trading rules or authorization to manage the manual holding.

At 15:28 IST the fresh read-only check succeeded for funds, holdings, positions,
orders, trades and GTT reads. It identified one BERGEPAINT DELIVERY BUY fill
at approximately INR 468.15, with broker execution time 15:07:01 IST. No GTT
groups were returned. The manual trade was recorded only in the separate
observation ledger, not adopted into either paper strategy. Holdings and net
positions overlap and must not be counted as two shares. Quantity fields do
not by themselves certify settlement, protection or reconciled real NAV.
Production blockers other than holdings retrieval still remain.

## Selected Setup: 7 October 2026

The user selected the Monday-review / cash-after-20-lakh variant and an intended
INR 100,000 starting pilot. Config: `config/rupeezy-production.json`. The older
research selection and results in `config/preferred-strategy.json` are preserved;
they do not describe this new pilot's capital or authorize live orders.

- Shared virtual sizing reference is INR 2,000,000, reduced from INR 5,000,000
  by the user on 7 October 2026. It is not cash or guaranteed funding.
- Swing risk remains 2.4% of virtual capital and 40% virtual position ceilings;
  aggregate planned swing stop risk is capped at 10% of reconciled shared real NAV.
  At INR 100,000 real NAV, that aggregate cap is INR 10,000, before gap risk.
  The virtual ceilings are now INR 48,000 planned risk and INR 800,000 position
  value per swing trade; actual quantities still obey the lower real-risk and
  available-margin constraints.
- Retain the 2 ATR stretch gate, existing technical entries, fundamental veto
  (skip missing/incomplete/stale records), support exits, 6% stop/target and
  10-session maximum hold. These calculations are wired into the paper runtime;
  full-universe market-hours operation still needs certification.
- ETF weekly review is the first open session in each Monday-Sunday week. Use
  that completed session's close, then execute only in the next open session;
  this is NOT a hindsight Monday-open order based on Monday's eventual close.
- ETF SMA40 exit remains two completed daily closes below SMA40, with a
  next-session executable exit. Monthly 15% entry stop and 20% peak trailing
  checks remain monthly; weekly rotation does not make them intraday stops.
- Before the threshold, new ETF targets are 4 * shared real NAV / 6. At the first
  reconciled real-NAV observation at least INR 2,000,000, permanently latch new
  ETF targets to NAV / 6 and DELIVERY. Existing MTF ETF positions are grandfathered
  until normal exits; no immediate conversion or forced sale is introduced.
- Symbol-specific broker margins and actual available funds constrain both
  strategies. ETF sizing reference 4 is not an assumption of uniform 4x funding.

The existing strategy ID is retained as the persistent funding-state key; its
historical name does not determine sizing. Read `virtual_capital` for the current
reference. The INR 2,000,000 ETF cash-only threshold refers to real NAV and is a
separate, unchanged rule.

The irreversible ETF latch is implemented in the SQLite paper journal and survives
restarts and later NAV declines. Caller-supplied NAV must eventually come from a
reconciled ledger, not configuration capital, margin trading power or gross assets.
No real/synthetic NAV observation was applied to the account during setup.
The configured Trader financing assumptions still require account-tariff validation.

Read-only preflight added on 2026-10-07: `scripts/rupeezy_preflight.py`.
It verifies the expected account, reads funds/positions/holdings/brokerage,
downloads the current instrument master and estimates sample MTF/delivery
margins. The client rejects all non-allowlisted endpoints, including order
submission, cancellation, position conversion and bank-account reads.
Preflight reuses the authorized saved session when present; expiry/revocation fails
closed rather than silently consuming an old callback. Private reports are
Git-ignored and owner-only.
The separate market-data collector now supports explicitly authorized session
reuse in `runtime/rupeezy/session.local.json` (owner-only, Git-ignored). See
`docs/rupeezy-marketdata.md`. Live order placement remains disabled.

With a valid saved session, run:

```sh
.venv/bin/python scripts/rupeezy_preflight.py
```

Only when the session expires, update the private callback file and run the
same command with `--refresh-session`. This explicitly saves the renewed token;
never paste callbacks/tokens into chat. Order-book GET access is now allowlisted
for reconciliation checks; order submission/cancellation remains forbidden.

To create a private setup-readiness report from a preflight snapshot:

```sh
.venv/bin/python scripts/rupeezy_production.py \
  --preflight runtime/rupeezy/preflight/<RUN>/summary.json
```

Snapshots older than five minutes or with future timestamps are not current
readiness evidence. The setup report always refuses live readiness until the
real execution/ledger/feed requirements are certified. It is not a
running paper/shadow strategy engine and never simulates fills as real trades.

Do not run the standalone login checker first: it discards its access token,
and the callback may not be reusable. Authentication does not authorize orders.
One successful preflight is not a production-readiness certificate. Holdings
must reconcile successfully, current fees/interest and master price units need
verification, and after-hours quotes cannot establish live feed readiness.
The earlier research comparison used INR 500,000 initial capital; this pilot
uses the newly selected INR 100,000 intent. Current per-symbol allowances
determine funding. See rupeezy-mtf-research.md for the dated research tariffs,
not an account-specific production fee certificate.

## Implemented

- Separate paper configuration; existing research selection remains intact.
- SQLite durable intent journal with duplicate/conflicting-ID detection.
- Shared-real-NAV planned swing stop-risk and contribution sizing helper.
- Explicit refusal to run in live mode. Paper intents are pending, not fills.
- Restart-persistent cash-after-20-lakh ETF latch; selected Monday review timing.
- Reusable-session preflight, EQ/EQUITIES instrument mapping and order-book reads.
- Private readiness reports separating broker connectivity from live readiness.
- Completed-candle swing signals, entry-frozen support exits and whole-universe
  weekly ETF ranking, with daily-provider availability checks.
- Shared paper cash/principal/fill ledger, atomic pending reservations, explicit
  charges, restart recovery and duplicate-fill rejection.
- Partial-fill logical protection replacement and cancel-before-exit checks;
  these are paper plans, NOT installed broker stops.
- Read-only broker trade-book normalization and signed postback verification.
  Postbacks are reconciliation hints, never assumed incremental fills.
- Integrated demo, explicit event replay and bounded read-only feed runner.

## Integrated Runtime

Run from `/Users/pranjal007/Documents/ChatGPT/ALgo`:

```sh
.venv/bin/python scripts/rupeezy_runtime.py demo
.venv/bin/python scripts/rupeezy_runtime.py live-shadow --duration 15
.venv/bin/python -m pytest -q
```

`demo` uses deterministic **synthetic** candles to produce an entry with the
existing research calculations. It explicitly supplies paper partial fills,
logical protection acknowledgments, a target exit, loan-principal repayment,
and illustrative interest/GST debits. It is an integration check, not a backtest
or market-profit claim. Each run writes a new private directory under
`runtime/rupeezy/integration/` containing `paper.sqlite3`, `snapshot.json` and
`result.json`. Existing journals are never overwritten.

`live-shadow` reuses the saved session and current instrument master, audits the
broker account read-only, and observes RELIANCE/NIFTYBEES by default. Its paper
book is separate from actual holdings; **entries stay halted** even if some
quotes are fresh. It sends no orders and never generates assumed fills from
prices. The 7 October after-hours check connected, received two quotes and
closed cleanly; both books failed freshness/unit verification. This is not a
market-hours latency or strategy-signal certification.

Current candle polling is opt-in via `--max-candle-requests N` and requires
`--calendar` and `--instrument-review`. It checks overlapping historical prices
before using missing-only new minutes; it does not modify canonical data. A
websocket's day OHLC is **not** a completed one-minute candle. The runner is
bounded to ten watched securities, not a certified 500-stock deployment.
The hot websocket callback only queues events; strategy work and margin reads
run separately on the consumer thread. Synchronous margin calls can outlive
the two-second quote budget and are rejected, not treated as executable.
Whole-universe current ETF daily refresh and market-hours scheduling remain
to be connected and forward-tested.

### Modules And State

Paths below are relative to the repository root:

| Path | Responsibility |
| --- | --- |
| `nifty_strategy/live_signals.py` | Reuses research signals, quarterly veto, stretch, confirmed zones and ETF ranking/exits; clips bars to availability time. |
| `nifty_strategy/trading_runtime.py` | Durable signals, exit-first routing, reviewed instrument/quote checks, margin requests and paper reservations. |
| `nifty_strategy/execution.py` | SQLite paper cash, funded principal, incremental fills, charges, positions and logical protection state. |
| `nifty_strategy/paper_broker.py` | Next-quote simulated partial fills, liquidity budgets, expiry, modeled fees and calendar-day financing. No broker client. |
| `nifty_strategy/operator_workflow.py` | Immutable request previews, exact-digest reviews and uncertainty reconciliation; submission boundary tested with fake transports only. |
| `nifty_strategy/rupeezy_events.py` | Signed postback hints, unique incremental broker-trade normalization and read-only account audit. |
| `nifty_strategy/rupeezy_marketdata.py` | Bounded websocket capture and queued runtime consumer. |
| `scripts/rupeezy_runtime.py` | Synthetic demo, quoted-paper demo, replay and bounded live-shadow/live-paper CLI. |
| `scripts/rupeezy_operator.py` | Inspect, prepare, review and export requests. No live submission command. |

SQLite transactions persist signals, intents, fills, charges and protection
generations. A reservation preceding a crash is recovered without creating a
second order. UNKNOWN orders retain their cash/risk reserves and halt entries;
terminal acknowledgments must agree with already-applied cumulative fills.
An entry kill switch does not disable exits. Changing persisted configuration
requires an explicit state migration; do not delete a journal to reset the ETF
cash-only latch.

Paper NAV is cash plus marked holdings minus funded principal. Sale fills repay
proportional principal immediately in this **model**. This is not verification
of actual broker settlement or debt repayment timing. Costs and interest must
arrive as explicit fill-fee/charge events; the runtime does not silently book
research estimates as actual broker charges. Broker trade records with unknown
fees retain `fees=None` and cannot enter the PAPER-only simulated ledger.

For swing partial fills, protection commands cover filled, unreserved shares.
Additional fills require replacing the logical stop/target group; the prior
group must be cancellation-confirmed first. Discretionary exits cannot compete
with an acknowledged protection group or a still-pending entry. No native
GTT/OCO is submitted here. Rupeezy documents GTT attachment after a regular
order is fully executed, which does not establish protection of partial fills.
See [regular orders](https://vortex.rupeezy.in/docs/latest/regular-order/) and
[GTT orders](https://vortex.rupeezy.in/docs/latest/gtt-order/).

Postback HMAC verification checks the exact raw body. A notification prompts
order/trade-book reconciliation, not a new fill inferred from cumulative traded
quantity. A public HTTPS receiver and real-account ownership/adoption are not
implemented. See [postbacks](https://vortex.rupeezy.in/docs/latest/postbacks/)
and [trade book](https://vortex.rupeezy.in/docs/latest/trades/).

### Explicit Paper Replay

```sh
.venv/bin/python scripts/rupeezy_runtime.py replay \
  --calendar runtime/rupeezy/calendar.local.json \
  --instrument-review runtime/rupeezy/instruments.local.json \
  --events runtime/rupeezy/events.local.jsonl
```

These are caller-supplied files, not pre-certified broker specifications.
`calendar` must contain `sessions` (unique ordered `YYYY-MM-DD` dates) and
`source`. Only ordinary 09:15-15:30 sessions are supported; special-session
timings are not inferred. `instrument-review` maps symbols to independently
reviewed `exchange`, `series`, `instrument_name`, `isin`, `token`, `tick_inr`,
`lot_size`, `price_band_scale`, `fee_reserve_inr` and, for paper replay only,
`paper_margin_fraction`. No current tick or price-band scaling is guessed.

One JSON event per line, in causal order:

| `type` | Other fields |
| --- | --- |
| `minutes` | `symbol`, minute-Parquet `path`, timezone-aware `asof` |
| `daily` | `frames` (symbol-to-CSV paths), `availability` (symbol-to-publication timestamps), `asof` |
| `quote` | `BookQuote` fields: symbol, bid/ask, quantities, cumulative volume, updated/observed timestamps and bands |
| `fill` | `fill_id`, `intent_id`, incremental `quantity`, `price`, explicit `fees`, `timestamp`, `source="PAPER"` |
| `order_state` | `intent_id`, `state`, `confirmed_filled` for CANCELLED/REJECTED |
| `protect_ack` | `position_id`, `generation`, `group_id` starting `paper:` |
| `protect_cancel` | `position_id`, exact prior `group_id` |
| `charge` | `charge_id`, `amount`, `category`: interest, financing_gst or broker_adjustment |
| `halt_entries` | `reason` |

Daily CSVs use the existing daily schema (`date,open,high,low,close,volume`);
minute Parquet uses a timezone-aware timestamp index and OHLCV columns.
Rank against the complete frozen ETF universe, not whichever daily files were
easiest to refresh. The eleven existing research exclusions are now explicit
in the production config, leaving 43 of the 54 ETF symbols. No new exclusions
are chosen from live results. No missing sessions/bars are synthesized.

## Quoted Paper And Operator Workflow: 8 October 2026

The selected strategy and capital settings are unchanged. This addition models
execution and provides request review tools; it does not enable real trading.
The one-share manual BERGEPAINT holding remains outside both strategy books.

### Supervised Mac Deployment

The user selected this Mac for supervised testing on 8 October. No launch agent,
unattended scheduler, live transport or broker-mutating process is installed.
The daily loss threshold still awaits selection; it is not silently defaulted.

The new local controls are wired into `live-paper`:

- A process lease prevents two local market runtimes from owning the same
  runtime directory. The OS releases the lock on exit, including process death.
- A private atomic heartbeat updates each second. `rupeezy_operator.py status`
  displays it; an older-than-ten-second or future-dated heartbeat is not live.
  A healthy heartbeat alone proves neither fresh quotes nor protection.
- The persistent PAPER daily-loss guard measures NAV loss, including modeled
  charges and unrealized P&L, against the first fully marked, reconciled paper
  NAV observed within 60 seconds of the ordinary session open. This opening
  window is an explicit staging approximation, not a verified exact broker
  opening NAV. Starting later without a saved baseline blocks new entries until
  the next session rather than rebasing away earlier losses.
- Breaching the selected percentage halts entries for the remainder of that
  session, even after a bounce or restart. Normal exits remain enabled. Missing
  policy, stale held marks or invalid NAV also prevent entry. Existing operator
  kills are never cleared by this guard. Persisted thresholds require explicit
  migration to change; deleting a journal is not a reset procedure.
- A new session can clear only this guard's own halt after acquiring a fresh
  opening baseline. Real NAV, deposits/withdrawals and broker funding are not
  inferred from this PAPER control. The real risk watchdog remains uncertified.

To halt new simulated entries in an existing live-paper journal:

```sh
.venv/bin/python scripts/rupeezy_operator.py halt-paper-entries \
  --paper-journal runtime/rupeezy/paper-live/pilot.sqlite3
```

This persists an entry halt and leaves normal exits running. Pending simulated
buys are cancelled on the next valid quote; no real broker order is cancelled.
There is no automatic resume command. Ctrl-C stops the bounded collector and
local monitoring, not real holdings. After sleep, loss of network or restart,
inspect the heartbeat, reservations and ownership before starting another run.
Closing the laptop or shutting down the Mac cannot leave this local monitor
running. An independent broker-installed protection path is still required.

The 17:31 IST read-only preflight on 8 October reported INR 49,531.85 available,
one holding and one open net position, with ten successful sample margin
estimates. The intended INR 100,000 starting pilot remains unchanged. Available
funds are not NAV; neither borrowing nor double-counting holdings/positions
fills the funding gap. The release report remained blocked, with no real orders
sent. This is a timestamped observation, not a promise of current funds.

At 17:39 IST the bounded read-only feed smoke test received two after-hours
quotes, rejected both as stale or unverified for trading, and closed with a
confirmed normal websocket shutdown. Lease/heartbeat lifecycle completed;
no strategy entries, paper fills or real orders occurred. This is not live
market-hours forward certification. The synthetic quoted-paper demo still
passed with zero accounting error and simulated principal repaid.

Run the offline integration check and inspect operator state:

```sh
.venv/bin/python scripts/rupeezy_runtime.py paper-demo
.venv/bin/python scripts/rupeezy_operator.py status
.venv/bin/python -m pytest -q
```

`paper-demo` generates synthetic candles, creates an intent, fills only on a
later quote, acknowledges logical paper protection, exits and repays simulated
principal. It writes a new private integration directory. A passing result is
not historical performance, real execution or a completed live-paper session.

### Execution Assumptions

- Both source and observed quote times must be later than intent creation.
  Freshness and consumer processing age are limited to two seconds.
- Fill only within the order's limit, using at most 10% of displayed quantity
  per book revision. Duplicate quotes and restarts cannot reuse consumed depth.
  BUY fills also obey a 1% cumulative-day-volume budget per symbol. These are
  model assumptions, not exchange queue position or guaranteed liquidity.
- Unfilled paper orders expire after 30 seconds. Gap-through stops can miss:
  no fill is invented below a SELL limit. Remaining exits may be re-evaluated
  on later quotes. Circuit limits and hidden liquidity are not certified.
- Partial entry cancellation precedes an exit; protection covers filled shares
  only. Its acknowledgments remain entirely local, not installed native stops.
- Dated Rupeezy cost formulas model brokerage, taxes, exchange/regulatory fees,
  pledge/DP charges and GST. Per-order brokerage and symbol-day charges are
  deduplicated across partial fills. Unconfirmed provisional refunds are not
  credited. Contract-note matching and current account tariff remain pending.
- Each elapsed calendar date, including weekends, accrues financing on the
  last observed principal at the configured 14.99% annual rate / 365, plus
  configured 18% financing GST. This is an approximation: broker debit cutoff,
  settlement and actual repayment timing need reconciliation.
- Fill accounting and liquidity/fee checkpoints commit atomically. Failed
  checkpoints roll back the fill. Fees exceeding the reserved budget or
  planned real-risk limit halt entries rather than forcing a fill.

### Bounded Market-Hours Paper Run

The command below requires independently reviewed inputs; these files are not
created or certified by this example. It reads the broker but cannot send orders.

```sh
.venv/bin/python scripts/rupeezy_runtime.py live-paper \
  --calendar runtime/rupeezy/calendar.local.json \
  --instrument-review runtime/rupeezy/instruments.local.json \
  --daily-manifest runtime/rupeezy/etf-daily.local.json \
  --paper-journal runtime/rupeezy/paper-live/pilot.sqlite3 \
  --symbols RELIANCE NIFTYBEES \
  --max-candle-requests 20 --duration 300
```

The calendar/spec schemas are described under Explicit Paper Replay. For this
mode, `paper_margin_fraction` must also be reviewed: it is hypothetical funding,
not a current broker margin verification. Paper capital is INR 100,000; it is
not a claim that this amount is deposited or that broker NAV is known.

The daily manifest contains `frames` (symbol-to-CSV-path mapping) and
`availability` (symbol-to-timezone-aware publication timestamp mapping). Ranking
requires all 43 frozen ETFs and sufficient completed history. Changes to the
manifest are read on subsequent quote processing. A fresh daily publisher and
full-universe scheduling are still needed; this is not an automated EOD service.
The runner watches at most ten symbols for at most five minutes per invocation.
It does not demonstrate deployment over all Nifty500 stocks.

Use a new output directory on each invocation; reusing the same paper journal
preserves positions, reservations, the ETF latch and consumed liquidity. Do not
delete it to clear uncertainty or change configuration. Inspect the generated
`result.json` and `snapshot.json`, including entry halts and pending orders.
Stopping the process stops local protection monitoring; it does not install a
broker stop or close a real holding. Do not use this process as live protection.

No complete market-hours strategy paper session has been run as part of this
implementation. Offline demonstrations and automated tests are distinct evidence.

### Individual Request Review

Prepare a hypothetical request from an explicit OrderIntent JSON and reviewed
instrument file; verified private session metadata supplies account binding:

```sh
.venv/bin/python scripts/rupeezy_operator.py prepare \
  --intent runtime/rupeezy/intent.local.json \
  --instrument-review runtime/rupeezy/instruments.local.json
.venv/bin/python scripts/rupeezy_operator.py export \
  --ticket <TICKET_ID> --out runtime/rupeezy/review.local.json
.venv/bin/python scripts/rupeezy_operator.py approve \
  --ticket <TICKET_ID> --digest <EXACT_DIGEST>
```

Review the symbol, side, product, quantity, tick price, account/config binding
and sizing basis yourself. Approval requires an interactive terminal and exact
digest, expires after 30 seconds for BUY / 300 seconds for SELL, and does not
submit anything. These time budgets are staging assumptions. CLI packets use
`paper_hypothesis` sizing and cannot authorize real orders. A fresh callback is
not requested or consumed by preview preparation.

Protection preview takes one explicitly supplied filled swing position and
the reviewed specification. It creates an OCO payload, not a broker order:

```sh
.venv/bin/python scripts/rupeezy_operator.py protection-preview \
  --position runtime/rupeezy/position.local.json \
  --instrument-review runtime/rupeezy/instruments.local.json \
  --out runtime/rupeezy/protection-preview.local.json
```

The preview uses filled quantity, tick-rounded stop/target and a two-tick
stop-limit buffer. That buffer is an execution assumption, not assurance of a
fill through a gap. Current LTP relationships and broker product/OCO behavior
still require validation; do not submit a preview blindly.

The library has an injected-transport review boundary tested only against fake
responses. There is no live transport in this CLI, and the release checker
cannot issue readiness. Uncertain submission states persist across restart;
they require exact order-book reconciliation and never trigger automatic retry.
An order ID is not a trade fill or confirmation of installed protection.
See [regular orders](https://vortex.rupeezy.in/docs/latest/regular-order/),
[GTT orders](https://vortex.rupeezy.in/docs/latest/gtt-order/) and
[postbacks](https://vortex.rupeezy.in/docs/latest/postbacks/) for broker semantics.

### Remaining Live Blockers

- Reconcile ownership, settlement and real NAV/debt; holdings reads succeeded on 8 October, but that alone does not certify accounting.
- Verify current tariff, funding debits, tick/price-band units, exchange calendar
  and per-order margin timing with the account's actual funds.
- Supply fresh completed candles for the full selected universe, including ETF
  publication availability, and forward-compare every signal with research.
- Implement authorized real order transport, authenticated notifications,
  ownership-aware real fills, contract-note fees, and installed protective orders.
- Certify cancellation/fill races, rejected stops, disconnections, manual trades,
  restart reconciliation and alerting before separately authorizing a live pilot.

Paper protection acknowledges a **logical plan only**. Until actual protective
orders and persistence are verified, holdings are not protected by this software.

## Observed Account Checks

Read-only preflight at 20:58 IST on 7 October 2026 reused the saved session.
It reported INR 50,000 net available, no open net positions, no nonterminal
orders, 499 unique EQ stock matches with matching ISINs from the 501-row supplied
universe, and 10 successful sample DELIVERY/MTF margin estimates. Two stock
rows have no permitted EQ mapping; no BE-series permission was inferred.

The holdings endpoint rejected the read. This is NOT treated as empty holdings;
holdings reconciliation blocks clean-start live execution. Brokerage access
does not yet verify the Trader plan or funding rate. Tick-unit interpretation
remains unverified; margin probes used disclosed conservative rounded prices.
After-hours quotes do not establish live freshness. The intended INR 100,000
pilot exceeds reported available funds by INR 50,000 at this snapshot; no deposit,
transfer, loan, order, cancellation or portfolio conversion was initiated.

Run from the repository root:

```sh
.venv/bin/python scripts/rupeezy_production.py
.venv/bin/python -m pytest tests/test_production.py
```

## Required before enabling live orders

1. Register Vortex application and enable MTF/DDPI for the actual account.
   Store credentials outside source control; never paste secrets into chat.
2. Verify current API authentication/version, account plan, funding interest
   cutoff, settlement reuse, ETF eligibility and all charges with the broker.
3. Connect live instrument master, quotes, NSE sessions/holidays and completed
   candle aggregation. Reject stale feeds and incomplete warmups. Reuse the
   existing strategy calculations, not a simplified replacement signal.
4. Implement a single shared cash/margin/position ledger using broker fills,
   including partial fills, manual positions, reserved pending orders and fees.
   Obtain broker margin estimates before every entry; virtual capital is not cash.
5. Journal submission BEFORE HTTP dispatch. Reconcile uncertain submissions via
   orderbook before retrying. An order identifier is not broker idempotency.
6. Implement protective swing stop/target orders for filled quantities, including
   partial fills; verify MTF GTT/OCO behavior and persistence with the broker.
   Prevent independent exit orders from overselling the same holding. Support
   breaks and ETF SMA40 signals must use completed bars and executable prices.
7. Implement cancellation, restart reconciliation, API throttling, alerting and
   a kill switch which blocks entries but keeps risk-reducing exits operational.
   Agree on daily loss/capital limits; these are new production controls and must
   not be silently inserted into claims about the historical backtest.
8. Shadow-run through a monthly ETF rotation and swing exits, inject disconnects,
   duplicate events, rejected/partial orders and unexpected holdings; compare
   signals with research output. Then manually authorize a small live pilot.

Do not reuse historical eligibility snapshots as today's trade permissions.
Rupeezy's discretionary liquidation, gaps, circuit limits, corporate actions,
and taxation mean the research return is not a production performance promise.

## Official API references

- https://vortex.rupeezy.in/docs/2.1/regular-order/
- https://vortex.rupeezy.in/docs/2.1/
- https://support.rupeezy.in/support/solutions/articles/21000004855-what-is-vortex-api-

The documented API supports NSE_EQ MTF. Accepted submission is not a fill;
postbacks/orderbook reconciliation are required. GTT creation documented after
full execution does not establish protection for partial fills.
