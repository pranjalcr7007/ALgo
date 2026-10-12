# Market data inventory and quality audit

Audited locally: 2026-10-05T19:06:59.

## Scope and interpretation

- Market-data files were read; credentials and authentication files were not read.
- Source date bounds are the UNION of files, not complete coverage for every symbol.
- Sources and repair snapshots overlap. Do not add row counts to estimate unique coverage.
- External archive paths may be readable despite the drive not appearing in /Volumes listing. External archives have metadata-only checks; row-level QA is deferred.
- Minute gaps count missing slots on observed weekday sessions against 09:15-15:29 (375 minutes). Special sessions can legitimately differ.
- Entirely absent sessions, holidays, listing dates and month-boundary duplicates are not resolved by this file-level audit.
- A price jump above 25% is a review flag, not proof of a bad candle. Corporate actions must be reconciled.
- Zero prices in illiquid option records are flagged; they must not be treated as executable fills.
- Cached execution data is derived, not an independent source. Daily ETFs/options cannot validate minute fills.
- Repeated timestamps in multi-contract derivatives files or multi-symbol reconciliation files are NOT proof of duplicate records. Contract/symbol identity must be included in a subsequent duplicate audit.
- Price jump counts in multi-contract files are exploratory only: sorting different contracts together can create artificial jumps. No option-chain-wide jump conclusion follows from these counts.
- Quarantine files with excluded/invalid in their names are omitted from usable candle counts, not declared clean. Field presence and volume values do not independently prove executable liquidity.

## Coverage by source

### Working strategy interpretation

- External original minute archive: 465 stock files, union 2018-2025; metadata inspected, full row QA pending.
- External 496-stock execution archive: union January 2021-August 2026, but derived and marked as an interrupted preparation attempt. Its presence does not certify a completed backtest or raw-data completeness.
- Main local FYERS minute archive: 500 symbols, union May 2023-September 2026; 33-symbol older gap-fill source is separate.
- Daily ETF folders contain 55 symbol/benchmark files, not 55 verified tradable ETFs. The last tested strategy accepted 43 of 49 ETF candidates and 484 of 500 stocks for its May 2023-August 2026 window.
- Latest strategy-specific decisions: `reports/qa-stretch-2atr-4x-rate14-2023-2026-v1/stock-qa.csv` and `etf-qa.csv`. These are prior-window decisions, not blanket approval for 2021 onward.
- Index minutes currently cover March-June 2026; six expired-futures files cover parts of March-June 2026, not a continuous multi-year futures history.
- 269 tactical option-contract files contain daily OHLCV/OI/lot fields. They are selected contracts, not every strike/expiry. No minute option execution, bid/ask, historical delta or IV coverage is certified by this audit.
- No Rupeezy candles have been downloaded yet; account activation is still blocking SSO.

