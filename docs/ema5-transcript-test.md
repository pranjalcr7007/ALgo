# 5 EMA transcript: long-only intraday test

## What is being tested

The user supplied Subasish's modified 5 EMA interview/video transcript. It distinguishes five-minute shorts and fifteen-minute buys. This first experiment tests only the long cash-stock leg on the existing 500-symbol universe. It is not an options/index-derivative test and does not implement the short leg. In particular, overnight cash MTF is not assumed to support short positions.

The transcript's buying description is abbreviated and refers back to another video. The explicit mirrored interpretation here is: a completed fifteen-minute candle lies entirely below EMA5, then buy when its high breaks. This is an interpretation, not a verified complete reproduction of the speaker's execution.

## Fixed first-run rules

- Session-anchored fifteen-minute candles; exclude incomplete bins. SMA-seeded EMA5 of closes.
- An alert requires high < EMA5, so neither body nor upper wick touches the average.
- Entry trigger = alert high plus one basis point. The buffer is a declared numerical assumption, not a historical exchange tick-size rule.
- The alert becomes usable only when its candle closes. It is valid during the following fifteen-minute bin, replaced or cancelled by the next completed candle, and cannot carry overnight.
- One trigger attempt per alert, even if the portfolio cannot accept it. A new alert can provide a later attempt.
- A minute's high reaching the trigger permits a stop-entry fill at max(minute open, trigger), plus the standard entry slippage. This handles gaps above the trigger without filling at an unavailable lower price.
- Stop = alert candle low. No arbitrary 2% or 6% stop is substituted. Size uses the distance from filled entry to that low plus the existing approximate friction allowance.
- Target = filled entry + 3 times the entry-to-stop distance. This is a fixed gross-price 3R research target from the transcript's risk/reward examples, not a net-cost 3R guarantee.
- No partial targets, automatic breakeven or discretionary trailing.
- At most four filled entries per day across the account, not four per stock. Simultaneous candidates are prioritized by completed alert-candle turnover, then symbol.
- No new entries at or after 15:00. Square off at the first observed minute open at or after 15:20. Exit at the last available bar if an earlier symbol-data end occurs.

Gap zones, range-shift classification and discretionary aggressive sizing have no numerical definitions in the transcript and are excluded from this first core-setup test. No fundamental veto, RSI/Supertrend gate, relative-strength rank or 52-week breakout condition is retained.

## Account and execution

Preserve the comparison funding profile: INR 200,000 real initial equity, INR 2,000,000 capped virtual sizing NAV, 2.4% desired risk / 40% maximum position ceiling, ten positions, 4x real-equity gross-exposure limit, 10% aggregate real-equity planned-risk budget and 1% of the previous observed minute's volume for entry participation. Those caps, not virtual cash, determine affordable quantities. The transcript's discretionary quantity boosts are not added.

Apply 5 bps slippage and 12 bps fees per side. The established end-of-day net-borrowing model accrues 10% annual interest daily including weekends. Daily square-off will ordinarily leave no overnight balance, but that does not mean a real broker permits these intraday trades without funding charges. Intraday eligibility, leverage, pledge charges, spreads, circuits, tick sizes and exit liquidity are not modeled. This is a synthetic leveraged intraday comparison, not verified m.stock product behavior.

Tick ordering is unavailable. Entry time is labelled by the trigger minute's start, but the actual trigger can occur later within that minute. Size and maintenance use pre-minute marks. If the entry minute's low crosses the stop, stop-first processing counts a loss even if that low could have preceded the trigger. This is a conservative ambiguity convention, not proof of the real intraminute path. Pre-trigger marks can also make entry sizing more conservative than sizing at the exact trigger time.

Margin maintenance is checked at observed opens; marked minute-close leverage can briefly cross 4x before liquidation. Square-off is evaluated after a gap stop but before other ordinary strategy exits at that open. Target/stop fills pay normal friction. A small candle stop can be dominated by round-trip costs despite a quoted 3R gross target.

## Data and reproduction

Dates: August 1, 2025 through August 31, 2026. Reuse raw minute OHLCV from `reports/full/execution/quality_reversion`; ignore cached old entry and exit flags. No new candle download or minute-cache copy is needed. The source's current-universe survivorship bias, corporate-action uncertainty and incomplete session coverage remain. This is previously studied development data, not a fresh holdout.

```sh
.venv/bin/python scripts/research_momentum.py \
  --ema5 --prepared-from reports/full \
  --start 2025-08-01 --end 2026-08-31 \
  --out reports/ema5-long-intraday-aug2025-aug2026-v2
```

