# GILLETTE fresh-download comparison

Compared 5 October 2026:

- New supplied file: `/Users/pranjal007/Downloads/GILLETTE.parquet`
- Stored archive: `/Volumes/Stuff/Movies/sockdata/external/IndianMarkets_DataBackfill/GILLETTE.parquet`
- Repository reference: https://github.com/rahulkanadia/IndianMarkets_DataBackfill/blob/main/GILLETTE.parquet

## Result

Files are byte-for-byte identical, and loaded DataFrames are equal including
row order, schema and the extra index column. Both SHA-256 hashes:
`35d5fe0d631932eb3dbb34bdda28b21d224c169152ef48c8208a2a2ce0d123dc`.

| Metric | Both files |
| --- | ---: |
| File bytes | 12,763,657 |
| Total rows | 719,007 |
| First timestamp | 2018-01-01 09:15:00 India-local |
| Last timestamp | 2025-12-31 15:29:00 India-local |
| Rows in 2021-2025 | 462,729 |
| Extra repeated timestamp rows | 9,435 |
| Timestamps with conflicting OHLCV | 4,264 |
| Added or removed unique timestamps | 0 |
| Missing slots from previous provisional 2021-2025 reconciliation | 9,517 |
| Missing slots on observed regular days only | 9,449 |

Conflicts compare Open/High/Low/Close/Volume, not the extra index column.
Every identified conflict falls within the 2021-2025 window.

Example: 2024-10-25 09:16 has two rows, one with Open/High 8373.00/8373.00,
another with 8361.10/8361.45. Both share Low 8341.00, Close 8355.95 and Volume 74.
This is a real price-field conflict, not just an identical duplicate.

Example missing range: 2022-11-15 11:33-11:44, 12 minute slots absent from both.

## Interpretation

Redownloading this repository file does not repair the archive. It shows the
stored copy matches the supplied new download, not that either is accurate.
Source-level repeated/conflicting rows need independent evidence before choosing
which version is correct. Missing minute slots may represent no trades, vendor
omissions or calendar errors; do not fabricate OHLCV or call them all corruption.
Special-session calendar timings remain provisional.

Neither file was overwritten or edited. Next compare a conflicting date and a
missing range with independent FYERS/Rupeezy minute history, verifying that price
adjustment conventions match. Do not use a blind keep-first/keep-last policy.
