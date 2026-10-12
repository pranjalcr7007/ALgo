#!/usr/bin/env python3
"""Download symbol parquet files from IndianMarkets_DataBackfill."""
import argparse
import csv
from pathlib import Path
import sys
import time
from urllib.error import HTTPError, URLError
from urllib.request import urlretrieve


BASE_URL = "https://raw.githubusercontent.com/rahulkanadia/IndianMarkets_DataBackfill/main"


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


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--universe", default="data/fyers/universe.csv")
    parser.add_argument("--out", default="data/external/IndianMarkets_DataBackfill")
    parser.add_argument("--symbols", default="")
    parser.add_argument("--overwrite", action="store_true")
    parser.add_argument("--sleep", type=float, default=0.1)
    args = parser.parse_args()

    out = Path(args.out)
    out.mkdir(parents=True, exist_ok=True)
    missing = []
    failed = []
    symbols = load_symbols(args.universe, args.symbols)
    for number, symbol in enumerate(symbols, 1):
        path = out / f"{symbol}.parquet"
        if path.exists() and not args.overwrite:
            print(f"[{number}/{len(symbols)}] Exists {symbol}", flush=True)
            continue
        url = f"{BASE_URL}/{symbol}.parquet"
        temp = path.with_suffix(".download")
        try:
            if temp.exists():
                temp.unlink()
            print(f"[{number}/{len(symbols)}] Downloading {symbol}", flush=True)
            urlretrieve(url, temp)
            if temp.stat().st_size < 1000:
                raise RuntimeError("downloaded file is unexpectedly small")
            temp.replace(path)
            time.sleep(args.sleep)
        except HTTPError as exc:
            if exc.code == 404:
                missing.append(symbol)
                print(f"[{number}/{len(symbols)}] Missing upstream {symbol}", flush=True)
            else:
                failed.append({"symbol": symbol, "error": f"HTTP {exc.code}"})
                print(f"[{number}/{len(symbols)}] Failed {symbol}: HTTP {exc.code}", flush=True)
        except (URLError, OSError, RuntimeError) as exc:
            failed.append({"symbol": symbol, "error": str(exc)})
            print(f"[{number}/{len(symbols)}] Failed {symbol}: {exc}", flush=True)
        finally:
            if temp.exists():
                temp.unlink()
    print(f"Done. Downloaded/existing {len(symbols)-len(missing)-len(failed)}; missing {len(missing)}; failed {len(failed)}")
    if missing:
        (out / "missing_symbols.txt").write_text("\n".join(missing) + "\n")
    if failed:
        (out / "download_failures.txt").write_text("\n".join(f"{x['symbol']}: {x['error']}" for x in failed) + "\n")
        raise SystemExit("Some downloads failed; rerun to resume.")


if __name__ == "__main__":
    sys.exit(main())
