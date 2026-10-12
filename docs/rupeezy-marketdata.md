# Rupeezy read-only market-data collection

Implemented 2026-10-07. This does not enable order placement or alter any strategy.

## Files and isolation

- Runner: `/Users/pranjal007/Documents/ChatGPT/ALgo/scripts/rupeezy_marketdata.py`.
- Collector and QA: `/Users/pranjal007/Documents/ChatGPT/ALgo/nifty_strategy/rupeezy_marketdata.py`.
- Restricted REST client and session handling: `/Users/pranjal007/Documents/ChatGPT/ALgo/nifty_strategy/rupeezy_readonly.py`.
- Private settings: `/Users/pranjal007/Documents/ChatGPT/ALgo/runtime/rupeezy/login.local.json`.
- Authorized reusable session: `/Users/pranjal007/Documents/ChatGPT/ALgo/runtime/rupeezy/session.local.json`.
- New source-only root: `/Volumes/Stuff/Movies/sockdata/external/Rupeezy_DataBackfill`.
- Historical files: `history-1m/<ticker>/<month-start>-<end-unix>.parquet`, with adjacent metadata and optional quarantine files.
- Streaming batches: `live/<run-time>/ticks-*.parquet` and `summary.json`.
- SDK master cache: `sdk-cache/`. No SDK cache is written to the home directory.

No FYERS, Yahoo, IndianMarkets or options files are merged, overwritten or substituted.
All new candles remain provisional until independently reconciled and approved.

## Authentication

The user approved saving the access token. The cache contains the identity-verified
token, application/account binding and a secret fingerprint, not the API secret,
MPIN, OTP or browser callback. It is created atomically with mode 0600, ignored by
Git, and never printed. Restore validates it with a read-only broker request.

Ordinary collector runs reuse this session. It is not permanent: expiry/revocation
requires another interactive login. No automatic MPIN/OTP bypass is implemented.
Do not run the old standalone login checker before a collector; that checker
discards its token. To replace an expired cache, update the callback in the private
settings and run the collector with `--refresh-session` once. No broker-confirmed
token lifetime is assumed. The token saved on 2026-10-07 reports an expiry claim
of 2026-10-08 08:00 IST. This is a locally decoded claim, not independently
signature-verified or a guarantee against earlier revocation.

## Live feed

Official `vortex-api==2.1.8` SDK, TLS verification enabled, fixed official endpoint,
full packet mode, one websocket. The verified cash inventory contains 500 stocks
and 54 ETFs; DUMMYHEG was not uniquely mapped. MNC has both an EQUITIES ETF
and an EQIDX index sharing the same label; the strict type filter selects only
the ETF with ISIN INF174KA1JF2. The NIFTY500 folder
resolved to an EQIDX instrument, not an ETF, and is excluded from the cash map.
Its initially downloaded index candles are retained under reference-indices/.
HFCL is BE series,
included for data only, not assumed ordinarily tradeable/MTF eligible. Historical
universe membership and listing dates are not established by this current master.

Decoded market-only rows are queued without blocking the websocket callback.
Live `volume` is the vendor's cumulative session value; it must not be treated
as per-minute volume without reset-aware differencing/aggregation. Historical
`v` is the candle volume. Index volume/OI fields are not economically equivalent
to traded-stock/derivative volume and must not be substituted into those filters.
A separate worker writes compressed Parquet batches. Text messages and order
postbacks are not persisted. Queue overflow, storage failure and disconnects are
reported; they must not be ignored by any future signal engine. This is a data
collector, not yet a stale-feed-aware production trading engine.

Run during market hours for representative streaming measurements:

```sh
cd /Users/pranjal007/Documents/ChatGPT/ALgo
.venv/bin/python scripts/rupeezy_marketdata.py live --duration 300
```

Measured local SDK decode/callback and queue-wait percentiles use the most recent
10,000 samples. They are not end-to-end network latency. Broker update timestamps
are second-resolution and after-hours snapshots can be hours old. Clock offset,
ISP, broker infrastructure, reconnects and workload determine actual latency.
No claim of lowest possible latency or guaranteed lossless live operation is made.
The SDK reactor is stopped at the end of a bounded run; start a new process for
another run.

