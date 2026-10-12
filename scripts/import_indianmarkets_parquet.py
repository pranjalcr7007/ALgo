#!/usr/bin/env python3
"""Import IndianMarkets_DataBackfill symbol parquet files into the local candle cache."""
import argparse
import csv
import json
from pathlib import Path
import sys

import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from nifty_strategy.data import store_symbol
from nifty_strategy.fyers import audit_excluded, clean_regular_candles


COLUMNS = {
    "Date": "timestamp",
    "Open": "open",
    "High": "high",
    "Low": "low",
    "Close": "close",
    "Volume": "volume",
}


def load_symbols(path, only):
    with Path(path).open() as handle:
        rows = list(csv.DictReader(handle))
    if not rows or "symbol" not in rows[0]:
        raise ValueError("Universe CSV must contain a symbol column")
    symbols = [row["symbol"].strip() for row in rows if row["symbol"].strip()]
    if only:
        wanted = {symbol.strip() for symbol in only.split(",") if symbol.strip()}
        symbols = [symbol for symbol in symbols if symbol in wanted]
    return symbols


def normalize_frame(path, start, end):
    frame = pd.read_parquet(path)
    missing = set(COLUMNS) - set(frame.columns)
    if missing:
        raise ValueError(f"{path.name} missing columns: {sorted(missing)}")
    frame = frame[list(COLUMNS)].rename(columns=COLUMNS)
    timestamp = pd.to_datetime(frame.timestamp)
    if timestamp.dt.tz is None:
        timestamp = timestamp.dt.tz_localize("Asia/Kolkata")
    else:
        timestamp = timestamp.dt.tz_convert("Asia/Kolkata")
    frame["timestamp"] = timestamp
    frame = frame.loc[(frame.timestamp >= start) & (frame.timestamp <= end)]
    frame = frame.sort_values("timestamp").drop_duplicates("timestamp", keep="last")
    return frame


def clean_frame(root, symbol, frame):
    clock_minutes = frame.timestamp.dt.hour * 60 + frame.timestamp.dt.minute
    regular = clock_minutes.between(555, 929) & frame.timestamp.dt.second.eq(0)
    if (~regular).any():
        audit_excluded(root, symbol, frame.loc[~regular], "outside_regular_session")
    frame = frame.loc[regular]
    if frame.empty:
        return frame
    clean, invalid = clean_regular_candles(frame)
    if not invalid.empty:
        audit_excluded(root, symbol, invalid, "invalid_ohlcv")
    return clean


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--source", default="data/external/IndianMarkets_DataBackfill")
    parser.add_argument("--universe", default="data/fyers/universe.csv")
    parser.add_argument("--out", default="data/indianmarkets/candles")
    parser.add_argument("--start", default="2023-11-01")
    parser.add_argument("--end", default="2024-11-30")
    parser.add_argument("--symbols", default="")
    parser.add_argument("--provider-name", default="indianmarkets-data-backfill")
    args = parser.parse_args()

    start = pd.Timestamp(args.start, tz="Asia/Kolkata")
    end = pd.Timestamp(args.end, tz="Asia/Kolkata") + pd.Timedelta(days=1) - pd.Timedelta(minutes=1)
    if start > end:
        parser.error("Start must precede end")

    source = Path(args.source)
    out = Path(args.out)
    out.mkdir(parents=True, exist_ok=True)
    (out / "provider.json").write_text(json.dumps({
        "provider": args.provider_name,
        "source": "https://github.com/rahulkanadia/IndianMarkets_DataBackfill",
        "interval": "1 minute",
        "timestamp": "start",
        "timezone": "Asia/Kolkata",
    }, indent=2))

    imported, missing, failed = [], [], []
    for symbol in load_symbols(args.universe, args.symbols):
        path = source / f"{symbol}.parquet"
        if not path.exists():
            missing.append(symbol)
            print(f"Missing source: {symbol}", flush=True)
            continue
        try:
            frame = normalize_frame(path, start, end)
            frame = clean_frame(out, symbol, frame)
            if frame.empty:
                failed.append({"symbol": symbol, "error": "empty_after_date_filter"})
                print(f"No rows in range: {symbol}", flush=True)
                continue
            store_symbol(out, symbol, frame)
            imported.append({"symbol": symbol, "rows": int(len(frame)),
                             "first": frame.timestamp.min().isoformat(),
                             "last": frame.timestamp.max().isoformat()})
            print(f"Imported {symbol}: {len(frame)} rows", flush=True)
        except Exception as exc:
            failed.append({"symbol": symbol, "error": str(exc)})
            print(f"Failed {symbol}: {exc}", flush=True)

    (out / "import_report.json").write_text(json.dumps({
        "imported": imported,
        "missing": missing,
        "failed": failed,
    }, indent=2))
    print(f"Imported {len(imported)} symbols; missing {len(missing)}; failed {len(failed)}")
    if failed:
        raise SystemExit("Some symbols failed; inspect import_report.json")


if __name__ == "__main__":
    main()
