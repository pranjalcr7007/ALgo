import requests, json

session = requests.Session()
session.headers.update({
    'User-Agent': 'Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7)',
    'Accept': 'application/json, */*',
    'Referer': 'https://www.nseindia.com/companies-listing/corporate-filings-actions',
    'X-Requested-With': 'XMLHttpRequest'
})
session.get("https://www.nseindia.com", timeout=10)
session.get("https://www.nseindia.com/companies-listing/corporate-filings-actions", timeout=10)

endpoints = [
    "https://www.nseindia.com/api/corporates-corporateActions?index=equities&symbol=RELIANCE",
    "https://www.nseindia.com/api/corporates-corporateActions?symbol=RELIANCE",
]
for url in endpoints:
    resp = session.get(url, timeout=10)
    print(f"{resp.status_code}: {url}")
    if resp.status_code == 200:
        data = resp.json()
        print(f"  Sample: {json.dumps(data[0] if isinstance(data, list) else data, indent=2)[:400]}")
