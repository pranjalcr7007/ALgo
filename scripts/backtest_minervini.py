import argparse
import pandas as pd
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from scripts.backtest_ema5_futures import load_contracts, charges

def simulate_vcp(frame, symbol, lot, account):
    # Resample to 15-minute bars to identify structural trends and VCPs
    bars = frame.resample('15min', origin='start_day', offset='15min').agg(
        {'open': 'first', 'high': 'max', 'low': 'min', 'close': 'last', 'volume': 'sum'}).dropna()
    
    # 1. Minervini Trend Template (Adapted for 15m)
    bars['sma50'] = bars.close.rolling(50).mean()
    bars['sma150'] = bars.close.rolling(150).mean()
    bars['sma200'] = bars.close.rolling(200).mean()
    
    # 2. Volatility & Volume Contraction Metrics
    bars['vol_sma30'] = bars.volume.rolling(30).mean()
    bars['atr30'] = (bars.high - bars.low).rolling(30).mean()
    
    # Local resistance (Pivot) looking back 15 bars
    bars['pivot'] = bars.high.rolling(15).max().shift(1)
    
    trades = []
    position = None
    setup_active = False
    pivot_price = 0
    stop_price = 0
    trigger_time = None
    
    for timestamp, row in bars.iterrows():
        # Exclude first few days while moving averages calculate
        if pd.isna(row.sma200): continue
            
        # -- EXIT LOGIC --
        if position is not None:
            p = position
            
            # Check Stop Loss
            if row.low <= p['stop']:
                exit_price = min(row.open, p['stop'])
                gross = (exit_price - p['entry']) * p['qty']
                fees = charges(p['entry'], exit_price, p['qty'], 1)
                account['cash'] += (gross - fees)
                
                trades.append(dict(
                    symbol=symbol, side='Long', entry_time=p['entry_time'], entry=p['entry'],
                    exit_time=timestamp, exit=exit_price, reason='Stop Loss',
                    gross=gross, fees=fees, net=gross-fees
                ))
                position = None
                continue
                
            # Check Target (3R)
            if row.high >= p['target']:
                exit_price = max(row.open, p['target'])
                gross = (exit_price - p['entry']) * p['qty']
                fees = charges(p['entry'], exit_price, p['qty'], 1)
                account['cash'] += (gross - fees)
                
                trades.append(dict(
                    symbol=symbol, side='Long', entry_time=p['entry_time'], entry=p['entry'],
                    exit_time=timestamp, exit=exit_price, reason='Target 3R',
                    gross=gross, fees=fees, net=gross-fees
                ))
                position = None
                continue
                
            # Intraday Square Off (Minervini holds for days/weeks, but these are futures expiring, 
            # we will hold overnight but close on expiry. To simplify, we hold until stop/target)
            if timestamp == bars.index[-1]:
                exit_price = row.close
                gross = (exit_price - p['entry']) * p['qty']
                fees = charges(p['entry'], exit_price, p['qty'], 1)
                account['cash'] += (gross - fees)
                trades.append(dict(
                    symbol=symbol, side='Long', entry_time=p['entry_time'], entry=p['entry'],
                    exit_time=timestamp, exit=exit_price, reason='Expiry SquareOff',
                    gross=gross, fees=fees, net=gross-fees
                ))
                position = None
                continue

        # -- ENTRY LOGIC (Breakout) --
        if position is None and setup_active:
            # If price breaks above the pivot, trigger entry!
            if row.high > pivot_price:
                entry_price = max(row.open, pivot_price)
                risk_per_share = entry_price - stop_price
                
                # Position Sizing: Risk 0.5% of account
                budget_risk = account['cash'] * account['risk_fraction']
                lots = int(budget_risk / (risk_per_share * lot))
                
                if lots > 0 and risk_per_share > 0:
                    quantity = lots * lot
                    target = entry_price + (3 * risk_per_share) # 3:1 Reward to Risk
                    
                    position = {
                        'entry_time': timestamp, 'entry': entry_price, 
                        'stop': stop_price, 'target': target, 'qty': quantity
                    }
                setup_active = False # Reset setup after trigger or fail
                continue
                
            # If setup takes too long to trigger (e.g. > 10 bars), cancel it
            if (timestamp - trigger_time).total_seconds() > (15 * 60 * 10):
                setup_active = False

        # -- SETUP LOGIC (Finding the VCP & Trigger Bar) --
        if position is None and not setup_active:
            # Stage 2 Uptrend: Price > 50 > 150 > 200, and 200 is trending up
            trend_up = (row.close > row.sma50 > row.sma150 > row.sma200)
            if not trend_up: continue
                
            # The "One-Two Punch" Tightness & Volume Dry-up
            candle_range = row.high - row.low
            tight = candle_range < (0.5 * row.atr30) # Range is less than half of normal
            dry = row.volume < (0.5 * row.vol_sma30) # Volume is less than half of normal
            
            # Near Pivot (Line of least resistance)
            near_pivot = (row.pivot - row.close) < row.atr30
            
            if tight and dry and near_pivot:
                setup_active = True
                pivot_price = row.pivot
                stop_price = row.low - 5 # Stop slightly below the tight trigger bar
                trigger_time = timestamp

    return trades

def main():
    contracts = load_contracts(Path('data/fyers/ema5-expired-futures'))
    results = []
    
    for name, symbol, lot, start, end, frame in contracts:
        # Starting with Rs 1,000,000, risk 0.5% per trade
        account = dict(cash=1000000., risk_fraction=0.005)
        trades = simulate_vcp(frame, symbol, lot, account)
        for t in trades:
            t['index'] = name
        results.extend(trades)
        
    df = pd.DataFrame(results)
    if df.empty:
        print("No VCP setups found matching the strict criteria.")
        return
        
    summary = []
    for idx, group in df.groupby('index'):
        pnl = group.net.sum()
        win_rate = (group.net > 0).mean()
        pf_pos = group[group.net > 0].net.sum()
        pf_neg = abs(group[group.net < 0].net.sum())
        profit_factor = pf_pos / pf_neg if pf_neg != 0 else float('inf')
        
        summary.append({
            'Index': idx,
            'VCP Breakouts Traded': len(group),
            'Win Rate': f"{win_rate:.1%}",
            'Net PnL': f"{pnl:,.0f}",
            'Profit Factor': f"{profit_factor:.2f}"
        })
        
    sum_df = pd.DataFrame(summary)
    print("\n================== MINERVINI VCP RESULTS ==================\n")
    print(sum_df.to_string(index=False))

if __name__ == '__main__':
    main()
