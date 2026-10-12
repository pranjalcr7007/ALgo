import pandas as pd
import yfinance as yf
import argparse
from pathlib import Path
import time

def safe_get(df, row_name, col_date):
    """Safely extract a value from a yfinance dataframe."""
    if df is not None and not df.empty and row_name in df.index and col_date in df.columns:
        val = df.loc[row_name, col_date]
        return val if pd.notna(val) else None
    return None

def fetch_historical_fundamentals(symbols, output_file):
    records = []
    
    print(f"Fetching historical fundamentals for {len(symbols)} stocks...")
    
    for idx, sym in enumerate(symbols):
        print(f"[{idx+1}/{len(symbols)}] Fetching {sym}...")
        tk = yf.Ticker(f"{sym}.NS" if not sym.endswith(".NS") else sym)
        
        try:
            # Fetch Annual and Quarterly Data
            statements = {
                "Annual": {
                    "bs": tk.balance_sheet,
                    "inc": tk.income_stmt,
                    "cf": tk.cash_flow
                },
                "Quarterly": {
                    "bs": tk.quarterly_balance_sheet,
                    "inc": tk.quarterly_income_stmt,
                    "cf": tk.quarterly_cash_flow
                }
            }
            
            for period_type, stmts in statements.items():
                bs, inc, cf = stmts["bs"], stmts["inc"], stmts["cf"]
                
                # Get all unique dates across the three statements
                all_dates = set()
                if not bs.empty: all_dates.update(bs.columns)
                if not inc.empty: all_dates.update(inc.columns)
                if not cf.empty: all_dates.update(cf.columns)
                
                for d in sorted(list(all_dates), reverse=True):
                    # Balance Sheet Metrics
                    current_assets = safe_get(bs, "Current Assets", d)
                    current_liabilities = safe_get(bs, "Current Liabilities", d)
                    total_debt = safe_get(bs, "Total Debt", d)
                    equity = safe_get(bs, "Common Stock Equity", d)
                    
                    # Income Statement Metrics
                    operating_income = safe_get(inc, "Operating Income", d)
                    total_revenue = safe_get(inc, "Total Revenue", d)
                    
                    # Cash Flow Metrics
                    operating_cash_flow = safe_get(cf, "Operating Cash Flow", d)
                    free_cash_flow = safe_get(cf, "Free Cash Flow", d)
                    
                    # Calculations
                    current_ratio = round(current_assets / current_liabilities, 2) if current_assets and current_liabilities else None
                    debt_to_equity = round(total_debt / equity, 2) if total_debt is not None and equity else None
                    opm = round((operating_income / total_revenue) * 100, 2) if operating_income and total_revenue else None
                    
                    cfo_cr = round(operating_cash_flow / 10000000, 2) if operating_cash_flow else None
                    fcf_cr = round(free_cash_flow / 10000000, 2) if free_cash_flow else None
                    
                    records.append({
                        "symbol": sym,
                        "report_date": d.strftime('%Y-%m-%d'),
                        "period_type": period_type,
                        "Debt_to_Equity": debt_to_equity,
                        "Current_Ratio": current_ratio,
                        "OPM_%": opm,
                        "CFO_Cr": cfo_cr,
                        "FCF_Cr": fcf_cr
                    })
                    
        except Exception as e:
            print(f"  [-] Error processing {sym}: {e}")
            
        time.sleep(1) # Rate limit protection
        
    df = pd.DataFrame(records)
    if not df.empty:
        # Sort by symbol and date descending
        df = df.sort_values(by=["symbol", "period_type", "report_date"], ascending=[True, True, False])
        Path(output_file).parent.mkdir(parents=True, exist_ok=True)
        df.to_csv(output_file, index=False)
        print(f"\nSuccessfully saved {len(df)} historical records to {output_file}")
    else:
        print("No historical data found.")
        
    return df

if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--universe", type=str, help="Path to CSV universe file (default uses 3 test stocks)")
    parser.add_argument("--output", default="data/historical_fundamentals.csv")
    args = parser.parse_args()
    
    symbols = ["RELIANCE", "TCS", "HDFCBANK"]
    if args.universe:
        try:
            univ_df = pd.read_csv(args.universe)
            symbols = univ_df['symbol'].tolist()
        except Exception as e:
            print(f"Error reading universe: {e}")
            
    df = fetch_historical_fundamentals(symbols, args.output)
    
    if not df.empty:
        print("\nPreview of Historical Data:")
        print("-" * 100)
        print(df.head(15).to_string(index=False))
        print("-" * 100)
