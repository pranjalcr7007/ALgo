# Entry rule research

The research is split into two reproducible stages.

## Build the feature ledger

```bash
.venv/bin/python scripts/build_entry_feature_ledger.py \
  --universe config/nifty50-2026-09-25.csv \
  --data data/fyers/candles \
  --start 2024-09-26 \
  --end 2026-09-25 \
  --out reports/nifty50-entry-feature-ledger-v1
```

This writes one parquet per symbol at every completed 15-minute timestamp. Each
row contains raw indicator values, all rule flags, next-minute entry details,
and net forward returns plus minute-path MFE/MAE at 1, 5 and 10 later sessions.
The return labels deduct the configured fees and slippage on both sides.

## Evaluate combinations

```bash
.venv/bin/python scripts/evaluate_entry_rule_combinations.py \
  --ledger reports/nifty50-entry-feature-ledger-v1 \
  --train-end 2025-09-25 \
  --test-start 2025-09-26 \
  --max-rules 3 \
  --min-train 30 \
  --min-test 20 \
  --out reports/nifty50-entry-rule-search-v1
```

A candidate entry occurs when its complete rule combination changes from false
to true. A stock cannot enter again before its previous fixed-horizon exit. The
first year ranks combinations by training t-statistic and mean net return. Test
metrics from the second year are reported but never used to assign rank.

This is a signal study, not a shared-cash portfolio backtest. It does not apply
the strategy's stops, targets, position limits or sizing. A promising rule set
must still pass a complete portfolio backtest and paper trading.

The pinned universe is the 25 September 2026 Nifty 50 snapshot. Applying that
current membership to earlier dates introduces survivorship bias. HINDUNILVR's
local candles stop on 18 September 2025, and TMPV has reduced bar coverage; the
coverage CSV preserves those limitations.
