# Canonical local backtest data

Created 7 October 2026 at:
`/Users/pranjal007/Documents/ChatGPT/ALgo/data/canonical`.

This is the default price archive for new stock/ETF backtests. Consolidated raw
price inputs were pruned on 7 October 2026 after independent hash checks.
There are no external-drive symlinks and no automatic
provider fallback. Source paths in manifests are provenance, not runtime reads.
Broker fee/approval inputs remain explicit model parameters, not inferred from
this price archive. No strategy, risk, sizing, leverage or interest rules changed.

## Contents

| Directory | Grain / role | Coverage |
| --- | --- | --- |
| stocks/minute | Regular-window OHLCV; source ID per row | 500 stock symbols; 148,845,722 rows |
| etfs/daily | Reviewed official-daily close series | 54 ETFs plus NIFTY500 benchmark; 59,058 rows total |
| etfs/minute | Independently retained minute OHLCV | 29 ETFs; 721,946 rows, partial date coverage |
| derivatives/minute | Provider-tagged options/futures | 4,850,985 available rows; incomplete historical universe |
| derivatives/daily | Archived NSE daily-contract CSVs | Daily volume/OI/lot fields where supplied; not minute fills |
| indices/minute | Cached FYERS index minute data | 59,250 rows, limited periods |
| indices/daily | Archived daily index references | Limited supplied observations |
| fundamentals | Frozen quarterly CSV and supplied filing data/schemas | Existing coverage/availability limitations unchanged |
| reference | Universe, observed sessions and dated derivative masters | Current universe and supplied reference records |
| quarantine | Invalid, conflicting or outside-window records | Not used as executable candles |

Stock archive union runs from 1 July 2019 to 25 September 2026. This is a union,
NOT a claim that all 500 stocks have complete history between those dates.
Individual dates, counts and provenance are in stock-quality.csv and minute-quality.csv.

The validated price/reference snapshot is approximately 2.3 GiB, excluding the
separately catalogued legacy/risk archives below. More space is advisable before
large execution-cache rebuilds.

## Retained Archives And Cleanup

The same local root also contains archives/indianmarkets (legacy GitHub-derived
candles and metadata), archives/indianmarkets-original-samples (original GitHub
samples), and archives/derivatives-risk-aug2026 (NSE SPAN ZIPs, bhavcopies, raw
contract masters and fee/RMS evidence). These were moved, not copied or deleted.
Their independent hash inventory is archives/manifest.json. They are NOT
auto-selected canonical backtest prices and have not gained quality certification
by being moved. The core price catalog and dataset ID remain unchanged.

Cleanup removed 20,447 allowlisted old price files (approximately 3.04 GiB):
incorporated FYERS originals, gapfills, repairs and reviewed ETF snapshot inputs.
Files absent from consolidation provenance, quarantine evidence, credentials,
universes, broker inputs, reports and unique derivative evidence were preserved.
Cleanup inventory: reports/data-cleanup-2026-10-07/files.csv and summary.json.
Some legacy tools and old reports still name historical raw paths; their exact
raw-source reconstruction now requires downloading those inputs again. Canonical
readers do not depend on the deleted files. Download tools retain separate raw
destinations and must not write into this immutable price snapshot.

## Source Selection

1. Valid FYERS originals are primary. Historical FYERS gap-fill supplies missing
   timestamps only where overlap price scales pass the compatibility check.
2. Reviewed FYERS repairs supersede their original overlaps. A materially changed
   repair price basis requires a whole-history source replacement, not partial
   interleaving. Known whole-refetch review flags are honored when available.
3. Rupeezy contributes missing valid stock minutes, not replacements for valid
   FYERS overlaps. Price compatibility requires at least 100 overlap observations
   and p95 OHLC relative differences no greater than 0.5%.
4. A provider-only period without overlap remains explicitly provisional. It is
   not certified by a successful download; later calendar/discontinuity checks
   still apply. No rescaling, interpolation or forward-filling is performed.
5. ETF daily prices preserve the reviewed FYERS/Yahoo hybrid series and applicable
   reviewed FYERS daily replacements. Minute last-trade closes do NOT replace
   official daily closes. NIFTY500 is a benchmark index, never an ETF holding.
