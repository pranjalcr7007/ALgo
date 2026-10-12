"""Official Kite Connect read-only data adapter. Requires a data-enabled API app."""
import io
import os
from pathlib import Path
import time
import pandas as pd
import requests
from .data import load_constituents, candle_frame, store_symbol


def kite_get(path, params=None):
    key, token = os.getenv("KITE_API_KEY"), os.getenv("KITE_ACCESS_TOKEN")
    if not key or not token:
        raise ValueError("Set KITE_API_KEY and KITE_ACCESS_TOKEN locally")
    for attempt in range(5):
        response = requests.get("https://api.kite.trade"+path, params=params,
                                headers={"X-Kite-Version":"3", "Authorization":f"token {key}:{token}"}, timeout=45)
        if response.status_code == 429 or response.status_code >= 500:
            time.sleep(min(30, 2**attempt))
            continue
        if response.status_code >= 400:
            raise RuntimeError(f"Kite request failed: HTTP {response.status_code}; verify token and data subscription")
        return response
    raise RuntimeError("Kite unavailable/rate limited after 5 attempts")


def fetch_kite_universe(path, constituents_path=None):
    constituents = load_constituents(constituents_path)
    if "Symbol" not in constituents or len(constituents) < 450:
        raise ValueError("Unexpected constituent file")
    instruments = pd.read_csv(io.StringIO(kite_get("/instruments/NSE").text))
    instruments = instruments.loc[instruments.instrument_type.eq("EQ")]
    merged = constituents.merge(instruments[["tradingsymbol", "instrument_token"]], left_on="Symbol", right_on="tradingsymbol", validate="one_to_one")
    if len(merged) != len(constituents):
        raise ValueError("Incomplete Kite symbol mapping")
    result = merged.rename(columns={"Symbol":"symbol", "ISIN Code":"isin"})[["symbol", "isin", "instrument_token"]]
    result["snapshot_date"] = pd.Timestamp.now(tz="Asia/Kolkata").date().isoformat()
    Path(path).parent.mkdir(parents=True, exist_ok=True)
    result.to_csv(path, index=False)
    return result


def download_kite(root, universe, start, end):
    start, end = pd.Timestamp(start), pd.Timestamp(end)
    if start > end:
        raise ValueError("Start must precede end")
    for row in universe.itertuples():
        cursor = start
        while cursor <= end:
            stop = min(cursor + pd.Timedelta(days=27), end)
            data = kite_get(f"/instruments/historical/{int(row.instrument_token)}/minute",
                            {"from":f"{cursor.date()} 09:15:00", "to":f"{stop.date()} 15:30:00", "continuous":0, "oi":0}).json()
            frame = candle_frame(data["data"]["candles"])
            if not frame.empty:
                timestamps = pd.to_datetime(frame.timestamp, utc=True)
                frame = frame.loc[timestamps + pd.Timedelta(minutes=1) <= pd.Timestamp.now(tz="UTC")]
                if not frame.empty:
                    store_symbol(root, row.symbol, frame)
            time.sleep(.36)  # Below Kite's 3 historical requests/second limit.
            cursor = stop + pd.Timedelta(days=1)
        print(f"Downloaded {row.symbol}", flush=True)
