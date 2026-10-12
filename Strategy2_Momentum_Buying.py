import os
import sys
import warnings
import math
from pathlib import Path
from datetime import datetime, timedelta
import pandas as pd
import numpy as np

# Auto-install dependencies if missing
try:
    import openpyxl
    import plotly
except ImportError:
    os.system(f"{sys.executable} -m pip install pandas numpy openpyxl plotly")
    import openpyxl
    import plotly

import plotly.graph_objects as go
import plotly.offline as pyo
from plotly.subplots import make_subplots

warnings.filterwarnings('ignore')
if sys.stdout.encoding != 'utf-8':
    sys.stdout.reconfigure(encoding='utf-8')

INITIAL_CAPITAL = 500000.0
START_DATE = pd.to_datetime('2023-05-02').tz_localize('Asia/Kolkata')
END_DATE = pd.to_datetime('2026-08-31').tz_localize('Asia/Kolkata')

BASE_DIR = Path('/Users/pranjal007/Documents/ChatGPT/ALgo')
DATA_DIR = BASE_DIR / 'data' / 'canonical'
MINUTE_DATA_DIR = DATA_DIR / 'stocks' / 'minute'
UNIVERSE_PATH = DATA_DIR / 'reference' / 'universe.csv'
BENCHMARK_PATH = DATA_DIR / 'indices' / 'daily' / 'nse' / 'NIFTY50.csv'
OUTPUT_DIR = BASE_DIR / 'Strategy2_Output'

OUTPUT_DIR.mkdir(parents=True, exist_ok=True)

def compute_rsi(series, period=14):
    delta = series.diff()
    gain = delta.where(delta > 0, 0.0)
    loss = (-delta).where(delta < 0, 0.0)
    avg_gain = gain.rolling(window=period, min_periods=period).mean()
    avg_loss = loss.rolling(window=period, min_periods=period).mean()
    rs = avg_gain / avg_loss
    return 100 - (100 / (1 + rs))

def compute_bb(series, period=20, std_dev=2):
    sma = series.rolling(window=period).mean()
    std = series.rolling(window=period).std()
    upper = sma + std_dev * std
    lower = sma - std_dev * std
    return sma, upper, lower

def load_universe():
    if not UNIVERSE_PATH.exists():
        print(f"Universe file not found at {UNIVERSE_PATH}")
        return []
    df = pd.read_csv(UNIVERSE_PATH)
    return df['symbol'].unique().tolist()

def load_benchmark():
    if not BENCHMARK_PATH.exists():
        print(f"Benchmark file not found at {BENCHMARK_PATH}")
        return None
    df = pd.read_csv(BENCHMARK_PATH)
    df['date'] = pd.to_datetime(df['date']).dt.tz_localize('Asia/Kolkata')
    df = df[(df['date'] >= START_DATE) & (df['date'] <= END_DATE)]
    df = df.set_index('date').sort_index()
    return df

def build_daily_data(symbols):
    daily_data = {}
    print("Building daily data from 1-min parquet files...")
    
    # Generate list of year-month strings for the period (include some padding for rolling features)
    start_padding = START_DATE - pd.Timedelta(days=200) # For monthly SMA 20
    date_range = pd.date_range(start=start_padding.tz_localize(None), end=END_DATE.tz_localize(None), freq='MS')
    ym_list = [d.strftime('%Y-%m') for d in date_range]
    if END_DATE.strftime('%Y-%m') not in ym_list:
        ym_list.append(END_DATE.strftime('%Y-%m'))
        
    for i, symbol in enumerate(symbols):
        symbol_dir = MINUTE_DATA_DIR / symbol
        if not symbol_dir.exists():
            continue
            
        dfs = []
        for ym in ym_list:
            pq_path = symbol_dir / f"{ym}.parquet"
            if pq_path.exists():
                try:
                    df = pd.read_parquet(pq_path)
                    dfs.append(df)
                except Exception as e:
                    pass
        
        if not dfs:
            continue
            
        df = pd.concat(dfs)
        if df.empty:
            continue
            
        df = df[~df.index.duplicated(keep='first')]
        df = df.sort_index()
        
        # Resample to daily
        daily = df.resample('D').agg({
            'open': 'first',
            'high': 'max',
            'low': 'min',
            'close': 'last',
            'volume': 'sum'
        }).dropna()
        
        if not daily.empty:
            daily_data[symbol] = daily
            
        if (i + 1) % 50 == 0:
            print(f"Processed {i + 1} symbols...")
            
    print(f"Built daily data for {len(daily_data)} symbols.")
    return daily_data

