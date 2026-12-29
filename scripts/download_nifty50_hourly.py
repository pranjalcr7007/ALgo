"""Download Yahoo candles used by nifty50_sweeps.py: hourly (last 730 days) for stocks, daily for the Nifty 50.

Yahoo only serves the last two years of hourly candles, so 2026 drops out during 2028.
"""
import json
import sys
import urllib.parse
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import pandas as pd

from nifty50_sweeps import MEMBERS_JAN_2021

URL = "https://query1.finance.yahoo.com/v8/finance/chart/"


def fetch(job):
    symbol, query, path = job
    req = urllib.request.Request(URL + urllib.parse.quote(symbol) + "?" + query, headers={"User-Agent": "Mozilla/5.0"})
    r = json.load(urllib.request.urlopen(req, timeout=30))["chart"]["result"][0]
    q = r["indicators"]["quote"][0]
    idx = pd.to_datetime(r["timestamp"], unit="s") + pd.Timedelta("5h30min")
    pd.DataFrame({k[0]: q[k] for k in ("open", "high", "low", "close", "volume")}, index=idx).dropna().to_parquet(path)


if __name__ == "__main__":
    out = Path(sys.argv[1]) / "yh"
    out.mkdir(parents=True, exist_ok=True)
    names = ["TMPV" if s == "TATAMOTORS" else s for s in MEMBERS_JAN_2021]
    jobs = [(f"{s}.NS", "range=730d&interval=1h", out / f"{s}.h.parquet") for s in names]
    jobs.append(("^NSEI", "period1=1577836800&period2=1893456000&interval=1d", out / "NSEI.d.parquet"))
    with ThreadPoolExecutor(6) as pool:
        list(pool.map(fetch, jobs))
    print(len(jobs), "files in", out)
