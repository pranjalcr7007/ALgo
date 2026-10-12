import argparse
import pandas as pd
from pathlib import Path
import os
import warnings
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from nifty_strategy.canonical import STOCK_MINUTES, require_dataset, validate_canonical_files

# Suppress pandas FutureWarning regarding concat
warnings.simplefilter(action='ignore', category=FutureWarning)

def charges(entry, exit_price, qty, side):
    # Simplified stock charges: 0.1% total friction (brokerage, STT, exchange, slippage proxy)
    turnover = (entry + exit_price) * qty
    return turnover * 0.001

def simulate_vcp(frame, symbol, account):
    # Resample to 15-minute bars
    bars = frame.resample('15min').agg(
        {'open': 'first', 'high': 'max', 'low': 'min', 'close': 'last', 'volume': 'sum'}).dropna()
    
    # Calculate MAs using 15-minute bars
    bars['sma50'] = bars.close.rolling(50).mean()
    bars['sma150'] = bars.close.rolling(150).mean()
    bars['sma200'] = bars.close.rolling(200).mean()
    
    # Calculate Contraction metrics
    bars['vol_sma30'] = bars.volume.rolling(30).mean()
    bars['atr30'] = (bars.high - bars.low).rolling(30).mean()
    
    # Local resistance pivot
    bars['pivot'] = bars.high.rolling(15).max().shift(1)
    
    trades = []
    position = None
    setup_active = False
    pivot_price = 0
    stop_price = 0
    trigger_time = None
    
    for timestamp, row in bars.iterrows():
        if pd.isna(row.sma200): continue
            
        # -- EXIT --
        if position is not None:
            p = position
            # Stop loss hit
            if row.low <= p['stop']:
                exit_price = min(row.open, p['stop'])
                gross = (exit_price - p['entry']) * p['qty']
                fees = charges(p['entry'], exit_price, p['qty'], 1)
                account['cash'] += (gross - fees)
                trades.append(dict(symbol=symbol, entry=p['entry'], exit=exit_price, net=gross-fees))
                position = None
                continue
                
            # Target (3R) hit
            if row.high >= p['target']:
                exit_price = max(row.open, p['target'])
                gross = (exit_price - p['entry']) * p['qty']
                fees = charges(p['entry'], exit_price, p['qty'], 1)
                account['cash'] += (gross - fees)
                trades.append(dict(symbol=symbol, entry=p['entry'], exit=exit_price, net=gross-fees))
                position = None
                continue

        # -- ENTRY --
        if position is None and setup_active:
            if row.high > pivot_price:
                entry_price = max(row.open, pivot_price)
                risk_per_share = entry_price - stop_price
                if risk_per_share > 0:
                    # Compounding position size: Risk 0.5% of CURRENT account equity
                    budget_risk = account['cash'] * account['risk_fraction']
                    qty = int(budget_risk / risk_per_share)
                    if qty > 0 and (qty * entry_price) <= account['cash']:
                        position = {
                            'entry': entry_price, 
                            'stop': stop_price, 
                            'target': entry_price + (3 * risk_per_share), 
                            'qty': qty
                        }
                setup_active = False
                continue
                
            # Timeout the setup if it takes too long to trigger
            if (timestamp - trigger_time).total_seconds() > (15 * 60 * 10):
                setup_active = False

        # -- SETUP (The VCP Logic) --
        if position is None and not setup_active:
            # Stage 2 Uptrend (15-min proxy)
            trend_up = (row.close > row.sma50 > row.sma150 > row.sma200)
            if not trend_up: continue
                
            candle_range = row.high - row.low
            # VCP rules: exceptionally tight price range and exceptionally low volume
            tight = candle_range < (0.5 * row.atr30)
            dry = row.volume < (0.5 * row.vol_sma30)
            # Must be near the pivot breakout level
            near_pivot = (row.pivot - row.close) < row.atr30
            
            if tight and dry and near_pivot:
                setup_active = True
                pivot_price = row.pivot
                # Stop is slightly below the trigger bar low (e.g. 0.2% buffer)
                stop_price = row.low * 0.998
                trigger_time = timestamp

    return trades

def main():
    require_dataset()
    universe_path = 'config/nifty50-2026-09-25.csv'
    symbols = pd.read_csv(universe_path)['symbol'].tolist()
    
    start_date = pd.Timestamp('2023-01-01', tz='Asia/Kolkata')
    end_date = pd.Timestamp('2026-08-31', tz='Asia/Kolkata')
    
    results = []
    # Start with 1,000,000 INR, risking 0.5% per trade
    account = dict(cash=1000000., risk_fraction=0.005) 
    
    print(f"Scanning {len(symbols)} NIFTY 50 stocks for Minervini VCPs (2023 - Aug 2026)...")
    
    for symbol in symbols:
        candle_dir = STOCK_MINUTES/symbol
        if not candle_dir.exists(): continue
            
        paths = []
        for p_file in sorted(candle_dir.glob('*.parquet')):
            file_month = pd.Timestamp(p_file.stem, tz='Asia/Kolkata')
            if start_date.replace(day=1) <= file_month <= end_date:
                paths.append(p_file)
        validate_canonical_files(STOCK_MINUTES, symbol, paths)
        dfs = [pd.read_parquet(p_file) for p_file in paths]
                
        if not dfs: continue
        frame = pd.concat(dfs).sort_index()
        frame = frame.loc[start_date:end_date]
        
        for col in ['open', 'high', 'low', 'close', 'volume']:
            frame[col] = pd.to_numeric(frame[col], errors='coerce')
            
        trades = simulate_vcp(frame, symbol, account)
        results.extend(trades)
        
    df = pd.DataFrame(results)
    if df.empty:
        print("No trades found.")
        return
        
    df['is_win'] = df.net > 0
    summary = df.groupby('symbol').agg(
        trades=('net', 'count'),
        win_rate=('is_win', 'mean'),
        net_pnl=('net', 'sum')
    ).reset_index()
    
    total_trades = len(df)
    total_pnl = df.net.sum()
    overall_win_rate = df.is_win.mean()
    pf_pos = df[df.net > 0].net.sum()
    pf_neg = abs(df[df.net < 0].net.sum())
    profit_factor = pf_pos / pf_neg if pf_neg != 0 else float('inf')
    
    print("\n================ MINERVINI VCP (NIFTY 50 STOCKS) ================")
    print(f"Period       : Jan 2023 to Aug 2026")
    print(f"Total Trades : {total_trades}")
    print(f"Win Rate     : {overall_win_rate:.1%}")
    print(f"Net PnL      : Rs {total_pnl:,.2f}")
    print(f"Profit Factor: {profit_factor:.2f}")
    print(f"Final Cash   : Rs {account['cash']:,.2f} (from 1,000,000 starting)")
    
    # Format win rate nicely
    summary['win_rate'] = (summary['win_rate'] * 100).map('{:.1f}%'.format)
    summary['net_pnl'] = summary['net_pnl'].astype(int)
    
    print("\n--- Top 15 Best Performing Stocks ---")
    print(summary.sort_values('net_pnl', ascending=False).head(15).to_string(index=False))

if __name__ == '__main__':
    main()
