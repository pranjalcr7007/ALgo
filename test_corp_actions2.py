import requests, json

session = requests.Session()
session.headers.update({'User-Agent': 'Mozilla/5.0'})
session.get("https://www.nseindia.com", timeout=10)

# Try different known NSE API endpoints for corporate actions
endpoints = [
    "https://www.nseindia.com/api/corporates-corporate-actions?symbol=RELIANCE&series=EQ",
    "https://www.nseindia.com/api/corporate-actions?index=equities&symbol=RELIANCE",
    "https://www.nseindia.com/api/quotes/corporate-results?symbol=RELIANCE",
    "https://www.nseindia.com/api/corporates-egm?index=equities&symbol=RELIANCE",
]
for url in endpoints:
    resp = session.get(url, timeout=10)
    print(f"{resp.status_code}: {url}")
    if resp.status_code == 200:
        data = resp.json()
        print(f"  Keys: {list(data[0].keys()) if isinstance(data, list) and data else data.keys() if isinstance(data, dict) else 'empty'}")
