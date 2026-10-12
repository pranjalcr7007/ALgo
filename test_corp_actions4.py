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

url = "https://www.nseindia.com/api/corporates-corporateActions?index=equities&symbol=RELIANCE"
data = session.get(url, timeout=10).json()
print(f"Total actions: {len(data)}")
# Show all unique action types
action_types = set(r.get('subject', '').split(' - ')[0] for r in data)
print("Action types:", action_types)

# Show splits and bonuses
for r in data:
    subj = r.get('subject', '').lower()
    if any(k in subj for k in ['split', 'bonus', 'demerger', 'rights']):
        print(json.dumps(r, indent=2))
