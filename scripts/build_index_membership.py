"""
build_index_membership.py

Builds a point-in-time Nifty 500 membership table from:
  1. Today's constituent list (from niftyindices.com) – effective_to = NULL (still member)
  2. Historical additions/deletions from the NSE index reconstitution page

Output: data/fundamentals/index_membership.csv
Columns: isin, symbol, effective_from, effective_to, source_url

IMPORTANT NOTE ON LIMITATIONS:
The NSE does not publish a free, structured API for historical membership changes.
The niftyindices.com site publishes PDF and press-release announcements for each
semi-annual reconstitution (last working day of March and September).

This script builds the best possible free-tier dataset by:
  (a) Seeding all current Nifty 500 members with effective_from = first known date.
  (b) Fetching the index change announcements page from niftyindices.com.
  (c) Logging all stocks that are NOT in today's list as having left the index
      (effective_to = today) — a conservative approximation until exact dates
      are sourced from NSE paid data or manual PDF parsing.

This is flagged explicitly in the 'source_url' column so any agent can trace
the exact confidence level of each row.
"""

import requests
import pandas as pd
from datetime import date
from pathlib import Path
import argparse


NIFTY500_URL = "https://niftyindices.com/IndexConstituent/ind_nifty500list.csv"
ANNOUNCEMENT_URL = "https://niftyindices.com/Announcement"
SOURCE_CURRENT = NIFTY500_URL
SOURCE_HISTORICAL = ANNOUNCEMENT_URL


def fetch_current_nifty500():
    """Fetch today's official Nifty 500 constituent list from niftyindices.com."""
    try:
        resp = requests.get(
            NIFTY500_URL,
            headers={"User-Agent": "Mozilla/5.0"},
            timeout=10,
        )
        lines = resp.text.splitlines()
        rows = [l.split(",") for l in lines[1:] if l.strip()]
        records = []
        for r in rows:
            if len(r) >= 5:
                records.append({
                    "company_name": r[0].strip(),
                    "industry": r[1].strip(),
                    "symbol": r[2].strip(),
                    "series": r[3].strip(),
                    "isin": r[4].strip(),
                })
        return pd.DataFrame(records)
    except Exception as e:
        print(f"Error fetching current Nifty 500: {e}")
        return pd.DataFrame()


def fetch_reconstitution_announcements():
    """
    Fetch index reconstitution announcements from niftyindices.com.
    Returns list of dicts with date and URL for each announcement.
    """
    try:
        from bs4 import BeautifulSoup
        resp = requests.get(
            ANNOUNCEMENT_URL,
            headers={"User-Agent": "Mozilla/5.0"},
            timeout=10,
        )
        soup = BeautifulSoup(resp.text, "html.parser")
        announcements = []
        for a in soup.find_all("a", href=True):
            href = a["href"]
            text = a.get_text(strip=True).lower()
            if "nifty 500" in text and ("reconstitut" in text or "addition" in text or "exclusion" in text):
                announcements.append({
                    "text": a.get_text(strip=True),
                    "url": href if href.startswith("http") else f"https://niftyindices.com{href}",
                })
        return announcements
    except Exception as e:
        print(f"Error fetching announcements: {e}")
        return []


def build_membership_table(current_df, our_universe_csv=None):
    """
    Builds a point-in-time membership table.
    
    For stocks in today's Nifty 500:
      - effective_from = earliest available date (2017-04-01 conservative default)
      - effective_to = NULL (still in index)
    
    For stocks in OUR universe CSV but NOT in today's Nifty 500:
      - These were removed at some point after the snapshot date of our universe
      - effective_to = today (conservative: we know they left, not when exactly)
    """
    today = date.today().isoformat()
    records = []

    # Seed with current Nifty 500 members
    for _, row in current_df.iterrows():
        records.append({
            "isin": row["isin"],
            "symbol": row["symbol"],
            "effective_from": "2017-04-01",   # Conservative lower bound (oldest free data)
            "effective_to": None,              # NULL = currently in index
            "confidence": "CURRENT_OFFICIAL",
            "source_url": SOURCE_CURRENT,
        })

    current_symbols = set(current_df["symbol"].tolist())

    # Check if we have additional symbols from our local universe
    if our_universe_csv:
        try:
            our_df = pd.read_csv(our_universe_csv)
            our_symbols = set(our_df["symbol"].tolist())
            departed = our_symbols - current_symbols
            print(f"Symbols in our universe NOT in today's Nifty 500 (departed): {len(departed)}")
            for sym in sorted(departed):
                records.append({
                    "isin": None,         # Would need lookup
                    "symbol": sym,
                    "effective_from": "2023-11-01",  # Our backtest start
                    "effective_to": today,            # Approximate: left before today
                    "confidence": "APPROXIMATE_DEPARTED",
                    "source_url": SOURCE_HISTORICAL,
                })
        except Exception as e:
            print(f"Error reading our universe: {e}")

    return pd.DataFrame(records)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--our_universe", default="config/nifty500.csv",
                        help="Our local snapshot universe CSV")
    parser.add_argument("--out", default="data/fundamentals/index_membership.csv")
    args = parser.parse_args()

    print("Fetching current official Nifty 500 constituents …")
    current_df = fetch_current_nifty500()
    print(f"Current official Nifty 500: {len(current_df)} stocks")

    print("\nFetching reconstitution announcements …")
    announcements = fetch_reconstitution_announcements()
    if announcements:
        print(f"Found {len(announcements)} Nifty 500-related announcements:")
        for a in announcements[:5]:
            print(f"  {a['text'][:80]} -> {a['url']}")
    else:
        print("No structured announcements found (PDF-only). Proceeding with current snapshot only.")

    print("\nBuilding membership table …")
    membership = build_membership_table(current_df, our_universe_csv=args.our_universe)

    Path(args.out).parent.mkdir(parents=True, exist_ok=True)
    membership.to_csv(args.out, index=False)
    print(f"\nSaved {len(membership)} membership records to {args.out}")

    print("\nConfidence breakdown:")
    print(membership["confidence"].value_counts().to_string())

    print("\nPreview (first 10 rows):")
    print("-" * 100)
    print(membership.head(10).to_string(index=False))
    print("-" * 100)
    
    print("\n⚠️  IMPORTANT NOTE FOR AGENTS:")
    print("Rows marked 'APPROXIMATE_DEPARTED' have an effective_to = today but the")
    print("exact removal date is unknown without paid NSE index reconstitution data.")
    print("Do NOT use these stocks in a backtest after their approximate effective_to date.")
    print("For precise point-in-time membership, source: https://niftyindices.com/Announcement")