| Source | Symbols/contracts | Files | First observed | Last observed | Rows | Read errors |
| --- | ---: | ---: | --- | --- | ---: | ---: |
| GitHub stock source | 465 | 465 | 2018-01-01 09:15:00+05:30 | 2025-12-31 15:29:00+05:30 | 282,514,703 | 0 |
| FYERS stock source | 500 | 18923 | 2023-05-02 09:15:00+05:30 | 2026-09-25 15:29:00+05:30 | 145,495,821 | 0 |
| FYERS historical gap-fill | 33 | 1115 | 2019-07-01 09:15:00+05:30 | 2026-08-31 15:29:00+05:30 | 8,210,179 | 0 |
| Converted GitHub bull-period candles | 424 | 5432 | 2023-11-01 09:15:00+05:30 | 2024-11-29 15:29:00+05:30 | 41,535,766 | 0 |
| Converted samples | 2 | 26 | 2023-11-01 09:15:00+05:30 | 2024-11-29 15:29:00+05:30 | 199,162 | 0 |
| Original ETF daily source | 55 | 55 | 2019-11-28 00:00:00+05:30 | 2026-08-31 00:00:00+05:30 | 56,202 | 0 |
| ETF repair snapshot | 4 | 4 | 2019-11-28 00:00:00+05:30 | 2026-08-31 00:00:00+05:30 | 5,706 | 0 |
| ETF repaired network snapshot | 55 | 55 | 2019-11-28 00:00:00+05:30 | 2026-08-31 00:00:00+05:30 | 56,202 | 0 |
| FYERS index minutes | 2 | 8 | 2026-03-02 09:15:00+05:30 | 2026-06-30 15:29:00+05:30 | 59,250 | 0 |
| FYERS expired futures | 6 | 6 | 2026-03-25 09:15:00+05:30 | 2026-06-30 15:29:00+05:30 | 90,747 | 0 |
| Tactical option contracts | 269 | 269 | 2023-05-02 00:00:00+05:30 | 2026-08-24 00:00:00+05:30 | 14,979 | 0 |
| Tactical benchmarks | 12 | 12 | 2022-01-03 00:00:00+05:30 | 2026-08-31 00:00:00+05:30 | 4,612 | 0 |
| Monthly hedge downloads | 5 | 54 | 2024-01-01 00:00:00+05:30 | 2024-12-26 00:00:00+05:30 | 9,931 | 0 |
| Hedge pilot downloads | 4 | 4 | 2024-11-01 00:00:00+05:30 | 2024-11-27 00:00:00+05:30 | 59 | 0 |
| NSE ETF cross-checks | 1 | 1 | 2019-11-28 00:00:00+05:30 | 2023-12-19 00:00:00+05:30 | 8 | 0 |
| Yahoo ETF cross-checks | 11 | 11 | 2019-11-28 00:00:00+05:30 | 2026-08-31 00:00:00+05:30 | 13,769 | 0 |
| Derivatives availability probe | 3 | 3 | 2024-11-25 00:00:00+05:30 | 2024-11-28 00:00:00+05:30 | 11 | 0 |
| Original full swing prepared cache | 0 | 0 | unavailable | unavailable | 0 | 0 |
| Latest prepared swing cache | 0 | 0 | unavailable | unavailable | 0 | 0 |
| June2024 swing prepared cache | 0 | 0 | unavailable | unavailable | 0 | 0 |
| Nifty50 prepared cache | 0 | 0 | unavailable | unavailable | 0 | 0 |
| Completed 74-stock prepared cache | 0 | 0 | unavailable | unavailable | 0 | 0 |
| Interrupted 496-stock local attempt | 0 | 0 | unavailable | unavailable | 0 | 0 |
| Interrupted 496-stock external attempt | 496 | 496 | 2021-01-01 09:15:00+05:30 | 2026-08-31 15:29:00+05:30 | 224,591,446 | 0 |
| FYERS recent repair | 28 | 346 | 2023-05-02 09:15:00+05:30 | 2026-09-01 15:29:00+05:30 | 2,435,604 | 0 |
| Yahoo stretch evidence | 13 | 13 | 2019-11-01 00:00:00+05:30 | 2026-08-31 00:00:00+05:30 | 19,688 | 0 |
| GitHub original local sample | 2 | 2 | 2018-01-01 09:15:00+05:30 | 2025-12-31 15:29:00+05:30 | 1,499,951 | 0 |
| Current prepared swing cache (derived) | 106 | 106 | 2023-05-02 09:15:00+05:30 | 2026-08-31 15:29:00+05:30 | 31,837,685 | 0 |

## Row-level findings

