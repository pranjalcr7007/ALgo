#!/bin/sh
# The full-history backtest with and without the quarterly results check, on gap-filled prices.
# Start in the repository root. Needs DATA (canonical-2021-2026-v3), QUARTERS (quarterly_results.csv), PYTHON and WORKERS.
set -e
H=research/full_history_2026-12-28
bt() { "$PYTHON" -W ignore scripts/backtest_full_system.py "$@" --start 2021-04-01 --end 2026-12-28 --workers "$WORKERS"; }
bt prepare --data "$DATA" --sessions $H/sessions.csv --out check --quarters "$QUARTERS"
bt prepare --data "$DATA" --sessions $H/sessions.csv --out nocheck
for out in check nocheck; do
  bt run --out $out --etf-prices $H/etf-prices.parquet --index $H/nifty500.parquet --seeds 4 --only full swing_only full_paper full_no_margin \
    full_5lakh october_settings etf_only full_order0 full_order1 full_order2 full_order3 full_paper_order0 full_paper_order1 full_paper_order2 full_paper_order3
done
