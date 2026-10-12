# Cached Market Data Inventory

Checked on 2026-10-05 against the mounted external drive, actual file metadata, previous report metadata and strategy documentation. No backtest was resumed and no market data was modified.

Dates below are the earliest/latest observations across each folder, not proof that every instrument has continuous coverage. Counts are physical files/symbols, not a historical point-in-time index universe. Overlapping sources and caches must not be added together as unique observations. Sizes are compressed data files, excluding quarantine files and other metadata.

## Stock Candle Sources

| Location | Data available | Observed overall dates | Count / size |
| --- | --- | --- | --- |
| `/Volumes/Stuff/Movies/sockdata/external/IndianMarkets_DataBackfill` | GitHub raw stock minute OHLCV; one Parquet per symbol, Date/Open/High/Low/Close/Volume columns | 2018-01-01 to 2025-12-31 | 465 symbols; 282,514,703 rows; 4.64 GiB |
| `/Users/pranjal007/Documents/ChatGPT/ALgo/data/fyers/candles` | FYERS stock minute OHLCV; symbol/YYYY-MM.parquet | 2023-05-02 to 2026-09-25 | 500 symbols; 145,495,821 rows; 2.84 GiB |
| `/Users/pranjal007/Documents/ChatGPT/ALgo/data/fyers/history-gapfill-2021-2026` | Additional FYERS histories for stocks missing from older sources; includes warmup | 2019-07-01 to 2026-08-31 | 33 symbols; 1,115 monthly files; 8,210,179 rows; 0.15 GiB |
| `/Users/pranjal007/Documents/ChatGPT/ALgo/data/indianmarkets/candles` | Converted subset of GitHub minutes used for the earlier bull-market test | 2023-11-01 to 2024-11-29 | 424 symbols; 41,535,766 rows; 0.89 GiB |
| `/Users/pranjal007/Documents/ChatGPT/ALgo/data/indianmarkets/sample-candles` | Two converted stock samples | 2023-11-01 to 2024-11-29 | 2 symbols; 199,162 rows |

The 2021-2026 source combination is **external GitHub + original local FYERS + historical FYERS gap-fill**, not just the local FYERS candles folder. Newer FYERS duplicate timestamps take precedence in the current loader. No interpolation is used.

Latest combined audit for 2021-01-01 through 2026-08-31: 496/500 stocks meet 90% raw minute coverage after their first observed date; 371/500 meet 90% across the full date range. Aggregate raw minute coverage is 86.55% for the full range, or 99.64% after observed starts. These numbers precede invalid-candle quarantine and do not certify corporate-action adjustments or listing dates.

Audit locations:
- `/Users/pranjal007/Documents/ChatGPT/ALgo/reports/history-90pct-2021-2026/stock-dq.csv`
- `/Users/pranjal007/Documents/ChatGPT/ALgo/reports/complete-history-2021-2026/stock-dq.csv`
- `/Users/pranjal007/Documents/ChatGPT/ALgo/reports/history-496-2021-2026/universe.csv`
- `/Users/pranjal007/Documents/ChatGPT/ALgo/scripts/select_complete_history.py`

## ETF Data

| Location | Contents | Overall dates |
| --- | --- | --- |
| `/Users/pranjal007/Documents/ChatGPT/ALgo/data/fyers/etf_momentum_daily` | Original daily OHLCV, 54 ETF files plus NIFTY500 benchmark; 56,202 rows | 2019-11-28 to 2026-08-31 |
| `/Users/pranjal007/Documents/ChatGPT/ALgo/data/fyers/etf_momentum_snapshots/2026-10-03-repair-network` | Frozen repaired daily snapshot; 54 ETFs plus benchmark; 56,202 rows; current runner input | 2019-11-28 to 2026-08-31 |
| `/Users/pranjal007/Documents/ChatGPT/ALgo/data/fyers/etf_momentum_snapshots/2026-10-03-repair` | Earlier partial repair snapshot; 4 daily files | 2019-11-28 to 2026-08-31 |
| `/Users/pranjal007/Documents/ChatGPT/ALgo/data/external/yahoo-etf-reconciliation-2026-10-03` | 11 alternate daily price files for cross-checking; not a complete ETF universe | 2019-11-28 to 2026-08-31 |
| `/Users/pranjal007/Documents/ChatGPT/ALgo/data/external/nse-etf-reconciliation-2026-10-03` | Selected official bhavcopy CSVs/ZIPs and gap/calendar evidence; not continuous candle history | Selected dates |

