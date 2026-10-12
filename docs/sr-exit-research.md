# Running the support/resistance exit experiment

This isolated research runner leaves the production strategy, saved configs and
previous reports unchanged. It implements the first phase of
[the proposal](/Users/pranjal007/Documents/ChatGPT/ALgo/docs/support-resistance-exit-proposal.md):
baseline, support-break only, resistance-profit only, hybrid A, and partial-runner B.
All keep the 6% hard stop and baseline entry conditions. Stop extensions and
averaging down are deliberately not implemented.

From the project directory:

```bash
.venv/bin/python scripts/research_sr_exits.py \
  --config config/exit-candidate-rank-44.json \
  --universe config/nifty50-2026-09-25.csv \
  --data data/fyers/candles \
  --start 2024-09-26 --end 2026-09-25 \
  --out reports/nifty50-sr-exits-v1
```

Choose a new output directory on each run. The command refuses existing directories
to preserve results. No API credentials or downloads are needed. It reports progress
per stock during preparation and per 25,000 timestamps during each portfolio replay.
Files are checkpointed after each stock and policy, but resuming an interrupted run
is not yet supported. `metadata.json` stays `running` until all work completes.

For a short workflow check, add `--symbols RELIANCE --start 2025-01-01
--end 2025-02-28` and use a separate output directory. This is not an efficacy test.

## Outputs

| File | Meaning |
| --- | --- |
| `comparison.csv` | Five shared-cash portfolios, in fixed order; no automatically selected winner |
| `paired_entries.csv` | Each raw entry replayed independently under all five policies; overlaps allowed only in this diagnostic |
| `paired_summary.csv` | Identical, complete entry opportunities; earlier/later development periods, not fresh holdouts |
| `coverage.csv` | Entry counts, warm-up, zone versions and incomplete sessions |
| `levels-SYMBOL.csv` | Daily zone versions, reaction counts, pivot dates and confirmation timestamps |
| `POLICY/trades.csv` | One row per complete position, combining partial exits |
| `POLICY/fills.csv` | Individual purchases and sales, integer quantities, fill prices and fees |
| `POLICY/decisions.csv` | Assigned levels and breakout/runner decisions |
| `POLICY/equity.csv` | Daily marks; drawdown in summary uses minute-close marks |
| `metadata.json` | Exact config, settings, fingerprints, arguments and limitations |

The level ledger's `invalid_at` records when a break eventually became observable;
that timestamp is not treated as known at the zone's creation. Selection checks only
whether a break has already occurred at the queried timestamp. Frozen trade levels
never move down to accommodate a loss.

The paired screen uses the same starting cash and risk/quantity formula for each
independent entry. It is not a portfolio return calculation. Final-data-truncated
opportunities are removed jointly across all five policies from its summary, and
entries whose exits cross the period split are excluded from the earlier period.
The actual portfolio naturally has different later entries when a policy releases
cash earlier or remains invested longer. Review both outputs.

## Execution rules

- Closed-bar signals execute at the next observed minute open. Daily pivots require
  two completed bars on each side. Hourly runner pivots have the same confirmation lag.
- Zone clustering uses deterministic sorted groups with bounded full price diameter.
  Historical reaction episodes must be separated and completed before eligibility.
  This is a concrete bounded-distance implementation, not fitted confidence scoring.
- The first eligible resistance must clear the minimum profit/cost hurdle; no jumping
  over a nearer unsuitable zone to manufacture a better target. No level means the
  corresponding baseline exit remains active.
- Stops precede targets when both are touched inside the same minute. Opening gaps
  execute at the opening price for stops; standing targets retain their limit price.
- A partial sale raises the remaining stop only on the next observed minute. The
  remaining 6% target stays active until a previously closed hour confirms breakout.
  A target filled earlier cannot be retrospectively cancelled. Same-timestamp
  partial/confirmation ambiguity does not grant breakout permission.
- A runner's unconfirmed partial position closes on rejection, timeout or session
  end. Confirmed runners can hold overnight, but never beyond the original holding cap.
- One-share positions close fully at the partial threshold. Larger partials round
  down, with at least one share sold. Fees apply to every filled quantity.
- All sells assume available liquidity. These are friction-adjusted candle simulations,
  not a broker-order or queue model; gap/circuit/exit-liquidity risks remain.

## Sensitivity, not another large search

Run defaults first. For an execution-cost stress run, reuse the command with
`--slippage-bps 10 --out reports/nifty50-sr-exits-slip10-v1`; then separately test 20 bps.
The optional `--fee-bps` overrides the existing percentage fee approximation, not
actual statutory/delivery charges. Do not infer current exchange tax rates from it.

Other one-at-a-time settings: `--zone-width`, `--break-buffer`, `--profit-buffer`,
`--min-profit`, `--partial-fraction`, and `--confirmation-minutes`. Units are ATR
multiples, entry-price fraction, partial quantity fraction, and trading minutes within
the same session respectively. Defaults come from the proposal and are recorded.
There is deliberately no optimizer or exhaustive grid. `--skip-paired` can omit the
independent-entry diagnostic for quicker portfolio-only sensitivity runs.

Inspect net returns, expectancy, initial-risk return, drawdown, worst/tail losses,
holding periods, capital use and missed entries. `capital_session_days` is the sum
of gross invested currency at observed minute marks divided by 375, not elapsed
calendar days; it excludes overnight financing. The worst-5% statistic includes its
sample count and is descriptive, not a reliable population tail estimate.

Walk-forward parameter selection, block-bootstrap uncertainty, historical membership,
verified corporate-action adjustments, full exchange-calendar validation and
exit-liquidity stress are not implemented by this first runner. Its period labels are
explicitly development periods. Do not call the most profitable row a validated edge
or deploy it without fresh-period testing and execution review.

## Tests

```bash
.venv/bin/python -m pytest -q
```

Focused tests check baseline parity with the existing simulator, stop precedence,
gaps, next-open support exits, resistance targets, partial fills, target-before-breakout
ordering, runner timeouts/rejections, and future-data invariance of level selection.
# Selected Policy: Full Saved Nifty 500 Universe

Run from the repository root. This uses the existing cached candles, excludes the
explicit `DUMMYHEG` placeholder, and runs only `support_only` with the saved 6%
stop, 6% target, and ten-session time exit:

```bash
.venv/bin/python scripts/research_sr_exits.py \
  --config config/exit-candidate-rank-44.json \
  --universe data/fyers/universe.csv --exclude-symbols DUMMYHEG \
  --data data/fyers/candles \
  --start 2024-06-01 --end 2026-09-25 \
  --policy support_only --skip-paired \
  --out reports/nifty500-support-only-jun2024-sep2026-v1
```

The end date is inclusive. Check `coverage.csv` for actual per-stock coverage and
warmup; this command does not download or repair candles. The saved snapshot has
501 symbols before the exclusion and 500 afterwards. Results are under
`support_only/summary.json` and `support_only/trades.csv`. Output directories must
be new. Execution files use bounded row groups, closing each reader before
yielding rows to avoid keeping a file descriptor open for every stock.