def prepare_multi_tf_data(daily_data):
    print("Preparing Weekly and Monthly data and calculating indicators...")
    monthly_data = {}
    weekly_data = {}
    
    for symbol, df in daily_data.items():
        # Weekly
        weekly = df.resample('W-FRI', label='right', closed='right').agg({
            'open': 'first', 'high': 'max', 'low': 'min', 'close': 'last', 'volume': 'sum'
        }).dropna()
        
        sma_w, upper_w, lower_w = compute_bb(weekly['close'])
        rsi_w = compute_rsi(weekly['close'])
        
        weekly['bb_upper'] = upper_w
        weekly['rsi'] = rsi_w
        weekly_data[symbol] = weekly
        
        # Monthly
        monthly = df.resample('M').agg({
            'open': 'first', 'high': 'max', 'low': 'min', 'close': 'last', 'volume': 'sum'
        }).dropna()
        
        sma_m, upper_m, lower_m = compute_bb(monthly['close'])
        rsi_m = compute_rsi(monthly['close'])
        
        monthly['bb_upper'] = upper_m
        monthly['rsi'] = rsi_m
        monthly_data[symbol] = monthly
        
    return weekly_data, monthly_data

_first_fig = [True]
def fig_to_div(fig):
    if _first_fig[0]:
        _first_fig[0] = False
        return pyo.plot(fig, include_plotlyjs=True, output_type='div')
    return pyo.plot(fig, include_plotlyjs=False, output_type='div')

