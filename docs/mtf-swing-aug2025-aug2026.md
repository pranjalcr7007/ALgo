# Constrained MTF Swing Test: August 2025 to August 2026

Recorded 1 October 2026. This is a development simulation, not a broker-certified
MTF margin model. The assumed annual financing rate is 10%, with maximum total
exposure of four times actual marked equity.

## Setup

- Period: 1 August 2025 through 31 August 2026 inclusive (13 months).
- Fresh account: INR 200,000; no positions carried into the window.
- Virtual sizing NAV ceiling: INR 2,000,000. Sizing NAV is the ceiling plus real
  account P&L after interest, bounded between zero and INR 2,000,000.
- Desired entry risk: 2.4% of virtual sizing NAV.
- Desired position cap: 40% of virtual sizing NAV.
- Leverage: maximum 4x marked real equity; borrowing is permitted only as needed.
- Additional safety guard: total planned loss to existing stops, including cost
  allowances, plus the proposed new trade cannot exceed 10% of real equity at
  entry. This is an additional assumption, not part of the original 2.4%/40%
  config and not an optimized risk threshold.
- Initially, virtual desired risk is INR 48,000; the additional real-equity risk
  budget is INR 20,000. Initial nominal buying power is INR 800,000, but the
  planned-risk guard normally binds sooner.
- Original technical entries, fundamental veto, 6% stop, 6% target, support-break
  exit, 10-session holding cap, and 1% entry-volume participation are preserved.
- Original 5 bps slippage and 12 bps fee approximation per side are preserved.
- Interest: 10%/365 of negative cash balance for each calendar day, including
  weekends. Daily debits affect equity and subsequent interest/entry capacity.
- If leverage exceeds the ceiling at a subsequent observed open, available
  positions are sold largest-first until the modeled constraint is met. Whole
  positions are sold; gap fills pay the configured slippage and fees.

## Results

| Metric | Value |
| --- | ---: |
| Starting real equity | INR 200,000 |
| Trading P&L before interest, after existing costs | INR 16,080.71 |
| Interest paid | INR 4,211.99 |
| Net P&L | INR 11,868.71 |
| Final real equity | INR 211,868.71 |
| Total return | 5.93% |
| CAGR | 5.48% |
| Maximum minute-mark drawdown | -39.43% |
| Trades | 27 |
| Win rate | 55.56% |
| Profit factor before financing | 1.11 |
| Average gross exposure / actual equity | 52.38% |
| Peak minute-close gross exposure / equity | 2.54x |
| Forced margin liquidations | 0 |
| Worst trade P&L before financing | INR -22,993.75 |
| Rejected entries | 6 |
| Lowest daily-close equity | INR 150,411.43 |

Trade P&L less interest reconciles exactly to the ending equity change. Thirteen
target exits earned INR 158,153.19, nine stop exits lost INR 128,222.14, four
holding-cap exits lost INR 16,178.84, and one end-of-window exit earned INR
2,328.48.

The real-equity risk guard did not prevent a large accumulated drawdown across
successive trades. Increasing the virtual capital did not supply additional real
money. The result is not attractive enough to justify using this MTF setup live
on the basis of this test.

## Reproduce

Run from the repository root; choose a new output directory:

```bash
.venv/bin/python scripts/research_sr_exits.py \
  --config config/support-only-quality-reversion.json \
  --universe data/fyers/universe.csv \
  --data data/fyers/candles \
  --fundamentals-file data/screener_historical_quarters.csv \
  --start 2025-08-01 --end 2026-08-31 \
  --warmup-days 550 --skip-missing-candles \
  --exclude-symbols DUMMYHEG --skip-paired --policy support_only \
  --risk-per-trade 0.024 --max-position-fraction 0.40 \
  --mtf-own-capital 200000 --mtf-virtual-capital 2000000 \
  --mtf-leverage 4 --mtf-annual-rate 0.10 --mtf-risk-fraction 0.10 \
  --reuse-prepared-from reports/full \
  --out reports/mtf-20l-virtual-2l-own-4x-aug2025-aug2026-risk10-rerun
```

