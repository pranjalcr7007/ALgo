# Daily momentum experiment, version 1

## Purpose and status

This is a separate, objective translation of `docs/Momentum_Trading_Research_Report.md`, not a replacement for the existing support-only swing strategy. Its thresholds are initial research choices, not optimized or proven settings. The historical window has already been used for strategy development and is not a fresh holdout.

## Entry rules

Evaluate a completed, regular 375-minute daily candle. All conditions must hold:

1. Close exceeds the highest high of the preceding 20 complete sessions. Exclude today's high from the reference.
2. Close > EMA10 > EMA20 > EMA50, and each EMA exceeds its previous-session value. Use the repository's SMA-seeded EMA implementation.
3. Volume is at least twice the mean volume of the preceding 20 complete sessions. Exclude today's volume from that mean.
4. Close times daily volume is at least INR 1,000,000,000 (INR 100 crore). This is a turnover proxy, not exact traded value.
5. The 63-session close-to-close return is positive and its contemporaneous percentile rank is at least 0.80 among stocks with finite returns in the available universe.
6. The signal and entry are on weekdays.

Execute at the next observed minute open after the daily candle is complete, normally the next session's 09:15 open. Rank simultaneous candidates by descending strength percentile, then symbol. A signal can be rejected by funding, position count, portfolio risk, or entry-volume limits. Existing positions are not pyramided.

Relative strength is a cross-sectional return proxy, not stock-versus-Nifty relative strength. The 252-session high is recorded for diagnostics but is not an entry gate. VCP, MACD, ADX, divergence, blow-off volume and fundamental screens are not implemented in this version. High relative volume is not proof of institutional buying.

## Exit rules

- Initial stop: 6% below the filled entry price; never extend it for support.
- Once a minute's high reaches a 10% gain, raise the stop to an approximate trading-cost-adjusted breakeven level, effective only from the next observed minute. Financing is not covered by that breakeven calculation.
- At a 20% gain, sell half the original quantity, rounded down with a minimum of one share. Disable further fixed targets for the remainder and queue the breakeven stop.
- If a completed daily close is below EMA20, sell the entire remaining quantity at the next observed open.
- Exit at the session close once the elapsed session counter reaches 60, or at the last available minute of the test window.
- Stops execute intrabar. An opening gap below the stop fills at the open, not the stop price. If the same minute touches stop and target, use the stop first. At opens, margin liquidation precedes strategy exits; a gap stop precedes an EMA exit, which precedes a target.
- Breakeven and partial sales cannot protect against overnight gaps, trading halts, or unavailable liquidity.

## Account and execution assumptions

The first run retains the most recent account experiment: INR 200,000 real initial equity, INR 2,000,000 virtual sizing reference, maximum 4x gross exposure, 10% annual borrowing interest accrued daily on net negative cash including weekends. Virtual capital is not spendable cash. The sizing NAV follows the existing capped virtual-NAV formula as real account equity changes.

Desired size uses 2.4% risk per trade and 40% maximum position fraction of virtual NAV. Actual quantities are also limited by real-equity leverage, a 10% aggregate planned-risk budget, ten positions, and 1% of the preceding minute's volume. There is no minimum order-size floor.

Both sides apply 5 basis points of slippage and 12 basis points of fees. Stops and partial exits pay the same friction. Maintenance leverage is checked at observed minute opens, with whole-position liquidations; minute-close marked leverage can temporarily exceed 4x. Eligibility, stock-specific MTF haircuts, circuit restrictions, exit-volume limits, pledging charges and broker-specific financing rules are not modeled. This is an assumed MTF simulation, not a verification of a broker's terms.

## Data reuse and bias controls

Use raw minute OHLCV from `reports/full/execution/quality_reversion/`; ignore its cached buy/exit flags, fundamental decisions, and support zones. Do not rebuild or duplicate the minute cache. Prepare daily features with 550 calendar days of warmup and only complete regular sessions. Rank each day independently using information available on that day; trade only after the daily close is available.

The source uses a current-universe snapshot. Delistings, corporate-action consistency, missing sessions and sparse-symbol coverage remain material limitations. Stocks without sufficient history cannot pass the strength/indicator rules. Signals from the preceding completed session may enter on the first test day. End-of-window signals without a subsequent bar cannot fill. The candidate ledger includes extra pre-start boundary signals and must not be interpreted as a list of executed trades.

## Files and command

