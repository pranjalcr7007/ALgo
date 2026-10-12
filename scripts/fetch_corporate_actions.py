"""
fetch_corporate_actions.py

Fetches corporate actions (splits, bonuses, demergers, rights) for the Nifty 500
from the NSE corporate actions API.

Output CSV: data/fundamentals/corporate_actions.csv
Columns: isin, symbol, action_type, ex_date, ratio_or_cash_amount, source_url
"""

import requests
import pandas as pd
import time
import argparse
import random
import re
from pathlib import Path
from datetime import datetime


# ── Action type parsing ──────────────────────────────────────────────────────

def parse_action(subject: str):
    """
    Parse a raw NSE subject string into a normalised action_type and
    ratio_or_cash_amount.

    Returns (action_type, ratio_or_cash_amount) or (None, None) for
    cash-dividend-only lines that don't affect price history.
    """
    s = subject.strip()
    sl = s.lower()

    # --- Stock Split: e.g. "Face Value Split From Rs.10/- To Rs. 2/-"
    if "split" in sl:
        # Try to extract old and new face values
        nums = re.findall(r"[\d]+(?:\.\d+)?", s)
        ratio = f"{nums[0]}:{nums[1]}" if len(nums) >= 2 else s
        return "SPLIT", ratio

    # --- Bonus: e.g. "Bonus 1:1" or " Bonus 1:2"
    if "bonus" in sl:
        m = re.search(r"(\d+)\s*:\s*(\d+)", s)
        ratio = m.group(0) if m else s
        return "BONUS", ratio

    # --- Rights: e.g. " Rights 1:15 @ Premium Rs 1247"
    if "rights" in sl or "right" in sl:
        m = re.search(r"(\d+)\s*:\s*(\d+)", s)
        ratio = m.group(0) if m else s
        return "RIGHTS", ratio

    # --- Demerger
    if "demerger" in sl or "de-merger" in sl:
        return "DEMERGER", s

    # --- Cash dividends → skip (they don't distort price charts)
    if "dividend" in sl:
        return None, None

    # --- Anything else we don't recognise is logged as-is
    return "OTHER", s


def fetch_corporate_actions(symbol: str, session: requests.Session):
    """Fetch all corporate actions for one symbol from the NSE API."""
    url = (
        "https://www.nseindia.com/api/corporates-corporateActions"
        f"?index=equities&symbol={symbol}"
    )
    records = []

    try:
        resp = session.get(url, timeout=10)
        if resp.status_code != 200:
            print(f"  [-] {symbol}: HTTP {resp.status_code}")
            return records

        data = resp.json()
        source_base = (
            "https://www.nseindia.com/companies-listing/corporate-filings-actions"
        )

        for r in data:
            action_type, ratio = parse_action(r.get("subject", ""))
            if action_type is None:
                continue  # Skip plain dividends

            # Parse ex_date
            raw_ex = r.get("exDate", "-")
            try:
                ex_dt = datetime.strptime(raw_ex, "%d-%b-%Y")
                ex_date = ex_dt.strftime("%Y-%m-%d")
            except Exception:
                ex_date = raw_ex

            records.append({
                "isin": r.get("isin"),
                "symbol": symbol,
                "action_type": action_type,
                "ex_date": ex_date,
                "ratio_or_cash_amount": ratio,
                "source_url": source_base,
            })

    except Exception as e:
        print(f"  [-] {symbol}: Exception – {e}")

    return records


def build_corporate_actions(symbols, output_csv, delay=1.5):
    session = requests.Session()
    session.headers.update({
        "User-Agent": (
            "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) "
            "AppleWebKit/537.36 (KHTML, like Gecko) "
            "Chrome/120.0.0.0 Safari/537.36"
        ),
        "Accept": "application/json, */*",
        "Referer": "https://www.nseindia.com/companies-listing/corporate-filings-actions",
        "X-Requested-With": "XMLHttpRequest",
    })

    print("Initialising NSE session …")
    try:
        session.get("https://www.nseindia.com", timeout=10)
        session.get(
            "https://www.nseindia.com/companies-listing/corporate-filings-actions",
            timeout=10,
        )
    except Exception:
        pass

    all_records = []
    print(f"Fetching corporate actions for {len(symbols)} stocks …")

    for i, sym in enumerate(symbols):
        print(f"[{i+1}/{len(symbols)}] {sym}")
        records = fetch_corporate_actions(sym, session)
        all_records.extend(records)
        time.sleep(delay + random.uniform(-0.3, 0.8))

    if not all_records:
        print("No price-affecting corporate actions found.")
        return None

    df = pd.DataFrame(all_records)
    df = df.sort_values(by=["symbol", "ex_date"])

    Path(output_csv).parent.mkdir(parents=True, exist_ok=True)
    df.to_csv(output_csv, index=False)
    print(f"\nSaved {len(df)} corporate actions to {output_csv}")
    return df


if __name__ == "__main__":
    parser = argparse.ArgumentParser(
        description="Fetch price-affecting corporate actions from NSE"
    )
    parser.add_argument("--universe", type=str, help="CSV with 'symbol' column")
    parser.add_argument("--symbols", nargs="+", help="Manual symbol list")
    parser.add_argument(
        "--out", default="data/fundamentals/corporate_actions.csv"
    )
    parser.add_argument("--delay", type=float, default=1.5)
    args = parser.parse_args()

    symbols = ["RELIANCE", "TCS", "HDFCBANK", "ICICIBANK", "WIPRO"]
    if args.universe:
        try:
            univ = pd.read_csv(args.universe)
            if "symbol" in univ.columns:
                symbols = univ["symbol"].tolist()
        except Exception as e:
            print(f"Error reading universe: {e}")
            raise SystemExit(1)
    elif args.symbols:
        symbols = args.symbols

    df = build_corporate_actions(symbols, args.out, delay=args.delay)

    if df is not None:
        print("\nPreview:")
        print("-" * 90)
        print(df.to_string(index=False))
        print("-" * 90)
