# External archive reconciliation results

Run completed 5 October 2026, for January 2021-December 2025 inclusive.
Source: `/Volumes/Stuff/Movies/sockdata/external/IndianMarkets_DataBackfill`.
465 stocks checked, 192,052,938 source rows in requested range, zero read errors.
No source files changed or gaps filled.

## Findings

| Check | Result |
| --- | ---: |
| Repeated timestamp rows beyond the first occurrence | 4,157,962 |
| Stocks with repeated timestamps | 464 |
| Invalid OHLC rows | 3,080 |
| Stocks with invalid OHLC rows | 449 |
| Negative/nonfinite volume rows | 0 |
| Zero-volume rows | 5,069,801 |
| Off-minute timestamps | 0 |
| Missing expected minute slots inside observed symbol history | 335,392 |
| Missing expected slots outside observed symbol history | 26,978,190 |

Zero volume is not automatically corruption. Rows with timestamps repeated are
not assumed to be identical. OHLC validity is separate from corporate-action
consistency and independent price accuracy.

Follow-up sample: SUNPHARMA has 9,750 repeated timestamps (19,500 rows), of which
365 timestamps contain different OHLCV values. This proves a keep-first/keep-last
deduplication rule cannot yet be considered safe. It does not estimate conflicts
for every other symbol. Full duplicate conflict classification is next.

Outside-observed-span gaps may reflect later listings, missing early archives,
symbol changes or cessation. They are not automatically genuine missing trading
data. Official listing, rename and suspension evidence is required.

Largest internal missing-slot totals: TECHNOE 43,716; JWL 41,040; GVT&D 22,374;
WELSPUNLIV 20,716; SWANCORP 9,537; GILLETTE 9,517. Diagnose identity changes and
coverage before removing these stocks from a historical universe.

## Calendar limitations

1,229 observed regular days; 65 sourced annual holidays; 12 observed special
or irregular days; four unresolved weekdays; 516 weekends without confirmed
sessions. These are archive-evidence classes, not an independently certified
exchange calendar.

Unresolved dates: 2023-06-29, 2024-01-22, 2024-05-20, 2024-11-20. They are excluded
from expected-slot denominators pending official amendment/closure evidence.

Special/irregular observations requiring independent timing checks:
2021-02-24, 2021-11-04, 2022-03-07, 2022-10-24, 2023-11-12, 2024-01-20,
2024-03-02, 2024-05-18, 2024-11-01, 2025-02-01, 2025-10-21, 2025-11-08.
Not every observed unusual day is a genuine special session: common provider
gaps or mock-session data can produce the same pattern. Do not certify these
timings from cross-stock consensus alone. Accordingly, missing-minute totals
remain provisional until independent session timings are applied.

## Outputs and next steps

- `reports/indianmarkets-minute-reconciliation/symbol-quality.csv`
- `reports/indianmarkets-minute-reconciliation/missing-minute-ranges.csv`
- `reports/indianmarkets-minute-reconciliation/market-calendar.csv`
- `reports/indianmarkets-minute-reconciliation/errors.json`

Priority: classify all conflicting duplicate candles; verify irregular session
timings and ad-hoc closures; reconcile symbol/listing history; quarantine invalid
rows; compare suspect prices against another provider. Only then decide repairs
and re-evaluate usable coverage. Do not call this archive production-clean yet.
