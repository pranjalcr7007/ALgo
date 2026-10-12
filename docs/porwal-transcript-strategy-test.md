# Porwal interview: explicit daily strategy test

## Scope

This separate experiment translates the user-supplied Ashwin Porwal interview transcript, titled "Secret of making big money from the Stock Market", into reproducible daily rules. It is not a claim to reproduce his complete personal system or performance. The working support-only strategy remains unchanged.

Important transcript sections: liquidity at 00:44 and 00:59; small-risk attempts and failed follow-through at 00:47-00:52; basic moving-average/high template at 01:05; moving-average exits at 01:34-01:38. These are practitioner statements, not independently verified empirical evidence.

## Frozen rules

Evaluate only complete 375-minute regular daily candles:

1. Daily close > SMA50 > SMA200.
2. SMA200 today > SMA200 twenty complete sessions ago. The slope lookback is an implementation assumption.
3. Daily close exceeds the highest high of the prior 252 complete sessions. Today's high is excluded. Require a fresh false-to-true transition, not another buy on every day above the reference.
4. Ten-session average of daily close times volume >= INR 1 billion (INR 100 crore). This is a turnover proxy, not exact traded value. It is not RVOL >= 2.
5. Entry signals and fills are on weekdays; enter at the next observed minute open after the completed daily signal. Prioritize simultaneous candidates by descending signal-day turnover and then symbol.

No old RSI/Supertrend entry, support-zone exit or fundamental veto is used. No cross-sectional top-20% requirement is used. There is no fresh benchmark/sector-relative-strength series in this implementation. VCP, F&O exclusion, sector rotation, market-breadth regime and discretionary selection are omitted rather than silently approximated as equivalent.

## Exits

- Hard stop: 2% below filled entry, active immediately. An opening gap below the stop fills at the observed open; ordinary stops use the established intrabar stop-first convention and friction.
- SMA exit: completed daily close < SMA10; sell at the next observed open. The fixed SMA10 is a choice from the speaker's SMA5/SMA10 examples, not a volatility- or angle-selected best period.
- Failed follow-through: on the first subsequent observed session after entry, when the entry session's completed daily candle becomes available, sell if that close is below the filled entry and below the preceding daily close. This interprets his one-day failed-entry examples. It is not a generic exit on every later down day, nor the intraday twenty-minute rule.
- Stop has priority, then daily SMA exit, then failed follow-through. The failure reason may therefore be classified as SMA exit if both hold.
- No fixed profit target, no partial sale, no automatic breakeven move and no pyramiding. The speaker's 50/50 partial examples give no reproducible universal trigger, so they are not invented here.
- Retain a disclosed administrative 60-session holding cap and mandatory last-available-bar liquidation. Neither is attributed to the speaker.
- Re-entry requires a fresh original signal. No mandatory four retries. Transaction costs and changed sizing mean four small losses are not equivalent to one large loss.

## Funding and data

Use the user-comparison account, not the speaker's personal account: INR 200,000 real initial equity; INR 2,000,000 capped virtual sizing reference; 2.4% desired trade-risk and 40% position ceiling; 4x real-equity gross leverage cap; 10% aggregate real-equity planned-risk budget; at most ten positions; entry size <= 1% of the preceding minute's volume. Virtual capital is not spendable cash. Equity evolves and the established capped virtual-NAV formula continues to apply.

Slippage: 5 bps per side. Approximate fees: 12 bps per side. Net negative end-of-day cash accrues 10% annual interest / 365 each calendar day, including weekends. Margin breaches are checked at observed minute opens and may cause forced liquidation. Broker eligibility, individual haircuts, trading circuits, exit liquidity and extra broker charges are not modeled. All these are comparison assumptions, not verified broker terms.

Reuse only raw OHLCV in `reports/full/execution/quality_reversion`, overriding its cached entry/exit flags. A 550-calendar-day warmup supplies completed daily history; insufficient histories cannot meet the 252-session rule. Test dates are August 1, 2025 through August 31, 2026 across the same 500 source symbols. Source data use a current-universe snapshot with unverified corporate-action consistency; this previously studied window is development evidence, not an untouched holdout.

## Implementation