## Historical downloads

The requested dates are May 2023 through August 2026, inclusive. Full-range probes
for RELIANCE and NIFTYBEES returned HTTP 500. Monthly requests worked, so the
collector uses nonoverlapping monthly windows, paced at least 1.05 seconds apart.
Saved-session clients coordinate pacing through a private file lock and apply a
conservative 45,000-request UTC-day ceiling. Other applications using the same
broker token are not included in that local counter.
Completed chunks resume without another HTTP request. `--max-requests` is an
explicit per-run request budget, not a completeness guarantee.

Full cash-universe backfill command:

```sh
cd /Users/pranjal007/Documents/ChatGPT/ALgo
.venv/bin/python scripts/rupeezy_marketdata.py history \
  --start 2023-05-01 --end 2026-08-31 --max-requests 23000 \
  --out /Volumes/Stuff/Movies/sockdata/external/Rupeezy_DataBackfill
```

The mapping implies 554 x 40 = 22,160 monthly chunks before cache hits. The pacing
alone takes about 6.5 hours; network/QA work adds time. Interrupted runs retain
completed chunks. Repeat the command to resume. No-data/failed chunks are recorded,
not filled with zeros, and retried only with `--retry-failed`. A skipped no-data
chunk is not a successfully complete month. Authentication rejection stops the run.
There must be at least 1 GiB free on the target filesystem. A disconnected volume
stops collection rather than silently downloading onto the internal disk.

Generate a source-local inventory and structural QA report without logging in:

```sh
.venv/bin/python scripts/rupeezy_marketdata.py qa
```

This writes `history-quality.csv` and `history-quality-summary.json` on the HDD,
including no-data chunks, quarantined rows, internal gaps and checksum verification.

QA checks aligned equal-length arrays, numeric finite values, positive prices,
OHLC bounds, nonnegative integer volume, unique minute timestamps and requested
date bounds. Invalid/duplicate rows are retained in quarantine. Valid rows are
sorted in IST. Metadata includes counts, observed session bounds and internal gaps.
No prices or missing minutes are forward-filled. Zero-volume bars remain visible.

This structural QA does NOT prove exchange-calendar completeness, IPO/delisting
coverage, valid corporate-action adjustment, historical symbol continuity, exact
session rules, or source accuracy. Muhurat/special sessions and the August 2026
cash-market session changes require appropriate calendars, not a universal
375-minute assumption. Surviving valid data must be independently reconciled.

## Derivatives and unavailable fields

History documentation advertises OHLCV, not historical depth, IV, Greeks or open
interest. Full live packets expose volume, OI and depth, but this does not turn
them into archived historical series. No missing OI is replaced with zero.

The current master is NOT an expired-contract catalog for May 2023-August 2026.
Never reuse dated exchange/broker tokens as current contract identities. The
collector accepts an explicit historical CSV (`--contract-catalog`) with `ticker`
and optional descriptive contract fields; identifiers still require verification
against actual returned data. Derivatives are historical-only per user instruction.

Capability test, kept in its own subfolder:

```sh
.venv/bin/python scripts/rupeezy_marketdata.py derivative-probe
```

This tests a small set of archived FYERS-name candidates and current Nifty/Bank
Nifty futures in August 2026. Empty responses are evidence about those requests,
not proof that every expired Rupeezy contract is inaccessible. A broker-supported
expired identifier catalog and archive entitlement need confirmation before an
all-derivative multi-year backfill can be claimed complete.

## Official references

- Historical API and fields: https://vortex.rupeezy.in/docs/latest/historical/
- Feed packet format and limits: https://vortex.rupeezy.in/docs/latest/feed/
- Master schema: https://vortex.rupeezy.in/docs/latest/instrument-list/
- SDK: https://github.com/RupeezyTech/pyvortex

Tests: `.venv/bin/python -m pytest tests/test_rupeezy_marketdata.py tests/test_rupeezy_readonly.py`.
