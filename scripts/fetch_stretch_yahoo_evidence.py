"""Independent daily evidence for unresolved FYERS jumps; never manufactures minute bars."""
import json
from pathlib import Path
import sys

import pandas as pd
import yfinance as yf

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from scripts.qa_stretch_inputs import price_flags, invalid_count


def main():
    root = Path('data/external/stretch-yahoo-evidence-2026-10-05')
    root.mkdir(parents=True, exist_ok=True)
    qa = Path('reports/qa-original-2atr-2023-2026-v1')
    etfs, stocks = pd.read_csv(qa/'etfs.csv'), pd.read_csv(qa/'stocks.csv')
    symbols = sorted(set(etfs.loc[etfs.large_gap_flags.gt(0), 'symbol']) | set(stocks.loc[stocks.raw_large_gap_flags.gt(0), 'symbol']))
    records = []
    for symbol in symbols:
        try:
            path = root/f'{symbol}.csv'
            if path.exists():
                frame = pd.read_csv(path)
            else:
                result = yf.Ticker(symbol+'.NS').history(start='2019-11-01', end='2026-09-01', auto_adjust=False, actions=True, repair=False)
                if result.empty:
                    raise ValueError('Yahoo returned no daily history')
                result.index = pd.DatetimeIndex(result.index).tz_localize(None).normalize()
                frame = result.rename(columns={c: c.lower().replace(' ', '_') for c in result.columns}).rename_axis('date').reset_index()
                frame.to_csv(path, index=False)
            price = frame.set_index(pd.to_datetime(frame.date))
            records.append(dict(symbol=symbol, status='downloaded', rows=len(frame),
                                invalid=invalid_count(price), jumps=len(price_flags(price)), source='Yahoo daily only',
                                limitation='Split-adjusted historical prices; cannot substitute for missing minute execution'))
            print(f'Yahoo evidence {symbol}: {len(frame)} rows', flush=True)
        except Exception as exc:
            records.append(dict(symbol=symbol, status='failed', error=type(exc).__name__))
            print(f'Yahoo evidence {symbol}: unavailable ({type(exc).__name__})', flush=True)
    (root/'manifest.json').write_text(json.dumps(records, indent=2)+'\n')


if __name__ == '__main__':
    main()
