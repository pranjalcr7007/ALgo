import pandas as pd
import yfinance as yf
import requests
from bs4 import BeautifulSoup
import time
import argparse
from pathlib import Path
import random

def get_screener_growth(symbol):
    """Fetches 5-Year Growth metrics and OPM from Screener.in"""
    clean_symbol = symbol.replace('.NS', '').strip()
    url = f"https://www.screener.in/company/{clean_symbol}/"
    headers = {"User-Agent": "Mozilla/5.0"}
    
    metrics = {
        "5Y_Sales_Growth_%": None,
        "5Y_Profit_Growth_%": None,
        "OPM_%": None,
        "Debt_to_Equity": None
    }
    
    try:
        resp = requests.get(url, headers=headers, timeout=5)
        if resp.status_code != 200: return metrics
        soup = BeautifulSoup(resp.text, 'html.parser')
        
        # 1. Get 5Y Growth from ranges-table
        tables = soup.find_all('table', class_='ranges-table')
        for t in tables:
            th = t.find('th')
            if not th: continue
            title = th.text.strip().lower()
            
            if "sales growth" in title:
                for tr in t.find_all('tr'):
                    tds = tr.find_all('td')
                    if len(tds) == 2 and "5 Years:" in tds[0].text:
                        metrics["5Y_Sales_Growth_%"] = tds[1].text.strip().replace('%', '')
            elif "profit growth" in title:
                for tr in t.find_all('tr'):
                    tds = tr.find_all('td')
                    if len(tds) == 2 and "5 Years:" in tds[0].text:
                        metrics["5Y_Profit_Growth_%"] = tds[1].text.strip().replace('%', '')

        # 2. Extract OPM from profit-loss table
        pl_sec = soup.find('section', id='profit-loss')
        if pl_sec:
            for tr in pl_sec.find_all('tr'):
                if tr.td and "OPM %" in tr.td.text:
                    tds = tr.find_all('td')
                    if len(tds) > 1:
                        metrics["OPM_%"] = tds[-1].text.strip().replace('%', '')
                        
        # 3. Extract Debt to Equity from Balance Sheet
        bs_sec = soup.find('section', id='balance-sheet')
        if bs_sec:
            borrowings, equity = 0, 0
            for tr in bs_sec.find_all('tr'):
                if not tr.td: continue
                txt = tr.td.text.lower()
                tds = tr.find_all('td')
                if len(tds) > 1:
                    val = tds[-1].text.strip().replace(',', '')
                    try:
                        val = float(val)
                        if "borrowings" in txt: borrowings = val
                        elif "equity capital" in txt or "reserves" in txt: equity += val
                    except: pass
            if equity > 0:
                metrics["Debt_to_Equity"] = round(borrowings / equity, 2)
                
    except Exception as e:
        pass
        
    return metrics

def get_yfinance_metrics(symbol):
    """Fetches advanced Cash Flow and Valuation metrics from Yahoo Finance."""
    tk = yf.Ticker(f"{symbol}.NS" if not symbol.endswith(".NS") else symbol)
    metrics = {
        "Current_Ratio": None,
        "CFO_Cr": None,
        "FCF_Cr": None,
        "EV_EBITDA": None
    }
    
    try:
        info = tk.info
        metrics["EV_EBITDA"] = info.get("enterpriseToEbitda")
        
        # Balance Sheet metrics
        bs = tk.balance_sheet
        if not bs.empty and "Current Assets" in bs.index and "Current Liabilities" in bs.index:
            ca = bs.loc["Current Assets"].iloc[0]
            cl = bs.loc["Current Liabilities"].iloc[0]
            if pd.notna(ca) and pd.notna(cl) and cl != 0:
                metrics["Current_Ratio"] = round(ca / cl, 2)
                
        # Cash flow metrics
        cf = tk.cash_flow
        if not cf.empty:
            if "Operating Cash Flow" in cf.index:
                cfo = cf.loc["Operating Cash Flow"].iloc[0]
                if pd.notna(cfo): metrics["CFO_Cr"] = round(cfo / 10000000, 2)
                
            if "Free Cash Flow" in cf.index:
                fcf = cf.loc["Free Cash Flow"].iloc[0]
                if pd.notna(fcf): metrics["FCF_Cr"] = round(fcf / 10000000, 2)
                
    except Exception as e:
        pass
        
    return metrics

def enrich_matrix(input_csv, output_csv, limit=None):
    df = pd.read_csv(input_csv)
    if limit:
        df = df.head(limit).copy()
        
    print(f"Enriching {len(df)} stocks with Buffett & Damodaran metrics...")
    
    new_cols = {
        "Debt_to_Equity": [], "Current_Ratio": [], "5Y_Sales_Growth_%": [],
        "5Y_Profit_Growth_%": [], "OPM_%": [], "CFO_Cr": [], "FCF_Cr": [], "EV_EBITDA": []
    }
    
    for idx, row in df.iterrows():
        sym = row['symbol']
        print(f"[{idx+1}/{len(df)}] Fetching advanced metrics for {sym}...")
        
        # 1. Fetch from Screener (Growth, OPM, D/E)
        scr_data = get_screener_growth(sym)
        # 2. Fetch from Yahoo Finance (Cash flows, EV/EBITDA, Liquidity)
        yf_data = get_yfinance_metrics(sym)
        
        new_cols["Debt_to_Equity"].append(scr_data.get("Debt_to_Equity"))
        new_cols["Current_Ratio"].append(yf_data.get("Current_Ratio"))
        new_cols["5Y_Sales_Growth_%"].append(scr_data.get("5Y_Sales_Growth_%"))
        new_cols["5Y_Profit_Growth_%"].append(scr_data.get("5Y_Profit_Growth_%"))
        new_cols["OPM_%"].append(scr_data.get("OPM_%"))
        new_cols["CFO_Cr"].append(yf_data.get("CFO_Cr"))
        new_cols["FCF_Cr"].append(yf_data.get("FCF_Cr"))
        new_cols["EV_EBITDA"].append(yf_data.get("EV_EBITDA"))
        
        time.sleep(1.5) # Prevent rate limiting
        
    for col, values in new_cols.items():
        df[col] = values
        
    df.to_csv(output_csv, index=False)
    print(f"\nSuccessfully saved enriched matrix to {output_csv}")
    return df

if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--input", default="data/nifty500_screener.csv")
    parser.add_argument("--output", default="data/nifty500_enriched.csv")
    parser.add_argument("--limit", type=int, default=None, help="Limit number of rows for testing")
    args = parser.parse_args()
    
    df = enrich_matrix(args.input, args.output, limit=args.limit)
    print("\nPreview:")
    print(df[["symbol", "Debt_to_Equity", "Current_Ratio", "5Y_Profit_Growth_%", "OPM_%", "FCF_Cr", "EV_EBITDA"]].head().to_string(index=False))