## Files and interpretation

- Runner: `scripts/research_sr_exits.py`.
- Financing, allocation, and maintenance logic: `nifty_strategy/sr_backtest.py`.
- Result: `reports/mtf-20l-virtual-2l-own-4x-aug2025-aug2026-risk10/comparison.csv`.
- Exact assumptions: the same report's `metadata.json` and
  `quality_reversion/support_only/summary.json`.
- Trades, fills, equity, and financing audit: the report's
  `quality_reversion/support_only/` directory. `decisions.csv` contains daily
  `mtf_interest` audit events.
- Prepared source: `reports/full`; cached data are filtered to this window,
  earlier entries are excluded, and the final bar is relabeled for window-end
  liquidation. Cached coverage counts describe the original preparation interval.

This is not directly comparable with the earlier post-hoc INR 73,458 profit
estimate: that estimate kept the old trade sizes, included a carried position,
and allowed margin violations. This test starts fresh and enforces financing and
entry constraints during the replay.

Limitations include unverified corporate-action adjustments and current-universe
survivorship bias, approximated transaction costs, no stock-specific MTF
eligibility/haircuts, no pledge fees or financing settlement delays, and no
circuit-limit or exit-liquidity model. The 10% risk guard is checked at entry;
gaps and subsequent price moves can exceed planned stop risk. The 4x assumption
does not imply every saved universe symbol is eligible for 4x with m.Stock.

Verification: focused tests cover baseline parity, window boundaries, weekend
interest, aggregate risk sizing, margin liquidation, and slippage-aware leverage
capacity; 28 tests passed. No live trading or deployment was performed.

## Follow-up: 2% hard stop, all other rules unchanged

The follow-up uses the same fresh-account dates, virtual sizing ceiling, 6%
target, financing rate, 4x entry leverage constraint, and 10% real-equity planned
risk guard. The hard stop is reduced from 6% to 2%. Sizing is recomputed using
the shorter stop distance, rather than freezing the old quantities.

| Metric | 6% stop | 2% stop |
| --- | ---: | ---: |
| Trading P&L before interest | INR 16,080.71 | INR 11,371.68 |
| Financing interest | INR 4,211.99 | INR 4,352.73 |
| Net profit | INR 11,868.71 | INR 7,018.95 |
| Final equity | INR 211,868.71 | INR 207,018.95 |
| Total return | 5.93% | 3.51% |
| CAGR | 5.48% | 3.24% |
| Maximum drawdown | -39.43% | -38.39% |
| Trades | 27 | 30 |
| Win rate before financing allocation | 55.56% | 23.33% |
| Average entry position cost | INR 202,643 | INR 311,790 |
| Average holding sessions | 5.52 | 2.67 |
| Forced margin exits | 0 | 3 |

The 2% stop did not improve the net-return/drawdown tradeoff in this development
window. Of 26 matched entry timestamps, three old target winners instead hit the
tighter stop, and two more old target winners exited for modeled margin
maintenance. The new run recorded seven targets, nineteen normal stops, one gap
stop, and three forced margin exits. Worst trade loss was INR 18,239.31.

The tighter stop increases allocations under the unchanged risk sizing rules.
Minute-close exposure peaked at 4.02x following price movements; maintenance is
checked and acted on at the next observed minute open, not continuously inside a
minute. Broker-specific maintenance rules may differ. A 2% stock-price trigger
does not guarantee a 2% net trade loss, or a 2% loss of actual account equity.

Result folder:
`reports/mtf-20l-virtual-2l-own-4x-aug2025-aug2026-risk10-stop2/`.
To reproduce, use the command above with `--stop-loss-pct 0.02` and a new `--out`
directory. The cached entry signals and levels are reused. The override is
recorded in the new report; the saved strategy config remains at 6%.

Verification: 29 focused tests passed, including an explicit intrabar 2%-stop
touch test with the 6% target retained. Trading profit minus interest reconciles
to the final real equity.
