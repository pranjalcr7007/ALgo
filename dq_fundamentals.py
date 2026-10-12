import pandas as pd

print("=" * 70)
print("CORPORATE ACTIONS DQ")
print("=" * 70)
try:
    ca = pd.read_csv("data/fundamentals/corporate_actions.csv")
    print(f"Total rows: {len(ca)}")
    print(f"Unique symbols: {ca['symbol'].nunique()}")
    print(f"\nAction type breakdown:")
    print(ca['action_type'].value_counts().to_string())
    print(f"\nDate range: {ca['ex_date'].min()} to {ca['ex_date'].max()}")
    print(f"\nMissing ISINs: {ca['isin'].isnull().sum()}")
    
    print("\nPrice-affecting actions (SPLIT / BONUS / DEMERGER / RIGHTS) only:")
    price_affecting = ca[ca['action_type'].isin(['SPLIT', 'BONUS', 'DEMERGER', 'RIGHTS'])]
    print(f"  Count: {len(price_affecting)} across {price_affecting['symbol'].nunique()} stocks")
    print(f"  Breakdown: {price_affecting['action_type'].value_counts().to_dict()}")
    
    print("\nRecent price-affecting events (last 3 years):")
    recent = price_affecting[price_affecting['ex_date'] >= '2023-01-01']
    print(recent[['symbol', 'action_type', 'ex_date', 'ratio_or_cash_amount']].to_string(index=False))
except Exception as e:
    print(f"Error: {e}")

print("\n" + "=" * 70)
print("INDEX MEMBERSHIP DQ")
print("=" * 70)
try:
    mem = pd.read_csv("data/fundamentals/index_membership.csv")
    print(f"Total rows: {len(mem)}")
    print(f"\nConfidence breakdown:")
    print(mem['confidence'].value_counts().to_string())
    print(f"\nDeparted stocks (APPROXIMATE_DEPARTED):")
    dept = mem[mem['confidence'] == 'APPROXIMATE_DEPARTED']
    print(dept[['symbol', 'effective_from', 'effective_to']].to_string(index=False))
except Exception as e:
    print(f"Error: {e}")
