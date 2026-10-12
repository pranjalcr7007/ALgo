import pandas as pd

try:
    df = pd.read_csv('data/screener_historical_quarters.csv')
    
    print("=== UPDATED HISTORICAL QUARTERS DQ REPORT ===")
    print(f"Total Rows: {len(df)}")
    print(f"Total Columns: {len(df.columns)} - {list(df.columns)}")
    print(f"Unique Symbols Scraped: {df['symbol'].nunique()}")
    
    print("\n--- Bank & Financial Coverage Test ---")
    banks = ['HDFCBANK', 'ICICIBANK', 'SBIN', 'AXISBANK', 'KOTAKBANK', 'BAJFINANCE', 'PNB', 'CHOLAFIN']
    found_banks = [b for b in banks if b in df['symbol'].values]
    missing_banks = [b for b in banks if b not in df['symbol'].values]
    print(f"Found: {found_banks}")
    if missing_banks:
        print(f"Still Missing: {missing_banks}")
    else:
        print("All major tested banks/NBFCs are present!")
    
    print("\n--- Look-Ahead Bias Check ---")
    if 'available_date' in df.columns:
        print(f"available_date range: {df['available_date'].min()} to {df['available_date'].max()}")
        print(f"Missing available_date: {df['available_date'].isnull().sum()}")
    else:
        print("available_date column MISSING!")
        
    print("\n--- Missing Values (Overall) ---")
    missing = df.isnull().sum()
    print(missing[missing > 0].to_string() if not missing[missing > 0].empty else "No missing values")
    
except Exception as e:
    print(f"Error analyzing data: {e}")
