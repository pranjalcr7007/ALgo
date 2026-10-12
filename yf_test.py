import yfinance as yf
import pandas as pd
symbols = ['RELIANCE.NS', 'TCS.NS', 'HDFCBANK.NS']
for s in symbols:
    tk = yf.Ticker(s)
    try:
        bs = tk.balance_sheet
        cf = tk.cash_flow
        inc = tk.income_stmt
        
        ca = bs.loc['Current Assets'].iloc[0] if 'Current Assets' in bs.index else None
        cl = bs.loc['Current Liabilities'].iloc[0] if 'Current Liabilities' in bs.index else None
        cr = ca / cl if ca and cl else None
        
        fcf = cf.loc['Free Cash Flow'].iloc[0] if 'Free Cash Flow' in cf.index else None
        cfo = cf.loc['Operating Cash Flow'].iloc[0] if 'Operating Cash Flow' in cf.index else None
        
        print(f"--- {s} ---")
        print(f"Current Ratio: {cr}")
        print(f"FCF: {fcf}")
        print(f"CFO: {cfo}")
    except Exception as e:
        print(f"Error {s}: {e}")
