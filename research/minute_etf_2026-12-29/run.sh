#!/bin/sh
# Runs with one-minute ETF prices. Start in the repository root after the `prepare` step of research/paper_now_2026-12-29/run.sh.
# Needs OUT (its folder), COVERED and MONDAY (folders with links to OUT's prepared data and stock-quality.csv), ETF_MINUTES (one parquet
# file per ETF, 3 January 2022 to 13 November 2026), PYTHON and WORKERS.
set -e
H=research/full_history_2026-12-28
bt() { "$PYTHON" -W ignore scripts/backtest_full_system.py "$@" --etf-prices $H/etf-prices.parquet --index $H/nifty500.parquet \
  --etf-minutes "$ETF_MINUTES" --workers "$WORKERS"; }
names() { for o in rank 0 1 2; do for c in open dear; do for v in "$@"; do echo "${v}_${c}_$o"; done; done; done; }
FULL="--start 2021-04-01 --end 2026-12-28"; MINUTES="--start 2022-01-03 --end 2026-11-13"
bt run --out "$OUT" $FULL --only $(names minute_now minute_buy minute_skip minute_next) \
  $(for s in live15 live10 live5 trail15; do echo "minutestop_${s}_open_rank minutestop_${s}_dear_rank"; done)
bt run --out "$COVERED" $MINUTES --only $(names minute_now minute_buy minute_skip minute_next | grep rank)
bt ranks --out "$MONDAY" $MINUTES
bt run --out "$MONDAY" $MINUTES --only $(names minute_buy minute_skip at14_buy at14_skip at15_buy at15_skip)
