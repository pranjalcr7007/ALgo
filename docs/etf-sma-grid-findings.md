# ETF SMA early-exit grid and support-break data gap

## Scope

Tested SMA periods 10, 20, 30, 40, 50, 60, 75, 100, 125, 150 and 200,
plus the unchanged monthly baseline. This is a predefined coarse grid, not
every integer period or a universal optimum. Keep all monthly entry rules,
49-ETF universe, 4x leverage, 14% calendar-day financing, fees and slippage.
No profit-triggered deleveraging. Swing reused unchanged, independent capital.
Two consecutive completed closes strictly below SMA trigger next-session-open
exit. Re-entry requires a later monthly ranking signal. The same opportunities
do not imply identical realized entries: exits change available capital.

Period: May 2, 2023 through August 31, 2026. Total initial real capital INR
500,000, half per sleeve. Virtual reference INR 2,500,000 per sleeve.

## Hourly support-break limitation

Exact requested rule was NOT tested. ETF cache contains daily OHLCV only.
No ETF symbols exist in either local stock intraday cache. It is impossible
to infer completed hourly closes and next-minute execution prices from daily
OHLC. No support/SMA equivalence or fabricated hourly bars were used.

Required next data: synchronized regular-session ETF minute OHLCV covering
the test period plus warmup for point-in-time daily confirmed zones. Use the
existing swing zone builder and freeze nearest eligible support below entry,
including ATR and lower boundary. Completed hourly close below the frozen
lower boundary minus 0.1 frozen daily ATR would trigger next-minute-open
exit, subject to observed data, gaps and executability. Confirmed pivots must
not be usable before their confirmation timestamp. If no valid support exists,
log that fact and retain other exits; do not fabricate a zone.

## Results

Amounts below are lakh INR. Combined equity is after modeled fees and interest,
and includes unrealized holdings. Drawdown uses common daily account marks.

| Rule | ETF interest | Combined final equity | Combined CAGR | Combined drawdown |
| --- | ---: | ---: | ---: | ---: |
| Monthly baseline | 8.55 | 22.39 | 56.82% | 49.82% |
| SMA10 | 0.78 | 12.13 | 30.49% | 30.17% |
| SMA20 | 1.15 | 11.34 | 27.85% | 31.03% |
| SMA30 | 2.03 | 14.87 | 38.70% | 26.50% |
| SMA40 | 3.13 | 20.29 | 52.26% | 27.90% |
| SMA50 | 3.87 | 20.01 | 51.61% | 36.66% |
| SMA60 | 4.73 | 21.25 | 54.38% | 38.64% |
| SMA75 | 5.61 | 21.20 | 54.27% | 41.55% |
| SMA100 | 6.84 | 24.01 | 60.15% | 46.32% |
| SMA125 | 7.37 | 24.17 | 60.45% | 49.61% |
| SMA150 | 7.17 | 21.24 | 54.37% | 49.49% |
| SMA200 | 7.69 | 20.76 | 53.30% | 49.51% |

## Selection discipline

Predeclared objective: highest ETF net return on May 2023-December 2025,
among SMA candidates. Winner SMA100: +503.35%, versus monthly baseline
+555.99%. Therefore the training objective does NOT justify replacing the
monthly baseline with any SMA. Continuing-account January-August 2026
return: SMA100 +17.45%, baseline -1.88%.

SMA125 wins final equity on the FULL inspected interval; choosing it after
seeing 2026 would use evaluation results for tuning. SMA40 is an interesting
risk-reduction candidate: ETF interest down approximately 63.4%, combined
drawdown down from 49.82% to 27.90%, final equity 20.29 instead of 22.39 lakh.
It is exploratory, not a preselected optimum or a recommendation for live use.
SMA40 still has six idealized margin exits; baseline has three, SMA100 one.
Shorter SMAs often cut eventual recoveries and increase turnover.

2026 has already been used in earlier research, so the chronological split
is not a pristine out-of-sample test. No further tuning was done after the grid.
Daily margin checks, uniform eligibility, idealized execution, approximate
charges, historical corporate-action and selection caveats remain. No saved
final strategy was replaced. Combined daily marks omit the same two ETF-only
special sessions as earlier reports.

## Reproduce and inspect

Runner: scripts/research_etf_sma_exits.py --out reports/NEW-UNIQUE-DIRECTORY
Outputs: reports/etf-sma-exit-grid-v1/comparison.csv and research_summary.json.
Each child policy contains combined equity/trades and etf/ source report.
Source: scripts/backtest_etf_rotation.py --daily-momentum-exit
--momentum-sma-period N. Cached daily input reused, no downloads.

20 focused tests passed, including parameter selection, missing-session breaks,
two-close confirmation, and prefix invariance. All combined ledgers reconciled.