def run_backtest():
    symbols = load_universe()
    if not symbols:
        print("No symbols found. Cannot run backtest.")
        return
        
    daily_data = build_daily_data(symbols)
    weekly_data, monthly_data = prepare_multi_tf_data(daily_data)
    
    # Create master list of trading days
    all_dates = pd.DatetimeIndex([])
    for df in daily_data.values():
        all_dates = all_dates.union(df.index)
    all_dates = all_dates[(all_dates >= START_DATE) & (all_dates <= END_DATE)].sort_values()
    
    print(f"Total trading days to process: {len(all_dates)}")
    
    active_basket = None
    basket_id_counter = 1
    
    baskets_history = []
    trades_history = []
    daily_portfolio = []
    scanner_log = []
    
    current_cash = INITIAL_CAPITAL
    
    # Active basket state
    # { 'basket_id': int, 'deployed_capital': float, 'entry_date': date, 'stocks': { symbol: { 'qty': int, 'entry_price': float, 'peak_price': float, 'entry_date': date } } }
    
    for i, current_date in enumerate(all_dates):
        # Update daily metrics if we have a basket
        portfolio_val = current_cash
        unrealised_pnl = 0
        n_held = 0
        
        if active_basket is not None:
            basket_pnl = 0
            stocks_to_exit = []
            
            # Check individual trailing stops and calculate current value
            for sym, pos in list(active_basket['stocks'].items()):
                n_held += 1
                df_sym = daily_data.get(sym)
                if df_sym is None or current_date not in df_sym.index:
                    # Stale price, use last known (approximate with peak price or entry)
                    sym_val = pos['qty'] * pos['peak_price']
                    portfolio_val += sym_val
                    basket_pnl += sym_val - (pos['qty'] * pos['entry_price'])
                    continue
                
                curr_close = df_sym.loc[current_date, 'close']
                curr_high = df_sym.loc[current_date, 'high']
                
                pos['peak_price'] = max(pos['peak_price'], curr_high)
                sym_val = pos['qty'] * curr_close
                portfolio_val += sym_val
                
                trade_pnl = sym_val - (pos['qty'] * pos['entry_price'])
                basket_pnl += trade_pnl
                
                # Check individual SL: 3% from peak
                if curr_close <= pos['peak_price'] * 0.97:
                    stocks_to_exit.append((sym, curr_close, 'Trailing SL'))
            
            unrealised_pnl = basket_pnl
            
            # Check combined basket exits
            basket_pnl_pct = basket_pnl / active_basket['deployed_capital']
            
            days_held = len([d for d in all_dates if active_basket['entry_date'] <= d <= current_date])
            
            basket_exit_reason = None
            if basket_pnl_pct <= -0.015:
                basket_exit_reason = 'Basket SL (-1.5%)'
            elif basket_pnl_pct >= 0.03:
                basket_exit_reason = 'Basket Target (+3.0%)'
            elif days_held >= 10:
                basket_exit_reason = 'Time Exit (10 days)'
            
            if basket_exit_reason:
                # Exit all
                for sym, pos in list(active_basket['stocks'].items()):
                    curr_close = daily_data[sym].loc[current_date, 'close'] if current_date in daily_data[sym].index else pos['peak_price']
                    exit_val = pos['qty'] * curr_close
                    current_cash += exit_val
                    
                    trades_history.append({
                        'basket_id': active_basket['basket_id'],
                        'trade_id': f"B{active_basket['basket_id']}_{sym}",
                        'symbol': sym,
                        'entry_date': pos['entry_date'],
                        'exit_date': current_date,
                        'entry_price': pos['entry_price'],
                        'exit_price': curr_close,
                        'qty': pos['qty'],
                        'cost': pos['qty'] * pos['entry_price'],
                        'proceeds': exit_val,
                        'pnl_inr': exit_val - (pos['qty'] * pos['entry_price']),
                        'pnl_pct': (curr_close / pos['entry_price']) - 1,
                        'hold_days': days_held,
                        'exit_reason': basket_exit_reason
                    })
                
                baskets_history.append({
                    'basket_id': active_basket['basket_id'],
                    'entry_date': active_basket['entry_date'],
                    'exit_date': current_date,
                    'n_stocks': active_basket['n_initial_stocks'],
                    'deployed_capital': active_basket['deployed_capital'],
                    'final_value': active_basket['deployed_capital'] + basket_pnl,
                    'basket_pnl_inr': basket_pnl,
                    'basket_pnl_pct': basket_pnl_pct,
                    'exit_reason': basket_exit_reason
                })
                print(f"[{current_date.date()}] Exited Basket {active_basket['basket_id']} | Reason: {basket_exit_reason} | PnL: {basket_pnl_pct:.2%}")
                active_basket = None
                
            else:
                # Process individual exits if basket is not exited
                for sym, exit_price, reason in stocks_to_exit:
                    pos = active_basket['stocks'].pop(sym)
                    exit_val = pos['qty'] * exit_price
                    current_cash += exit_val
                    
                    trades_history.append({
                        'basket_id': active_basket['basket_id'],
                        'trade_id': f"B{active_basket['basket_id']}_{sym}",
                        'symbol': sym,
                        'entry_date': pos['entry_date'],
                        'exit_date': current_date,
                        'entry_price': pos['entry_price'],
                        'exit_price': exit_price,
                        'qty': pos['qty'],
                        'cost': pos['qty'] * pos['entry_price'],
                        'proceeds': exit_val,
                        'pnl_inr': exit_val - (pos['qty'] * pos['entry_price']),
                        'pnl_pct': (exit_price / pos['entry_price']) - 1,
                        'hold_days': days_held,
                        'exit_reason': reason
                    })
                
                if len(active_basket['stocks']) == 0:
                    # All stocks exited individually
                    baskets_history.append({
                        'basket_id': active_basket['basket_id'],
                        'entry_date': active_basket['entry_date'],
                        'exit_date': current_date,
                        'n_stocks': active_basket['n_initial_stocks'],
                        'deployed_capital': active_basket['deployed_capital'],
                        'final_value': active_basket['deployed_capital'] + basket_pnl, # approximate
                        'basket_pnl_inr': basket_pnl, # approximate
                        'basket_pnl_pct': basket_pnl_pct,
                        'exit_reason': 'All individual SL'
                    })
                    print(f"[{current_date.date()}] Exited Basket {active_basket['basket_id']} | Reason: All individual SL")
                    active_basket = None
        
        # Scanner & Entry Logic (if no active basket)
        qualifying_symbols = []
        if active_basket is None:
            # Run scanner
            for sym in daily_data.keys():
                df_w = weekly_data.get(sym)
                df_m = monthly_data.get(sym)
                df_d = daily_data.get(sym)
                
                if df_w is None or df_m is None or df_d is None: continue
                
                # Get last COMPLETED monthly and weekly candles before current_date
                completed_m = df_m[df_m.index < current_date]
                completed_w = df_w[df_w.index < current_date]
                
                if completed_m.empty or completed_w.empty: continue
                
                last_m = completed_m.iloc[-1]
                last_w = completed_w.iloc[-1]
                
                cond_m = (last_m['close'] > last_m['bb_upper']) and (last_m['rsi'] > 60)
                cond_w = (last_w['close'] > last_w['bb_upper']) and (last_w['rsi'] > 60)
                
                if cond_m and cond_w:
                    # Check Daily entry logic
                    past_d = df_d[df_d.index <= current_date]
                    if len(past_d) >= 2:
                        day_D1 = past_d.iloc[-1]
                        day_D = past_d.iloc[-2]
                        
                        is_D_red = day_D['close'] < day_D['open']
                        is_D1_green = day_D1['close'] > day_D1['open']
                        cross_high = day_D1['high'] > day_D['high']
                        
                        if is_D_red and is_D1_green and cross_high:
                            qualifying_symbols.append((sym, last_w['rsi'], day_D1['close']))
                            
            scanner_log.append({
                'date': current_date,
                'n_qualifying': len(qualifying_symbols),
                'qualifying_symbols': ','.join([x[0] for x in qualifying_symbols]),
                'basket_formed': len(qualifying_symbols) > 0
            })
            
            if len(qualifying_symbols) > 0:
                # Sort by weekly RSI descending
                qualifying_symbols.sort(key=lambda x: x[1], reverse=True)
                selected = qualifying_symbols[:8]
                
                n_selected = len(selected)
                alloc_per_stock = current_cash / n_selected
                
                new_basket = {
                    'basket_id': basket_id_counter,
                    'deployed_capital': 0,
                    'entry_date': current_date,
                    'n_initial_stocks': n_selected,
                    'stocks': {}
                }
                
                for sym, rsi, entry_price in selected:
                    qty = math.floor(alloc_per_stock / entry_price)
                    if qty > 0:
                        cost = qty * entry_price
                        current_cash -= cost
                        new_basket['deployed_capital'] += cost
                        new_basket['stocks'][sym] = {
                            'qty': qty,
                            'entry_price': entry_price,
                            'peak_price': entry_price,
                            'entry_date': current_date
                        }
                
                if new_basket['deployed_capital'] > 0:
                    active_basket = new_basket
                    print(f"[{current_date.date()}] Formed Basket {basket_id_counter} with {n_selected} stocks. Deployed: {new_basket['deployed_capital']:,.2f}")
                    basket_id_counter += 1
                else:
                    # Revert if somehow no qty could be bought
                    active_basket = None
        else:
            scanner_log.append({
                'date': current_date,
                'n_qualifying': 0,
                'qualifying_symbols': '',
                'basket_formed': False
            })
            
        daily_portfolio.append({
            'date': current_date,
            'portfolio_value': portfolio_val,
            'cash': current_cash,
            'n_held': n_held,
            'basket_id': active_basket['basket_id'] if active_basket else None,
            'unrealised_pnl': unrealised_pnl
        })
        
    # Generate Output
    df_port = pd.DataFrame(daily_portfolio)
    df_port['daily_return_pct'] = df_port['portfolio_value'].pct_change().fillna(0)
    
    df_trades = pd.DataFrame(trades_history)
    df_baskets = pd.DataFrame(baskets_history)
    df_scan = pd.DataFrame(scanner_log)
    
    benchmark_df = load_benchmark()
    
    generate_excel(df_port, df_trades, df_baskets, df_scan)
    generate_html(df_port, df_trades, df_baskets, df_scan, benchmark_df)
    
    print("Backtest complete. Results saved to:", OUTPUT_DIR)


