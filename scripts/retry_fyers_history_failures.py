"""Probe annual daily windows before retrying failed minute-history downloads."""
import json
from pathlib import Path
import sys
import time

import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from nifty_strategy.fyers import history, download_fyers


def main():
    root = Path('data/fyers/history-gapfill-2021-2026')
    failures = json.loads((root/'missing_download_errors.json').read_text())
    universe = pd.read_csv('reports/external-missing-fyers-universe.csv')
    records = []
    for failure in failures:
        symbol = failure['symbol']
        row = universe.loc[universe.symbol.eq(symbol)]
        errors, first = [], None
        print('Probing available history:', symbol, flush=True)
        for year in range(2019, 2027):
            left = f'{year}-07-01' if year == 2019 else f'{year}-01-01'
            right = '2026-08-31' if year == 2026 else f'{year}-12-31'
            try:
                candles = history(dict(symbol=f'NSE:{symbol}-EQ', resolution='D',
                    date_format='1', range_from=left, range_to=right, cont_flag='1'))
                if candles:
                    first = pd.to_datetime(min(c[0] for c in candles), unit='s', utc=True).tz_convert('Asia/Kolkata').date()
                    break
            except RuntimeError as exc:
                errors.append(dict(year=year, error=str(exc)))
            time.sleep(.4)
        record = dict(symbol=symbol, probe_errors=errors, first_observed_daily=str(first))
        if first is None:
            record['status'] = 'unresolved_no_successful_daily_window'
        else:
            try:
                download_fyers(root, row, str(first), '2026-08-31')
                record['status'] = 'downloaded_from_first_observed_daily'
            except RuntimeError as exc:
                record.update(status='minute_download_failed', error=str(exc))
        records.append(record)
        (root/'retry_report.json').write_text(json.dumps(records, indent=2))
    print('Retry statuses:', pd.Series([r['status'] for r in records]).value_counts().to_dict())


if __name__ == '__main__':
    main()
