import gzip
import io
import json
import os
from pathlib import Path
import time
from urllib.parse import quote
import pandas as pd
import requests
from .strategy import validate_minutes
from .canonical import validate_canonical_files

NIFTY_URL = "https://www.niftyindices.com/IndexConstituent/ind_nifty500list.csv"
INSTRUMENTS_URL = "https://assets.upstox.com/market-quote/instruments/exchange/NSE.json.gz"


def get(url, token=None):
    headers = {"Accept": "application/json", "User-Agent": "nifty-strategy/0.1"}
    if token:
        headers["Authorization"] = f"Bearer {token}"
    for attempt in range(5):
        response = requests.get(url, headers=headers, timeout=45)
        if response.status_code == 429 or response.status_code >= 500:
            time.sleep(min(30, 2**attempt))
            continue
        # Do not include request headers/tokens in diagnostics.
        if response.status_code >= 400:
            raise RuntimeError(f"Data request failed: HTTP {response.status_code}")
        return response
    raise RuntimeError("Provider unavailable/rate limited after 5 attempts")


def load_constituents(local_path=None):
    if local_path:
        constituents = pd.read_csv(local_path)
    else:
        response = get(NIFTY_URL)
        if "<html" in response.text[:500].lower():
            raise ValueError("NSE returned HTML instead of CSV. Download Index Constituent from the official Nifty 500 page and pass universe --constituents /path/to/file.csv")
        constituents = pd.read_csv(io.StringIO(response.text))
    if not {"Symbol", "ISIN Code"}.issubset(constituents.columns) or len(constituents) < 450:
        raise ValueError("Unexpected Nifty 500 constituent file; refusing incomplete universe")
    return constituents


def fetch_universe(path, constituents_path=None):
    constituents = load_constituents(constituents_path)
    instruments = pd.DataFrame(json.loads(gzip.decompress(get(INSTRUMENTS_URL).content)))
    instruments = instruments[(instruments.segment == "NSE_EQ") & (instruments.instrument_type == "EQ")]
    mapped = constituents.merge(instruments[["isin", "instrument_key"]], left_on="ISIN Code", right_on="isin", validate="one_to_one")
    if len(mapped) != len(constituents):
        raise ValueError("Some constituent ISINs were not mapped to Upstox instruments")
    result = mapped.rename(columns={"Symbol":"symbol"})[["symbol", "isin", "instrument_key"]]
    result["snapshot_date"] = pd.Timestamp.now(tz="Asia/Kolkata").date().isoformat()
    Path(path).parent.mkdir(parents=True, exist_ok=True)
    result.to_csv(path, index=False)
    return result


def candle_frame(rows):
    if not rows:
        return pd.DataFrame(columns=["timestamp", "open", "high", "low", "close", "volume"])
    return pd.DataFrame([r[:6] for r in rows], columns=["timestamp", "open", "high", "low", "close", "volume"])


def read_symbol(root, symbol, start=None, end=None):
    if not symbol or Path(symbol).name != symbol or symbol in (".", ".."):
        raise ValueError("Invalid symbol path")
    files = sorted((Path(root)/symbol).glob("*.parquet"))
    if start:
        files = [p for p in files if p.stem >= str(start)[:7]]
    if end:
        files = [p for p in files if p.stem <= str(end)[:7]]
    if not files:
        raise FileNotFoundError(f"No candles for {symbol} in {root}")
    validate_canonical_files(root, symbol, files)
    data = pd.concat([pd.read_parquet(p) for p in files]).sort_index()
    data = data[~data.index.duplicated(keep="last")]
    if start:
        data = data.loc[data.index >= pd.Timestamp(start, tz="Asia/Kolkata")]
    if end:
        data = data.loc[data.index < pd.Timestamp(end, tz="Asia/Kolkata") + pd.Timedelta(days=1)]
    return validate_minutes(data)


def store_symbol(root, symbol, frame):
    if not symbol or Path(symbol).name != symbol or symbol in (".", ".."):
        raise ValueError("Invalid symbol path")
    frame = validate_minutes(frame)
    dest = Path(root)/symbol
    dest.mkdir(parents=True, exist_ok=True)
    for month, chunk in frame.groupby(frame.index.strftime("%Y-%m")):
        path = dest/f"{month}.parquet"
        if path.exists():
            chunk = pd.concat([pd.read_parquet(path), chunk])
            chunk = chunk[~chunk.index.duplicated(keep="last")].sort_index()
        temp = path.with_suffix(".tmp")
        chunk.to_parquet(temp)
        temp.replace(path)


def download(root, universe, start, end, intraday=False):
    token = os.environ.get("UPSTOX_ACCESS_TOKEN")
    if not token:
        raise ValueError("Set UPSTOX_ACCESS_TOKEN locally to an Upstox analytics/access token")
    start, end = pd.Timestamp(start), pd.Timestamp(end)
    if start > end:
        raise ValueError("Start must precede end")
    errors = []
    Path(root).mkdir(parents=True, exist_ok=True)
    manifest_path = Path(root)/"upstox_chunks.json"
    completed = set(json.loads(manifest_path.read_text())) if manifest_path.exists() else set()
    for row in universe.itertuples():
        key = quote(row.instrument_key, safe="")
        cursor = start
        try:
            while cursor <= end:
                stop = min(cursor + pd.Timedelta(days=27), end)
                chunk_key = f"{row.instrument_key}|{cursor.date()}|{stop.date()}"
                if not intraday and chunk_key in completed and (Path(root)/row.symbol).exists():
                    cursor = stop + pd.Timedelta(days=1)
                    continue
                if intraday:
                    url = f"https://api.upstox.com/v3/historical-candle/intraday/{key}/minutes/1"
                else:
                    url = f"https://api.upstox.com/v3/historical-candle/{key}/minutes/1/{stop.date()}/{cursor.date()}"
                rows = get(url, token).json()["data"]["candles"]
                if rows:
                    frame = candle_frame(rows)
                    # Current API may include the still-forming minute.
                    times = pd.to_datetime(frame.timestamp, utc=True)
                    frame = frame.loc[times + pd.Timedelta(minutes=1) <= pd.Timestamp.now(tz="UTC")]
                    if not frame.empty:
                        store_symbol(root, row.symbol, frame)
                if not intraday and stop.date() < pd.Timestamp.now(tz="Asia/Kolkata").date():
                    completed.add(chunk_key)
                    temp = manifest_path.with_suffix(".tmp")
                    temp.write_text(json.dumps(sorted(completed), indent=2))
                    temp.replace(manifest_path)
                time.sleep(.25)  # <=4 req/s, conservative default; sequential downloads.
                if intraday:
                    break
                cursor = stop + pd.Timedelta(days=1)
            print(f"Downloaded {row.symbol}", flush=True)
        except (requests.RequestException, RuntimeError, ValueError, KeyError) as exc:
            errors.append({"symbol": row.symbol, "error": str(exc)})
            print(f"Failed {row.symbol}: {exc}", flush=True)
    if errors:
        Path(root).mkdir(parents=True, exist_ok=True)
        (Path(root)/"download_errors.json").write_text(json.dumps(errors, indent=2))
        raise RuntimeError(f"{len(errors)} downloads failed; inspect download_errors.json and rerun")
