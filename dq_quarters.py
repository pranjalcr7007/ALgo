import pandas as pd

try:
    df = pd.read_csv('data/screener_historical_quarters.csv')
    
    print("=== HISTORICAL QUARTERS DATA QUALITY REPORT ===")
    print(f"Total Rows: {len(df)}")
    print(f"Total Columns: {len(df.columns)}")
    print(f"Unique Symbols Scraped: {df['symbol'].nunique()}")
    
    df['date'] = pd.to_datetime(df['quarter'], format='%b %Y', errors='coerce')
    if not df['date'].isnull().all():
        print(f"Date Range: {df['date'].dt.strftime('%b %Y').min()} to {df['date'].dt.strftime('%b %Y').max()}")
    
    print("\n--- Rows per Stock (Coverage) ---")
    counts = df.groupby('symbol').size()
    print(f"Average quarters per stock: {counts.mean():.1f}")
    print(f"Min quarters: {counts.min()} | Max quarters: {counts.max()}")
    if counts.min() < 5:
        short_hist = counts[counts < 5].index.tolist()
        print(f"Stocks with < 5 quarters ({len(short_hist)}): {short_hist[:10]}...")
    
    print("\n--- Missing Values (Null/NaN) ---")
    missing = df.drop(columns=['date']).isnull().sum()
    print(missing[missing > 0].to_string() if not missing[missing > 0].empty else "No missing values")
    
    print("\n--- Zero Values ---")
    zeros = (df.drop(columns=['date']) == 0).sum()
    print(zeros[zeros > 0].to_string() if not zeros[zeros > 0].empty else "No zero values")
    
    print("\n--- Negative Values (Expected for losses) ---")
    numerics = df.select_dtypes(include=['float64', 'int64'])
    negatives = (numerics < 0).sum()
    print(negatives[negatives > 0].to_string() if not negatives[negatives > 0].empty else "No negative values")
    
    print("\n--- Summary Statistics (Outliers Check) ---")
    print(df[['sales', 'opm_pct', 'net_profit', 'eps']].describe().round(2).to_string())
    
except Exception as e:
    print(f"Error analyzing data: {e}")
