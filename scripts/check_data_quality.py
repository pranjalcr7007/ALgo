#!/usr/bin/env python3
"""Check cached minute-candle data quality for a Nifty universe."""
import argparse
import csv
import json
from pathlib import Path
import sys

import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from nifty_strategy.data import read_symbol


EXPECTED_COLUMNS = ["open", "high", "low", "close", "volume"]


def load_universe(path):
    with Path(path).open() as handle:
        rows = list(csv.DictReader(handle))
    if not rows or "symbol" not in rows[0]:
        raise ValueError("Universe CSV must contain a symbol column")
    symbols = [row["symbol"] for row in rows]
    duplicates = sorted({symbol for symbol in symbols if symbols.count(symbol) > 1})
    if duplicates:
        raise ValueError(f"Universe contains duplicate symbols: {duplicates[:10]}")
    return symbols


def expected_months(start, end):
    first = pd.Timestamp(start).to_period("M")
    last = pd.Timestamp(end).to_period("M")
    return {str(month) for month in pd.period_range(first, last, freq="M")}


def read_month_file(path):
    frame = pd.read_parquet(path)
    missing = [column for column in EXPECTED_COLUMNS if column not in frame.columns]
    if missing:
        raise ValueError(f"missing columns {missing}")
    return frame


def check_symbol(root, symbol, start, end, expected_month_set, min_coverage_ratio):
    symbol_dir = root / symbol
    result = {
        "symbol": symbol,
        "status": "ok",
        "issues": [],
        "month_files": 0,
        "rows": 0,
        "sessions": 0,
        "first_timestamp": "",
        "last_timestamp": "",
        "coverage_ratio": 0.0,
        "short_session_dates": "",
    }
    if not symbol_dir.exists():
        result["status"] = "fail"
        result["issues"].append("missing_symbol_folder")
        return result

    files = sorted(symbol_dir.glob("*.parquet"))
    result["month_files"] = len(files)
    if not files:
        result["status"] = "fail"
        result["issues"].append("no_month_files")
        return result

    months = {path.stem for path in files}
    missing_months = sorted(expected_month_set - months)
    if missing_months:
        result["issues"].append(f"missing_month_files={len(missing_months)}")

    file_errors = []
    for path in files:
        try:
            frame = read_month_file(path)
        except Exception as exc:
            file_errors.append(f"{path.name}:{exc}")
            continue
        if frame.index.has_duplicates:
            file_errors.append(f"{path.name}:duplicate_timestamps")
    if file_errors:
        result["status"] = "fail"
        result["issues"].append("file_errors=" + "|".join(file_errors[:5]))
        return result

    try:
        data = read_symbol(root, symbol, start, end)
    except Exception as exc:
        result["status"] = "fail"
        result["issues"].append(f"read_symbol_failed={exc}")
        return result

    if data.empty:
        result["status"] = "fail"
        result["issues"].append("empty_after_date_filter")
        return result

    result["rows"] = int(len(data))
    result["sessions"] = int(data.index.normalize().nunique())
    result["first_timestamp"] = data.index.min().isoformat()
    result["last_timestamp"] = data.index.max().isoformat()

    session_counts = data.groupby(data.index.normalize()).size()
    full_sessions = int(session_counts.ge(375).sum())
    if result["sessions"]:
        result["coverage_ratio"] = round(full_sessions / result["sessions"], 4)
    short_sessions = int(session_counts.lt(375).sum())
    short_dates = [stamp.date().isoformat() for stamp in session_counts[session_counts.lt(375)].index]
    result["short_session_dates"] = "|".join(short_dates)
    if short_sessions:
        result["issues"].append(f"short_sessions={short_sessions}")
    if result["coverage_ratio"] < min_coverage_ratio:
        result["issues"].append(f"low_session_coverage={result['coverage_ratio']}")

    if not result["issues"]:
        result["status"] = "ok"
    elif result["status"] != "fail":
        result["status"] = "warn"
    return result


def write_csv(path, rows):
    if not rows:
        return
    Path(path).parent.mkdir(parents=True, exist_ok=True)
    with Path(path).open("w", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=list(rows[0].keys()))
        writer.writeheader()
        writer.writerows(rows)


def suppress_common_short_sessions(rows, min_symbols):
    counts = {}
    for row in rows:
        for date in filter(None, row["short_session_dates"].split("|")):
            counts[date] = counts.get(date, 0) + 1
    common = {date for date, count in counts.items() if count >= min_symbols}
    if not common:
        return []
    for row in rows:
        dates = set(filter(None, row["short_session_dates"].split("|")))
        uncommon = dates - common
        if dates and not uncommon:
            row["issues"] = [issue for issue in row["issues"] if not issue.startswith("short_sessions=")]
        elif uncommon:
            row["issues"] = [
                f"short_sessions={len(uncommon)}" if issue.startswith("short_sessions=") else issue
                for issue in row["issues"]
            ]
            row["short_session_dates"] = "|".join(sorted(uncommon))
        if row["status"] == "warn" and not row["issues"]:
            row["status"] = "ok"
    return sorted(common)


def main():
    parser = argparse.ArgumentParser(description="Validate cached Nifty minute-candle data quality")
    parser.add_argument("--universe", default="data/fyers/universe.csv")
    parser.add_argument("--data", default="data/fyers/candles")
    parser.add_argument("--start", default="2024-06-01")
    parser.add_argument("--end", default="2026-09-25")
    parser.add_argument("--out", default="reports/data-quality/summary.csv")
    parser.add_argument("--json-out", default="reports/data-quality/summary.json")
    parser.add_argument("--min-coverage-ratio", type=float, default=0.95)
    parser.add_argument("--common-short-session-ratio", type=float, default=0.8)
    args = parser.parse_args()

    root = Path(args.data)
    symbols = load_universe(args.universe)
    months = expected_months(args.start, args.end)
    rows = [
        check_symbol(root, symbol, args.start, args.end, months, args.min_coverage_ratio)
        for symbol in symbols
    ]
    common_short_dates = suppress_common_short_sessions(
        rows,
        min_symbols=max(1, int(len(symbols) * args.common_short_session_ratio)),
    )

    write_csv(args.out, rows)
    Path(args.json_out).parent.mkdir(parents=True, exist_ok=True)
    Path(args.json_out).write_text(json.dumps(rows, indent=2))

    counts = pd.Series([row["status"] for row in rows]).value_counts().to_dict()
    print(f"Checked {len(rows)} symbols")
    print(f"Status counts: {counts}")
    print(f"CSV: {args.out}")
    print(f"JSON: {args.json_out}")
    if common_short_dates:
        print(f"Common short sessions suppressed: {', '.join(common_short_dates)}")

    failures = [row for row in rows if row["status"] == "fail"]
    warnings = [row for row in rows if row["status"] == "warn"]
    if failures:
        print("Failures:")
        for row in failures[:20]:
            print(f"  {row['symbol']}: {'; '.join(row['issues'])}")
    if warnings:
        print("Warnings:")
        for row in warnings[:20]:
            print(f"  {row['symbol']}: {'; '.join(row['issues'])}")
    raise SystemExit(1 if failures else 0)


if __name__ == "__main__":
    main()
