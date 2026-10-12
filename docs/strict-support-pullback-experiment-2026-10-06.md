# Strict Support Pullback Experiment

Independent cash-funded research, not a change to the preferred swing-plus-ETF strategy. Below a historical mean is not proof of fundamental undervaluation. Strong support is a measurable hypothesis, not a promise of recovery.

## Entry Gate

1. Completed daily close is at least two Wilder ATR14 below SMA50. SMA200 must be above its value twenty completed observed sessions earlier.
2. Use only swing lows strictly below their three preceding and three following daily lows. A pivot becomes usable only after its three following candles close, and must have been confirmed before the setup session.
3. Cluster confirmed lows from the previous 252 observed sessions. Full cluster diameter may not exceed 0.5 current ATR. Zone center is median pivot price; zone boundaries are center plus/minus 0.25 ATR.
4. Require at least three distinct historical reactions, at least ten sessions apart. Each must have closed at least 1.5 ATR above the zone upper boundary within ten sessions of its pivot. All required reaction evidence must have completed before the current setup session. The last reaction must originate within sixty sessions.
5. Prior completed closes below zone lower boundary minus 0.1 ATR invalidate older reaction evidence. A break on the touch day is known at that day's close, not midnight; the same touch cannot be counted as a new post-break reaction.
6. Setup candle range must overlap the zone or approach its upper edge within 0.1 ATR. Its low must remain above the proposed stop, and its close cannot be below the confirmed-break boundary.
7. Freeze the support boundaries and ATR, the stop at lower boundary minus 0.25 ATR, and the setup SMA50 target. Do not move support down to accommodate a loss.
8. For the revised `support_bounce` policy, within the next five completed observed sessions, require close above the previous candle close, above the support upper boundary, above its own open, and in the top 35% of its daily range. Volume must be at least 1.2 times the preceding twenty-session median, excluding the confirmation day. Require gross mean-recovery reward relative to stop plus a 0.5% cost allowance to be at least 2:1. The initial `strict` policy instead required a previous-high breakout, top-25% close, 1.5 volume ratio and three-session expiry.
9. Cancel an active setup when its stop is touched, a completed close breaks frozen support minus 0.1 frozen ATR, the frozen target has already recovered, or five sessions expire. A new setup can then form, but an active setup is not continually moved.
10. Reuse the existing quarterly quality-reversion veto at confirmation: missing/stale/incomplete records skip; evaluable records require the existing profit-growth and prior-high-discount conditions. Do not call these records historical ROE/ROCE/P-E evidence.
11. At the next session open, slipped entry must still be below the frozen target and above the stop, with at most 8% entry-to-stop distance. Reward-to-risk after modeled adverse exit slippage and a conservative 0.5% cost allowance must still be at least 2:1. Missing next-session complete bar cancels entry.

If multiple zones qualify on a setup day, choose most reactions, then most recent reaction completion, then highest zone upper boundary. None of these choices uses the subsequent trade outcome.

## Monthly Selection

At most two successful entries, in distinct stocks, per calendar month. Zero-entry months are permitted. No guaranteed one-or-two selection count and no month-end hindsight ranking.

Simultaneous pending entries rank by known confirmation information: reaction count, plus `min(reward/risk,5)/10`, plus `min(volume_ratio,3)/100`, with symbol as deterministic tie breaker. Entries on different days are accepted sequentially; the first two successful purchases consume the quota. A rejected entry does not consume a slot. The engine exports uncapped qualifying signals and quota rejections separately.

A quota limits activity; it does not make weak signals better. Judge gate quality from its uncapped signals as well as the realized portfolio, rather than claim scarcity proves predictive strength.

## Risk, Exits And Data

