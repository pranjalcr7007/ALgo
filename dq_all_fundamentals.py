import pandas as pd

print("=" * 70)
print("QUARTERLY FILINGS DQ")
print("=" * 70)
try:
    df = pd.read_csv("data/fundamentals/quarterly_filings.csv")
    print(f"Total rows:           {len(df):,}")
    print(f"Unique symbols:       {df['symbol'].nunique()}")
    print(f"Date range (pub):     {df['published_at'].min()[:10]} to {df['published_at'].max()[:10]}")
    print(f"Date range (quarter): {df['quarter_end'].min()} to {df['quarter_end'].max()}")
    
    # Rows where we have actual financials (2023 onwards)
    recent = df[df['quarter_end'] >= '2023-01-01']
    with_financials = recent.dropna(subset=['revenue_cr'])
    print(f"\nFilings since Jan 2023: {len(recent):,}")
    print(f"With revenue data:      {len(with_financials):,} ({100*len(with_financials)/len(recent):.1f}%)")
    
    # Check revision counts
    revisions = df.groupby(['symbol', 'quarter_end']).size()
    multi_version = revisions[revisions > 1]
    print(f"\nQuarters with revisions: {len(multi_version)} (max versions: {revisions.max()})")
    
    print(f"\nStatement scope breakdown:")
    print(df['statement_scope'].value_counts().head(5).to_string())
    
    print(f"\nMissing values in key columns:")
    for col in ['published_at', 'revenue_cr', 'net_profit_cr', 'eps_inr']:
        pct = 100 * df[col].isnull().sum() / len(df)
        print(f"  {col:20s}: {df[col].isnull().sum():,} ({pct:.1f}%)")
        
    print("\nSample recent filings with financials (TCS):")
    tcs = df[(df['symbol'] == 'TCS') & (df['quarter_end'] >= '2024-01-01')]
    print(tcs[['quarter_end', 'published_at', 'filing_id', 'revenue_cr', 'eps_inr', 'statement_scope']].to_string(index=False))
except Exception as e:
    print(f"Error: {e}")

print("\n" + "=" * 70)
print("FULL FUNDAMENTALS FOLDER SUMMARY")
print("=" * 70)
import os
folder = "data/fundamentals"
for f in sorted(os.listdir(folder)):
    path = os.path.join(folder, f)
    size_kb = os.path.getsize(path) / 1024
    print(f"  {f:50s} {size_kb:8.1f} KB")
