import pandas as pd
from pathlib import Path

csv_path = 'reports/ema5-futures-reworked-filtered/trades.csv'
df = pd.read_csv(csv_path)
df['entry_time'] = pd.to_datetime(df['entry_time'])
df['hour'] = df['entry_time'].dt.hour
df['time_bracket'] = df['entry_time'].apply(lambda x: f"{x.hour:02d}:00 - {x.hour:02d}:59" if x.hour > 9 else (f"09:15 - 09:59" if x.minute >= 15 else "09:00 - 09:14"))
df['is_win'] = df['net_pnl'] > 0

print("=== Performance by Time of Day ===")
grouped = df.groupby('time_bracket').agg(
    trades=('net_pnl', 'count'),
    win_rate=('is_win', 'mean'),
    net_pnl=('net_pnl', 'sum'),
    avg_pnl=('net_pnl', 'mean')
).round({'win_rate': 3, 'net_pnl': 2, 'avg_pnl': 2})
print(grouped)

print("\n=== Performance by Side (Long/Short) ===")
side_grouped = df.groupby(['side', 'time_bracket']).agg(
    trades=('net_pnl', 'count'),
    win_rate=('is_win', 'mean'),
    net_pnl=('net_pnl', 'sum')
).round({'win_rate': 3, 'net_pnl': 2})
print(side_grouped)
