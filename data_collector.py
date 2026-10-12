import json
import time
from datetime import datetime
from pathlib import Path
import sys

# Add the dashboard directory to the python path so we can import fetcher
sys.path.insert(0, "/Users/pranjal007/.gemini/antigravity/scratch/market-dashboard")
from fetcher import fetch_all_market_data, score_market

ALGO_DIR = Path("/Users/pranjal007/Documents/ChatGPT/ALgo")
SNAPSHOT_DIR = ALGO_DIR / "snapshots"
SNAPSHOT_DIR.mkdir(exist_ok=True)

def collect():
    now = datetime.now()
    print(f"[{now.strftime('%Y-%m-%d %H:%M:%S')}] Fetching live market data...")
    try:
        # 1. Fetch live data
        data = fetch_all_market_data()
        
        # 2. Score the market
        scores = score_market(data)
        
        # Add the explicit timestamp to the payload
        scores["timestamp_collected"] = now.isoformat()
        
        # 3. Save the historical snapshot
        filename = now.strftime("snapshot_%Y%m%d_%H%M.json")
        filepath = SNAPSHOT_DIR / filename
        filepath.write_text(json.dumps(scores, indent=2))
        
        # 4. Update the latest risk state for the algo connector
        latest_path = ALGO_DIR / "market_risk_state.json"
        latest_path.write_text(json.dumps(scores, indent=2))
        
        print(f"[{now.strftime('%Y-%m-%d %H:%M:%S')}] Success: Saved {filename}")
        
    except Exception as e:
        print(f"[{now.strftime('%Y-%m-%d %H:%M:%S')}] ERROR: {e}")

if __name__ == "__main__":
    collect()