ETF file layout is SYMBOL/daily.csv. Histories start on instrument-specific dates; the earliest date above may belong to the benchmark. Of the 54 ETF candidates, 46 qualified under the recent runner's screening. These caches are daily, not verified minute-level ETF execution data.

## Index, Futures and Options

| Location | Contents | Overall dates |
| --- | --- | --- |
| `/Users/pranjal007/Documents/ChatGPT/ALgo/data/fyers/ema5-indices` | NIFTY50 and BANKNIFTY minute candles; 8 monthly files, 59,250 rows | 2026-03-02 to 2026-06-30 |
| `/Users/pranjal007/Documents/ChatGPT/ALgo/data/fyers/ema5-expired-futures` | Six expired Nifty/BankNifty futures files; 90,747 rows, excluding invalid files | 2026-03-25 to 2026-06-30 |
| `/Users/pranjal007/Documents/ChatGPT/ALgo/data/external/tactical-hedge-2024/contracts` | 269 selected NIFTY put-contract daily histories; 14,979 rows | 2023-05-02 to 2026-08-24 |
| `/Users/pranjal007/Documents/ChatGPT/ALgo/data/external/tactical-hedge-2024/benchmarks` | Daily hedge research benchmarks plus auxiliary CSVs | 2022-01-03 to 2026-08-31 across dated CSVs |
| `/Users/pranjal007/Documents/ChatGPT/ALgo/data/external/nse-hedge-2024` | Monthly contract discovery, selected option/futures histories and signal-date evidence | 2024-01-01 to 2024-12-26 across dated CSVs |
| `/Users/pranjal007/Documents/ChatGPT/ALgo/data/external/nse-hedge-pilot-nov2024` | Four pilot daily contract histories | 2024-11-01 to 2024-11-27 |
| `/Users/pranjal007/Documents/ChatGPT/ALgo/data/external/nse-derivatives-probe-2026-10-03` | Small availability/probe samples, not a backtesting universe | 2024-11-25 to 2024-11-28 across dated CSVs |

The tactical directory name is misleading: it includes data beyond 2024. Selected contract caches do NOT provide every strike/expiry, continuous options chains, historical bid/ask or minute execution observations. The older ETF NIFTY500 daily benchmark does not substitute for NIFTY50 or BANKNIFTY minute/futures prices.

## Prepared Backtest Caches

These contain OHLCV plus strategy-specific buy/exit flags and hourly features. They are derived from source candles and do not extend source history merely because a report requested an earlier start. Reusing old signal flags for a different strategy is unsafe. Confirm matching data, parameters, date window and quarantine behavior before reusing complete preparations.

