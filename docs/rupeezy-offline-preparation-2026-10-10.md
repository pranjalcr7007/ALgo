# Rupeezy Offline Preparation: October 10, 2026

No orders, GTTs, cancellations or other trading actions were sent. Strategy
settings and the 2 GiB runtime disk floor are unchanged. This is a preparation
report, not live acceptance.

## Data Audit and Cache

Command: `.venv/bin/python scripts/rupeezy_offline_prepare.py --seed`.

The audit covers 501 stocks and 43 ETFs across 300 completed ordinary sessions,
July 23, 2025 through October 9, 2026. It checks canonical source hashes,
OHLCV validity, duplicate timestamps, session alignment and missing timestamps.
The canonical archive was not modified; the runtime cache is separate.

- 499 stock sources and 42 ETF sources were seeded successfully.
- No source was complete through October 9 across that whole window.
- 492 stock sources end September 25; eight end September 1; DUMMYHEG has no
  canonical bars. ETF daily sources end August 31.
- Stock observed-minute coverage is 95.89% among the 500 readable sources,
  using 300 sessions times 375 minutes per source. This excludes the entirely
  missing DUMMYHEG and must not be called full-universe coverage.
- ETF daily coverage is 89.12% of 43 times 300 expected daily observations.
- RELIANCE and NIFTYBEES could not merge with their existing October 9 runtime
  cache because the histories do not overlap. The overlap safeguard was retained.
- Daily ETF data is not minute data; these percentages are not interchangeable.

Full per-symbol dates, gaps and seed outcomes:
`runtime/rupeezy/offline-preparation/20261010-204819-503192/summary.json`.
Free disk after preparation was approximately 2.2 GiB, close to the 2 GiB floor.
Any repair download must retain the projected-write guard.

## Instrument Review

`scripts/rupeezy_instrument_review.py` compared Rupeezy's downloaded master
against the independently downloaded NSE instrument master from Kite.
542 of 544 required instruments matched identity, lot size and tick size.
For those matches, Rupeezy raw tick divided by 100 equals Kite's INR tick.

The MNC symbol collision selected an index as well as the ETF. Selection now
requires EQUITIES where that classification is supplied. A regression test
covers the collision. HFCL is currently listed as BE instead of EQ; DUMMYHEG
has no matching candidate. Neither was silently substituted or excluded.

Price-band units and current valid bands remain unverified. Tick evidence is
not evidence of price-band scaling. No production instrument specification was
marked verified.

Evidence: `runtime/rupeezy/instrument-review/20261010-205040-245537/summary.json`.
Sources: [Rupeezy master documentation](https://vortex.rupeezy.in/docs/2.2/instrument-list/)
and [Kite instrument documentation](https://kite.trade/docs/connect/v3/market-quotes/).

## Current Account Reads

At 20:54 IST, the fresh user-supplied callback authenticated successfully and
the session was saved privately for reuse. No credentials were printed.
All eight read-only API requests returned successfully.

- Broker-reported deposit and net available: INR 99,531.28 each.
- Collateral, total utilization, transfers, withdrawals and sale credit: zero.
- Position response: empty day and net arrays.
- Equity trade report: two records; MTF trade report: zero records.
- Holdings and MTF-interest responses: successful status with `data: null`.

Successful transport is not the same as an affirmative empty holding/loan
statement. The reports do not yet establish a new reconciled opening cash and
loan principal; both remain unconfirmed. Available funds were not substituted
for NAV or loan principal, and no accounting rollover was forced.

Private evidence: `runtime/rupeezy/account-evidence/20261010-205443-043697/summary.json`.
[Rupeezy report definitions](https://vortex.rupeezy.in/docs/latest/reports/).

## Computation Benchmark

`scripts/rupeezy_scan_benchmark.py` ran actual historical swing computations on
ten cached stocks without broker access, journal writes or order generation.
Mean computation time was 0.2507 seconds per stock. Linear serial extrapolation
to 501 stocks is 125.6 seconds, not a measured full-universe latency result.

This exposes an offline engineering issue: full recomputation cannot be assumed
to meet the 30-second entry window. Incremental/cached computation needs causal
equivalence tests, followed by a full-universe benchmark. Data-delivery latency
is a separate issue; a faster feed alone does not fix this computation cost.

Evidence: `runtime/rupeezy/offline-preparation/benchmark-20261010-205158.json`.

## Regression Verification

Full offline acceptance: **627 passed, zero failed, zero skipped**. The initial
sandboxed run passed 626 and could not bind the dashboard loopback test server;
rerunning with loopback permission passed all 627 without code changes.

Report: `runtime/rupeezy/offline-acceptance/20261010T152513825071Z/summary.json`.
Source hash: `7a9eff87e7ae381f61c51d370a86d5010468cb83ba06771245eb51c6ca3f2783`.

## Remaining Work

1. Repair recent history and validate the complete configured universe.
2. Resolve the two instrument mappings and obtain verified price-band evidence.
3. Establish actual opening cash, debt and inventory without inferring them
   from available funds or successful-but-null responses.
4. Optimize and measure full-universe scan throughput without changing rules.
5. Complete market-hours feed/reconnect checks and user-operated protective
   order lifecycle acceptance. Offline regression tests do not certify these.