| Source | Invalid OHLC | Bad volume | Zero volume | Duplicate timestamps | Short sessions | Missing minute slots | Jump flags |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| GitHub stock source | not audited | not audited | not audited | not audited | not audited | not audited | not audited |
| FYERS stock source | 0 | 0 | 3243328 | 0 | 6165 | 196416 | 14 |
| FYERS historical gap-fill | 0 | 0 | 1062335 | 0 | 5049 | 290444 | 1 |
| Converted GitHub bull-period candles | 0 | 0 | 589094 | 0 | 1935 | 3111 | 6 |
| Converted samples | 0 | 0 | 0 | 0 | 8 | 8 | 1 |
| Original ETF daily source | 0 | 0 | 2872 | 0 | 0 | 0 | 10 |
| ETF repair snapshot | 0 | 0 | 0 | 0 | 0 | 0 | 2 |
| ETF repaired network snapshot | 0 | 0 | 2872 | 0 | 0 | 0 | 10 |
| FYERS index minutes | 0 | 0 | 9 | 0 | 0 | 0 | 0 |
| FYERS expired futures | 8 | 0 | 3831 | 0 | 2 | 3 | 0 |
| Tactical option contracts | 2230 | 87 | 2143 | 72 | 0 | 0 | 4515 |
| Tactical benchmarks | 0 | 0 | 4612 | 0 | 0 | 0 | 14 |
| Monthly hedge downloads | 4141 | 0 | 0 | 9005 | 0 | 0 | 370 |
| Hedge pilot downloads | 0 | 0 | 0 | 0 | 0 | 0 | 29 |
| NSE ETF cross-checks | 4 | 0 | 0 | 3 | 0 | 0 | 3 |
| Yahoo ETF cross-checks | 0 | 0 | 294 | 0 | 0 | 0 | 2 |
| Derivatives availability probe | 0 | 0 | 0 | 0 | 0 | 0 | 5 |
| Interrupted 496-stock external attempt | not audited | not audited | not audited | not audited | not audited | not audited | not audited |
| FYERS recent repair | 0 | 0 | 15041 | 0 | 97 | 2886 | 10 |
| Yahoo stretch evidence | 0 | 0 | 370 | 0 | 0 | 0 | 2 |
| GitHub original local sample | 489 | 0 | 66 | 19500 | 3940 | 1300361 | 1 |
| Current prepared swing cache (derived) | 0 | 0 | 123871 | 0 | 526 | 1315 | 3 |

## Paths and derivatives fields

### GitHub stock source
- Path: `/Volumes/Stuff/Movies/sockdata/external/IndianMarkets_DataBackfill`
- Exists: True; row-level quality and field-presence checks deferred (metadata only).
- Ignored non-candle files: 0; inspect JSON for details.

### FYERS stock source
- Path: `/Users/pranjal007/Documents/ChatGPT/ALgo/data/fyers/candles`
- Exists: True; files with volume: 18923; open interest: 0; lot size: 0.
- Ignored non-candle files: 0; inspect JSON for details.

### FYERS historical gap-fill
- Path: `/Users/pranjal007/Documents/ChatGPT/ALgo/data/fyers/history-gapfill-2021-2026`
- Exists: True; files with volume: 1115; open interest: 0; lot size: 0.
- Ignored non-candle files: 0; inspect JSON for details.

### Converted GitHub bull-period candles
- Path: `/Users/pranjal007/Documents/ChatGPT/ALgo/data/indianmarkets/candles`
- Exists: True; files with volume: 5432; open interest: 0; lot size: 0.
- Ignored non-candle files: 0; inspect JSON for details.

### Converted samples
- Path: `/Users/pranjal007/Documents/ChatGPT/ALgo/data/indianmarkets/sample-candles`
- Exists: True; files with volume: 26; open interest: 0; lot size: 0.
- Ignored non-candle files: 0; inspect JSON for details.

### Original ETF daily source
- Path: `/Users/pranjal007/Documents/ChatGPT/ALgo/data/fyers/etf_momentum_daily`
- Exists: True; files with volume: 55; open interest: 0; lot size: 0.
- Ignored non-candle files: 0; inspect JSON for details.

