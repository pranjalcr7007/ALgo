# QA-rebuilt Maximum 2 ATR stretch backtest

## Scope and model

Dates: 2023-05-02 through 2026-08-31, inclusive.
Initial real capital INR 500,000. Shared virtual sizing reference INR 5,000,000.
Uniform 4x leverage; daily interest at 14% annually on net debit. Sale proceeds
immediately reduce borrowing. This is the requested legacy funding simulation,
not verified Zerodha or m.Stock eligibility, interest or settlement behavior.

Swing uses the existing support-only quality-reversion configuration with
2.4% virtual sizing risk, 40% virtual position cap and a 10% real-NAV aggregate
planned swing-stop-risk cap. The last completed hourly
`(close - EMA20) / Wilder ATR14` must be at most 2. ETF allocation is
`4 * shared real NAV / 6`; rotation and SMA40 exits retain the existing rules.
Exits are processed before ETF entries, then swing entries.

Swing entry is the existing RSI(14) 55-70 / bullish hourly Supertrend /
hourly turnover INR 1 billion rule set, with weekday entries and the stretch
gate. Stops and targets are 6%; maximum holding is 10 observed sessions.
Confirmed hourly support-break exits are enabled through `support_only`.
Trailing stops and ordinary trend exits are disabled. ETF SMA40 early exit
requires two completed daily closes below the SMA, with execution next open.
Modeled fees are 12 basis points per side; slippage is 5 basis points for
stocks and 10 for ETFs. Swing entry participation is capped at 1% of the
previous minute's volume. These are modeling assumptions, not live fill proof.

The quarterly gate remains a veto: missing, stale or incomplete fundamentals
do not automatically reject technical entries. The original seven-column
Screener quarterly file is retained, rather than switching the strategy's
fundamental data source during this replication.

## Source inventory and repairs

- Original stock minutes: `data/fyers/candles`.
- Separate fresh FYERS repair cache: `data/fyers/stretch-repair-2026-10-05`.
- ETF original source: the immutable snapshot referenced by `ETF` in
  `scripts/backtest_qa_stretch.py`.
- Independent Yahoo daily evidence:
  `data/external/stretch-yahoo-evidence-2026-10-05`.
- Fundamentals: `data/screener_historical_quarters.csv`: 6,360 rows, 500 symbols,
  no duplicate symbol-quarter keys and no missing availability dates.
- Corporate-action reference: `data/fundamentals/corporate_actions.csv`.

The old `reports/full` and original prepared stretch caches were unavailable.
Indicators and confirmed support zones therefore had to be rebuilt. This is
not an exact replay of the old 867.38% result. Source qualification can change
the universe and ETF rankings even with unchanged trading rules.

Initial stock QA flagged seven instruments with large overnight jumps and
23 with entire missing sessions after their first observation. Repairs were
downloaded into a separate folder; original raw files were not overwritten.
The FORCEMOT full-history request failed partly. Other fresh downloads did not
automatically resolve all adjustment discrepancies. Invalid/provider bars are
quarantined, not synthesized into plausible prices.

Stock acceptance requires valid OHLCV, no unresolved overnight discontinuity
above 25%, no missing full sessions after first observation, and at least 99%
regular-minute coverage. This does not establish full-period or pre-IPO
availability. Small intraday omissions require a separate held-trade audit.

For ETFs with unresolved FYERS discontinuities, a complete Yahoo daily series
is eligible only with sufficient recent FYERS overlap, matching price scale,
complete observed-session coverage and no unresolved large jumps in the
warmup/test window. No Yahoo daily bars replace stock execution minutes.
No provider is selected on the basis of its resulting portfolio profit.

## Reproduction

```sh
.venv/bin/python scripts/qa_stretch_inputs.py
.venv/bin/python scripts/repair_stretch_inputs.py
.venv/bin/python scripts/fetch_stretch_yahoo_evidence.py
.venv/bin/python scripts/backtest_qa_stretch.py
# Subsequent identical runs verify source/config fingerprints and reuse preparation:
.venv/bin/python scripts/backtest_qa_stretch.py --reuse-prepared
.venv/bin/python scripts/audit_zerodha_trade_gaps.py \
  --run reports/qa-stretch-2atr-4x-rate14-2023-2026-v1
```

Outputs: `reports/qa-stretch-2atr-4x-rate14-2023-2026-v1` contains source hashes,
stock/ETF QA, preparation configuration, execution and support/feature caches,
scores, trade/fill/decision ledgers, equity, comparison, metadata and summary.
Preparation reuse must fail if accepted raw prices or fundamentals/config
change. ETF scores are regenerated from qualified daily inputs.

## Interpretation limits

- Daily ETF proxy: intraday marks are stale until close. No bid/ask or circuit
  and exit-liquidity modeling. Stop execution can exceed planned loss.
- Original percentage charges are retained, not broker-specific statutory fees.
- Split-adjusted historical prices can be retrospectively revised; this audit
  does not certify every surviving minute's corporate-action consistency.
- Current universe and whole-history QA exclusions introduce survivorship and
  retrospective selection bias. They are not a causal live universe rule.
- Cached benchmark calendar is not an independently certified exchange calendar.
- Quarterly availability is modeled; publication/revision history is not proven
  point-in-time merely because availability dates are non-null.
- Some inherited expectancy/tail/holding statistics cover swing trades only;
  combined win rate, profit factor and charges are computed from both ledgers.
- Profit is after modeled fees and financing. Open positions must remain part
  of equity reconciliation, not be counted as closed realized profit.

Additional public sources and access limitations are documented in
`docs/backtest-data-source-alternatives.md`. The official NSE archive check
timed out; it has not been counted as a successful validation.

Verification: 248 automated tests passed during this work.
## Completed result

Final replay with all currently qualified inputs:

| Metric | Result |
| --- | ---: |
| Initial equity | INR 500,000 |
| Final equity | INR 4,865,577.13 |
| Net return | 873.12% |
| CAGR | 97.96% |
| Maximum daily-mark drawdown | 35.88% |
| Closed trades | 291 (188 swing, 103 ETF) |
| Win rate | 57.73% |
| Profit factor | 2.9575 |
| Interest paid | INR 753,294.98 |
| Modeled transaction fees | INR 403,721.35 |
| Margin liquidations | 10 |
| Ledger reconciliation error | Less than INR 0.000001 |

QA accepted 484 stocks and 43 ETFs. Six ETFs remained excluded: MIDSELIETF,
PVTBANIETF, SELECTIPO, LOWVOLIETF, NV20IETF and QUAL30IETF. Yahoo alternatives
were checked but did not pass all coverage/price requirements; none was used
in the final replay. Fresh qualified MID150BEES evidence was included.

The exact held-trade audit flags seven missing minute slots across four of
188 swing trades: CHOLAFIN (1), HDFCBANK (2), ICICIBANK (2), ZEEL (2). Missing
minutes may reflect absent prints or provider omissions. No prices were
invented, and no losing trades were retrospectively removed. The result is
not a certified gap-free or live-ready backtest.

The interim FYERS-only replay is preserved as `fyers-only-summary.json`
(INR 4,997,485.55 final equity). It is an intermediate data-reconciliation
result, not an additional strategy selected for higher profit.

Tapetide authenticated daily and adjustment checks were subsequently completed.
It does not supply stock-minute bars or ETF history through its stock tools.
Its HAL split evidence corroborates the existing exclusion rationale; it did
not change this portfolio run. Never count a successful login as verified
complete historical coverage.