- `nifty_strategy/transcript_momentum.py`: daily SMA/turnover/breakout features and causal minute-stream adapter.
- `scripts/research_momentum.py --transcript`: separate mode; earlier momentum mode remains available without the flag.
- `nifty_strategy/sr_backtest.py`: optional transcript execution behavior; disables target/breakeven only for this mode. The numerical execution-config target is an unused compatibility field, not an active target.
- `tests/test_transcript_momentum.py`: fresh breakout, indicator causality, disabled target/breakeven and first-session-only failure tests. Full suite: 118 passed before the run.

```sh
.venv/bin/python scripts/research_momentum.py \
  --transcript --prepared-from reports/full \
  --start 2025-08-01 --end 2026-08-31 \
  --out reports/porwal-transcript-daily-mtf-aug2025-aug2026-v1
```

Use a new output directory for repeats. The report includes actual fills, closed trades, daily equity, the candidate ledger, coverage, daily features, source hashes and complete settings. Candidate signals include some pre-start boundary days and are not executed-trade counts. Final equity includes financing; trade win rate and profit factor do not allocate financing per trade.

## Evaluation

Compare account return after costs/interest, drawdown, expectancy, tail losses, holding periods, leverage and forced liquidations with the matching original support-only MTF run (+5.93% return, 39.43% maximum drawdown, INR 4,211.99 interest, 27 trades). The standalone momentum v1 and hourly momentum-fade overlay are different experiments, not the baseline of this one.

Even a positive result would validate only these declared assumptions on this dataset/window. It would not verify the speaker's claimed returns or prove that the omitted discretionary rules are unnecessary. Do not retrospectively switch SMA periods, highs or stop percentages solely to improve this result; any further candidates need predeclared tests and chronological validation.

## Completed outcome

Results: `reports/porwal-transcript-daily-mtf-aug2025-aug2026-v1`. Cash and buy/sell quantities reconciled; no positions remained at the final mark. Full test suite before execution: 118 passed.

| Metric | Transcript approximation | Original support-only MTF |
| --- | ---: | ---: |
| Final real equity | INR 85,820.97 | INR 211,868.71 |
| Net return after interest | -57.09% | +5.93% |
| Maximum minute-mark drawdown | -68.50% | -39.43% |
| Trades | 215 | 27 |
| Win rate before interest allocation | 14.88% | 55.56% |
| Profit factor before interest allocation | 0.753 | 1.110 |
| Trading P&L before interest | INR -98,852.24 | INR +16,080.71 |
| Interest | INR 15,326.79 | INR 4,211.99 |
| Average holding sessions | 2.94 | 5.52 |
| Average gross exposure / real equity | 1.805x | 0.524x |
| Forced margin liquidations | 25 | 0 |

Exit breakdown, whole-trade P&L after trading friction but before financing:

| Final exit | Trades | Aggregate P&L |
| --- | ---: | ---: |
| Daily SMA10 | 35 | INR +282,039.70 |
| Hard stop | 111 | INR -284,958.18 |
| Failed follow-through | 35 | INR -28,631.39 |
| Gap stop | 5 | INR -9,541.18 |
| Margin liquidation | 25 | INR -62,411.15 |
| Window end | 4 | INR +4,649.96 |

The strategy produced 32 winning trades across 123 traded symbols. Average winning trade net return was +6.91%; average losing trade net return was -1.81%, unweighted by trade notional and excluding financing allocation. Some winners were substantial: BHARATFORG approximately +22.96%, ADANIENSOL +26.02%, and CANBK +10.80% after trading friction. However, the observed win frequency was too low for these winners to compensate for the losing attempts and account costs.

Explicit transaction fees totalled INR 72,530.17 and are already included in trading P&L; do not subtract them again. Slippage is embedded in fill prices. More trading and higher average exposure increased total financing costs despite shorter individual holding periods.

Peak minute-close leverage was 4.172x. This does not mean entries were permitted beyond the configured 4x limit: the inherited model checks maintenance at subsequent observed minute opens, so adverse price marks can temporarily cross the limit before forced liquidation. Actual broker monitoring, stock eligibility, circuits and charges can differ. The 25 margin exits are a material adverse result, not a benign strategy detail.

Conclusion: do not adopt this daily approximation with the tested virtual-NAV sizing and MTF profile. The simplified high/MA/turnover entry does not capture the speaker's discretionary quality selection, VCP, relative strength or regime judgments. The result is evidence against this declared implementation/account combination, not proof that his full personal strategy has these results. Preserve the original strategy and this negative test; do not change thresholds retrospectively to disguise failure.
