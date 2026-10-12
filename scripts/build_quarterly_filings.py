import requests
import pandas as pd
import time
import argparse
import random
from pathlib import Path
from datetime import datetime

def fetch_nse_publication_history(symbol, session):
    """Fetches the official filing timestamps and revisions from NSE API."""
    url = f"https://www.nseindia.com/api/corporates-financial-results?index=equities&symbol={symbol}&period=Quarterly"
    records = []
    
    try:
        resp = session.get(url, timeout=10)
        if resp.status_code == 200:
            data = resp.json()
            for r in data:
                try:
                    q_end = pd.to_datetime(r.get('toDate')).strftime('%Y-%m-%d')
                except:
                    continue
                    
                # Format published_at to standard ISO or requested format
                pub_date = r.get('broadCastDate')
                if pub_date:
                    try:
                        # e.g., "16-Jan-2025 20:20:21"
                        pub_dt = datetime.strptime(pub_date, '%d-%b-%Y %H:%M:%S')
                        pub_str = pub_dt.strftime('%Y-%m-%d %H:%M:%S+05:30')
                    except:
                        pub_str = pub_date + " (date-only)"
                else:
                    pub_str = None
                
                source_url = r.get('xbrl') if r.get('xbrl') and r.get('xbrl') != '-' else r.get('resultDetailedDataLink')
                if not source_url or source_url == '-':
                    source_url = "https://www.nseindia.com/companies-listing/corporate-integrated-filing"
                    
                records.append({
                    'isin': r.get('isin'),
                    'symbol': symbol,
                    'quarter_end': q_end,
                    'published_at': pub_str,
                    'filing_id': r.get('seqNumber'),
                    'statement_scope': r.get('consolidated'),
                    'source_url': source_url
                })
        else:
            print(f"  [-] {symbol}: HTTP {resp.status_code}")
    except Exception as e:
        print(f"  [-] {symbol}: Exception - {e}")
        
    return records

def build_filings_dataset(symbols, screener_csv, output_csv):
    print(f"Loading Screener financials from {screener_csv}...")
    try:
        scr = pd.read_csv(screener_csv)
        # Convert 'quarter' (e.g., 'Dec 2023') to 'quarter_end' (e.g., '2023-12-31')
        scr['quarter_end_dt'] = pd.to_datetime(scr['quarter'], format='%b %Y', errors='coerce') + pd.offsets.MonthEnd(1)
        scr['quarter_end'] = scr['quarter_end_dt'].dt.strftime('%Y-%m-%d')
    except Exception as e:
        print(f"Error loading screener data: {e}")
        return None
        
    session = requests.Session()
    session.headers.update({
        'User-Agent': 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36',
        'Accept': 'application/json, text/javascript, */*; q=0.01',
        'Accept-Language': 'en-US,en;q=0.9',
        'Referer': 'https://www.nseindia.com/companies-listing/corporate-integrated-filing'
    })
    
    # Initialize session cookies
    print("Initializing NSE session...")
    try:
        session.get("https://www.nseindia.com", timeout=10)
    except:
        pass
        
    all_filings = []
    print(f"Fetching NSE filing history for {len(symbols)} stocks...")
    
    for i, sym in enumerate(symbols):
        print(f"[{i+1}/{len(symbols)}] Fetching {sym}...")
        records = fetch_nse_publication_history(sym, session)
        all_filings.extend(records)
        time.sleep(random.uniform(1.5, 3.0))
        
    if not all_filings:
        print("No filing records fetched.")
        return None
        
    filings_df = pd.DataFrame(all_filings)
    
    print("Merging NSE publication history with Screener financials...")
    # Merge on symbol and quarter_end
    merged = pd.merge(filings_df, scr, on=['symbol', 'quarter_end'], how='left')
    
    # Determine revenue_basis
    merged['revenue_basis'] = 'sales' # Default
    # Mark banks/financials based on their typical Screener rows if we knew them, 
    # but since we already normalized them into 'sales' in the previous step, we can label them based on sector later.
    # For now, if the symbol is in our known banks list, label as 'interest_earned'
    banks = ['HDFCBANK', 'ICICIBANK', 'SBIN', 'AXISBANK', 'KOTAKBANK', 'BAJFINANCE', 'PNB', 'CHOLAFIN']
    merged.loc[merged['symbol'].isin(banks), 'revenue_basis'] = 'interest_earned'
    
    # Rename columns to match requirements
    merged = merged.rename(columns={
        'sales': 'revenue_cr',
        'net_profit': 'net_profit_cr',
        'eps': 'eps_inr'
    })
    
    # Reorder columns as requested
    cols = ['isin', 'symbol', 'quarter_end', 'published_at', 'filing_id', 'statement_scope', 
            'revenue_cr', 'revenue_basis', 'net_profit_cr', 'eps_inr', 'opm_pct', 'source_url']
            
    # Keep only target columns, adding missing ones if necessary
    for c in cols:
        if c not in merged.columns:
            merged[c] = None
    merged = merged[cols]
    
    # Drop rows without a valid quarter_end or published_at
    merged = merged.dropna(subset=['quarter_end', 'published_at'])
    
    # Sort by symbol, quarter_end, published_at (oldest filing for that quarter first)
    merged = merged.sort_values(by=['symbol', 'quarter_end', 'published_at'])
    
    Path(output_csv).parent.mkdir(parents=True, exist_ok=True)
    merged.to_csv(output_csv, index=False)
    print(f"\nSuccessfully saved {len(merged)} exact filing records to {output_csv}")
    
    return merged

if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--universe", type=str, help="Path to universe CSV")
    parser.add_argument("--screener_data", default="data/screener_historical_quarters.csv")
    parser.add_argument("--out", default="data/fundamentals/quarterly_filings.csv")
    parser.add_argument("--limit", type=int, default=None)
    args = parser.parse_args()
    
    symbols = ["RELIANCE", "TCS", "HDFCBANK"]
    if args.universe:
        try:
            univ_df = pd.read_csv(args.universe)
            if 'symbol' in univ_df.columns:
                symbols = univ_df['symbol'].tolist()
        except:
            pass
            
    if args.limit:
        symbols = symbols[:args.limit]
        
    df = build_filings_dataset(symbols, args.screener_data, args.out)
    
    if df is not None:
        print("\nPreview of Quarterly Filings:")
        print("-" * 120)
        # Show a slice to demonstrate revisions
        print(df[['symbol', 'quarter_end', 'published_at', 'filing_id', 'revenue_cr', 'eps_inr']].head(20).to_string(index=False))
        print("-" * 120)
