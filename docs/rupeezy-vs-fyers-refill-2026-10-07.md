# Rupeezy versus FYERS and refill: 7 October 2026

Conclusion: strong agreement on overlapping stock candles and useful incremental
older history, but Rupeezy is not uniformly more complete. Keep FYERS plus
validated repairs as primary for now. Treat Rupeezy as a source-isolated
reconciliation/donor candidate, not an automatically superior replacement.

No existing candle files or backtest strategy settings were changed.

## Scope and comparison sources

- Rupeezy: `/Volumes/Stuff/Movies/sockdata/external/Rupeezy_DataBackfill/history-1m`.
- Original FYERS: `data/fyers/candles`.
- Historical FYERS refill: `data/fyers/history-gapfill-2021-2026`.
- Recent FYERS repair: `data/fyers/stretch-repair-2026-10-05`.
- Frozen daily ETF reference: `data/fyers/etf_momentum_snapshots/2026-10-03-repair-network`.
- Additional daily ETF comparison: `data/etf/hybrid-yahoo-fyers-2026-10-05`.

Three analyses were run: original+recent repair; original+historical refill+recent
repair; and the latter stock combination with the hybrid daily ETF reference.
Later stock roots supersede overlapping original bars for this comparison only.
No IndianMarkets candles were used. Including a historical refill root here does
not imply that every existing backtest variant previously selected that root.

This is only the downloaded Rupeezy pilot: all 500 mapped stock symbols were
checked for May 2023, plus the remaining 39 monthly RELIANCE windows through
August 2026. Many symbols have no May data. Long-period coverage for the rest
of the stock universe has not been tested. ETFs have differing available windows.

## Stock results

FYERS + historical refill + recent repair, compared on matching valid timestamps:

| Metric | May 2023 | Entire downloaded stock sample |
| --- | ---: | ---: |
| Matched valid minute candles | 3,484,731 | 3,784,221 |
| All four OHLC fields exactly match | 3,484,731 (100%) | 3,739,018 (98.8055%) |
| Volume exactly matches | 3,484,727 (four differ) | 3,742,970 (98.9099%) |
| Any OHLC discrepancy greater than 0.1% of FYERS price | 0 | 50 |
| Rupeezy-only timestamps | 32,935 | 33,056 |
| FYERS-only valid timestamps | 0 | 1,498 |

All agreement percentages use matched valid minute candles as denominator, not
the full expected market calendar. Equality is tested at numerical tolerance
1e-8 for prices; volume uses absolute tolerance 0.0001 with no relative tolerance.
The 50 discrepancies above 0.1% are in later RELIANCE history. Minor differences
can reflect vendor revisions or aggregation differences; cause is not proven.

Rupeezy supplies these May timestamps absent from the compared FYERS+refill files:

| Stock | Additional valid minutes |
| --- | ---: |
| HFCL | 8,250 |
| ZYDUSLIFE | 8,250 |
| ZENSARTECH | 8,250 |
| ECLERX | 8,185 |

These are candidate fills, not independently certified exchange candles. Current
ISIN matching, historical listing/symbol continuity, session eligibility and
corporate-action adjustment still require validation. HFCL is currently BE
series in the master; historical candles do not authorize current MTF trading.

The other 121 extra Rupeezy RELIANCE minutes consist of 120 evening timestamps
on 12 November 2023 and 1 November 2024, and a 15:30 timestamp on 20 June 2023.
They are outside the ordinary cash-session window and must not be advertised as
ordinary-session gap repairs. Special-session policies must be applied explicitly.

## Confirmed warning: early June 2026 missing

The Rupeezy monthly files for RELIANCE, NIFTYBEES and MNC begin on 4 June 2026.
RELIANCE's existing FYERS file contains 375 nonzero-volume bars on each of
1, 2 and 3 June: 1,125 valid minutes absent from the Rupeezy file.

Four additional read-only broker requests were made with the saved session:

- RELIANCE, 1 June alone: no_data.
- RELIANCE, 2 June alone: no_data.
- RELIANCE, 3 June alone: no_data.
- NIFTYBEES, 1-3 June: no_data.

Thus shorter date windows did not recover those candles at the time of testing.
This is a verified retrieval gap, not proof of its underlying cause or that all
Rupeezy symbols have the same gap. Retain existing validated FYERS candles rather
than deleting them in favor of these Rupeezy files.

RELIANCE also has 315 FYERS-only August 2026 timestamps, all between 15:15 and
15:29 after 3 August. Of these, 267 have zero volume. The broker master flags
this stock for a closing-auction session. These differences require session-rule
reconciliation and should not be equated automatically with 315 missing tradable
minutes. The remaining FYERS-only timestamps across the sample are small gaps
in later RELIANCE history.

## ETF comparison is not apples-to-apples

Our existing ETF files are daily bars. Rupeezy is minute OHLCV. Rupeezy daily
aggregates use first open, maximum high, minimum low, last minute close and summed
volume. That last-trade close need not equal a vendor's official daily close.
Missing minute observations or auction inclusion can also affect these aggregates.

Against the current hybrid daily reference, 2,001 overlapping ETF sessions across
28 symbols were compared:

- 1,697 sessions have matching open/high/low within INR 0.011 on all three fields.
- 255 sessions have close within INR 0.011.
- 583 sessions have equal volume.

The pure FYERS daily snapshot comparison covered 2,023 sessions and 29 symbols;
open/high/low matched within INR 0.011 in 1,719 sessions. Differences in sampled
symbols reflect the selected snapshot's available files, not a controlled new
portfolio universe. Untraded/blocked ETFs were not promoted by this analysis.

Some ETF close differences are material. For example, MNC's April 2026 p95
absolute close-relative difference is about 3.33% against the frozen FYERS daily
series. NIFTYBEES's worst sampled monthly p95 is about 0.564% in March 2026.
These need daily-close-definition, liquidity and session reconciliation. Do not
assume the difference is wholly explained or that either vendor is automatically
correct. Do not mix daily last-trade prices and official closing prices silently
in ETF rankings/SMA exits.

## Recommendation and limits

1. Retain existing validated FYERS+repair inputs as the baseline.
2. Use isolated Rupeezy history to investigate and fill specific verified gaps.
3. Do not overwrite overlapping FYERS bars automatically, including early June.
4. Reconcile ETF daily-close conventions before switching historical ETF signals.
5. Apply exchange and symbol-specific session calendars; never forward-fill bars
   or treat every minute lacking a trade as a corrupt dataset.

Agreement across brokers is reassuring but is not independent proof of exchange
accuracy: vendors may share underlying data. Neither corporate-action handling
nor full expected-minute completeness has been certified here. This analysis
does not justify an unqualified source-quality ranking across all dates/assets.

## Reproducibility

Script: `/Users/pranjal007/Documents/ChatGPT/ALgo/scripts/compare_rupeezy_fyers.py`.

Detailed outputs:

- `reports/rupeezy-vs-fyers-2026-10-07/`.
- `reports/rupeezy-vs-fyers-plus-gapfill-2026-10-07/`.
- `reports/rupeezy-vs-fyers-refill-hybrid-2026-10-07/`.

Each contains `summary.json`, `stocks-monthly.csv`, and `etfs-daily-comparison.csv`.
Tests: 322 passed, including comparison tests for invalid/duplicate rows and
price, volume and timestamp disagreement. No data source was merged or replaced.
