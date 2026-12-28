#!/bin/sh
# Every run behind docs/full-history-2021-2026.md. Start in the repository root, after `prepare` has filled out/.
# Usage: PYTHON=.venv/bin/python WORKERS=4 sh research/full_history_2026-12-28/run-2026.sh
set -e
R=research/full_history_2026-12-28
for d in out2023 outetf; do
  mkdir -p "$d"
  cp out/stock-quality.csv "$d/"
  ln -sfn ../out/prepared "$d/prepared"
done
run() { "$PYTHON" -W ignore scripts/backtest_full_system.py run --etf-prices $R/etf-prices.parquet --index $R/nifty500.parquet --workers "$WORKERS" "$@"; }
run --out out --start 2021-04-01 --end 2026-12-28 --seeds 4
run --out out2023 --start 2023-05-02 --end 2026-08-31 --only october_settings full etf_only
run --out outetf --start 2019-03-01 --end 2026-12-28 --only etf_only etf_only_no_margin
"$PYTHON" -W ignore scripts/export_backtest_dashboard.py --runs $R/dashboard-runs.json --out site
cp out/comparison.csv site/comparison-2021.csv
cp out2023/comparison.csv site/comparison-2023.csv
cp outetf/comparison.csv site/comparison-etf.csv
cp out/stock-quality.csv site/
