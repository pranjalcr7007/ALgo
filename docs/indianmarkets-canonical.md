# Replacement minute data, 2021 to 2025

The FYERS-based `data/canonical` archive was lost in December 2026. This is a
replacement for stock minutes only, built from the public GitHub archive
[IndianMarkets_DataBackfill](https://github.com/rahulkanadia/IndianMarkets_DataBackfill).
It is a different source, so earlier backtest results are not directly comparable.

```sh
python3 scripts/download_indianmarkets_parquet.py --universe config/nifty500.csv
python3 scripts/build_indianmarkets_canonical.py
```

The build writes `data/canonical-indianmarkets/stocks/minute/SYMBOL/YYYY-MM.parquet`
(about 2.7 GB) with a hash manifest, so the existing readers accept it. Timestamps are
bar starts in Asia/Kolkata, 09:15 to 15:29.

## Result of the 27 December 2026 build

| | Rows |
| --- | ---: |
| Raw rows, January 2021 to December 2025 | 192,052,938 |
| Repeated rows collapsed | 4,055,943 |
| Conflicting duplicates quarantined | 202,886 |
| Invalid or outside 09:15 to 15:29, quarantined | 126,678 |
| Mock or short weekend sessions and wrong-price days, quarantined | 148,492 |
| Clean rows, 465 stocks | 187,518,939 |

## Split adjustment

The raw archive adjusts old splits but not most splits from late 2024 onward. Daily
closes were compared with Yahoo Finance, and `config/indianmarkets-corrections.json`
lists every factor applied (34 stocks) and every day excluded (5 stocks).
Prices are not adjusted for splits after December 2025, dividends, or the demergers
named in that file. ABFRL (2025-05-22), JWL (2021-04-27), TECHNOE (2024-06-26) and
WELSPUNLIV (2023-12-14) still open more than 25% away from the previous close.
ICICIPRULI could not be checked against Yahoo.

## Not included

2026, 35 of the 500 listed stocks, ETFs, indices, fundamentals and the universe file.
The stock list is today's Nifty 500, so survivorship bias remains.
