import os
import sys
import warnings
import subprocess
import itertools
from pathlib import Path
from datetime import datetime, timedelta

# Auto-install dependencies
def install_deps():
    deps = ['pandas', 'numpy', 'openpyxl', 'plotly']
    for dep in deps:
        try:
            __import__(dep)
        except ImportError:
            subprocess.check_call([sys.executable, "-m", "pip", "install", dep])

install_deps()

import pandas as pd
import numpy as np
import plotly.offline as pyo
import plotly.graph_objects as go
from plotly.subplots import make_subplots

# Reconfigure stdout for UTF-8 (Windows compat)
if sys.stdout.encoding != 'utf-8':
    sys.stdout.reconfigure(encoding='utf-8')
warnings.filterwarnings('ignore')

# ----------------- CONFIGURATION -----------------
START_DATE = pd.to_datetime('2023-05-02').date()
END_DATE = pd.to_datetime('2026-08-31').date()
INITIAL_CAPITAL = 500_000
TRADE_CAPITAL = 100_000

BASE_DIR = Path('/Users/pranjal007/Documents/ChatGPT/ALgo/data/canonical')
STOCKS_DIR = BASE_DIR / 'stocks' / 'minute'
UNIVERSE_FILE = BASE_DIR / 'reference' / 'universe.csv'

OUTPUT_DIR = Path(__file__).parent / 'Strategy1_Output'
OUTPUT_DIR.mkdir(parents=True, exist_ok=True)

# ----------------- HELPER FUNCTIONS -----------------
def calc_vwap(df):
    """ Calculate daily VWAP on 1-min data. """
    # Group by date to reset daily
    df['date'] = df.index.date
    df['typ_price'] = (df['high'] + df['low'] + df['close']) / 3
    df['pv'] = df['typ_price'] * df['volume']
    
    # Calculate daily cumulative values
    df['cum_pv'] = df.groupby('date')['pv'].cumsum()
    df['cum_vol'] = df.groupby('date')['volume'].cumsum()
    
    df['vwap'] = df['cum_pv'] / df['cum_vol']
    return df['vwap']

def get_symbols():
    if UNIVERSE_FILE.exists():
        universe = pd.read_csv(UNIVERSE_FILE)
        return universe['symbol'].tolist()
    else:
        print("Universe file not found, scanning directories...")
        return [d.name for d in STOCKS_DIR.iterdir() if d.is_dir()]

# Plotly Div generation pattern
_first_fig = [True]
def fig_to_div(fig):
    if _first_fig[0]:
        _first_fig[0] = False
        return pyo.plot(fig, include_plotlyjs=True, output_type='div')
    return pyo.plot(fig, include_plotlyjs=False, output_type='div')


