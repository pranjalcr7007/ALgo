import requests
import json

session = requests.Session()
session.headers.update({
    'User-Agent': 'Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/115.0.0.0 Safari/537.36',
    'Accept': '*/*',
    'Accept-Language': 'en-US,en;q=0.9',
    'Referer': 'https://www.nseindia.com/companies-listing/corporate-integrated-filing'
})
session.get("https://www.nseindia.com", timeout=10)

url = "https://www.nseindia.com/api/corporate-financial-results?index=equities&symbol=RELIANCE"
r = session.get(url, timeout=10)
print("Status:", r.status_code)
if r.status_code == 200:
    data = r.json()
    print("Len:", len(data))
    if data:
        print(json.dumps(data[0], indent=2))
