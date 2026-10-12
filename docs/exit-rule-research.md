# Exit rule research

The exit screen starts from the entries produced by
`config/rsi-supertrend-bullish-weekday-turnover-fixed-10d.json`. It tests every
combination of:

- hard stop: 2%, 3%, 4%, 5%, 6%, or 8%;
- profit target: 4%, 6%, 8%, 10%, 12%, or 15%;
- trailing stop: disabled, 3%, 5%, 7%, or 10%;
- condition exit: disabled, 15-minute close below the aligned hourly
  Supertrend, completed-hour Supertrend bearish, or 15-minute RSI below 50;
- maximum holding period: 5, 10, 15, or 20 later observed sessions.

The hard stop and profit target are always enabled in screened policies. A
condition or trailing stop is an additional exit, not a replacement for the
percentage barriers.

## Run the screen

```bash
.venv/bin/python scripts/research_exit_conditions.py \
  --config config/rsi-supertrend-bullish-weekday-turnover-fixed-10d.json \
  --universe config/nifty50-2026-09-25.csv \
  --data data/fyers/candles \
  --start 2024-09-26 --end 2026-09-25 \
  --split-date 2025-09-26 \
  --out reports/nifty50-exit-rule-search-v1
```

The script ranks policies only on the first year's return t-statistic and mean
net return. The second year is printed and saved but never affects rank. Costs
include the configured fees and slippage. Fills use the next minute's open;
gaps fill adversely, and a stop wins when one minute's OHLC touches both stop
and target.

This screen enforces non-overlapping trades within each stock but does not model
shared cash, the ten-position portfolio limit, or cross-stock competition for
capital. Its shortlist is therefore diagnostic, not a final backtest.

## Create a full-backtest config

After reviewing the training-ranked table and its untouched test columns,
materialize one policy by rank:

```bash
.venv/bin/python scripts/create_exit_policy_config.py \
  --results reports/nifty50-exit-rule-search-v1/eligible_ranked_by_train.csv \
  --rank 1 \
  --out config/exit-candidate-rank-1.json
```

Then run that config through the normal portfolio backtester with a new report
directory. Compare several policies selected by training rank, not by whichever
one happened to look best in the test columns.

## Research limits

The current Nifty 50 snapshot introduces survivorship bias. Corporate-action
adjustments remain externally unverified. Testing thousands of policies creates
multiple-comparison risk even with a chronological holdout. Once the holdout is
used to choose a policy, it is no longer untouched; use walk-forward testing and
paper trading before treating the result as deployable.