Implementation: `nifty_strategy/ema5_reversal.py`, the optional EMA5 path in `nifty_strategy/sr_backtest.py`, and `scripts/research_momentum.py --ema5`. The original strategy remains available. Tests: `tests/test_ema5_reversal.py`; full suite before run: 124 passed.

The v1 report is a failed preparation attempt, explicitly marked failed in its metadata: HEROMOTOCO had no requested-window feature rows, exposing an empty-group handling bug. The fix preserves empty histories without inventing signals. v2 is the restarted run; do not treat v1 as a completed backtest.

For compatibility, feature outputs retain names `daily_features.parquet` and `candidate_signals.csv`, but this mode stores fifteen-minute features and untriggered alert candles, respectively. Alert counts are not filled trades and are not triggered-order counts. `coverage.csv`'s inherited complete-session column counts complete fifteen-minute bins in this mode. Numerical percentage stop/target fields in execution config are unused compatibility fields; actual stops and targets are per-trade candle levels.

Review net profit after all friction/funding, drawdown, actual win/loss size, turnover, fees, rejected opportunities and margin liquidations. Compare with original swing results only as an account outcome, not an apples-to-apples claim about holding period or short/derivative performance. Do not adopt the strategy from one positive run, or conclude that the speaker's complete strategy fails from one negative cash-stock approximation.

## Completed outcome and validation caveat

Completed report: `reports/ema5-long-intraday-aug2025-aug2026-v2`. Cash and buy/sell quantities reconciled, no positions remained at the final mark, and filled entries never exceeded four per day. Source fingerprints matched the code used by the run.

| Metric | EMA5 long-stock approximation | Original support-only MTF |
| --- | ---: | ---: |
| Final real equity | INR 3,776.17 | INR 211,868.71 |
| Return after interest | -98.11% | +5.93% |
| Maximum minute-mark drawdown | -98.38% | -39.43% |
| Closed trades | 1,054 | 27 |
| Win rate after trading costs, before financing allocation | 26.85% | 55.56% |
| Profit factor before financing allocation | 0.386 | 1.110 |
| Trading P&L before interest | INR -196,219.58 | INR +16,080.71 |
| Financing interest | INR 4.25 | INR 4,211.99 |
| Forced margin liquidations | 146 | 0 |

There were 445 stops, 21 gap stops, 79 targets, 363 square-offs and 146 margin exits across 406 traded stocks. Explicit fees totalled INR 119,692.36 and are already included in trading P&L. Adding back fees on the same realized quantities/fill prices still leaves INR -76,527.22, but that is a fixed-fill diagnostic, not a lower-fee portfolio rerun: different costs would change equity, leverage and later quantities. Slippage remains embedded in this diagnostic. Do not conclude that fees alone explain the loss or that these retained swing-cost approximations are a verified intraday broker tariff.

Average winning trade net return was +1.174%; average losing trade net return was -0.974%, unweighted by capital and excluding interest allocation. None of the 79 target exits had negative trade P&L in this actual run. The initial concern about very narrow targets being absorbed by friction was a possibility to check, not the observed explanation for target outcomes.

### Overnight exceptions

The result is not perfectly intraday-only. Three positions entered on October 21, 2025 had no observed 15:20 square-off in that source session and remained open into October 23: BHARTIARTL, OLAELEC and SIGNATURE. They subsequently exited on a target or stop, with aggregate P&L INR -1,906.58. Daily equity shows three open positions on October 21; this also explains the nonzero interest. These facts are recorded in `metadata.json` under `post_run_validation`.

The implementation's cutoff uses clock time on observed bars, not an exchange calendar with early session closes. A truly clean intraday evaluation needs validated session schedules and appropriate handling or exclusion of truncated/special sessions. Do not claim every position was flattened daily, do not invent a nonexistent 15:20 fill, and do not simply subtract these trades as though that were an exact portfolio rerun.

Peak marked leverage was 4.058x before next-observed-open maintenance. The configured 4x entry limit did not provide a buffer against subsequent equity declines, resulting in frequent whole-position margin liquidations. This synthetic strict-maintenance model and aggressive virtual-NAV sizing are material parts of the negative account outcome.

Conclusion: do not trade this implemented version. The setup/account/cost combination performed severely poorly, with an additional short-session data caveat. This does not establish the result of the speaker's short leg, index/options implementation or discretionary gap/range sizing. A more faithful next evaluation would require the intended instrument, verified costs/margin rules and a session-calendar-aware intraday simulator, followed by independent validation rather than retrospective threshold tuning.
