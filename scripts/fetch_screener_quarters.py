import requests
from bs4 import BeautifulSoup
import pandas as pd
import time
import argparse
import random
from pathlib import Path

def get_parsed_val(data_dict, possible_keys, index):
    """Helper to safely extract and parse floats using multiple possible row names."""
    for k in possible_keys:
        if k in data_dict and index < len(data_dict[k]):
            val = data_dict[k][index]
            if val and val != '-':
                try:
                    return float(val.replace(',', '').replace('%', ''))
                except ValueError:
                    pass
    return None

def fetch_quarterly_data(symbol):
    """Scrapes historical quarterly P&L data from Screener.in, supporting Banks and NBFCs."""
    clean_symbol = symbol.replace('.NS', '').strip()
    url = f"https://www.screener.in/company/{clean_symbol}/"
    headers = {
        "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36"
    }
    
    records = []
    
    try:
        resp = requests.get(url, headers=headers, timeout=10)
        if resp.status_code != 200:
            print(f"  [-] {clean_symbol}: HTTP {resp.status_code}")
            return records
            
        soup = BeautifulSoup(resp.text, 'html.parser')
        q_sec = soup.find('section', id='quarters')
        
        if not q_sec:
            print(f"  [-] {clean_symbol}: Quarters table not found.")
            return records
            
        table = q_sec.find('table')
        
        # 1. Get the quarter strings (e.g., 'Dec 2023')
        headers_row = table.find('thead').find_all('th')
        quarters = [th.text.strip() for th in headers_row][1:] 
        
        # Target row names (including Bank/NBFC specific labels)
        target_labels = [
            'Sales', 'Revenue', 'Interest Earned', 'Interest', 
            'OPM %', 'Financing Margin %', 
            'Net Profit', 'EPS in Rs'
        ]
        
        # 2. Extract the rows
        raw_data = {}
        for tr in table.find('tbody').find_all('tr'):
            tds = tr.find_all('td')
            if not tds: continue
            
            row_name = tds[0].text.strip().replace('+', '').strip()
            
            if row_name in target_labels:
                vals = [td.text.strip() for td in tds[1:]]
                raw_data[row_name] = vals
                
        # 3. Pivot the data into a flat format
        for i, q in enumerate(quarters):
            sales_val = get_parsed_val(raw_data, ['Sales', 'Revenue', 'Interest Earned', 'Interest'], i)
            opm_val = get_parsed_val(raw_data, ['OPM %', 'Financing Margin %'], i)
            net_profit_val = get_parsed_val(raw_data, ['Net Profit'], i)
            eps_val = get_parsed_val(raw_data, ['EPS in Rs'], i)
            
            record = {
                'symbol': symbol,
                'quarter': q,
                'sales': sales_val,
                'opm_pct': opm_val,
                'net_profit': net_profit_val,
                'eps': eps_val
            }
            records.append(record)
                
    except Exception as e:
        print(f"  [-] {clean_symbol}: Exception - {e}")
        
    return records

def scrape_universe_quarters(symbols, output_file, delay=2.5):
    all_records = []
    
    print(f"Starting historical quarters scrape for {len(symbols)} stocks...")
    
    for i, sym in enumerate(symbols):
        print(f"[{i+1}/{len(symbols)}] Fetching {sym}...")
        
        records = fetch_quarterly_data(sym)
        if records:
            all_records.extend(records)
            
        sleep_time = delay + random.uniform(-0.5, 1.0)
        time.sleep(max(1.0, sleep_time)) 
        
    if not all_records:
        print("No data fetched.")
        return None
        
    df = pd.DataFrame(all_records)
    
    # Fix Look-Ahead Bias: Create exact 'available_date' = Quarter End + 60 days
    df['quarter_end_dt'] = pd.to_datetime(df['quarter'], format='%b %Y', errors='coerce') + pd.offsets.MonthEnd(1)
    df['available_date'] = (df['quarter_end_dt'] + pd.Timedelta(days=60)).dt.strftime('%Y-%m-%d')
    
    # Clean up and sort
    df = df.drop(columns=['quarter_end_dt'])
    df = df.sort_values(by=['symbol', 'available_date'], ascending=[True, False])
    
    Path(output_file).parent.mkdir(parents=True, exist_ok=True)
    df.to_csv(output_file, index=False)
    print(f"\nSuccessfully saved {len(df)} historical quarterly records to {output_file}")
    
    return df

if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Fetch historical quarters from Screener.in")
    parser.add_argument("--universe", type=str, help="Path to CSV containing a 'symbol' column")
    parser.add_argument("--symbols", nargs="+", help="Manual list of symbols")
    parser.add_argument("--out", default="data/screener_historical_quarters.csv", help="Output CSV path")
    parser.add_argument("--delay", type=float, default=2.5, help="Base delay between requests in seconds")
    args = parser.parse_args()

    symbols_to_fetch = []
    if args.universe:
        try:
            univ_df = pd.read_csv(args.universe)
            if 'symbol' in univ_df.columns:
                symbols_to_fetch = univ_df['symbol'].tolist()
        except Exception as e:
            print(f"Error reading universe: {e}")
            exit(1)
    elif args.symbols:
        symbols_to_fetch = args.symbols
    else:
        symbols_to_fetch = ["RELIANCE", "TCS", "HDFCBANK", "ICICIBANK", "BAJFINANCE"]

    df = scrape_universe_quarters(symbols_to_fetch, output_file=args.out, delay=args.delay)
    
    if df is not None:
        print("\nPreview of Fixed Historical Quarters Data:")
        print("-" * 100)
        print(df.head(15).to_string(index=False))
        print("-" * 100)
