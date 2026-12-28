# Quarterly results file

The swing strategy's results check blocks a buy unless the last four quarters were profitable and the latest quarter's sales and profit beat the same quarter a year earlier (`nifty_strategy/fundamental_screen.py`). The file it reads was lost in December 2026. `scripts/build_quarterly_results.py` rebuilds it from NSE's own list of company filings.

## Build and refresh

```
python scripts/build_quarterly_results.py --out data/fundamentals/quarterly_results.csv
python scripts/build_quarterly_results.py --out data/fundamentals/quarterly_results.csv --update
```

The first run downloads about 1,000 lists and 12,000 filings and takes 20 to 40 minutes. `--update` asks only for filings published since the last run. Downloads are kept in `data/fundamentals/nse-filings`, and `--offline` rebuilds the CSV from them. It needs `www.nseindia.in` (NSE's current address), `nsearchives.nseindia.com` and `www.screener.in`.

The backtests and paper trading read `data/canonical/fundamentals/screener_historical_quarters.csv`. Copying the file there switches the check on. `load_quarters` recognises this format by its `published_at` column, so no code changes are needed.

## What a row means

- One row per filing, standalone results, three months, in Rs crore. A correction is a separate row with its own time.
- `published_at` is the later of the times NSE gives for the filing, in IST. A backtest cannot see a result before then.
- `figure_source` is `filing`, `year_sum` (NSE has no usable file, so the quarter is worked out from the year-to-date figure of a later filing) or `screener` (insurers and other gaps).
- `date_source` is `nse`, `nse_later_filing` or `estimated` (quarter end + 60 days).
- `quarterly_results_skipped.csv` lists every filing left out, the reason, and whether another row covers that quarter.

## Limits

- Figures are as first published. After a merger or demerger, the year-on-year comparison can use a different business on each side, because the old quarter is not restated.
- Insurers have no usable figures at NSE before 2025, so they start when Screener's page does, about September 2023.
- The stock list is today's Nifty 500. Companies that dropped out are not included.
- The original file dated every result at quarter end + 60 days and mostly began in June 2023. Backtests with this file will therefore differ from the October 2026 ones.