| Location | Actual stored dates | Files / size |
| --- | --- | --- |
| `/Users/pranjal007/Documents/ChatGPT/ALgo/reports/full/execution/quality_reversion` | 2023-05-02 to 2026-09-01 | 500 stock files; 3.65 GiB |
| `/Users/pranjal007/Documents/ChatGPT/ALgo/reports/latest/execution` | 2023-11-01 to 2024-10-31 | 459 stock files; 1.08 GiB |
| `/Users/pranjal007/Documents/ChatGPT/ALgo/reports/nifty500-support-only-jun2024-sep2026-v1/execution` | 2024-06-03 to 2026-09-25 | 500 stock files; 2.65 GiB |
| `/Users/pranjal007/Documents/ChatGPT/ALgo/reports/nifty50-sr-exits-jun2024-sep2026-v1/execution` | 2024-06-03 to 2026-09-25 | 34 stored files; 0.14 GiB |
| `/Users/pranjal007/Documents/ChatGPT/ALgo/reports/zerodha-2atr-90pct-2021-aug2026-v1/execution` | 2021-01-01 to 2026-08-31 | 74 stock files; 0.55 GiB |
| `/Volumes/Stuff/Movies/sockdata/reports/zerodha-2atr-496-2021-aug2026-v1/execution` | 2021-01-01 to 2026-08-31 | 239 completed stock preparations; 2.89 GiB; run interrupted, no final portfolio result |
| `/Users/pranjal007/Documents/ChatGPT/ALgo/reports/zerodha-2atr-496-2021-aug2026-v1/execution` | 2021-01-01 to 2026-08-31 | 1 preparation from the abandoned low-disk-space local attempt |

The report named full requested 2022-10-01, but its actual stored execution bars start 2023-05-02. The report named latest contains a historical 2023-2024 window, not necessarily the latest market data. Support-zone CSVs, stretch features, preparations and decisions are companion derived files in each report root. `/Users/pranjal007/Documents/ChatGPT/ALgo/data/engulfing-zone-candidates` is another strategy-specific candidate cache, not an independent candle provider.

## Fundamentals and Reference Data

- `/Users/pranjal007/Documents/ChatGPT/ALgo/data/screener_historical_quarters.csv`: 6,360 rows, 500 symbols; available_date spans 2020-08-29 to 2026-08-29. Contains selected 2020 quarters and March2023-June2026 quarters, not continuous 2021-2022 history. Modeled availability dates are not verified release timestamps. This is the quarterly file referenced by the current swing runner.
- `/Users/pranjal007/Documents/ChatGPT/ALgo/data/fundamentals/quarterly_filings.csv`: 38,385 filing rows, 457 symbols. Actual quarter_end range 2007-03-31 to 2024-12-31; published_at range 2007-07-03 to 2025-03-25. The current file does not itself supply 2025-2026 quarters. Counts include filings, not necessarily unique usable symbol-quarters. Schema is alongside the CSV.
- `/Users/pranjal007/Documents/ChatGPT/ALgo/data/fundamentals/index_membership.csv`: 528 rows/symbols with effective dates/confidence; not independently certified point-in-time membership history.
- `/Users/pranjal007/Documents/ChatGPT/ALgo/data/fundamentals/corporate_actions.csv`: 1,543 rows, 364 symbols; parseable ex_dates from 2005-06-23 to 2026-10-01, with six unparseable dates. Not proof that price adjustments are consistent.
- `/Users/pranjal007/Documents/ChatGPT/ALgo/data/nifty500_advanced.csv`: latest fundamental snapshot, 500 rows; not historical screening data. Schema: nifty500_advanced.schema.json alongside it.
- `/Users/pranjal007/Documents/ChatGPT/ALgo/data/fyers/universe.csv`: current symbol mapping, including the placeholder handled separately by the runner; not candles or a historical membership ledger.
- `/Users/pranjal007/Downloads/Zerodha - Approved Securities for MTF.csv` and `/Users/pranjal007/Downloads/Pay Later (MTF).csv`: supplied broker funding snapshots, not historical prices or date-varying margin records.

## Inventory Reproduction

`/Users/pranjal007/Documents/ChatGPT/ALgo/scripts/inventory_cached_data.py` reads Parquet timestamp statistics and dated CSV columns. The per-file inventory, counts, sizes and errors are saved in `/Users/pranjal007/Documents/ChatGPT/ALgo/docs/cached-data-inventory-2026-10-05.json`. This checks existence and observed bounds, not a new full data-quality certification. It intentionally omits credentials, quarantine datasets and date-free reference CSVs from candle counts.

To rebuild the inventory only:

```sh
.venv/bin/python scripts/inventory_cached_data.py
```

Keep source candles separate from report caches. The halted backtest remains stopped.