### ETF repair snapshot
- Path: `/Users/pranjal007/Documents/ChatGPT/ALgo/data/fyers/etf_momentum_snapshots/2026-10-03-repair`
- Exists: True; files with volume: 4; open interest: 0; lot size: 0.
- Ignored non-candle files: 0; inspect JSON for details.

### ETF repaired network snapshot
- Path: `/Users/pranjal007/Documents/ChatGPT/ALgo/data/fyers/etf_momentum_snapshots/2026-10-03-repair-network`
- Exists: True; files with volume: 55; open interest: 0; lot size: 0.
- Ignored non-candle files: 0; inspect JSON for details.

### FYERS index minutes
- Path: `/Users/pranjal007/Documents/ChatGPT/ALgo/data/fyers/ema5-indices`
- Exists: True; files with volume: 8; open interest: 0; lot size: 0.
- Ignored non-candle files: 0; inspect JSON for details.

### FYERS expired futures
- Path: `/Users/pranjal007/Documents/ChatGPT/ALgo/data/fyers/ema5-expired-futures`
- Exists: True; files with volume: 6; open interest: 0; lot size: 0.
- Ignored non-candle files: 0; inspect JSON for details.

### Tactical option contracts
- Path: `/Users/pranjal007/Documents/ChatGPT/ALgo/data/external/tactical-hedge-2024/contracts`
- Exists: True; files with volume: 269; open interest: 269; lot size: 269.
- Ignored non-candle files: 0; inspect JSON for details.

### Tactical benchmarks
- Path: `/Users/pranjal007/Documents/ChatGPT/ALgo/data/external/tactical-hedge-2024/benchmarks`
- Exists: True; files with volume: 12; open interest: 0; lot size: 0.
- Ignored non-candle files: 0; inspect JSON for details.

### Monthly hedge downloads
- Path: `/Users/pranjal007/Documents/ChatGPT/ALgo/data/external/nse-hedge-2024`
- Exists: True; files with volume: 48; open interest: 48; lot size: 48.
- Ignored non-candle files: 10; inspect JSON for details.

### Hedge pilot downloads
- Path: `/Users/pranjal007/Documents/ChatGPT/ALgo/data/external/nse-hedge-pilot-nov2024`
- Exists: True; files with volume: 4; open interest: 4; lot size: 4.
- Ignored non-candle files: 0; inspect JSON for details.

### NSE ETF cross-checks
- Path: `/Users/pranjal007/Documents/ChatGPT/ALgo/data/external/nse-etf-reconciliation-2026-10-03`
- Exists: True; files with volume: 0; open interest: 0; lot size: 0.
- Ignored non-candle files: 14; inspect JSON for details.

### Yahoo ETF cross-checks
- Path: `/Users/pranjal007/Documents/ChatGPT/ALgo/data/external/yahoo-etf-reconciliation-2026-10-03`
- Exists: True; files with volume: 5; open interest: 0; lot size: 0.
- Ignored non-candle files: 0; inspect JSON for details.

### Derivatives availability probe
- Path: `/Users/pranjal007/Documents/ChatGPT/ALgo/data/external/nse-derivatives-probe-2026-10-03`
- Exists: True; files with volume: 3; open interest: 3; lot size: 3.
- Ignored non-candle files: 0; inspect JSON for details.

### Original full swing prepared cache
- Path: `/Users/pranjal007/Documents/ChatGPT/ALgo/reports/full/execution`
- Exists: False; files with volume: 0; open interest: 0; lot size: 0.
- Ignored non-candle files: 0; inspect JSON for details.

### Latest prepared swing cache
- Path: `/Users/pranjal007/Documents/ChatGPT/ALgo/reports/latest/execution`
- Exists: False; files with volume: 0; open interest: 0; lot size: 0.
- Ignored non-candle files: 0; inspect JSON for details.

