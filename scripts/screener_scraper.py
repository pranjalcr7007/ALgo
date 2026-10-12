import requests
from bs4 import BeautifulSoup
import pandas as pd
import time
import argparse
from pathlib import Path
import random

def get_screener_data(symbol):
    """Scrapes basic top ratios from Screener.in for a given symbol."""
    # Clean symbol (sometimes Screener uses slightly different IDs, but standard NSE works for most)
    clean_symbol = symbol.replace('.NS', '').strip()
    url = f"https://www.screener.in/company/{clean_symbol}/"
    headers = {
        "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36"
    }
    
    try:
        response = requests.get(url, headers=headers, timeout=10)
        if response.status_code != 200:
            print(f"  [-] {clean_symbol}: HTTP {response.status_code} - Might be missing or IP blocked.")
            return None
            
        soup = BeautifulSoup(response.text, 'html.parser')
        top_ratios_ul = soup.find('ul', id='top-ratios')
        
        if not top_ratios_ul:
            print(f"  [-] {clean_symbol}: 'top-ratios' block not found.")
            return None
            
        ratios = {"symbol": symbol} # keeping original symbol for joining later
        list_items = top_ratios_ul.find_all('li')
        
        for li in list_items:
            name_span = li.find('span', class_='name')
            num_span = li.find('span', class_='number')
            
            if name_span and num_span:
                name = name_span.text.strip().replace('\n', ' ')
                value = num_span.text.strip().replace(',', '')
                try:
                    value = float(value)
                except ValueError:
                    pass
                
                # Standardize column names (e.g. "Stock P/E" -> "stock_pe")
                clean_name = name.lower().replace(' ', '_').replace('/', '_')
                ratios[clean_name] = value
                
        return ratios
        
    except Exception as e:
        print(f"  [-] {clean_symbol}: Exception occurred - {e}")
        return None

def fetch_screener_universe(symbols, output_file="data/screener_fundamentals.csv", delay=2.5):
    data_records = []
    
    print(f"Starting scrape for {len(symbols)} stocks from Screener.in...")
    print(f"Estimated time: ~{round(len(symbols) * delay / 60, 1)} minutes.")
    print("WARNING: Aggressive scraping will result in an IP ban. Enforcing random delays.")
    
    for i, sym in enumerate(symbols):
        print(f"[{i+1}/{len(symbols)}] Fetching {sym}...")
        
        record = get_screener_data(sym)
        if record:
            data_records.append(record)
            
        # Randomize delay slightly to look more human (2 to 3.5 seconds)
        sleep_time = delay + random.uniform(-0.5, 1.0)
        time.sleep(max(1.0, sleep_time)) 
        
    if not data_records:
        print("No data fetched.")
        return None
        
    df = pd.DataFrame(data_records)
    Path(output_file).parent.mkdir(parents=True, exist_ok=True)
    df.to_csv(output_file, index=False)
    print(f"\nSuccessfully saved {len(data_records)} records to {output_file}")
    
    return df

if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Fetch fundamentals from Screener.in")
    parser.add_argument("--universe", type=str, help="Path to CSV containing a 'symbol' column")
    parser.add_argument("--symbols", nargs="+", help="Manual list of symbols (used if no universe provided)")
    parser.add_argument("--out", default="data/screener_fundamentals.csv", help="Output CSV path")
    parser.add_argument("--delay", type=float, default=2.5, help="Base delay between requests in seconds")
    args = parser.parse_args()

    symbols_to_fetch = []
    if args.universe:
        try:
            univ_df = pd.read_csv(args.universe)
            if 'symbol' in univ_df.columns:
                symbols_to_fetch = univ_df['symbol'].tolist()
            else:
                print(f"Error: CSV {args.universe} must contain a 'symbol' column.")
                exit(1)
        except Exception as e:
            print(f"Error reading universe CSV: {e}")
            exit(1)
    elif args.symbols:
        symbols_to_fetch = args.symbols
    else:
        print("No universe or symbols provided. Defaulting to a small test list.")
        symbols_to_fetch = ["RELIANCE", "TCS", "HDFCBANK"]

    df = fetch_screener_universe(symbols_to_fetch, output_file=args.out, delay=args.delay)
    
    if df is not None:
        print("\nPreview of Screener Data:")
        print("-" * 80)
        print(df.head().to_string(index=False))
        print("-" * 80)
