# ETF archive reconciliation, 3 October 2026

Original FYERS caches and backtests remain unchanged. Downloaded official evidence lives in `data/external/nse-etf-reconciliation-2026-10-03/`.

## Gap results

All nine questioned ETF dates were absent under the relevant symbol from both NSE's full daily report and its legacy cash-market bhavcopy:

- MOVALUE: 2023-03-21, 2023-04-06, 2023-07-05, 2023-07-19.
- HNGSNGBEES: 2020-03-31.
- GILT5YBEES, searched as NETFGILT5Y: 2021-04-09, 2021-06-17, 2021-07-23, 2021-08-03.

This is evidence consistent with non-trading sessions for those instruments, not nine recoverable price candles. Absence is not by itself a complete certification of listing, suspension or non-trading status. Do not manufacture OHLC or silently forward-fill observations. A reviewed no-trade exception policy could permit historical observation-based ranking while continuing to require a real signal-date candle, but the strict strategy has not been modified here.

## Benchmark discrepancy

The official index archive contains Nifty 500 on 2020-08-10: open 9257.2, high 9308.75, low 9241.5, close 9268.55. This is a genuine missing benchmark-cache observation, not an extra ETF session. The row is preserved in `calendar-evidence.json` and `indices-2020-08-10.csv`. It has not been merged into FYERS without neighboring-date/price-basis reconciliation. It predates the tested 2023-2026 window.

## Zero-volume samples

Official rows were recovered for four representative zero-volume cache dates under verified prior symbols:

| Current symbol | Historical symbol | Date | Official close | Actual traded units | FYERS close | FYERS units |
| --- | --- | --- | ---: | ---: | ---: | ---: |
| FMCGIETF | ICICIFMCG | 2021-08-10 | 365.02 | 5857 | 36.50 | 0 |
| FMCGIETF | ICICIFMCG | 2023-12-19 | 567.11 | 25426 | 56.71 | 0 |
| DIVOPPBEES | NETFDIVOPP | 2019-11-28 | 29.54 | 1209 | 29.54 | 0 |
| DIVOPPBEES | NETFDIVOPP | 2022-05-09 | 43.90 | 19171 | 43.90 | 0 |

The sampled zero volumes are not actual zero-trading sessions. FMCGIETF also shows an approximately tenfold raw-versus-cache price difference; adjustment/action basis must be reconciled before adding units or prices. No split ratio or volume transformation is assumed from the observed price ratio alone. These four samples do not repair all 1194 zero-volume rows.

## Provenance and next work

`gap-evidence.json` contains source URLs, archive hashes, symbol aliases, and report outcomes. `candidate-rows.csv` preserves both source formats; duplicate evidence rows must not be treated as extra daily observations. Legacy rows contain ISINs for further identity reconciliation.

Verified rename references:

- https://archives.nseindia.com/content/circulars/CML52187.pdf (NETFGILT5Y and NETFDIVOPP, effective 10 May 2022).
- https://nsearchives.nseindia.com/content/circulars/CMPT59834.pdf (ICICIFMCG to FMCGIETF, effective 20 December 2023; references cash-market circular CML59760).

Archive URL conventions were checked against the public nselib and jugaad-data repositories. Their code was not installed or executed.

Remaining work: bulk historical unit-volume recovery under aliases, independent adjustment/action validation, reviewed instrument-specific no-trade exceptions, calendar reconciliation, rerun DQ, then a separately versioned strategy replay. No revised performance claims were made.
