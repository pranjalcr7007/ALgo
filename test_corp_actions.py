import requests, json

session = requests.Session()
session.headers.update({'User-Agent': 'Mozilla/5.0'})
session.get("https://www.nseindia.com", timeout=10)

# Test corporate actions API
url = "https://www.nseindia.com/api/corporates-corporate-actions?index=equities&symbol=RELIANCE"
resp = session.get(url, timeout=10)
print("Status:", resp.status_code)
if resp.status_code == 200:
    data = resp.json()
    print(f"Records: {len(data)}")
    if data:
        print(json.dumps(data[0], indent=2))
else:
    print(resp.text[:500])
