# Nifty 500 Swing Trading Research: Current Findings

Last updated: 1 October 2026

This document is the durable handoff for the Nifty 500 positional swing-trading
research. It records what was implemented, what the tests actually showed, the
current candidate policy, the data and simulation assumptions, and the next
questions to answer. It should be read before changing the strategy or running
another large experiment.

## Current status

The strongest current research candidate is:

- technical entry: 15-minute close crossing above aligned hourly Supertrend;
- momentum/liquidity gates: 15-minute RSI from 55 through 70 inclusive and
  hourly turnover above INR 1 billion;
- trend gate: hourly Supertrend direction bullish;
- quarterly quality-reversion gate used as a veto when it is evaluable;
- exit: 6% hard stop, 6% profit target, confirmed support-break exit, and a
  maximum holding period of 10 observed sessions;
- costs: 5 bps slippage and 12 bps fee approximation per side;
- recommended research sizing: 1.8% NAV risk budget per accepted entry, with a
  30% NAV maximum position and at most 10 simultaneous positions.

The 1.8%/30% sizing is the current recommendation for further validation. It is
not a live deployment decision. A 2.4%/40% variant earned more in the development
backtest, but its single-stock concentration, gap exposure, and worst loss were
materially larger.

## Strategy flow

For each stock, the signal engine builds completed 15-minute bars and completed
60-minute bars. Hourly values are aligned backward to the signal bar, so a
forming hourly candle cannot qualify an entry.

An entry candidate requires all of the following at the same completed
15-minute timestamp:

1. The 15-minute close crosses from at/below to above the aligned hourly
   Supertrend line.
2. RSI(14) on the 15-minute series is between 55 and 70, inclusive.
3. Hourly turnover is greater than INR 1,000,000,000.
4. The aligned hourly Supertrend direction is bullish.
5. The timestamp is on a weekday. This excludes weekend special sessions.
6. The point-in-time quality-reversion veto does not reject the entry.

The signal executes at the next observed minute open with configured slippage.
Position quantity is the minimum permitted by:

- the NAV risk budget divided by the 6% stop distance plus round-trip cost;
- the maximum position fraction of NAV;
- available cash;
- the 1% volume-participation limit.

The simulator uses integer share quantities. It does not pyramid, average down,
or hold multiple lots of the same symbol concurrently.

## Fundamental veto

The configured screen is `quality_reversion`. It is a veto on an otherwise valid
technical entry; fundamentals do not generate entries.

The backtests documented here used:

`data/screener_historical_quarters.csv`

with `Non-Consolidated` scope and a maximum age of 180 days. This source models
availability for Screener history. It is not equivalent to a fully verified
filing-specific, revision-aware institutional database.

When sufficient point-in-time quarterly history exists, the latest available
quarter must satisfy:

- positive net profit in each of the latest four quarters;
- latest-quarter sales greater than the corresponding quarter one year earlier;
- latest-quarter net profit greater than the corresponding quarter one year
  earlier;
- entry price between 15% and 40% below the highest daily high from the prior
  252 completed sessions. At least 200 observations are required for this price
  reference.

The required comparison uses only information available at the signal time.
The current user-selected missing-data rule is permissive:

- missing, incomplete, or stale quarterly data skips the fundamental check and
  allows the technical entry;
- complete/evaluable fundamentals that fail the rules reject the entry;
- evaluable fundamentals without enough prior price history reject the entry.

This behavior is intentional because historical fundamental quality is not yet
trusted enough to exclude every stock with missing records.

Historical ROE, ROCE, and P/E are not available in this backtest source, so the
implemented historical gate is not the complete original quality-reversion idea.
It substitutes persistent profitability, year-over-year sales/profit growth, and
the 52-week correction range.

The newer files under `data/fundamentals/` include quarterly filings, corporate
actions, and index membership schemas. They were not used by the current full
result. A future migration must be treated as a new experiment because changing
availability timestamps, scope, revisions, corporate-action exclusions, or
historical membership can change the opportunity set.

## Support and resistance exit

The selected exit policy is `support_only`. Every position starts with:

- hard stop: 6% below the slipped entry price;
- profit target: 6% above the slipped entry price;
- maximum holding period: 10 later observed sessions;
- no trailing stop;
- no generic Supertrend/trend exit;
- no averaging down;
- no resistance-based partial sale or runner.

The support overlay can close a position before its percentage stop. Support
zones are built from confirmed daily pivot lows using only data available at the
time. Relevant defaults are:

