import pandas as pd
import argparse
from pathlib import Path

def filter_quantamental_universe(input_csv, output_csv):
    """
    Filters the advanced Nifty 500 matrix using strict 
    Graham, Buffett, and Damodaran criteria.
    """
    df = pd.read_csv(input_csv)
    print(f"Initial Universe: {len(df)} stocks")
    
    # Clean up any problematic types (converting strings to numeric where necessary)
    numeric_cols = ['Debt_to_Equity', 'Current_Ratio', '5Y_Profit_Growth_%', 
                    'OPM_%', 'FCF_Cr', 'EV_EBITDA', 'stock_p_e', 'roe']
    
    for col in numeric_cols:
        if col in df.columns:
            df[col] = pd.to_numeric(df[col], errors='coerce')
            
    # --- 1. The Graham Safety Net ---
    # Current Ratio > 1.2 (Liquid enough to pay short term obligations)
    # Debt to Equity < 1.0 (Not over-leveraged)
    cond_graham = (df['Current_Ratio'] >= 1.2) & (df['Debt_to_Equity'] <= 1.0)
    
    # --- 2. The Buffett Moat & Growth ---
    # 5-Year Profit Growth > 10% (Consistent earnings compounder)
    # Operating Profit Margin > 15% (Pricing power / Moat)
    # ROE > 15% (Efficient use of shareholder capital)
    cond_buffett = (df['5Y_Profit_Growth_%'] >= 10) & (df['OPM_%'] >= 15) & (df['roe'] >= 15)
    
    # --- 3. The Damodaran Valuation & Cash Flow ---
    # Free Cash Flow > 0 (Actually generating cash, not just paper profits)
    # EV / EBITDA < 20 (Not paying a ridiculous premium)
    cond_damodaran = (df['FCF_Cr'] > 0) & (df['EV_EBITDA'] <= 25) 
    # (Note: Set EV/EBITDA to 25 to accommodate the Indian growth premium)
    
    # Combine all filters
    god_tier = df[cond_graham & cond_buffett & cond_damodaran].copy()
    
    # Sort by ROE to see the most efficient companies at the top
    god_tier = god_tier.sort_values(by='roe', ascending=False)
    
    print(f"\nFinal Fundamentally Strong Universe: {len(god_tier)} stocks")
    
    # Save the final list to the config directory for the trading bot to use
    Path(output_csv).parent.mkdir(parents=True, exist_ok=True)
    
    # Save just the symbols to a clean CSV for the bot
    god_tier[['symbol']].to_csv(output_csv, index=False)
    
    # Save a detailed report for human review
    report_cols = ['symbol', 'market_cap', 'Current_Ratio', 'Debt_to_Equity', 
                   '5Y_Profit_Growth_%', 'OPM_%', 'roe', 'FCF_Cr', 'EV_EBITDA']
    report_path = str(output_csv).replace('.csv', '_report.csv')
    god_tier[report_cols].to_csv(report_path, index=False)
    
    print(f"Saved symbol list to: {output_csv}")
    print(f"Saved detailed metrics to: {report_path}")
    
    return god_tier

if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Filter fundamentally strong stocks.")
    parser.add_argument("--input", default="data/nifty500_advanced.csv")
    parser.add_argument("--output", default="config/nifty500_fundamentally_strong.csv")
    args = parser.parse_args()
    
    survivors = filter_quantamental_universe(args.input, args.output)
    
    if len(survivors) > 0:
        print("\nTop 10 Survivors (Ranked by ROE):")
        print("-" * 80)
        print(survivors[['symbol', 'roe', 'OPM_%', '5Y_Profit_Growth_%', 'EV_EBITDA']].head(10).to_string(index=False))
        print("-" * 80)
