#!/usr/bin/env bash
# Download the gold candles used by gold_liquidity_sweep.py (about 400 MB).
# Usage: scripts/download_gold_1m.sh <folder> <last-full-month YYYY-MM> <days to add from the next month>
set -euo pipefail
out=$1; last=$2; days=$3
B=https://s3-ap-northeast-1.amazonaws.com/data.binance.vision/data/futures/um
mkdir -p "$out"/{perp_xaut,perp_xau,fund}
months() { local m=$1; while [[ ! $m > $last ]]; do echo "$m"; m=$(date -d "$m-01 +1 month" +%Y-%m); done; }
next=$(date -d "$last-01 +1 month" +%Y-%m)
klines() {
  for m in $(months "$2"); do echo "$B/monthly/klines/$1/1m/$1-1m-$m.zip"; done
  for d in $(seq -w 1 "$days"); do echo "$B/daily/klines/$1/1m/$1-1m-$next-$d.zip"; done
}
fetch() { (cd "$1" && xargs -P8 -n1 curl -sSfO --retry 5 --retry-all-errors); }
klines XAUTUSDT 2026-03 | fetch "$out/perp_xaut" &
klines XAUUSDT 2025-12 | fetch "$out/perp_xau" &
{ for m in $(months 2026-03); do echo "$B/monthly/fundingRate/XAUTUSDT/XAUTUSDT-fundingRate-$m.zip"; done
  for m in $(months 2025-12); do echo "$B/monthly/fundingRate/XAUUSDT/XAUUSDT-fundingRate-$m.zip"; done; } | fetch "$out/fund" &
curl -sSfL --retry 5 --retry-all-errors -o "$out/xauusd_1m.download" \
  "https://www.kaggle.com/api/v1/datasets/download/novandraanugrah/xauusd-gold-price-historical-data-2004-2024/XAU_1m_data.csv" &
for job in $(jobs -p); do wait "$job"; done
