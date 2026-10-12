import argparse
import json
from pathlib import Path
import sys
import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from scripts.backtest_ema5_futures import load_contracts, charges, simulate

def simulate_with_pdh(frame, symbol, lot, start, end, reward, slippage, account=None):
    # Calculate daily high/low/close for previous day
    daily = frame.resample('D').agg({'open': 'first', 'high': 'max', 'low': 'min', 'close': 'last'}).dropna()
    daily['pdh'] = daily.high.shift(1)
    daily['pdl'] = daily.low.shift(1)
    daily['pdc'] = daily.close.shift(1)
    
    # Broadcast pdh/pdl/pdc to the intraday frame
    frame = frame.copy()
    frame['date'] = frame.index.floor('D')
    frame = frame.merge(daily[['pdh', 'pdl', 'pdc']], left_on='date', right_index=True, how='left')
    frame.index = frame.index.set_names(['timestamp']) # Reset index name
    
    # Run the base simulation
    trades = simulate(frame, symbol, lot, start, end, reward, slippage, account, 
                      dual_tf=True, min_sl_points=20, max_sl_points=120, trail=True)
                      
    # Filter trades: only keep trades where the alert candle was within 0.15% of PDH/PDL/PDC
    filtered_trades = []
    for t in trades:
        alert_time = t['alert_time']
        if alert_time not in frame.index: continue
        row = frame.loc[alert_time]
        
        # Check proximity
        px = t['entry']
        thresh = px * 0.0015 # 0.15% threshold (~33 points for Nifty 22k, ~75 for BN 50k)
        
        near_pdh = abs(px - row.pdh) < thresh
        near_pdl = abs(px - row.pdl) < thresh
        near_pdc = abs(px - row.pdc) < thresh
        
        # Add context to trade
        t['near_pdh'] = near_pdh
        t['near_pdl'] = near_pdl
        t['near_pdc'] = near_pdc
        
        filtered_trades.append(t)
        
    return filtered_trades

def main():
    contracts = load_contracts(Path('data/fyers/ema5-expired-futures'))
    results = []
    
    for name, symbol, lot, start, end, frame in contracts:
        account = dict(cash=1000000., risk_fraction=0.005, margin_fraction=0.20, daily_stop_limit=3, rejected_signals=0)
        trades = simulate_with_pdh(frame, symbol, lot, start, end, 3, 1, account)
        for t in trades:
            t['index'] = name
        results.extend(trades)
        
    df = pd.DataFrame(results)
    
    print("=== All Trades vs Trades Near PDH/PDL/PDC ===")
    
    df['is_near_level'] = df['near_pdh'] | df['near_pdl'] | df['near_pdc']
    
    # 1. Total performance
    total = df.groupby('index').agg(
        trades=('net_pnl', 'count'),
        win_rate=('net_pnl', lambda x: (x > 0).mean()),
        net_pnl=('net_pnl', 'sum')
    ).round({'win_rate': 3, 'net_pnl': 2})
    print("\n-- All Trades --")
    print(total)
    
    # 2. Performance when near a key level
    near = df[df['is_near_level']].groupby('index').agg(
        trades=('net_pnl', 'count'),
        win_rate=('net_pnl', lambda x: (x > 0).mean()),
        net_pnl=('net_pnl', 'sum')
    ).round({'win_rate': 3, 'net_pnl': 2})
    print("\n-- Near PDH/PDL/PDC --")
    print(near)
    
    # 3. Performance by level side
    print("\n-- Reversals at PDH (Shorts) --")
    shorts_pdh = df[(df['side'] == -1) & df['near_pdh']].groupby('index').agg(
        trades=('net_pnl', 'count'),
        win_rate=('net_pnl', lambda x: (x > 0).mean()),
        net_pnl=('net_pnl', 'sum')
    ).round({'win_rate': 3, 'net_pnl': 2})
    print(shorts_pdh)
    
    print("\n-- Reversals at PDL (Longs) --")
    longs_pdl = df[(df['side'] == 1) & df['near_pdl']].groupby('index').agg(
        trades=('net_pnl', 'count'),
        win_rate=('net_pnl', lambda x: (x > 0).mean()),
        net_pnl=('net_pnl', 'sum')
    ).round({'win_rate': 3, 'net_pnl': 2})
    print(longs_pdl)

if __name__ == '__main__':
    main()