### June2024 swing prepared cache
- Path: `/Users/pranjal007/Documents/ChatGPT/ALgo/reports/nifty500-support-only-jun2024-sep2026-v1/execution`
- Exists: False; files with volume: 0; open interest: 0; lot size: 0.
- Ignored non-candle files: 0; inspect JSON for details.

### Nifty50 prepared cache
- Path: `/Users/pranjal007/Documents/ChatGPT/ALgo/reports/nifty50-sr-exits-jun2024-sep2026-v1/execution`
- Exists: False; files with volume: 0; open interest: 0; lot size: 0.
- Ignored non-candle files: 0; inspect JSON for details.

### Completed 74-stock prepared cache
- Path: `/Users/pranjal007/Documents/ChatGPT/ALgo/reports/zerodha-2atr-90pct-2021-aug2026-v1/execution`
- Exists: False; files with volume: 0; open interest: 0; lot size: 0.
- Ignored non-candle files: 0; inspect JSON for details.

### Interrupted 496-stock local attempt
- Path: `/Users/pranjal007/Documents/ChatGPT/ALgo/reports/zerodha-2atr-496-2021-aug2026-v1/execution`
- Exists: False; files with volume: 0; open interest: 0; lot size: 0.
- Ignored non-candle files: 0; inspect JSON for details.

### Interrupted 496-stock external attempt
- Path: `/Volumes/Stuff/Movies/sockdata/reports/zerodha-2atr-496-2021-aug2026-v1/execution`
- Exists: True; row-level quality and field-presence checks deferred (metadata only).
- Ignored non-candle files: 0; inspect JSON for details.

### FYERS recent repair
- Path: `/Users/pranjal007/Documents/ChatGPT/ALgo/data/fyers/stretch-repair-2026-10-05`
- Exists: True; files with volume: 346; open interest: 0; lot size: 0.
- Ignored non-candle files: 0; inspect JSON for details.

### Yahoo stretch evidence
- Path: `/Users/pranjal007/Documents/ChatGPT/ALgo/data/external/stretch-yahoo-evidence-2026-10-05`
- Exists: True; files with volume: 13; open interest: 0; lot size: 0.
- Ignored non-candle files: 0; inspect JSON for details.

### GitHub original local sample
- Path: `/Users/pranjal007/Documents/ChatGPT/ALgo/data/external/indianmarkets_sample`
- Exists: True; files with volume: 2; open interest: 0; lot size: 0.
- Ignored non-candle files: 0; inspect JSON for details.

### Current prepared swing cache (derived)
- Path: `/Users/pranjal007/Documents/ChatGPT/ALgo/reports/qa-stretch-2atr-4x-rate14-2023-2026-v1/execution`
- Exists: True; files with volume: 106; open interest: 0; lot size: 0.
- Ignored non-candle files: 0; inspect JSON for details.

## Fundamental and reference files