def generate_excel(df_port, df_trades, df_baskets, df_scan):
    excel_path = OUTPUT_DIR / 'Strategy2_Momentum_Buying_Results.xlsx'
    
    # Calculate Summary metrics
    initial_val = INITIAL_CAPITAL
    final_val = df_port['portfolio_value'].iloc[-1] if not df_port.empty else initial_val
    days = (END_DATE - START_DATE).days
    years = days / 365.25
    cagr = ((final_val / initial_val) ** (1/years) - 1) * 100 if years > 0 else 0
    total_pnl = final_val - initial_val
    
    df_port['peak'] = df_port['portfolio_value'].cummax()
    df_port['dd'] = (df_port['portfolio_value'] - df_port['peak']) / df_port['peak']
    max_dd = df_port['dd'].min() * 100
    
    daily_rf = 0.06 / 252
    excess_ret = df_port['daily_return_pct'] - daily_rf
    sharpe = np.sqrt(252) * (excess_ret.mean() / excess_ret.std()) if excess_ret.std() != 0 else 0
    
    downside = excess_ret[excess_ret < 0]
    sortino = np.sqrt(252) * (excess_ret.mean() / downside.std()) if len(downside) > 0 and downside.std() != 0 else 0
    
    win_baskets = len(df_baskets[df_baskets['basket_pnl_inr'] > 0]) if not df_baskets.empty else 0
    tot_baskets = len(df_baskets)
    win_rate_baskets = (win_baskets / tot_baskets * 100) if tot_baskets > 0 else 0
    
    win_trades = len(df_trades[df_trades['pnl_inr'] > 0]) if not df_trades.empty else 0
    tot_trades = len(df_trades)
    win_rate_trades = (win_trades / tot_trades * 100) if tot_trades > 0 else 0
    
    summary_data = {
        'Metric': ['Initial Capital', 'Final Value', 'Total PnL', 'CAGR (%)', 'Max Drawdown (%)', 'Sharpe Ratio', 'Sortino Ratio',
                   'Total Baskets', 'Basket Win Rate (%)', 'Total Trades', 'Trade Win Rate (%)', 
                   'Avg Basket PnL (%)', 'Avg Trade PnL (%)', 'Avg Hold Days'],
        'Value': [
            initial_val, final_val, total_pnl, cagr, max_dd, sharpe, sortino,
            tot_baskets, win_rate_baskets, tot_trades, win_rate_trades,
            df_baskets['basket_pnl_pct'].mean() * 100 if not df_baskets.empty else 0,
            df_trades['pnl_pct'].mean() * 100 if not df_trades.empty else 0,
            df_trades['hold_days'].mean() if not df_trades.empty else 0
        ]
    }
    df_summary = pd.DataFrame(summary_data)
    
    with pd.ExcelWriter(excel_path, engine='openpyxl') as writer:
        df_summary.to_excel(writer, sheet_name='Summary', index=False)
        if not df_trades.empty:
            # timezone unaware for excel
            df_trades['entry_date'] = df_trades['entry_date'].dt.tz_localize(None)
            df_trades['exit_date'] = df_trades['exit_date'].dt.tz_localize(None)
            df_trades.to_excel(writer, sheet_name='All_Trades', index=False)
        if not df_baskets.empty:
            df_baskets['entry_date'] = df_baskets['entry_date'].dt.tz_localize(None)
            df_baskets['exit_date'] = df_baskets['exit_date'].dt.tz_localize(None)
            df_baskets.to_excel(writer, sheet_name='Baskets', index=False)
        if not df_port.empty:
            df_port_copy = df_port.copy()
            df_port_copy['date'] = df_port_copy['date'].dt.tz_localize(None)
            df_port_copy.drop(columns=['peak', 'dd']).to_excel(writer, sheet_name='Daily_Portfolio', index=False)
        if not df_scan.empty:
            df_scan_copy = df_scan.copy()
            df_scan_copy['date'] = df_scan_copy['date'].dt.tz_localize(None)
            df_scan_copy.to_excel(writer, sheet_name='Scanner_Log', index=False)