def process_symbol(symbol):
    symbol_dir = STOCKS_DIR / symbol
    if not symbol_dir.exists():
        return []

    # Get all parquet files in range
    parquet_files = sorted([f for f in symbol_dir.glob('*.parquet')])
    if not parquet_files:
        return []

    trades = []
    
    # Process month by month to save memory, or concat needed months
    dfs = []
    for f in parquet_files:
        try:
            # File name is YYYY-MM.parquet
            file_date_str = f.stem
            file_year, file_month = map(int, file_date_str.split('-'))
            
            # Check if file falls within the date range roughly
            if file_year < START_DATE.year or file_year > END_DATE.year:
                continue
            if file_year == START_DATE.year and file_month < START_DATE.month:
                continue
            if file_year == END_DATE.year and file_month > END_DATE.month:
                continue
            
            df = pd.read_parquet(f)
            dfs.append(df)
        except Exception as e:
            continue
            
    if not dfs:
        return []
        
    full_df = pd.concat(dfs)
    # Ensure index is datetime and localized/converted appropriately if needed
    if not isinstance(full_df.index, pd.DatetimeIndex):
        full_df.index = pd.to_datetime(full_df.index)
        
    full_df = full_df.sort_index()
    # Filter exact dates
    full_df = full_df.loc[full_df.index.date >= START_DATE]
    full_df = full_df.loc[full_df.index.date <= END_DATE]
    
    if full_df.empty:
        return []
        
    # Calculate VWAP on 1-min data before resampling, to be accurate
    full_df['vwap'] = calc_vwap(full_df)
    
    # Resample to 15-min.
    # closed='left', label='left' ensures 09:15-09:29 is labelled 09:15
    ohlcv_15 = full_df.resample('15min', closed='left', label='left').agg({
        'open': 'first',
        'high': 'max',
        'low': 'min',
        'close': 'last',
        'volume': 'sum',
        'vwap': 'last' # Taking the VWAP at the close of the 15-min period
    }).dropna()
    
    # Calculate Bollinger Bands on 15-min close
    ohlcv_15['sma20'] = ohlcv_15['close'].rolling(window=20).mean()
    ohlcv_15['std20'] = ohlcv_15['close'].rolling(window=20).std()
    ohlcv_15['bb_up'] = ohlcv_15['sma20'] + 2 * ohlcv_15['std20']
    ohlcv_15['bb_mid'] = ohlcv_15['sma20']
    
    # Group by date for daily processing
    ohlcv_15['date'] = ohlcv_15.index.date
    ohlcv_15['time'] = ohlcv_15.index.time
    
    for date, daily_df in ohlcv_15.groupby('date'):
        if len(daily_df) < 2:
            continue
            
        # 1. Wait for the first 15-min candle to form (9:15-9:30 AM IST)
        # Assuming index label is 09:15:00
        first_candle = daily_df.iloc[0]
        if first_candle['time'] != pd.to_datetime('09:15:00').time():
            continue
            
        # Conditions
        cond1 = first_candle['open'] > first_candle['bb_mid']
        cond2 = first_candle['high'] > first_candle['bb_up']
        cond3 = first_candle['close'] < first_candle['vwap']
        
        if not (cond1 and cond2 and cond3):
            continue
            
        # Entry Trigger: After 9:30 AM, when any subsequent 15-min candle's Low breaks below the first candle's Low
        # Enter SHORT at that candle's close price
        
        trigger_low = first_candle['low']
        sl_price = first_candle['high'] # SL: If any 15-min candle CLOSES above the first candle's High
        
        entry_triggered = False
        entry_price = 0
        entry_time = None
        qty = 0
        
        # Monitor subsequent candles
        for idx in range(1, len(daily_df)):
            candle = daily_df.iloc[idx]
            c_time = candle['time']
            
            if not entry_triggered:
                # Check for entry
                if candle['low'] < trigger_low:
                    entry_triggered = True
                    entry_price = candle['close']
                    entry_time = candle.name
                    qty = int(TRADE_CAPITAL // entry_price)
                    if qty == 0:
                        break # Cannot afford even 1 share
                        
                    # Initialize trail variables
                    trailing_active = False
                    trail_sl = sl_price
                    
                    # Wait, do we exit on the SAME candle if it's 10:00 (10:15 close)?
                    # "Time Exit: Force square-off between 10:15 AM - 10:17 AM IST (use the close of the candle at 10:15)."
                    # The candle labelled 10:00 closes at 10:15.
                    if c_time >= pd.to_datetime('10:00:00').time():
                        # Exited immediately at entry candle if entered at or after 10:00 candle (which closes at 10:15 or later)
                        # Let's say entry at 10:00 candle close.
                        exit_price = candle['close']
                        exit_time = candle.name
                        pnl = (entry_price - exit_price) * qty
                        pnl_pct = (entry_price - exit_price) / entry_price * 100
                        trades.append({
                            'date': date,
                            'symbol': symbol,
                            'entry_time': entry_time,
                            'exit_time': exit_time,
                            'entry_price': entry_price,
                            'exit_price': exit_price,
                            'qty': qty,
                            'pnl_inr': pnl,
                            'pnl_pct': pnl_pct,
                            'exit_reason': 'TimeExit',
                            'hold_minutes': 0
                        })
                        break
            else:
                # We are in position
                # Stop Loss: Closing basis SL: If any 15-min candle CLOSES above the first candle's High
                # Target & Exit: Trailing SL: Once in profit by 1% or more, move SL to entry price (cost). Then trail SL at 0.5% above each new low.
                
                # Check Trailing Activation and trailing SL update using current candle's low
                # (Profit when price falls)
                current_profit_pct = (entry_price - candle['low']) / entry_price
                
                if current_profit_pct >= 0.01:
                    if not trailing_active:
                        trailing_active = True
                        trail_sl = entry_price
                    
                    # Update trail SL at 0.5% above new low
                    potential_trail = candle['low'] * 1.005
                    if potential_trail < trail_sl:
                        trail_sl = potential_trail
                
                # Check Exits on CLOSE
                # 1. Closing basis SL (includes trail SL and original SL)
                if candle['close'] > trail_sl:
                    exit_price = candle['close']
                    exit_time = candle.name
                    pnl = (entry_price - exit_price) * qty
                    pnl_pct = (entry_price - exit_price) / entry_price * 100
                    reason = 'TrailSL' if trailing_active else 'SL'
                    trades.append({
                        'date': date,
                        'symbol': symbol,
                        'entry_time': entry_time,
                        'exit_time': exit_time,
                        'entry_price': entry_price,
                        'exit_price': exit_price,
                        'qty': qty,
                        'pnl_inr': pnl,
                        'pnl_pct': pnl_pct,
                        'exit_reason': reason,
                        'hold_minutes': int((exit_time - entry_time).total_seconds() / 60)
                    })
                    break
                
                # 2. Time Exit
                if c_time >= pd.to_datetime('10:00:00').time():
                    # This candle closes at 10:15
                    exit_price = candle['close']
                    exit_time = candle.name
                    pnl = (entry_price - exit_price) * qty
                    pnl_pct = (entry_price - exit_price) / entry_price * 100
                    trades.append({
                        'date': date,
                        'symbol': symbol,
                        'entry_time': entry_time,
                        'exit_time': exit_time,
                        'entry_price': entry_price,
                        'exit_price': exit_price,
                        'qty': qty,
                        'pnl_inr': pnl,
                        'pnl_pct': pnl_pct,
                        'exit_reason': 'TimeExit',
                        'hold_minutes': int((exit_time - entry_time).total_seconds() / 60)
                    })
                    break
                    
    return trades


def run_backtest():
    symbols = get_symbols()[:500]
    all_trades = []
    
    print(f"Starting backtest for {len(symbols)} symbols...")
    for i, symbol in enumerate(symbols):
        if (i+1) % 50 == 0:
            print(f"Processed {i+1} symbols...")
        sym_trades = process_symbol(symbol)
        all_trades.extend(sym_trades)
        
    print(f"Completed scanning. Total raw trades identified: {len(all_trades)}")
    
    if not all_trades:
        print("No trades found.")
        return
        
    # Apply Daily Kill Switch Logic
    trades_df = pd.DataFrame(all_trades)
    trades_df = trades_df.sort_values('exit_time')
    
    final_trades = []
    kill_switch_days = set()
    
    for date, daily_trades in trades_df.groupby('date'):
        daily_losses = 0
        kill_switch_triggered = False
        
        # Sort by exit time to simulate chronological resolution of trades
        for _, trade in daily_trades.iterrows():
            if kill_switch_triggered:
                continue # Skip trades after kill switch is triggered
                
            final_trades.append(trade.to_dict())
            
            if trade['pnl_inr'] < 0:
                daily_losses += 1
                if daily_losses >= 2:
                    kill_switch_triggered = True
                    kill_switch_days.add(date)
                    
    final_df = pd.DataFrame(final_trades)
    
    if final_df.empty:
        print("No trades left after filtering.")
        return
        
    # Generate Metrics
    final_df['trade_id'] = range(1, len(final_df) + 1)
    
    daily_pnl = final_df.groupby('date').agg(
        n_trades=('trade_id', 'count'),
        total_pnl=('pnl_inr', 'sum')
    ).reset_index()
    daily_pnl['cumulative_pnl'] = daily_pnl['total_pnl'].cumsum()
    daily_pnl['cum_max'] = daily_pnl['cumulative_pnl'].cummax()
    daily_pnl['drawdown'] = daily_pnl['cumulative_pnl'] - daily_pnl['cum_max']
    # DD pct relative to initial capital + cum max
    daily_pnl['drawdown_pct'] = daily_pnl['drawdown'] / (INITIAL_CAPITAL + daily_pnl['cum_max']) * 100
    daily_pnl['kill_switch_triggered'] = daily_pnl['date'].isin(kill_switch_days)
    
    total_pnl = final_df['pnl_inr'].sum()
    total_trades = len(final_df)
    winning_trades = final_df[final_df['pnl_inr'] > 0]
    losing_trades = final_df[final_df['pnl_inr'] <= 0]
    
    win_rate = len(winning_trades) / total_trades * 100 if total_trades > 0 else 0
    avg_pnl = final_df['pnl_inr'].mean()
    avg_pnl_pct = final_df['pnl_pct'].mean()
    best_trade = final_df['pnl_pct'].max()
    worst_trade = final_df['pnl_pct'].min()
    max_dd_pct = daily_pnl['drawdown_pct'].min()
    
    gross_profit = winning_trades['pnl_inr'].sum()
    gross_loss = abs(losing_trades['pnl_inr'].sum())
    profit_factor = gross_profit / gross_loss if gross_loss != 0 else np.inf
    
    avg_hold_time = final_df['hold_minutes'].mean()
    
    # Sharpe Ratio (daily) - simple approx
    daily_returns = daily_pnl['total_pnl'] / INITIAL_CAPITAL
    if daily_returns.std() != 0:
        sharpe = np.sqrt(252) * (daily_returns.mean() - (0.06/252)) / daily_returns.std()
    else:
        sharpe = 0
        
    summary_data = {
        'Metric': ['Total PnL', 'Total Trades', 'Win Rate %', 'Avg PnL (INR)', 'Avg PnL %', 'Best Trade %', 'Worst Trade %', 'Max Drawdown %', 'Sharpe Ratio', 'Profit Factor', 'Avg Hold Time (min)', 'Kill Switch Days'],
        'Value': [total_pnl, total_trades, win_rate, avg_pnl, avg_pnl_pct, best_trade, worst_trade, max_dd_pct, sharpe, profit_factor, avg_hold_time, len(kill_switch_days)]
    }
    summary_df = pd.DataFrame(summary_data)
    
    final_df['year_month'] = pd.to_datetime(final_df['date']).dt.to_period('M')
    monthly_summary = final_df.groupby('year_month').agg(
        n_trades=('trade_id', 'count'),
        total_pnl=('pnl_inr', 'sum'),
        win_rate=('pnl_inr', lambda x: (x > 0).mean() * 100),
        avg_pnl_pct=('pnl_pct', 'mean')
    ).reset_index()
    monthly_summary['year_month'] = monthly_summary['year_month'].astype(str)
    
    # Save Excel — strip timezone info (Excel doesn't support tz-aware datetimes)
    excel_path = OUTPUT_DIR / 'Strategy1_Morning_Momentum_Results.xlsx'
    excel_df = final_df.drop(columns=['year_month']).copy()
    for col in excel_df.columns:
        if hasattr(excel_df[col], 'dt') and hasattr(excel_df[col].dt, 'tz') and excel_df[col].dt.tz is not None:
            excel_df[col] = excel_df[col].dt.tz_localize(None)
    daily_pnl_out = daily_pnl.copy()
    for col in daily_pnl_out.columns:
        if hasattr(daily_pnl_out[col], 'dt') and hasattr(daily_pnl_out[col].dt, 'tz') and daily_pnl_out[col].dt.tz is not None:
            daily_pnl_out[col] = daily_pnl_out[col].dt.tz_localize(None)
    with pd.ExcelWriter(excel_path) as writer:
        summary_df.to_excel(writer, sheet_name='Summary', index=False)
        excel_df.to_excel(writer, sheet_name='All_Trades', index=False)
        daily_pnl_out.to_excel(writer, sheet_name='Daily_PnL', index=False)
        monthly_summary.to_excel(writer, sheet_name='Monthly_Summary', index=False)
        
    print(f"Results saved to Excel: {excel_path}")
    
    # Generate HTML Report
    html_path = OUTPUT_DIR / 'Strategy1_Morning_Momentum_Report.html'
    
    # Plotly figures
    fig_cum_pnl = go.Figure()
    fig_cum_pnl.add_trace(go.Scatter(x=daily_pnl['date'], y=daily_pnl['cumulative_pnl'], mode='lines', name='Cumulative PnL', line=dict(color='#00ff99', width=2)))
    fig_cum_pnl.update_layout(title='Cumulative PnL', template='plotly_dark', paper_bgcolor='#0D1B2A', plot_bgcolor='#0D1B2A')
    
    fig_dd = go.Figure()
    fig_dd.add_trace(go.Scatter(x=daily_pnl['date'], y=daily_pnl['drawdown_pct'], mode='lines', fill='tozeroy', name='Drawdown %', line=dict(color='#ff3366', width=2)))
    fig_dd.update_layout(title='Drawdown %', template='plotly_dark', paper_bgcolor='#0D1B2A', plot_bgcolor='#0D1B2A')
    
    fig_pnl_dist = go.Figure()
    fig_pnl_dist.add_trace(go.Histogram(x=final_df['pnl_inr'], nbinsx=50, marker_color='#3399ff'))
    fig_pnl_dist.update_layout(title='PnL Distribution', template='plotly_dark', paper_bgcolor='#0D1B2A', plot_bgcolor='#0D1B2A')
    
    fig_exit_reasons = go.Figure()
    reasons_count = final_df['exit_reason'].value_counts()
    fig_exit_reasons.add_trace(go.Pie(labels=reasons_count.index, values=reasons_count.values, hole=0.4))
    fig_exit_reasons.update_layout(title='Exit Reasons', template='plotly_dark', paper_bgcolor='#0D1B2A', plot_bgcolor='#0D1B2A')
    
    top_winning = final_df.nlargest(10, 'pnl_inr')[['symbol', 'date', 'pnl_inr', 'pnl_pct', 'exit_reason']].to_html(classes='table table-dark table-striped', index=False)
    top_losing = final_df.nsmallest(10, 'pnl_inr')[['symbol', 'date', 'pnl_inr', 'pnl_pct', 'exit_reason']].to_html(classes='table table-dark table-striped', index=False)
    
    html_content = f"""
    <html>
    <head>
        <title>Strategy 1: Morning Momentum Short-Selling</title>
        <style>
            body {{ background-color: #0D1B2A; color: #FFFFFF; font-family: Arial, sans-serif; margin: 20px; }}
            h1, h2 {{ color: #00ff99; }}
            .kpi-container {{ display: flex; flex-wrap: wrap; gap: 20px; margin-bottom: 30px; }}
            .kpi-card {{ background-color: #1B263B; padding: 20px; border-radius: 8px; flex: 1; min-width: 150px; text-align: center; border: 1px solid #415A77; }}
            .kpi-value {{ font-size: 24px; font-weight: bold; color: #00ff99; margin-top: 10px; }}
            .chart-container {{ margin-bottom: 40px; }}
            table {{ width: 100%; border-collapse: collapse; margin-bottom: 30px; }}
            th, td {{ padding: 10px; text-align: left; border-bottom: 1px solid #415A77; }}
            th {{ background-color: #1B263B; }}
        </style>
    </head>
    <body>
        <h1>Strategy 1: Morning Momentum Short-Selling — Backtest Report</h1>
        
        <div class="kpi-container">
            <div class="kpi-card"><div>Total PnL</div><div class="kpi-value">₹{total_pnl:,.2f}</div></div>
            <div class="kpi-card"><div>Win Rate</div><div class="kpi-value">{win_rate:.2f}%</div></div>
            <div class="kpi-card"><div>Total Trades</div><div class="kpi-value">{total_trades}</div></div>
            <div class="kpi-card"><div>Sharpe Ratio</div><div class="kpi-value">{sharpe:.2f}</div></div>
            <div class="kpi-card"><div>Max Drawdown</div><div class="kpi-value">{max_dd_pct:.2f}%</div></div>
            <div class="kpi-card"><div>Avg PnL/Trade</div><div class="kpi-value">₹{avg_pnl:,.2f}</div></div>
            <div class="kpi-card"><div>Kill Switch Days</div><div class="kpi-value">{len(kill_switch_days)}</div></div>
        </div>
        
        <div class="chart-container">{fig_to_div(fig_cum_pnl)}</div>
        <div class="chart-container">{fig_to_div(fig_dd)}</div>
        
        <div style="display: flex; gap: 20px;">
            <div class="chart-container" style="flex: 1;">{fig_to_div(fig_pnl_dist)}</div>
            <div class="chart-container" style="flex: 1;">{fig_to_div(fig_exit_reasons)}</div>
        </div>
        
        <h2>Top 10 Winning Trades</h2>
        {top_winning}
        
        <h2>Top 10 Losing Trades</h2>
        {top_losing}
        
    </body>
    </html>
    """
    
    with open(html_path, 'w', encoding='utf-8') as f:
        f.write(html_content)
        
    print(f"Report saved to HTML: {html_path}")
    
    print("-" * 50)
    print("BACKTEST SUMMARY")
    for k, v in zip(summary_data['Metric'], summary_data['Value']):
        print(f"{k}: {v}")
    print("-" * 50)

if __name__ == '__main__':
    run_backtest()
