"""FYERS v3 read-only History API adapter; minute candles stored in IST."""
import io
import json
import os
from pathlib import Path
import time
import pandas as pd
import requests
from .data import get, load_constituents, store_symbol

HISTORY_URL = "https://api-t1.fyers.in/data/history"
NSE_ARCHIVE_URL = "https://archives.nseindia.com/content/indices/ind_nifty500list.csv"


def credentials():
    app_id = os.environ.get("FYERS_APP_ID", "").strip()
    token = os.environ.get("FYERS_ACCESS_TOKEN", "").strip()
    if not token and os.environ.get("FYERS_ACCESS_TOKEN_FILE"):
        token = Path(os.environ["FYERS_ACCESS_TOKEN_FILE"]).expanduser().read_text().strip()
    if not app_id and not token:
        saved = Path("data/fyers/auth.json")
        if saved.exists():
            auth = json.loads(saved.read_text())
            app_id, token = auth.get("app_id", ""), auth.get("access_token", "")
    if not app_id or not token:
        raise ValueError("Set FYERS_APP_ID and FYERS_ACCESS_TOKEN (or FYERS_ACCESS_TOKEN_FILE) locally")
    return app_id, token


def history(params):
    app_id, token = credentials()
    for attempt in range(5):
        try:
            response = requests.get(HISTORY_URL, params=params,
                                    headers={"Authorization":f"{app_id}:{token}"}, timeout=45)
        except requests.RequestException:
            if attempt == 4:
                raise RuntimeError("FYERS network request failed after retries") from None
            time.sleep(2**attempt)
            continue
        if response.status_code in (401, 403):
            raise PermissionError("FYERS rejected credentials; renew your access token and verify app permissions")
        if response.status_code == 429 or response.status_code >= 500:
            time.sleep(2**attempt)
            continue
        if response.status_code != 200:
            raise RuntimeError(f"FYERS history failed: HTTP {response.status_code}")
        try:
            result = response.json()
        except ValueError:
            raise RuntimeError("FYERS returned invalid JSON") from None
        if not isinstance(result, dict):
            raise RuntimeError("Unexpected FYERS response shape")
        code = result.get("code")
        if str(code) == "429":
            time.sleep(2**attempt)
            continue
        if result.get("s") != "ok" or not isinstance(result.get("candles"), list):
            # Never turn provider errors into successful empty history or log response text.
            raise RuntimeError("FYERS reported an API error; check symbol, dates, token and History permission")
        return result["candles"]
    raise RuntimeError("FYERS unavailable/rate limited after 5 attempts; rerun to resume")


def fetch_fyers_universe(path, constituents_path=None):
    if constituents_path:
        source = load_constituents(constituents_path)
    else:
        # Reuse the alternative official archive URL supplied in the user's working script.
        try:
            response = get(NSE_ARCHIVE_URL)
            source = pd.read_csv(io.StringIO(response.text))
            if not {"Symbol", "ISIN Code"}.issubset(source.columns) or len(source) < 450:
                raise ValueError("Invalid archive constituent CSV")
        except (requests.RequestException, RuntimeError, ValueError):
            source = load_constituents()
    symbols = source.Symbol.astype(str).str.strip()
    if symbols.duplicated().any() or symbols.str.contains(r"[/\\:]", regex=True).any():
        raise ValueError("Invalid or duplicate constituent symbols")
    result = pd.DataFrame({"symbol":symbols, "isin":source["ISIN Code"],
                           "fyers_symbol":"NSE:"+symbols+"-EQ"})
    result["snapshot_date"] = pd.Timestamp.now(tz="Asia/Kolkata").date().isoformat()
    Path(path).parent.mkdir(parents=True, exist_ok=True)
    result.to_csv(path, index=False)
    return result


def audit_excluded(root, symbol, frame, reason):
    if frame.empty:
        return
    excluded = frame.copy()
    excluded["symbol"] = symbol
    excluded["reason"] = reason
    audit = Path(root)/"excluded_candles.parquet"
    if audit.exists():
        excluded = pd.concat([pd.read_parquet(audit), excluded], ignore_index=True)
    excluded = excluded.drop_duplicates(["symbol", "timestamp", "reason"], keep="last")
    excluded.to_parquet(audit, index=False)


def clean_regular_candles(frame):
    numeric = frame[["open","high","low","close","volume"]].apply(pd.to_numeric, errors="coerce")
    finite = numeric.notna().all(axis=1)
    positive = numeric[["open","high","low","close"]].gt(0).all(axis=1) & numeric.volume.ge(0)
    bounds = (numeric.high.ge(numeric[["open","close","low"]].max(axis=1)) &
              numeric.low.le(numeric[["open","close","high"]].min(axis=1)))
    valid = finite & positive & bounds
    return frame.loc[valid].assign(**{column: numeric.loc[valid, column] for column in numeric.columns}), frame.loc[~valid]


