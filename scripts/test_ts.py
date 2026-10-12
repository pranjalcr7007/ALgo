import pandas as pd
from pathlib import Path
d = Path('data/fyers/candles/RELIANCE/2023-05.parquet').stem
print(pd.Timestamp(d, tz='Asia/Kolkata'))
