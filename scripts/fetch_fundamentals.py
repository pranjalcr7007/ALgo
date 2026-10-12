import yfinance as yf
import pandas as pd
from pathlib import Path
import time
import argparse

def fetch_nse_fundamentals(symbols, output_file="data/fundamentals_matrix.csv"):
    """
    Fetches fundamental data for a list of Indian stocks using Yahoo Finance
    and saves them to a CSV.
    """
    data_records = []
    
    print(f"Fetching fundamentals for {len(symbols)} stocks...")
    for sym in symbols:
        # Append .NS for National Stock Exchange of India (NSE)
        ticker_str = f"{sym}.NS" if not sym.endswith(".NS") else sym
        ticker = yf.Ticker(ticker_str)
        
        try:
            info = ticker.info
            
            # Extract basic fundamental ratios and metrics
            record = {
                "Symbol": sym,
                "Sector": info.get("sector", "N/A"),
                "Industry": info.get("industry", "N/A"),
                "MarketCap_Cr": round(info.get("marketCap", 0) / 10000000, 2), # Convert to Crores
                "PE_Ratio": info.get("trailingPE", None),
                "Forward_PE": info.get("forwardPE", None),
                "PB_Ratio": info.get("priceToBook", None),
                "ROE_pct": round((info.get("returnOnEquity", 0) or 0) * 100, 2),
                "Debt_To_Equity": info.get("debtToEquity", None),
                "Profit_Margin_pct": round((info.get("profitMargins", 0) or 0) * 100, 2),
                "Operating_Margin_pct": round((info.get("operatingMargins", 0) or 0) * 100, 2)
            }
            
            # Extract latest Income Statement data (Annual)
            financials = ticker.financials
            if not financials.empty:
                latest_financials = financials.iloc[:, 0] # Most recent reported year
                record["Total_Revenue_Cr"] = round(latest_financials.get("Total Revenue", 0) / 10000000, 2)
                record["Net_Income_Cr"] = round(latest_financials.get("Net Income", 0) / 10000000, 2)
            else:
                record["Total_Revenue_Cr"] = None
                record["Net_Income_Cr"] = None
            
            data_records.append(record)
            print(f"  [+] {sym}: P/E {record['PE_Ratio']}, ROE {record['ROE_pct']}%")
            
        except Exception as e:
            print(f"  [-] Error fetching {sym}: {e}")
        
        # Sleep to avoid rate limiting
        time.sleep(1)
        
    df = pd.DataFrame(data_records)
    
    # Ensure data directory exists
    Path(output_file).parent.mkdir(parents=True, exist_ok=True)
    df.to_csv(output_file, index=False)
    print(f"\nSuccessfully saved fundamental data to {output_file}")
    
    return df

if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Fetch NSE fundamentals to CSV")
    parser.add_argument("--symbols", nargs="+", default=["RELIANCE", "TCS", "HDFCBANK", "INFY", "ITC"], 
                        help="List of NSE symbols to fetch")
    parser.add_argument("--out", default="data/fundamentals_matrix.csv", help="Output CSV path")
    args = parser.parse_args()

    df = fetch_nse_fundamentals(args.symbols, output_file=args.out)
    
    print("\nPreview of Fundamental Data Matrix:")
    print("-" * 80)
    print(df[["Symbol", "Sector", "MarketCap_Cr", "PE_Ratio", "ROE_pct", "Debt_To_Equity"]].head().to_string(index=False))
    print("-" * 80)