def download_fyers(root, universe, start, end):
    credentials()  # Fail before touching cache if configuration is absent.
    start, end = pd.Timestamp(start), pd.Timestamp(end)
    if start > end:
        raise ValueError("Start must precede end")
    root = Path(root)
    root.mkdir(parents=True, exist_ok=True)
    provenance = root/"provider.json"
    if provenance.exists():
        if json.loads(provenance.read_text()).get("provider") != "fyers":
            raise ValueError("Choose a separate FYERS data directory; cache belongs to another provider")
    elif any(root.glob("*/*.parquet")):
        raise ValueError("Existing cache has unknown provenance; choose an empty FYERS data directory")
    provenance.write_text(json.dumps({"provider":"fyers", "interval":"1 minute", "timestamp":"start"}))
    manifest = root/"fyers_chunks.json"
    completed = json.loads(manifest.read_text()) if manifest.exists() else {}
    errors = []
    for row in universe.itertuples():
        symbol = row.symbol
        if not isinstance(symbol, str) or Path(symbol).name != symbol or symbol in (".", "..") or ":" in symbol:
            raise ValueError("Universe symbol must be an NSE ticker, e.g. RELIANCE")
        provider_symbol = getattr(row, "fyers_symbol", f"NSE:{symbol}-EQ")
        if provider_symbol != f"NSE:{symbol}-EQ":
            raise ValueError(f"FYERS symbol mapping does not match NSE equity ticker {symbol}")
        cursor = start
        try:
            while cursor <= end:
                stop = min(cursor+pd.Timedelta(days=94), end)
                key = f"{provider_symbol}|{cursor.date()}|{stop.date()}"
                record = completed.get(key)
                if record is not None and all((root/f).exists() for f in record["files"]):
                    cursor = stop+pd.Timedelta(days=1)
                    continue
                raw = history({"symbol":provider_symbol,"resolution":"1","date_format":"1",
                               "range_from":str(cursor.date()),"range_to":str(stop.date()),"cont_flag":"1"})
                files = []
                count = 0
                if raw:
                    if any(len(r) != 6 for r in raw):
                        raise ValueError("Unexpected FYERS OHLCV candle shape")
                    frame = pd.DataFrame(raw, columns=["timestamp","open","high","low","close","volume"])
                    frame["timestamp"] = pd.to_datetime(frame.timestamp, unit="s", utc=True).dt.tz_convert("Asia/Kolkata")
                    frame = frame.sort_values("timestamp").drop_duplicates("timestamp", keep="last")
                    now = pd.Timestamp.now(tz="UTC")
                    frame = frame.loc[(frame.timestamp >= cursor.tz_localize("Asia/Kolkata")) &
                                      (frame.timestamp < (stop+pd.Timedelta(days=1)).tz_localize("Asia/Kolkata")) &
                                      (frame.timestamp+pd.Timedelta(minutes=1) <= now)]
                    clock_minutes = frame.timestamp.dt.hour*60 + frame.timestamp.dt.minute
                    regular = clock_minutes.between(555, 929) & frame.timestamp.dt.second.eq(0)
                    excluded = frame.loc[~regular].copy()
                    if not excluded.empty:
                        audit_excluded(root, symbol, excluded, "outside_regular_session")
                        print(f"Excluded {int((~regular).sum())} non-regular-session bars for {symbol}; retained in excluded_candles.parquet", flush=True)
                    frame = frame.loc[regular]
                    if not frame.empty:
                        frame, invalid = clean_regular_candles(frame)
                        if not invalid.empty:
                            audit_excluded(root, symbol, invalid, "invalid_ohlcv")
                            print(f"Excluded {len(invalid)} invalid OHLCV bars for {symbol}; retained in excluded_candles.parquet", flush=True)
                    if not frame.empty:
                        store_symbol(root, symbol, frame)
                        files = [f"{symbol}/{m}.parquet" for m in sorted(frame.timestamp.dt.strftime("%Y-%m").unique())]
                        count = len(frame)
                if stop.date() < pd.Timestamp.now(tz="Asia/Kolkata").date():
                    completed[key] = {"files":files,"rows":count}
                    temp = manifest.with_suffix(".tmp")
                    temp.write_text(json.dumps(completed, indent=2))
                    temp.replace(manifest)
                if count == 0:
                    print(f"No candles: {symbol} {cursor.date()} through {stop.date()}", flush=True)
                time.sleep(.4)
                cursor = stop+pd.Timedelta(days=1)
            print(f"Downloaded/resumed {symbol}", flush=True)
        except PermissionError:
            raise
        except (RuntimeError, ValueError) as exc:
            errors.append({"symbol":symbol,"error":str(exc)})
            print(f"Failed {symbol}: {exc}", flush=True)
    (root/"fyers_errors.json").write_text(json.dumps(errors, indent=2))
    if errors:
        raise RuntimeError(f"{len(errors)} symbols failed; inspect fyers_errors.json and rerun to resume")
