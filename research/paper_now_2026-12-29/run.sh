#!/bin/sh
# The strategy as paper trading runs it from 29 December 2026: veto on, 300-minute days counted, ETF buys in rank order.
# Start in the repository root. Needs DATA (canonical-2021-2026-v3), QUARTERS (quarterly_results.csv), OUT, PYTHON and WORKERS.
set -e
H=research/full_history_2026-12-28
bt() { "$PYTHON" -W ignore scripts/backtest_full_system.py "$@" --out "$OUT" --start 2021-04-01 --end 2026-12-28 --workers "$WORKERS"; }
bt prepare --data "$DATA" --sessions $H/sessions.csv --quarters "$QUARTERS" --veto-counts-short-days
bt run --etf-prices $H/etf-prices.parquet --index $H/nifty500.parquet --only full_paper \
  paper_now paper_now_all_etfs paper_now_dearest_buys paper_now_forced_sales paper_now_etf_only paper_now_no_cash_rule $(seq -f paper_now_order%g 0 11)