- `config/momentum-daily-v1.json`: strategy parameters.
- `nifty_strategy/momentum.py`: daily features, cross-sectional ranks, point-in-time execution adapter.
- `scripts/research_momentum.py`: preparation, account configuration, portfolio replay and outputs.
- `nifty_strategy/sr_backtest.py`: shared execution engine with optional momentum exits. Original support-only behavior remains available.
- `tests/test_momentum.py`: point-in-time, ranking, partial-profit, breakeven and intrabar tests.

Run from the repository root, using a new output directory each time:

```sh
.venv/bin/python scripts/research_momentum.py \
  --config config/momentum-daily-v1.json \
  --prepared-from reports/full \
  --start 2025-08-01 --end 2026-08-31 \
  --out reports/momentum-daily-mtf-aug2025-aug2026-v1
```

Output: `summary.json`, `comparison.csv`, `trades.csv`, `fills.csv`, `equity.csv`, `decisions.csv`, `candidate_signals.csv`, `daily_features.parquet`, `coverage.csv` and source-hashed `metadata.json`. Closed-trade P&L includes approximate trading friction but excludes financing; final account equity and total return include financing. Compare against the matching swing MTF window, not an unleveraged or differently sized report.

## Evidence and next comparisons

### Completed first run

Window: 2025-08-01 through 2026-08-31. All 500 source symbols were evaluated. Results are in `reports/momentum-daily-mtf-aug2025-aug2026-v1/`. The full repository test suite passed: 108 tests.

| Metric | Momentum v1 | Support-only swing, 6% stop |
| --- | ---: | ---: |
| Initial real equity | INR 200,000 | INR 200,000 |
| Final real equity | INR 136,866.25 | INR 211,868.71 |
| Return after interest | -31.57% | +5.93% |
| Trading P&L before interest | INR -57,347.68 | INR +16,080.71 |
| Interest | INR 5,786.08 | INR 4,211.99 |
| Maximum minute-mark drawdown | -53.81% | -39.43% |
| Closed trades | 117 | 27 |
| Win rate, before financing allocation | 27.35% | 55.56% |
| Profit factor, before financing allocation | 0.670 | 1.110 |
| Mean holding sessions | 12.04 | 5.52 |
| Average gross exposure / real equity | 1.317x | 0.524x |
| Peak gross exposure / real equity | 2.823x | 2.541x |
| Margin liquidations | 0 | 0 |

The old 2% swing-stop variant returned +3.51%, also better than this momentum experiment. These comparisons hold account funding, costs, sizing limits and dates consistent, but intentionally change entries, exits and fundamental eligibility together; they do not isolate which momentum component caused the deterioration.

Momentum had 60 final stop exits, four final gap-stop exits, 51 daily EMA exits and two window-end exits. Ten trades had partial-profit fills; their full trade P&L is attributed to their final exit reason, not counted as ten additional trades. The 60 stop-exit trades collectively lost INR 143,372.74. This group includes breakeven stops as well as initial stops, so this count is not a count of full 6% losses. The 51 EMA-exit trades collectively gained INR 75,649.35, but include losing trades too. Average filled initial position notional was INR 37,940.14; INR 800,000 was a virtual-NAV position ceiling, not a guaranteed allocation.

All buy/sell quantities reconciled, the last account mark had zero positions, and final equity reconciled to initial equity plus trade P&L minus interest within floating-point tolerance. Financing aggravated the loss but did not create it. Increased gross exposure did not improve returns. Do not deploy this version or claim that this negative experiment disproves all momentum strategies. Any next test should isolate a small number of entry/exit components and use chronological validation, rather than optimize this same window until it looks profitable.

[Jegadeesh and Titman's NBER research](https://www.nber.org/papers/w7159) supports the existence of historical return momentum in the studied settings. [AQR's momentum investing review](https://www.aqr.com/-/media/AQR/Documents/Insights/White-Papers/The-Case-for-Momentum-Investing.pdf) discusses the broader evidence and practical considerations. Neither validates these particular breakout, RVOL, EMA or exit thresholds, this Indian stock dataset, or this leveraged account model.

[Daniel and Moskowitz's momentum-crash research](https://www.nber.org/papers/w20439) documents important momentum tail risks in the portfolios studied. Its findings cannot be mechanically applied to this long-only breakout implementation, but are a reason to measure drawdown and tail losses rather than assume persistence is safe.

Compare after-cost, after-interest account returns, expectancy, drawdown, worst/tail trades, holding periods, gross exposure and margin liquidations. Then test a small predeclared set of variants on chronological validation windows and run a genuinely untouched period. Ablations should establish whether volume, ranking and partial exits add value; adding more conditions is not automatically an improvement. Preserve failed results rather than tuning only until a profitable combination appears.
