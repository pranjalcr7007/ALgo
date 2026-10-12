# External archive minute reconciliation

Script: `scripts/reconcile_indianmarkets_minutes.py`.
Source: `/Volumes/Stuff/Movies/sockdata/external/IndianMarkets_DataBackfill`.
Source is never modified. Outputs are local CSV/JSON/Markdown, not candle copies.

## Run

Default coverage is January 2021-December 2025 (the original archive ends in 2025).

```sh
.venv/bin/python scripts/reconcile_indianmarkets_minutes.py \
  --start 2021-01-01 --end 2025-12-31 \
  --out reports/indianmarkets-minute-reconciliation
```

For an already generated calendar:

```sh
.venv/bin/python scripts/reconcile_indianmarkets_minutes.py \
  --calendar reports/indianmarkets-calendar-2021-2025/market-calendar.csv \
  --out reports/indianmarkets-minute-reconciliation
```

Use `--symbols SUNPHARMA RELIANCE` for a smoke test; calendar discovery still
uses the whole archive, not only those stocks. Use `--calendar-only` to skip
OHLCV scans. Earlier archive years can be requested with `--start 2018-01-01`,
but their official holidays are not bundled and will remain evidence-labelled.

## Outputs

- `market-calendar.csv`: every requested date, classification, expected minute
  offsets, supporting symbol count and source/evidence label.
- `symbol-quality.csv`: coverage, full missing sessions, duplicates, off-minute
  timestamps, invalid OHLCV and zero volume.
- `missing-minute-ranges.csv`: missing contiguous minute ranges per stock/day;
  marks whether they fall outside the observed symbol span.
- `errors.json` and `README.md`: failures, limitations and provenance.

## What calendar verification means

Regular NSE continuous sessions are 09:15-15:30 India time: minute-start candles
09:15 through 15:29. Pre-open/closing-auction bars are not regular candles.
Official annual NSE equity holiday lists for 2021-2025 are sourced in the script.
Muhurat dates are not treated as fully closed. Their minutes and other special
sessions are inferred from cross-stock observations and explicitly unverified.
Known ad-hoc closures/amendments not loaded remain unresolved rather than hidden.
In particular, June 2023's amended Bakri Id date needs independent verification.

An absent weekday is NOT automatically a holiday. Calendar consensus cannot
detect a provider outage affecting every stock. Unresolved dates must be checked
against NSE circulars or dated bhavcopies before making strict coverage claims.
Official holiday rows conflicting with archive observations are flagged.

Calendar overrides can be supplied with `--calendar-overrides`: CSV columns
`date,kind,minute_offsets,source`, with JSON arrays of minute-of-day integers.
Use empty arrays only for verified closures. Source should link the actual NSE
circular. This permits correct multi-window special sessions without filling
the between-session break with invented expected minutes.

## Limits

Timestamp-column memory is bounded to one symbol; OHLCV is read in 65,536-row
batches. Does not load the whole archive into RAM. Before/after observed history
is still reported, NOT assumed to be pre-listing or delisted. Listing dates,
suspensions and symbol renames need separate evidence.

This reconciles candles to expected time slots, not to an independent vendor's
prices. Duplicate timestamp counts do not yet distinguish identical/conflicting
duplicate prices. Corporate-action consistency, bid/ask liquidity and full
historical calendar certification are separate follow-up checks.

Sources: https://www.nseindia.com/static/market-data/market-timings ;
https://archives.nseindia.com/content/circulars/CMTR46623.pdf ;
https://archives.nseindia.com/content/circulars/CMTR50560.pdf ;
https://archives.nseindia.com/content/circulars/CMTR54757.pdf ;
https://archives.nseindia.com/content/circulars/CMTR59722.pdf ;
https://nsearchives.nseindia.com/content/circulars/CMTR65587.pdf .