| Setting | Value |
| --- | ---: |
| Daily lookback | 120 sessions |
| Pivot confirmation | 2 bars on each side |
| ATR period | 14 |
| Zone half-width | 0.25 ATR |
| Maximum cluster span | 0.50 ATR |
| Minimum reactions | 2 |
| Reaction distance | 1.0 ATR |
| Reaction window | 5 sessions |
| Minimum reaction separation | 3 sessions |
| Recent-session window | 60 sessions |
| Break buffer | 0.10 ATR |

At entry, the simulator freezes the nearest eligible support zone. A position
exits for `support_break` when an already-completed hourly close is below the
zone's lower boundary minus 0.10 ATR. The level never moves downward to excuse a
loss.

Execution is conservative when minute OHLC is ambiguous: the stop is processed
before the target if both are touched in the same minute. Opening gaps through a
stop fill at the adverse open. Standing targets fill at their target price. Exit
liquidity, bid/ask queues, circuit limits, and market impact are not modeled.

## Full-period development test

The principal report is:

`reports/full/comparison.csv`

The command requested 1 October 2022 through 1 September 2026 with 550 calendar
days of warm-up. The effective portfolio interval was 2 May 2023 through
1 September 2026 because earlier usable signals were unavailable after data and
warm-up requirements. The current Nifty 500 snapshot was used, with `DUMMYHEG`
explicitly excluded. This creates survivorship bias.

Baseline sizing was 1.2% NAV risk per trade and a 20% maximum position:

| Metric | Result |
| --- | ---: |
| Initial capital | INR 1,000,000 |
| Final equity | INR 1,327,831 |
| Total return | 32.78% |
| CAGR | 8.87% |
| Maximum minute-mark drawdown | -7.98% |
| Trades | 215 |
| Win rate | 59.07% |
| Profit factor | 1.51 |
| Daily Sharpe, zero risk-free rate | 1.06 |
| Mean P&L per trade | INR 1,525 |
| Mean net return per trade | 103.81 bps |
| Worst trade | INR -19,958 |
| Worst 5% mean P&L | INR -15,592 |
| Mean holding period | 6.27 sessions |
| Average gross exposure | 23.94% |
| Peak gross exposure | approximately 100% |
| Rejected entries | 11 |

The return was concentrated by entry year:

| Entry year | Trades | Win rate | Aggregate trade P&L |
| --- | ---: | ---: | ---: |
| 2023 | 43 | 44.19% | INR -19,743 |
| 2024 | 114 | 63.16% | INR 243,150 |
| 2025 | 31 | 64.52% | INR 76,120 |
| 2026 through August | 27 | 59.26% | INR 28,304 |

Approximately 74% of full-period profit came from 2024. The strategy was
profitable after 2024, but the one-year result should not be projected as the
normal annual return.

Exit attribution in the baseline full run was:

| Exit reason | Trades | Win rate | Aggregate P&L |
| --- | ---: | ---: | ---: |
| Target | 92 | 100% | INR 872,750 |
| Maximum holding period | 77 | 44.16% | INR -56,700 |
| Hard stop | 37 | 0% | INR -428,604 |
| Support break | 6 | 0% | INR -28,507 |
| Gap stop | 2 | 0% | INR -32,560 |
| End of data | 1 | 100% | INR 1,451 |

The target winners fund the strategy. Hard stops are the main loss source, while
the ten-session time exits are mildly negative in aggregate. This does not prove
that simply removing or extending the time exit will improve the portfolio; doing
so changes capital availability and overlap.

## Favorable one-year result

The report at `reports/latest/comparison.csv` covers 1 November 2023 through
31 October 2024 and uses the same config and fundamental screen. It produced:

| Metric | Result |
| --- | ---: |
| Final equity | INR 1,283,584 |
| Total return/CAGR | 28.36% / 28.38% |
| Maximum drawdown | -7.94% |
| Trades | 123 |
| Win rate | 63.41% |
| Profit factor | 1.98 |
| Daily Sharpe | 2.04 |
| Average gross exposure | 45.04% |

This was a favorable regime and includes much of the strong 2024 contribution.
It demonstrates that the strategy can perform strongly when suitable signals are
abundant. It does not establish a 20%-30% expected annual return.

## Capital-utilization experiment

The full baseline averaged only 23.94% gross exposure. Average open positions
were 1.63, the median was one, and the portfolio held no position on 33.70% of
observed sessions. It never exceeded seven positions despite allowing ten.

