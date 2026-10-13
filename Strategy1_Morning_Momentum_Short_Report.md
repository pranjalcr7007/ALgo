# Strategy 1: Morning Momentum Short-Selling (Intraday) — Backtest Specification & Audit Report

## 1. Overview & Metadata

- **Strategy Name:** Strategy 1: Morning Momentum Short-Selling (Intraday)
- **Script Path:** `/Users/pranjal007/Documents/ChatGPT/ALgo/Strategy1_Morning_Momentum_Short.py`
- **Output Directory:** `/Users/pranjal007/Documents/ChatGPT/ALgo/Strategy1_Output`
- **Artifacts Generated:**
  - Excel Analysis: `/Users/pranjal007/Documents/ChatGPT/ALgo/Strategy1_Output/Strategy1_Morning_Momentum_Results.xlsx`
  - Interactive HTML Report: `/Users/pranjal007/Documents/ChatGPT/ALgo/Strategy1_Output/Strategy1_Morning_Momentum_Report.html`
- **Backtest Period:** `2023-05-02` to `2026-08-31` (~3.33 calendar years)
- **Timeframe:** 15-minute intraday bars (resampled from 1-minute canonical bars)
- **Asset Universe:** 500 NSE equities from local canonical dataset (`/Users/pranjal007/Documents/ChatGPT/ALgo/data/canonical/stocks/minute/<SYMBOL>/YYYY-MM.parquet`)
- **Execution Model:** Direct stock short-sale proxy for Put/Futures intraday momentum setup

---

## 2. Core Performance Summary

| Metric | Backtest Value | Notes |
| :--- | :--- | :--- |
| **Initial Capital** | ₹5,00,000.00 | Default portfolio starting equity |
| **Final Capital** | ₹8,67,612.81 | Ending equity after backtest period |
| **Total Net PnL** | ₹3,67,612.81 | Cumulative realized profit |
| **Absolute Return** | **+73.52%** | Total return on starting capital |
| **CAGR** | **18.00%** | Annualized compounded growth rate (3.33 yrs) |
| **Total Closed Trades** | 4,262 | Executed trades |
| **Win Rate** | **52.23%** | 2,226 winning trades out of 4,262 |
| **Average Trade PnL (INR)**| ₹86.25 | Per trade expectation |
| **Average Trade PnL (%)**  | +0.0869% | Average percentage return per trade |
| **Profit Factor** | **1.36** | Gross Profit / Gross Loss |
| **Sharpe Ratio** | **0.87** | Annualized (risk-free rate = 6.0% p.a.) |
| **Maximum Drawdown** | **-9.18%** | Peak-to-trough equity drawdown |
| **Average Holding Time** | ~20.89 minutes | Pure intraday capture |
| **Best Single Trade** | +7.60% | Maximum profitable move |
| **Worst Single Trade** | -7.08% | Maximum adverse move |
| **Kill Switch Days** | 784 days | Days where trading stopped early after 2 losses |

---

## 3. Strategy Rules & Exact Implementation Logic

### A. Technical Indicators
1. **Timeframe:** 15-minute bars resampled from canonical 1-minute data (`9:15` to `15:30` IST).
2. **Bollinger Bands:** 20-period Simple Moving Average (SMA), 2 Standard Deviations calculated on 15-min close.
3. **Daily VWAP:** Standard Volume-Weighted Average Price, strictly reset at the start of each trading session (`09:15` IST):
   $$\text{VWAP} = \frac{\sum (\text{Typical Price} \times \text{Volume})}{\sum \text{Volume}}, \quad \text{where } \text{Typical Price} = \frac{\text{High} + \text{Low} + \text{Close}}{3}$$

### B. Signal Filtering (First Candle `09:15 - 09:30 IST`)
To qualify for a short setup on any given day, the stock's first 15-minute candle must satisfy all three conditions:
1. **Open Condition:** `Open > Bollinger Middle Band (20 SMA)`
2. **High Condition:** `High > Upper Bollinger Band` (Upper wick pierces outside the upper band)
3. **Close Condition:** `Close < VWAP` (Bearish rejection showing selling pressure below intraday average)

### C. Entry Trigger
- **Observation Window:** Post-`09:30` IST.
- **Trigger:** If any subsequent 15-minute bar breaks below the **Low** of the first 15-minute candle (`09:15 - 09:30`), trigger a **SHORT entry** at that bar's closing price.

### D. Position Sizing & Allocation Limits
- **Max Allocation per Trade:** ₹1,00,000 per stock (`100,000 / entry_price` rounded down to integer quantity).
- **Portfolio Capital:** ₹5,00,000 base capital.
- **Maximum Daily Loss Limit (Kill Switch):** If 2 losing trades are recorded across the portfolio in a single day, the kill switch engages and halts all further new entries for the rest of that session.

### E. Risk Management & Exits
1. **Closing-Basis Stop Loss (Primary SL):** If any 15-minute candle closes above the **High** of the first candle (`09:15 - 09:30`), close the position immediately.
2. **Trailing Stop Loss:**
   - Once unrealized gain reaches $\ge +1.0\%$, move SL to breakeven (`entry_price`).
   - Trail stop loss at `0.5%` above each subsequent new low formed during the trade.
3. **Time-Based Exit:** Mandatory square-off at `10:15` IST (close of the `10:00 - 10:15` bar). No positions are held past `10:17` IST to avoid intraday theta decay/sideways chop.

---

## 4. Key Strengths & Strategy Characteristics

1. **Tight Drawdown Profile (-9.18%):**
   The rapid time-exit (`10:15` IST) and tight stop loss above the morning high contain tail risk effectively.
2. **Short Holding Period (~21 mins):**
   Exposure to market noise and broader intraday index swings is minimized by capturing only the opening reversal momentum.
3. **High Capital Velocity:**
   Capital is liberated by `10:15` AM, allowing capital to be utilized for other non-correlated intraday setups.
4. **Kill Switch Impact:**
   784 sessions triggered the 2-loss stop, preventing severe compound drawdowns during strong trending gap-up days.

---

## 5. File & Schema Reference for Automated Parsing

### A. Results Excel (`Strategy1_Morning_Momentum_Results.xlsx`)
- **Sheet `Summary`:**
  - `Metric`: [Total PnL, Total Trades, Win Rate %, Avg PnL (INR), Avg PnL %, Best Trade %, Worst Trade %, Max Drawdown %, Sharpe Ratio, Profit Factor, Avg Hold Time (min), Kill Switch Days]
  - `Value`: Corresponding floating-point and integer metrics.
- **Sheet `All_Trades`:**
  - Columns: `trade_id`, `date`, `symbol`, `entry_time`, `exit_time`, `entry_price`, `exit_price`, `qty`, `pnl_inr`, `pnl_pct`, `exit_reason`, `hold_minutes`
  - Datetime columns have been normalized to timezone-unaware strings/timestamps.
- **Sheet `Daily_PnL`:**
  - Columns: `date`, `n_trades`, `total_pnl`, `cumulative_pnl`, `drawdown_pct`, `kill_switch_triggered`
- **Sheet `Monthly_Summary`:**
  - Columns: `year_month`, `n_trades`, `total_pnl`, `win_rate`, `avg_pnl_pct`

### B. Interactive HTML Report (`Strategy1_Morning_Momentum_Report.html`)
- Standalone file containing embedded Plotly visual components:
  1. KPI Metric Summary Cards
  2. Daily Cumulative Equity & Drawdown Curves
  3. Monthly Realized PnL Heatmap
  4. Trade PnL Distribution & Holding Duration Histograms
  5. Exit Reason Breakdown Chart
  6. Filterable/Sortable Trades Table