def generate_html(df_port, df_trades, df_baskets, df_scan, benchmark_df):
    html_path = OUTPUT_DIR / 'Strategy2_Momentum_Buying_Report.html'
    
    initial_val = INITIAL_CAPITAL
    final_val = df_port['portfolio_value'].iloc[-1] if not df_port.empty else initial_val
    days = (END_DATE - START_DATE).days
    years = days / 365.25
    cagr = ((final_val / initial_val) ** (1/years) - 1) * 100 if years > 0 else 0
    total_pnl = final_val - initial_val
    
    df_port['peak'] = df_port['portfolio_value'].cummax()
    df_port['dd'] = (df_port['portfolio_value'] - df_port['peak']) / df_port['peak']
    max_dd = df_port['dd'].min() * 100
    
    daily_rf = 0.06 / 252
    excess_ret = df_port['daily_return_pct'] - daily_rf
    sharpe = np.sqrt(252) * (excess_ret.mean() / excess_ret.std()) if excess_ret.std() != 0 else 0
    
    tot_baskets = len(df_baskets)
    win_rate_baskets = (len(df_baskets[df_baskets['basket_pnl_inr'] > 0]) / tot_baskets * 100) if tot_baskets > 0 else 0
    tot_trades = len(df_trades)
    win_rate_trades = (len(df_trades[df_trades['pnl_inr'] > 0]) / tot_trades * 100) if tot_trades > 0 else 0
    
    # 1. Equity Curve
    fig_eq = go.Figure()
    fig_eq.add_trace(go.Scatter(x=df_port['date'], y=df_port['portfolio_value']/initial_val*100, name='Strategy', line=dict(color='#00ffcc', width=2)))
    
    if benchmark_df is not None and not benchmark_df.empty:
        # Align benchmark
        bench_start_val = benchmark_df['close'].iloc[0]
        aligned_bench = benchmark_df.reindex(df_port['date'], method='ffill')
        fig_eq.add_trace(go.Scatter(x=aligned_bench.index, y=aligned_bench['close']/bench_start_val*100, name='NIFTY 50', line=dict(color='#ff9900', width=2)))
    
    fig_eq.update_layout(title='Portfolio Value vs Benchmark (Normalized to 100)', template='plotly_dark', paper_bgcolor='#0D1B2A', plot_bgcolor='#0D1B2A')
    
    # 2. Drawdown
    fig_dd = go.Figure()
    fig_dd.add_trace(go.Scatter(x=df_port['date'], y=df_port['dd']*100, fill='tozeroy', name='Drawdown %', line=dict(color='#ff3366')))
    fig_dd.update_layout(title='Portfolio Drawdown (%)', template='plotly_dark', paper_bgcolor='#0D1B2A', plot_bgcolor='#0D1B2A')
    
    # 3. Monthly Heatmap
    df_port['year'] = df_port['date'].dt.year
    df_port['month'] = df_port['date'].dt.month
    monthly_ret = df_port.groupby(['year', 'month'])['daily_return_pct'].apply(lambda x: (np.prod(1 + x) - 1) * 100).unstack()
    
    fig_hm = go.Figure(data=go.Heatmap(
        z=monthly_ret.values,
        x=['Jan', 'Feb', 'Mar', 'Apr', 'May', 'Jun', 'Jul', 'Aug', 'Sep', 'Oct', 'Nov', 'Dec'],
        y=monthly_ret.index,
        colorscale='RdYlGn',
        text=np.round(monthly_ret.values, 2),
        texttemplate="%{text}%"
    ))
    fig_hm.update_layout(title='Monthly Returns (%)', template='plotly_dark', paper_bgcolor='#0D1B2A', plot_bgcolor='#0D1B2A')
    
    # 4. Distributions
    fig_dist_basket = go.Figure(data=[go.Histogram(x=df_baskets['basket_pnl_pct']*100 if not df_baskets.empty else [], marker_color='#33ccff')])
    fig_dist_basket.update_layout(title='Basket PnL Distribution (%)', template='plotly_dark', paper_bgcolor='#0D1B2A', plot_bgcolor='#0D1B2A')
    
    fig_dist_trade = go.Figure(data=[go.Histogram(x=df_trades['pnl_pct']*100 if not df_trades.empty else [], marker_color='#9966ff')])
    fig_dist_trade.update_layout(title='Trade PnL Distribution (%)', template='plotly_dark', paper_bgcolor='#0D1B2A', plot_bgcolor='#0D1B2A')
    
    # 5. Exit Reasons
    if not df_trades.empty:
        exit_counts = df_trades['exit_reason'].value_counts()
        fig_pie = go.Figure(data=[go.Pie(labels=exit_counts.index, values=exit_counts.values, hole=0.3)])
        fig_pie.update_layout(title='Trade Exit Reasons', template='plotly_dark', paper_bgcolor='#0D1B2A', plot_bgcolor='#0D1B2A')
    else:
        fig_pie = go.Figure()
        
    # 6. Scanner Frequency
    if not df_scan.empty:
        df_scan['year_month'] = df_scan['date'].dt.to_period('M').astype(str)
        monthly_qual = df_scan.groupby('year_month')['n_qualifying'].sum()
        fig_bar = go.Figure(data=[go.Bar(x=monthly_qual.index, y=monthly_qual.values, marker_color='#ffcc00')])
        fig_bar.update_layout(title='Total Qualifying Stocks per Month', template='plotly_dark', paper_bgcolor='#0D1B2A', plot_bgcolor='#0D1B2A')
    else:
        fig_bar = go.Figure()
        
    # HTML assembly
    html_content = f"""
    <html>
    <head>
        <title>Strategy 2: Momentum Buying Setup</title>
        <style>
            body {{ background-color: #0D1B2A; color: #FFFFFF; font-family: Arial, sans-serif; padding: 20px; }}
            .kpi-container {{ display: flex; flex-wrap: wrap; gap: 20px; margin-bottom: 30px; }}
            .kpi-card {{ background-color: #1B2A47; padding: 20px; border-radius: 8px; flex: 1; min-width: 200px; text-align: center; }}
            .kpi-value {{ font-size: 24px; font-weight: bold; color: #00ffcc; }}
            .kpi-label {{ font-size: 14px; color: #A0B0CC; }}
            table {{ width: 100%; border-collapse: collapse; margin-top: 20px; }}
            th, td {{ padding: 10px; border: 1px solid #1B2A47; text-align: left; }}
            th {{ background-color: #1B2A47; }}
        </style>
    </head>
    <body>
        <h1>Strategy 2: Momentum Buying Setup &mdash; Backtest Report</h1>
        
        <div class="kpi-container">
            <div class="kpi-card"><div class="kpi-label">CAGR</div><div class="kpi-value">{cagr:.2f}%</div></div>
            <div class="kpi-card"><div class="kpi-label">Total PnL</div><div class="kpi-value">&#8377;{total_pnl:,.2f}</div></div>
            <div class="kpi-card"><div class="kpi-label">Max Drawdown</div><div class="kpi-value">{max_dd:.2f}%</div></div>
            <div class="kpi-card"><div class="kpi-label">Sharpe Ratio</div><div class="kpi-value">{sharpe:.2f}</div></div>
            <div class="kpi-card"><div class="kpi-label">Win Rate (Baskets)</div><div class="kpi-value">{win_rate_baskets:.1f}%</div></div>
            <div class="kpi-card"><div class="kpi-label">Win Rate (Trades)</div><div class="kpi-value">{win_rate_trades:.1f}%</div></div>
            <div class="kpi-card"><div class="kpi-label">Total Baskets</div><div class="kpi-value">{tot_baskets}</div></div>
            <div class="kpi-card"><div class="kpi-label">Total Trades</div><div class="kpi-value">{tot_trades}</div></div>
        </div>

        <div>{fig_to_div(fig_eq)}</div>
        <div>{fig_to_div(fig_dd)}</div>
        <div>{fig_to_div(fig_hm)}</div>
        
        <div style="display:flex;">
            <div style="flex:1;">{fig_to_div(fig_dist_basket)}</div>
            <div style="flex:1;">{fig_to_div(fig_dist_trade)}</div>
        </div>
        
        <div style="display:flex;">
            <div style="flex:1;">{fig_to_div(fig_pie)}</div>
            <div style="flex:1;">{fig_to_div(fig_bar)}</div>
        </div>
        
        <h2>Top 10 Traded Symbols</h2>
    """
    
    if not df_trades.empty:
        top_syms = df_trades['symbol'].value_counts().head(10)
        html_content += "<ul>"
        for sym, count in top_syms.items():
            html_content += f"<li>{sym}: {count} trades</li>"
        html_content += "</ul>"
    
    html_content += """
        <h2>Baskets Summary</h2>
        <div style="overflow-x:auto;">
    """
    if not df_baskets.empty:
        df_baskets_display = df_baskets.copy()
        df_baskets_display['entry_date'] = df_baskets_display['entry_date'].dt.strftime('%Y-%m-%d')
        df_baskets_display['exit_date'] = df_baskets_display['exit_date'].dt.strftime('%Y-%m-%d')
        df_baskets_display['basket_pnl_pct'] = (df_baskets_display['basket_pnl_pct']*100).round(2).astype(str) + '%'
        html_content += df_baskets_display.to_html(index=False, classes='table')
        
    html_content += """
        </div>
    </body>
    </html>
    """
    
    with open(html_path, 'w', encoding='utf-8') as f:
        f.write(html_content)

if __name__ == '__main__':
    run_backtest()
