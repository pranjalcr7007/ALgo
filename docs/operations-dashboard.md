# Operator Dashboard

Local address: http://127.0.0.1:8767/. The existing backtest dashboard on port
8765 is unchanged. This is a supervised local control desk, not a live trader.

Start from the repository root:

```sh
.venv/bin/python scripts/operations_dashboard.py --background
```

For foreground operation, omit `--background`; Ctrl-C stops the dashboard.
Stopping this dashboard does not sell holdings or stop a separately running
market collector. It does not install broker stops. No launch agent is installed.

## Views

- Overview: last reported broker funds, intended pilot capital, virtual sizing,
  unknown real NAV, process heartbeat, read-only checks and account records.
- Portfolio: existing `runtime/rupeezy/paper-live/*.sqlite3` journals, simulated
  positions, intents, principal, charges and request previews. Synthetic demo
  journals are not mistaken for managed portfolio books. A separate section
  projects operator-owned real requests, fills and actual imported charges from
  `runtime/rupeezy/live/owned-orders.sqlite3`; it does not invent real NAV.
- Readiness: explicit remaining requirements. The status is always live-locked;
  cached connectivity or editing configuration cannot certify execution.
- Strategy: the selected proportions with denominators, Monday ETF review,
  SMA40 exits, 20-lakh cash-only ETF latch and dated fee assumptions.
- Activity: bounded control jobs and persisted integration results.

Every five seconds the UI rereads local evidence, not the broker. Broker and
holding timestamps remain explicit. Real balances never inherit hypothetical
paper capital. Unknown fees, NAV, borrowing or settlement remain unknown.
Holdings and net positions are displayed separately rather than added together.

## Controls

Each operation requires a confirmation dialog. Controls are restricted to:

- Refresh broker checks: read-only preflight followed by release inspection.
  A blocked release is an expected result, not automatic trading permission.
- Check market feed: a 15-second read-only observation of RELIANCE/NIFTYBEES.
  After-hours quotes do not establish intraday freshness or signal quality.
- Paper integration check: synthetic entry/exit in a new separate journal.
- Halt paper entries: only an existing isolated paper-live journal. Normal
  exits remain available; pending paper buys cancel on the next valid quote.
- Optional daily overlay: explicitly choose 1% or 2% of session-start NAV.
  This changes the selected baseline and is not active by default. Existing
  persisted thresholds cannot be silently rewritten, and an active market
  runner prevents settings changes. The real NAV watchdog remains uncertified.

There is no live start, broker buy/sell, cancellation, transfer, automatic
BERGEPAINT sale or arbitrary-command endpoint. Live start is visibly disabled.
The dashboard does not bootstrap a full market-hours paper engine without its
reviewed calendar, instruments and full ETF data inputs.
The separate operator CLI in `scripts/rupeezy_live.py` has a human-reviewed
mutation path, but no dashboard endpoint can invoke it. Its request/fill tools
are not full-strategy live certification. See `docs/rupeezy-operator-live.md`.

## Security And State

The HTTP service binds only to 127.0.0.1, validates the exact Host header,
rejects cross-site reads, and requires same-origin POSTs with a per-process
CSRF token. CSP forbids remote assets, framing and inline executable scripts.
Reports use allowlisted projections; session tokens, callback URLs, account
identifiers and raw brokerage responses are not served. SQLite reads are
read-only and transaction-consistent. Table strings are escaped before rendering.
This is not multi-user authentication; anyone controlling the local machine
has local operator access. Do not publish it through a tunnel or reverse proxy.

One bounded control job runs at a time. Private logs live under
`runtime/rupeezy/dashboard/jobs/`. Job history in the UI is process-local;
integration reports and the underlying books persist. Risk-setting changes
write an audit record under `runtime/rupeezy/dashboard/`. Lucide icons are
bundled locally with their license; no CDN requests are needed.

## Selected Risk Policy: 8 October 2026

The user explicitly requested the same backtested proportions: 2.4% of virtual
capital per swing trade, 40% of virtual capital position ceiling, and 10% of
shared real NAV aggregate planned swing stop risk. Gap losses can exceed planned
stop risk. ETF monthly stops are not intraday protection or part of this swing
risk ceiling. Virtual capital remains 20 lakh, intended starting cash 1 lakh.
No additional daily cutoff existed in the baseline; rollout now explicitly
records `baseline_without_added_daily_cutoff`. The prior pending daily-budget
requirement is superseded by this user selection. Removing an already-persisted
daily overlay still requires explicit migration, not deleting its journal.

At 18:03 IST, read-only broker checks confirmed another INR 50,000 transfer and
INR 99,531.85 available funds. The manual one-share BERGEPAINT holding is not
assigned to a strategy. This timestamped evidence is not reconciled real NAV or
an assumption that selling recovers exactly INR 468.15 after charges.
