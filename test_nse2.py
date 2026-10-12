import requests
import json

headers = {'User-Agent': 'Mozilla/5.0'}
session = requests.Session()
session.headers.update(headers)
session.get("https://www.nseindia.com", timeout=10)

api_url = "https://www.nseindia.com/api/corporates-financial-results?index=equities&symbol=RELIANCE"
data = session.get(api_url, timeout=10).json()

# Find the most recent consolidated quarter
recent = next((r for r in data if r.get('consolidated') == 'Consolidated' and r.get('period') == 'Quarterly'), None)
if recent:
    print(json.dumps(recent, indent=2))
else:
    print("No recent consolidated quarter found. First record:")
    print(json.dumps(data[0], indent=2))