Portfolio-only sizing overrides were added to
`scripts/research_sr_exits.py`. They can reuse prepared entry streams and level
books because sizing is applied during shared-cash simulation rather than signal
preparation.

Three sizes were compared on the identical cached opportunity set:

| Risk / position cap | Final equity | Total return | CAGR | Drawdown | Sharpe | Avg exposure | Trades | Rejected |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| 1.2% / 20% | INR 1,327,831 | 32.78% | 8.87% | -7.98% | 1.06 | 23.94% | 215 | 11 |
| 1.8% / 30% | INR 1,449,458 | 44.95% | 11.77% | -9.52% | 1.18 | 28.79% | 209 | 17 |
| 2.4% / 40% | INR 1,524,932 | 52.49% | 13.49% | -11.12% | 1.20 | 31.09% | 206 | 20 |

Tail-loss comparison:

| Risk / cap | Worst trade | Worst 5% mean | Profit factor | Mean P&L |
| --- | ---: | ---: | ---: | ---: |
| 1.2% / 20% | INR -19,958 | INR -15,592 | 1.51 | INR 1,525 |
| 1.8% / 30% | INR -30,061 | INR -23,506 | 1.59 | INR 2,151 |
| 2.4% / 40% | INR -40,354 | INR -30,050 | 1.62 | INR 2,548 |

The 30% variant is the preferred next-stage setting. It captured most of the
benefit from larger allocations with less concentration than the 40% variant.
The 40% version also crowded out more overlapping signals. Its apparent drawdown
may understate live risk because one severe overnight gap in a 40% position can
exceed the candle-model loss.

Sizing alone cannot meet the original 20%-30% CAGR goal. Even the 40% variant
raised average exposure only to 31.09%, because a larger position cannot deploy
cash on days with no accepted signal. Further concentration would make the
portfolio depend heavily on one or two stocks.

## What earlier experiments taught us

Several stricter or popular entry filters were explored during development,
including ADX/DI strength, rising EMA, signal-candle close location, Donchian
breakout, and a prior 51-week-high condition. Adding more gates generally reduced
the opportunity set and did not establish a stronger portfolio edge. Donchian
was tested as an entry gate, not as a separate complete trading system.

The earlier technical-only configuration initially produced negative returns.
Moving to the RSI/Supertrend/turnover rule, selecting the support-only exit, and
using the quality-reversion veto materially improved development results. These
changes were made through repeated research, so none of the periods repeatedly
inspected during selection should be described as untouched out-of-sample data.

The fundamental veto rejected only 11 entries in the full baseline run. It is
therefore not the main reason for low capital utilization. A strict, identical
full-period no-fundamental-veto comparison remains necessary before attributing
the current performance improvement to fundamentals.

## Reproduction commands

Baseline full-period run, including preparation:

```bash
.venv/bin/python scripts/research_sr_exits.py \
  --config config/support-only-quality-reversion.json \
  --universe data/fyers/universe.csv \
  --data data/fyers/candles \
  --fundamentals-file data/screener_historical_quarters.csv \
  --start 2022-10-01 \
  --end 2026-09-01 \
  --warmup-days 550 \
  --skip-missing-candles \
  --exclude-symbols DUMMYHEG \
  --skip-paired \
  --policy support_only \
  --out reports/full
```

Recommended 1.8%/30% sizing using the completed cache:

```bash
.venv/bin/python scripts/research_sr_exits.py \
  --config config/support-only-quality-reversion.json \
  --universe data/fyers/universe.csv \
  --data data/fyers/candles \
  --fundamentals-file data/screener_historical_quarters.csv \
  --start 2022-10-01 \
  --end 2026-09-01 \
  --warmup-days 550 \
  --skip-missing-candles \
  --exclude-symbols DUMMYHEG \
  --skip-paired \
  --policy support_only \
  --risk-per-trade 0.018 \
  --max-position-fraction 0.30 \
  --reuse-prepared-from reports/full \
  --out reports/full-utilization-risk18-pos30-rerun
```

The output directory must not already exist. Cache compatibility checks protect
the prepared signal data: changes to entry rules, indicator settings,
fundamentals, dates, universe, source candles, or support/resistance preparation
must trigger a new preparation. Portfolio-only sizing overrides may reuse it.

## Important files

