# Yahoo daily evidence for excluded ETFs

Fresh Yahoo downloads checked 5 October 2026. Approved FYERS inputs and ETF
universe were not changed. Evidence: `data/external/yahoo-excluded-etfs-2026-10-05`.
Reproduce: `.venv/bin/python scripts/check_yahoo_excluded_etfs.py`.

| Symbol | First Yahoo row | Last row | Missing benchmark daily sessions | Zero-volume rows | Recent close p95 error vs FYERS |
| --- | --- | --- | ---: | ---: | ---: |
| MIDSELIETF | 2019-11-01 | 2026-08-31 | 3 | 2 | effectively 0% |
| PVTBANIETF | 2019-11-01 | 2026-08-31 | 3 | 2 | effectively 0% |
| SELECTIPO | 2025-03-10 | 2026-08-31 | 1 | 294 | 0.2401% |
| LOWVOLIETF | 2019-11-01 | 2026-08-31 | 3 | 2 | effectively 0% |
| NV20IETF | 2019-11-01 | 2026-08-31 | 3 | 2 | effectively 0% |
| QUAL30IETF | 2023-08-10 | 2026-08-31 | 4 | 1 | effectively 0% |

Missing dates for MIDSELIETF/PVTBANIETF/LOWVOLIETF/NV20IETF:
2024-08-27, 2024-10-30, 2024-11-05. QUAL30IETF additionally lacks 2023-10-06.
SELECTIPO lacks 2025-10-24. Every listed missing date falls in the requested
May 2023-August 2026 window, after that ticker's observed Yahoo start.

No remaining >25% overnight jumps were found in five downloaded series.
NV20IETF has one such flag on 2020-03-24, outside the requested backtest window;
it is a review flag, not proof of corruption. Recent overlap from September
2025 contains 246 sessions for five ETFs and 245 for SELECTIPO.

Yahoo reports split events for every series except SELECTIPO. Recent matching
does NOT prove early prices/volumes use the same adjustment scale. Historical
OHLC from Yahoo can be split adjusted even with auto_adjust=False. Do not splice
unadjusted FYERS rows into a split-adjusted Yahoo series without event-by-event
verification. Volume accuracy and low-liquidity executable fills are not certified.

All six fail the strict complete-history candidate check at present. Better
continuity alone does not make them approved replacements. Next investigate
missing dates with FYERS daily data, exchange records and corporate-action
factors, especially the three common missing dates. Also verify SELECTIPO's
volume against independent traded-volume records before permitting entries.

The calendar used matches the frozen backtest benchmark-derived calendar, not
a newly certified exchange calendar. Downloads are daily evidence only, not
minute execution data. No portfolio backtest was run or result relabelled.
