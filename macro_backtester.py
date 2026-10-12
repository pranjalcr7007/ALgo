import yfinance as yf
import pandas as pd
import plotly.graph_objects as go
from plotly.subplots import make_subplots
import numpy as np

# 1. Scoring Functions (matching fetcher.py)
def score_vix(v):
    if pd.isna(v): return None
    if v < 15: return 5
    if v < 20: return 4
    if v < 25: return 3
    if v < 30: return 2
    return 1

def score_sp500(c):
    if pd.isna(c): return None
    if c >= 0.5: return 5
    if c >= -0.5: return 4
    if c >= -1.5: return 3
    if c >= -2.5: return 2
    return 1

def score_dxy(v):
    if pd.isna(v): return None
    if v < 102: return 5
    if v < 104: return 4
    if v < 106: return 3
    if v < 107: return 2
    return 1

def score_us10y(v):
    if pd.isna(v): return None
    if v < 4.0: return 5
    if v < 4.3: return 4
    if v < 4.5: return 3
    if v < 4.8: return 2
    return 1

def score_india_vix(v):
    if pd.isna(v): return None
    if v < 13: return 5
    if v < 16: return 4
    if v < 20: return 3
    if v < 24: return 2
    return 1

def score_nifty(c):
    if pd.isna(c): return None
    if c >= 0.5: return 5
    if c >= -0.5: return 4
    if c >= -1.5: return 3
    if c >= -2.5: return 2
    return 1

def score_gold(c):
    if pd.isna(c): return None
    if c <= -1.0: return 5
    if c <= 0.0: return 4
    if c <= 1.0: return 3
    if c <= 2.0: return 2
    return 1

def score_crude(c):
    if pd.isna(c): return None
    if c <= -1.0: return 5
    if c <= 0.5: return 4
    if c <= 1.5: return 3
    if c <= 3.0: return 2
    return 1

def score_usdinr(v):
    if pd.isna(v): return None
    if v <= 83.0: return 5
    if v <= 83.5: return 4
    if v <= 84.0: return 3
    if v <= 84.5: return 2
    return 1

def avg_notnone(vals):
    clean = [v for v in vals if v is not None]
    return sum(clean) / len(clean) if clean else None

print("Downloading 2 years of historical data from Yahoo Finance...")

# Download Data
tickers = {
    "NIFTY": "^NSEI",
    "INDIA_VIX": "^INDIAVIX",
    "SP500": "^GSPC",
    "CBOE_VIX": "^VIX",
    "US10Y": "^TNX",
    "DXY": "DX-Y.NYB",
    "GOLD": "GC=F",
    "CRUDE": "CL=F",
    "USDINR": "INR=X"
}

df_list = []
for name, ticker in tickers.items():
    print(f"Fetching {name}...")
    t = yf.Ticker(ticker)
    hist = t.history(period="2y")
    if hist.empty:
        continue
    # We need Close price, and for some we need % change
    df_temp = hist[['Close']].copy()
    df_temp.columns = [f"{name}_Close"]
    if name in ["NIFTY", "SP500", "GOLD", "CRUDE"]:
        df_temp[f"{name}_PctChg"] = df_temp[f"{name}_Close"].pct_change() * 100
    df_list.append(df_temp)

# Merge all on Date index
print("Merging and aligning data...")
df = pd.concat(df_list, axis=1)

# Forward fill missing data (due to different market holidays)
df.ffill(inplace=True)
df.dropna(subset=['NIFTY_Close'], inplace=True) # Ensure Nifty exists

# Compute scores for each row
records = []
for date, row in df.iterrows():
    # Layer 1
    s1 = avg_notnone([
        score_vix(row.get("CBOE_VIX_Close")),
        score_sp500(row.get("SP500_PctChg")),
        score_dxy(row.get("DXY_Close")),
        score_us10y(row.get("US10Y_Close"))
    ])
    
    # Layer 2
    s2 = avg_notnone([
        score_india_vix(row.get("INDIA_VIX_Close")),
        score_nifty(row.get("NIFTY_PctChg"))
    ])
    
    # Layer 4
    s4 = avg_notnone([
        score_gold(row.get("GOLD_PctChg")),
        score_crude(row.get("CRUDE_PctChg")),
        score_usdinr(row.get("USDINR_Close"))
    ])
    
    # Composite Macro Score (equal weighting for simplicity in backtest)
    comp = avg_notnone([s1, s2, s4])
    
    records.append({
        "Date": date,
        "Nifty": row.get("NIFTY_Close"),
        "Layer1_Global": s1,
        "Layer2_India": s2,
        "Layer4_Commodities": s4,
        "Macro_Composite_Score": comp
    })

results = pd.DataFrame(records)
# Apply a slight smoothing (3-day moving average) to the score to reduce daily noise
results["Smoothed_Score"] = results["Macro_Composite_Score"].rolling(window=3).mean()

# Save to CSV
csv_path = "historical_macro_scores.csv"
results.to_csv(csv_path, index=False)
print(f"Saved historical scores to {csv_path}")

# Visualizing with Plotly
print("Generating interactive chart...")
fig = make_subplots(specs=[[{"secondary_y": True}]])

# Add Nifty 50 Line
fig.add_trace(
    go.Scatter(x=results["Date"], y=results["Nifty"], name="Nifty 50", line=dict(color="white", width=2)),
    secondary_y=False,
)

# Add Smoothed Macro Score Line
fig.add_trace(
    go.Scatter(x=results["Date"], y=results["Smoothed_Score"], name="Macro Risk Score (1-5)", line=dict(color="#00D4AA", width=2)),
    secondary_y=True,
)

# Add color zones for the Score (Background colors)
fig.add_hrect(y0=1, y1=2, line_width=0, fillcolor="red", opacity=0.1, secondary_y=True, annotation_text="Panic / Risk-Off")
fig.add_hrect(y0=2, y1=3.5, line_width=0, fillcolor="orange", opacity=0.1, secondary_y=True)
fig.add_hrect(y0=3.5, y1=5, line_width=0, fillcolor="green", opacity=0.1, secondary_y=True, annotation_text="Safe / Risk-On")


fig.update_layout(
    title_text="Nifty 50 vs. Dashboard Macro Risk Score (Past 2 Years)",
    template="plotly_dark",
    hovermode="x unified"
)
fig.update_yaxes(title_text="Nifty 50 Price", secondary_y=False)
fig.update_yaxes(title_text="Macro Score (1=Panic, 5=Safe)", secondary_y=True, range=[1, 5])

html_path = "macro_backtest_chart.html"
fig.write_html(html_path)
print(f"Chart successfully saved to {html_path}")
print("Done!")