| Purpose | Path |
| --- | --- |
| Current saved config | `config/support-only-quality-reversion.json` |
| Main research runner | `scripts/research_sr_exits.py` |
| Shared-cash SR simulator | `nifty_strategy/sr_backtest.py` |
| Signal construction | `nifty_strategy/strategy.py` |
| Fundamental veto | `nifty_strategy/fundamental_screen.py` |
| Support/resistance engine | `nifty_strategy/support_resistance.py` |
| Nifty 500 universe snapshot | `data/fyers/universe.csv` |
| Minute candles | `data/fyers/candles/` |
| Historical quarterly source used | `data/screener_historical_quarters.csv` |
| New fundamental datasets | `data/fundamentals/` |
| Full prepared cache and baseline | `reports/full/` |
| Recommended sizing report | `reports/full-utilization-risk18-pos30/` |
| Aggressive sizing report | `reports/full-utilization-risk24-pos40/` |
| Favorable one-year report | `reports/latest/` |
| Entry research notes | `docs/entry-rule-research.md` |
| Exit research notes | `docs/exit-rule-research.md` |
| SR implementation notes | `docs/sr-exit-research.md` |
| SR research proposal | `docs/support-resistance-exit-proposal.md` |

Inside each completed portfolio report, inspect:

- `comparison.csv` for headline metrics;
- `metadata.json` for exact arguments, config, hashes, included symbols, and
  caveats;
- `quality_reversion/support_only/trades.csv` for completed positions;
- `quality_reversion/support_only/fills.csv` for individual fills and fees;
- `quality_reversion/support_only/equity.csv` for the marked equity curve;
- `quality_reversion/support_only/decisions.csv` for assigned support levels;
- `coverage.csv` for symbol-level coverage and gate counts;
- `levels-SYMBOL.csv` for point-in-time zone versions.

Sizing reports intentionally reference `reports/full/execution/` through their
metadata rather than duplicating the large prepared parquet cache.

## Known limitations

The results must be interpreted with all of these limitations:

- The universe is a current Nifty 500 snapshot applied to earlier dates, creating
  survivorship and membership bias.
- The full research period has been repeatedly inspected and used to make choices.
  It is development evidence, not a fresh holdout.
- Corporate-action consistency in the candle history has not been externally
  verified for every stock.
- Some newer current-universe stocks did not exist throughout the historical
  interval. Effective coverage differs by symbol.
- Quarterly availability in the source may be modeled rather than tied exactly
  to each original filing and revision.
- The fundamental veto passes missing/incomplete/stale data by design.
- Costs are fixed approximations. The simulation lacks bid/ask spread variation,
  order queues, circuit limits, market impact, taxes by transaction type, and
  financing.
- Entry liquidity is capped by observed volume; exits assume fills and therefore
  under-model liquidity stress.
- Minute OHLC cannot reveal the true order of intrabar events. The simulator uses
  stop-first handling where necessary.
- Maximum drawdown is based on minute-close marks. Overnight gaps can produce
  worse live losses.
- Daily coverage checks cannot always distinguish exchange holidays from missing
  sessions.
- Average gross exposure is low because accepted signals are sparse. Raising
  position size cannot solve zero-signal periods.
- Parameter and policy choices were selected after many comparisons, creating
  multiple-testing and overfitting risk.

## Recommended next work

Resume in this order:

1. Run an exact full-period comparison with `--fundamental-screens none` while
   keeping dates, entries, exits, costs, and recommended sizing fixed. It needs a
   separate prepared cache because the fundamental gate changes buy flags.
2. Migrate one experiment to the point-in-time files under `data/fundamentals/`,
   including historical membership and corporate-action exclusions, then compare
   opportunity-by-opportunity against the current source.
3. Reserve a genuinely unseen chronological period or begin paper trading. Do not
   use it to tune thresholds before measuring the frozen policy.
4. Address idle cash with a separately researched, low-correlation secondary
   strategy or a cash-equivalent sleeve. Avoid increasing single-stock exposure
   above 30% merely to force utilization.
5. Investigate the 77 maximum-holding exits using a predeclared small set of time
   policies. Compare shared-cash portfolio results because longer holds alter later
   entry availability.
6. Stress costs, gaps, and exit liquidity. At minimum, rerun with 10 and 20 bps
   slippage and apply synthetic adverse overnight gaps to open positions.
7. Use walk-forward selection and block-bootstrap confidence intervals before
   treating the observed CAGR, Sharpe, or drawdown as stable expectations.

The current conclusion is that the strategy has a positive development edge with
controlled historical drawdown, especially in the 2024 regime. The recommended
30% sizing improved capital use and raised full-period CAGR from 8.87% to 11.77%,
but signal scarcity remains the binding constraint. The next return improvement
should come from validated breadth or an independent strategy, not from further
single-stock concentration.