- INR 500,000 cash; no leverage, averaging down or virtual capital.
- 1% planned risk and 10% position-notional limit, each measured against current real NAV. Maximum ten positions. Conservative quantity sizing includes a 0.5% estimated transaction-cost allowance, actual entry cash costs and 1% of the previous twenty-session median daily volume.
- Frozen structural stop, frozen setup SMA50 target, sixty observed-session holding limit, end-of-data liquidation.
- Rupeezy Trader cash-delivery cost model retained: STT, brokerage, applicable exchange/SEBI/IPFT/stamp/GST/DP charges. No MTF interest. Sale proceeds held until the next observed session.
- Five bps adverse slippage each side. Gap-aware stops; stop first when both barriers are crossed in a daily candle.
- Reuse all 484 daily caches from `reports/daily-pullback-cash-484stocks-2023-2026-v2/daily`. No downloads or changes to stock sources. Price sources remain cached FYERS plus repairs. The cache starts at the run window; support history before that window is unavailable here.
- Daily OHLC execution proxy, not minute fills; intraday exit timestamps are represented at session close. Current membership, unverified corporate-action adjustment, missing-session filtering and modeled fundamental availability remain limitations. This is repeatedly studied development data, not an unseen holdout. Stops may execute worse than the entry-distance limit during gaps or circuits.

## Implementation

- `nifty_strategy/support_pullback.py`: strict support and recovery features.
- `nifty_strategy/daily_pullback.py`: existing cash simulation, with optional monthly cap, actual-entry reward/risk filter and signal ranking. Existing defaults are preserved.
- `scripts/research_support_pullback.py`: full cached-universe research runner.
- `tests/test_support_pullback.py`: support evidence, break timing, prefix invariance, quota/ranking and opening-gap reward/risk tests.
- Authoritative revised-bounce results: `reports/strict-support-pullback-cash-484stocks-2023-2026-v3/`.
- Initial strict policy: `reports/strict-support-pullback-cash-484stocks-2023-2026-v2/`.
- v1 used the initial session-date break representation before the explicit closing-time correction. Use v2 for findings.

```sh
.venv/bin/python scripts/research_support_pullback.py \
  --confirmation support_bounce \
  --out reports/strict-support-pullback-cash-484stocks-2023-2026-v4
```

Outputs include full features, uncapped candidate signals, coverage and veto counts, source hashes, portfolio decisions, trades, charges, equity and summaries. A new output directory is required.

## Findings

The initial strict gate generated zero confirmations and zero trades. The revised bounce gate was defined after observing excessive scarcity, not after selecting profitable trades; this is still development calibration and not fresh validation.

Across 484 stocks, May 2023-August 2026, the revised gate produced:

- 197 strong-support setups.
- 223 above-support, above-prior-close confirmation-day observations during active setups (multiple observations per setup are possible).
- 128 also met bullish candle/location requirements.
- 46 also met the volume requirement.
- Only four met all of those requirements plus the 2:1 signal reward/risk requirement and trend gate.
- The existing quarterly veto rejected two, leaving two tradable signals.
- Two trades executed; the monthly quota did not reject any signal.

| Metric | Revised bounce result |
|---|---:|
| Initial cash | INR 500,000 |
| Final equity | INR 495,670.80 |
| Net return | -0.87% |
| Maximum daily-mark drawdown | -1.83% |
| Trades | 2 |
| Win rate | 0% |
| Transaction fees | INR 517.43 |
| MTF interest | INR 0 |
| Mean holding sessions | 14.5 |
| Average daily-mark capital utilization | 0.366% of real NAV |

| Stock | Entry | Exit | Support reactions | Net P&L | Exit |
|---|---|---|---:|---:|---|
| MSUMI | 18 Nov 2024 | 23 Dec 2024 | 3 | INR -861.51 | Structural stop |
| RECLTD | 5 Feb 2025 | 12 Feb 2025 | 4 | INR -3,467.69 | Structural stop |

The smaller portfolio loss and drawdown are primarily a consequence of almost all capital staying idle, not evidence that the entry gate is profitable. Two trades cannot establish reliable strategy performance. Source corporate-action caveats still apply to these stocks.

The gate overshot the requested activity: two trades across forty calendar months, not one or two trades each month. Thirty-eight months had no entries. The strongest bottleneck after candle/volume confirmation was the 2:1 mean-target reward/risk requirement. A future activity calibration should vary a small predefined set of confirmation thresholds while retaining support evidence and risk limits, and must not pick settings merely for the best historical P&L.

Do not deploy or merge this candidate. The preferred combined strategy is unchanged. All 292 tests passed, including a positive synthetic support-bounce signal, frozen references, prefix invariance, actual-open reward/risk, support-break timing and successful-fill monthly quota accounting.