6. Derivatives retain provider and grain distinctions. Daily contract tables,
   dated masters and minute candles are not silently interchanged or merged.

Stock row origins in this snapshot:

| Source ID | Origin | Selected rows |
| --- | --- | ---: |
| 1 | FYERS original | 143,609,039 |
| 2 | FYERS historical refill | 2,768,144 |
| 3 | FYERS reviewed repair | 2,435,604 |
| 4 | Rupeezy additional history | 32,935 |

Rupeezy's added May 2023 rows are for HFCL, ZYDUSLIFE, ZENSARTECH and ECLERX.
HFCL currently maps to BE series; archived prices do not authorize present-day
ordinary-series or MTF trading. Some refill-only periods are provisional.

The known June 1-3 2026 Rupeezy retrieval gap does not remove valid FYERS data:
the canonical RELIANCE reader returns all 1,125 existing valid minutes.

## Checks And Limits

All 21,583 catalogued files passed hash verification. Selected minute candles
passed finite positive OHLC, nonnegative volume, valid bounds, unique timestamps
and minute alignment checks. Stock/ETF minute bars use 09:15-15:29 IST window;
special sessions are quarantined rather than mixed into ordinary-session models.
Derivatives retain a separate session-uncertified grain rather than imposing cash
hours on futures/options. Source repair overlap was checked across 270 months;
no material price-basis conflicts were found in those overlaps.

Daily ETF QA blocks SELECTIPO, QUAL30IETF, MOVALUE, HNGSNGBEES and GILT5YBEES
for known missing daily sessions or existing unresolved QA. Files remain available
for investigation, but the current working runner skips blocked series. The
standalone ETF runner requires explicit exclusions before proceeding with a
blocked member of its requested universe. Existing strategy-specific exclusions
are separate and remain unchanged.

Archive build completeness is NOT exchange-calendar or corporate-action
certification. Entirely missing sessions, listing dates, survivorship bias,
historical symbol continuity, auction-window execution, sparse trading and
price/volume adjustment conventions still require reconciliation. Zero-volume
bars are preserved and are not proof of executable liquidity. Missing OI/IV/depth
are not fabricated. Existing daily derivative artifacts remain tagged unverified
and cannot certify historical bid/ask or minute execution.

## Use And Reproduction

The current working combined runner defaults to this archive:
`scripts/backtest_qa_stretch.py`. Its stock prices, ETF daily references, universe
and quarterly fundamental CSV are local canonical inputs. General CLI stock
backtests, stock research default paths, the ETF runner and canonical history
selector were also migrated. No historical report was recalculated in this task.

Preparation signatures include the canonical dataset ID. Old execution caches
must be rebuilt; do not reuse a cached profitable signal stream from the old
provider data and call it a canonical run. The older cached-only shared-capital
replay tool rejects such reuse by default. Its --allow-legacy-data switch is only
for deliberate archived-result reproduction, not new canonical testing.

Explicit legacy price arguments remain possible for reproducibility. Legacy
specialized provider/download adapters are not a blanket interchangeable reader
for every new grain; use the canonical paths/catalog and verify their contract,
timestamp and lot schema before invoking them. In particular, preserving partial
derivative history does not establish all expired-contract identifiers or allow
an old downloader to modify this frozen archive. Do not treat legacy cached-only
experiments as fresh canonical tests.

Policy record: `config/data-sources.json`.
Dataset: manifest.json, validation.json, stock-quality.csv, minute-quality.csv,
etf-daily-quality.csv, plus per-file provenance metadata.

```sh
cd /Users/pranjal007/Documents/ChatGPT/ALgo
.venv/bin/python scripts/audit_canonical_data.py
```

Builder: scripts/build_canonical_data.py. It uses a 2 GiB local free-space reserve,
resumable incomplete chunks and atomic writes. Publication occurs only after
the complete audit. A completed snapshot is not overwritten by the builder;
use a new output directory for a new version and select it explicitly via the
working runner's --data-root. Rebuilding requires the original input sources,
including re-downloads of any pruned inputs, but reading this completed local
snapshot does not.

No live trading enabled; no brokerage orders sent.
