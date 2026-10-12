#!/usr/bin/env python3
"""Prepare FYERS candle cache repair from a data-quality report."""
import argparse
import json
import shutil
from pathlib import Path
import sys

import pandas as pd


def months_between(start, end):
    return {str(month) for month in pd.period_range(pd.Timestamp(start).to_period("M"),
                                                     pd.Timestamp(end).to_period("M"), freq="M")}


def overlaps(left, right, start, end):
    return pd.Timestamp(left) <= end and pd.Timestamp(right) >= start


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--dq", required=True, help="CSV produced by scripts/check_data_quality.py")
    parser.add_argument("--universe", default="data/fyers/universe.csv")
    parser.add_argument("--data", default="data/fyers/candles")
    parser.add_argument("--start", required=True)
    parser.add_argument("--end", required=True)
    parser.add_argument("--statuses", default="warn,fail")
    parser.add_argument("--remove-month-files", action="store_true",
                        help="Delete selected monthly parquet files so they are rebuilt from the provider")
    parser.add_argument("--apply", action="store_true")
    args = parser.parse_args()

    start, end = pd.Timestamp(args.start), pd.Timestamp(args.end)
    if start > end:
        parser.error("Start must precede end")

    root = Path(args.data)
    manifest = root / "fyers_chunks.json"
    if not manifest.exists():
        parser.error(f"Missing manifest: {manifest}")

    dq = pd.read_csv(args.dq)
    universe = pd.read_csv(args.universe)
    statuses = {status.strip() for status in args.statuses.split(",") if status.strip()}
    repair_symbols = set(dq.loc[dq.status.isin(statuses), "symbol"].astype(str))
    repair_symbols &= set(universe.symbol.astype(str))
    provider_by_symbol = dict(zip(universe.symbol.astype(str),
                                  universe.get("fyers_symbol", "NSE:" + universe.symbol.astype(str) + "-EQ").astype(str)))
    repair_providers = {provider_by_symbol[symbol] for symbol in repair_symbols if symbol in provider_by_symbol}
    month_set = months_between(start, end)

    completed = json.loads(manifest.read_text())
    retained = {}
    removed_keys = []
    for key, record in completed.items():
        provider, left, right = key.split("|")
        if provider in repair_providers and overlaps(left, right, start, end):
            removed_keys.append(key)
        else:
            retained[key] = record

    month_files = []
    if args.remove_month_files:
        for symbol in sorted(repair_symbols):
            symbol_dir = root / symbol
            for month in sorted(month_set):
                path = symbol_dir / f"{month}.parquet"
                if path.exists():
                    month_files.append(path)

    print(f"Repair symbols: {len(repair_symbols)}")
    print(f"Manifest checkpoints to clear: {len(removed_keys)}")
    print(f"Month parquet files to remove: {len(month_files)}")
    if not args.apply:
        print("Dry run only. Add --apply to modify the cache.")
        return

    backup = manifest.with_suffix(f".json.backup-{pd.Timestamp.now().strftime('%Y%m%d-%H%M%S')}")
    shutil.copy2(manifest, backup)
    manifest.write_text(json.dumps(retained, indent=2))
    for path in month_files:
        path.unlink()
    print(f"Backed up manifest to {backup}")
    print("Repair preparation complete. Rerun the FYERS downloader for the same date range.")


if __name__ == "__main__":
    sys.exit(main())
