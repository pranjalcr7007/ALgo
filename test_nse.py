import requests

def get_nse_data(symbol):
    headers = {
        'User-Agent': 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36',
        'Accept': '*/*',
        'Accept-Language': 'en-US,en;q=0.5',
    }
    
    session = requests.Session()
    session.headers.update(headers)
    
    try:
        # Step 1: Hit homepage for cookies
        session.get("https://www.nseindia.com", timeout=10)
        
        # Step 2: Hit API
        api_url = f"https://www.nseindia.com/api/corporates-financial-results?index=equities&symbol={symbol}"
        resp = session.get(api_url, timeout=10)
        
        if resp.status_code == 200:
            print("SUCCESS! Data keys:")
            data = resp.json()
            if isinstance(data, list) and len(data) > 0:
                print(data[0].keys())
                print("\nSample row:")
                for k, v in data[0].items():
                    print(f"{k}: {v}")
            else:
                print("Empty list returned or not a list:", type(data))
        else:
            print(f"FAILED with status code {resp.status_code}")
            
    except Exception as e:
        print(f"Exception: {e}")

get_nse_data("RELIANCE")
