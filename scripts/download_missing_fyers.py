"""Download uncovered FYERS date ranges using the existing completion manifest."""
import argparse
import json
from pathlib import Path
import sys

import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from nifty_strategy.fyers import download_fyers


def missing_ranges(start, end, covered):
    cursor = start
    day = pd.Timedelta(days=1)
    for left, right in sorted(covered):
        if right < cursor or left > end:
            continue
        if left > cursor:
            yield cursor, min(end, left-day)
        cursor = max(cursor, right+day)
        if cursor > end:
            return
    if cursor <= end:
        yield cursor, end


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--universe", default="data/fyers/universe.csv")
    parser.add_argument("--data", default="data/fyers/candles")
    parser.add_argument("--start", default="2023-05-01")
    parser.add_argument("--end", default="2024-11-30")
    parser.add_argument("--exclude-symbols", default="DUMMYHEG")
    parser.add_argument("--dry-run", action="store_true")
    args = parser.parse_args()
    start, end = pd.Timestamp(args.start), pd.Timestamp(args.end)
    if start > end:
        parser.error("Start must precede end")
    root = Path(args.data)
    universe = pd.read_csv(args.universe)
    if universe.empty or universe.symbol.isna().any() or universe.symbol.duplicated().any():
        parser.error("Universe requires nonempty unique symbols")
    exclusions = {s.strip() for s in args.exclude_symbols.split(",") if s.strip()}
    universe = universe.loc[~universe.symbol.isin(exclusions)]
    manifest = root / "fyers_chunks.json"
    completed = json.loads(manifest.read_text()) if manifest.exists() else {}
    coverage = {}
    for key, record in completed.items():
        provider, left, right = key.split("|")
        if all((root / name).exists() for name in record["files"]):
            coverage.setdefault(provider, []).append((pd.Timestamp(left), pd.Timestamp(right)))
    failures = []
    for number, (_, row) in enumerate(universe.iterrows(), 1):
        provider = row.get("fyers_symbol", f"NSE:{row.symbol}-EQ")
        gaps = list(missing_ranges(start, end, coverage.get(provider, [])))
        print(f"[{number}/{len(universe)}] {row.symbol}: {len(gaps)} uncovered ranges", flush=True)
        for left, right in gaps:
            print(f"  {left.date()} through {right.date()}", flush=True)
            if args.dry_run:
                continue
            try:
                download_fyers(root, universe.loc[[row.name]], str(left.date()), str(right.date()))
            except RuntimeError as exc:
                failures.append({"symbol": row.symbol, "start": str(left.date()),
                                 "end": str(right.date()), "error": str(exc)})
    if not args.dry_run:
        (root / "missing_download_errors.json").write_text(json.dumps(failures, indent=2))
        if failures:
            raise SystemExit("Some ranges failed; see missing_download_errors.json. Rerun to resume.")
        print("Download complete. Empty provider responses are not proof of complete historical coverage.")


if __name__ == "__main__":
    main()