- `/Users/pranjal007/Documents/ChatGPT/ALgo/data/fundamentals_matrix.csv`: 5 rows; columns: Symbol, Sector, Industry, MarketCap_Cr, PE_Ratio, Forward_PE, PB_Ratio, ROE_pct, Debt_To_Equity, Profit_Margin_pct, Operating_Margin_pct, Total_Revenue_Cr, Net_Income_Cr; null cells: 1; date labels: none.
- `/Users/pranjal007/Documents/ChatGPT/ALgo/data/historical_fundamentals.csv`: 32 rows; columns: symbol, report_date, period_type, Debt_to_Equity, Current_Ratio, OPM_%, CFO_Cr, FCF_Cr; null cells: 69; date labels: report_date: 2022-03-31 to 2026-06-30.
- `/Users/pranjal007/Documents/ChatGPT/ALgo/data/nifty500_advanced.csv`: 500 rows; columns: symbol, market_cap, current_price, high___low, stock_p_e, book_value, dividend_yield, roce, roe, face_value, Debt_to_Equity, Current_Ratio, 5Y_Sales_Growth_%, 5Y_Profit_Growth_%, OPM_%, CFO_Cr, FCF_Cr, EV_EBITDA; null cells: 260; date labels: none.
- `/Users/pranjal007/Documents/ChatGPT/ALgo/data/nifty500_enriched.csv`: 5 rows; columns: symbol, market_cap, current_price, high___low, stock_p_e, book_value, dividend_yield, roce, roe, face_value, Debt_to_Equity, Current_Ratio, 5Y_Sales_Growth_%, 5Y_Profit_Growth_%, OPM_%, CFO_Cr, FCF_Cr, EV_EBITDA; null cells: 0; date labels: none.
- `/Users/pranjal007/Documents/ChatGPT/ALgo/data/nifty500_screener.csv`: 500 rows; columns: symbol, market_cap, current_price, high___low, stock_p_e, book_value, dividend_yield, roce, roe, face_value; null cells: 19; date labels: none.
- `/Users/pranjal007/Documents/ChatGPT/ALgo/data/nifty50_screener.csv`: 50 rows; columns: symbol, market_cap, current_price, high___low, stock_p_e, book_value, dividend_yield, roce, roe, face_value; null cells: 1; date labels: none.
- `/Users/pranjal007/Documents/ChatGPT/ALgo/data/screener_fundamentals.csv`: 4 rows; columns: Symbol, Market Cap, Current Price, High / Low, Stock P/E, Book Value, Dividend Yield, ROCE, ROE, Face Value; null cells: 0; date labels: none.
- `/Users/pranjal007/Documents/ChatGPT/ALgo/data/screener_historical_quarters.csv`: 6,360 rows; columns: symbol, quarter, sales, opm_pct, net_profit, eps, available_date; null cells: 62; date labels: quarter: Dec 2023 to Sep 2025; available_date: 2020-08-29 to 2026-08-29.
- `/Users/pranjal007/Documents/ChatGPT/ALgo/data/fundamentals/corporate_actions.csv`: 1,543 rows; columns: isin, symbol, action_type, ex_date, ratio_or_cash_amount, source_url; null cells: 0; date labels: ex_date: - to 2026-10-01.
- `/Users/pranjal007/Documents/ChatGPT/ALgo/data/fundamentals/index_membership.csv`: 528 rows; columns: isin, symbol, effective_from, effective_to, confidence, source_url; null cells: 528; date labels: none.
- `/Users/pranjal007/Documents/ChatGPT/ALgo/data/fundamentals/quarterly_filings.csv`: 38,385 rows; columns: isin, symbol, quarter_end, published_at, filing_id, statement_scope, revenue_cr, revenue_basis, net_profit_cr, eps_inr, opm_pct, source_url; null cells: 129933; date labels: quarter_end: 2007-03-31 to 2024-12-31.

## Repair priorities

1. External HDD is connected. Perform a bounded-memory row-level audit of its archives before claiming full 2021 coverage.
2. Reconcile per-symbol merged minute calendars against exchange holidays and listing dates; quantify wholly absent sessions.
3. Quarantine invalid OHLCV and resolve splits/bonuses using action ledgers and independent price evidence. Never fabricate replacement prices.
4. After Rupeezy activation, probe historical depth for stocks and ETFs, then replace the daily ETF execution proxy with QA-approved minute data.
5. Option data needs contract-by-contract expiry/strike coverage, historical lot sizes, tradable volume/OI, bid/ask and IV checks. Current files do not establish a complete option chain.
6. Verify fundamental filing availability and revisions; null counts alone cannot establish point-in-time correctness.

Detailed per-file checks: `/Users/pranjal007/Documents/ChatGPT/ALgo/reports/data-quality-inventory-2026-10-05/file-quality.csv`.
Machine-readable inventory and errors: `/Users/pranjal007/Documents/ChatGPT/ALgo/reports/data-quality-inventory-2026-10-05/inventory.json`.

Reproduce: `.venv/bin/python scripts/audit_data_inventory.py`.
