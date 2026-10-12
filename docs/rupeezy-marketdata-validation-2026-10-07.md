# Rupeezy data validation: 2026-10-07

Read-only account authentication and reusable private session succeeded. No orders
were sent; production config remains paper mode with live_enabled=false.

All new downloads are isolated at:
`/Volumes/Stuff/Movies/sockdata/external/Rupeezy_DataBackfill`.
Existing FYERS, Yahoo, IndianMarkets and derivative archives were not changed.

## Corrected live-feed test

Run: `live/20261007-175736-248922/summary.json`, 15 seconds after market close.

| Measurement | Result |
| --- | --- |
| Subscribed stock symbols | 500 |
| Subscribed genuine ETFs | 54 |
| Instruments with a received snapshot | 554 |
| Records received / written | 554 / 554 |
| Queue drops / unknown instruments / malformed records | 0 / 0 / 0 |
| Runtime connection errors / reconnects | 0 / 0 |
| Normal close handshake | Confirmed, code 1000 |
| Local SDK decode/callback p95 | 0.0564 ms |
| Local persistence-que ue wait p95 | 6.6075 ms |

These are after-hours snapshots, not moving live-market prices. Broker update ages
were hours old. The local measurements are NOT network latency or a market-hours
capacity/reliability guarantee. A longer open-session test remains necessary.

Instrument QA caught an index/ETF classification error: NIFTY500 resolved to
EQIDX, so its downloaded candles were moved to reference-indices/, not retained
as ETF history. MNC has both an ETF and an index sharing a symbol. Filtering
instrument_name=EQUITIES resolves the genuine MNC ETF (ISIN INF174KA1JF2).
DUMMYHEG remains unmapped; HFCL BE-series is data-only, not a permission to trade.

## Historical pilot

All 40 monthly windows were queried for RELIANCE, NIFTYBEES and MNC. The first
two returned nonempty data in every month. MNC returned no data before March
2024; that observation is not independently verified listing-history evidence.

Every one of the 554 mapped cash instruments was queried for May 2023:

| Kind | Nonempty retained valid data | No data returned | Total queried |
| --- | ---: | ---: | ---: |
| Stocks | 428 | 72 | 500 |
| ETFs | 28 | 26 | 54 |

The requested full universe/date backfill is NOT complete. Only 671 of the
planned 22,160 instrument-months have metadata so far. This is query progress,
not minute coverage. No-data months can reflect IPO dates, renames, identifier
problems, archive limitations or missing data; they have not all been resolved.

Aggregate cash-history structural QA:

- 4,539,404 retained valid rows across 564 nonempty monthly chunks.
- 107 monthly no-data responses (includes the May and three-symbol probes).
- Valid data span: 2023-05-02 09:15 IST to 2026-08-31 15:29 IST; this does not
  mean every instrument or intervening date is covered.
- 278 invalid OHLC bars quarantined, not repaired or silently retained.
- 45,273 missing minutes inside observed daily first/last candle bounds.
- Zero checksum failures and zero missing files for successful chunks.
- Cash Parquet files, including quarantine: 62,466,015 bytes.

These gap counts exclude missing session edges and entirely absent sessions.
They are not all necessarily data errors: thin trading, halts or special
sessions can produce legitimate missing candles. Exchange/listing calendars,
corporate actions and historical symbol/ISIN continuity remain unverified.
Do not use these provisional files to claim an accurate production backtest.

Source-local details: `history-quality.csv`, `history-quality-summary.json`,
and each monthly JSON/quarantine file. Re-run the `qa` mode after further downloads.

## Derivative capability check

Separate directory: `derivative-probe/`. Ten August 2026 requests were made:

- Four archived candidate names (two Nifty options, one Sensex option, one Nifty
  future) returned no_data.
- Current Nifty/Bank Nifty October and November futures returned 11,312 minute
  OHLCV rows in total. Current December futures returned no_data for August.
- No HTTP failures occurred in this probe.

This does NOT establish a complete expired-contract archive. Archived FYERS
names are candidates, not independently verified Rupeezy historic identifiers.
Do not substitute current broker tokens for expired instruments. Broker archive
entitlement and a historical contract catalog are still required. Full historical
OI, IV, Greeks and order-book depth have not been retrieved.

## Session and next steps

`runtime/rupeezy/session.local.json` and the rate-coordination file are owner-only
(0600) and Git-ignored. Collector runs reuse the verified token. Its locally
decoded expiry claim is 2026-10-08 08:00 IST, not independently signature-verified
or guaranteed against earlier revocation. Interactive login is still required
when the broker expires or revokes it; not for every collector command.

Run the resumable full cash-history command in `docs/rupeezy-marketdata.md`.
The remaining multi-hour backfill was not left running by this validation turn.
An initial feed's abrupt shutdown was corrected; the final test confirmed a
normal handshake. No evidence of market-hours feed stability is claimed yet.

Verification: 320 tests passed. Latest strategy rules and production orders were
not enabled or changed.

Official references:

- https://vortex.rupeezy.in/docs/latest/historical/
- https://vortex.rupeezy.in/docs/latest/feed/
- https://vortex.rupeezy.in/docs/latest/instrument-list/
- https://github.com/RupeezyTech/pyvortex
