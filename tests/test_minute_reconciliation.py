import csv
import io
import numpy as np
import pandas as pd
from scripts.reconcile_indianmarkets_minutes import missing_ranges, reconcile


def test_ranges():
    assert missing_ranges(np.arange(10), np.array([0, 1, 5, 7, 8, 9])) == [(2, 4, 3), (6, 6, 1)]


def test_minute_duplicates_and_price_bounds(tmp_path):
    path = tmp_path / 'TEST.parquet'
    pd.DataFrame({'Date': pd.to_datetime(['2024-01-02 09:15', '2024-01-02 09:15', '2024-01-02 09:17']),
                  'Open': [10, 10, 10], 'High': [11, 11, 9], 'Low': [9, 9, 9],
                  'Close': [10, 10, 10], 'Volume': [100, 100, -1]}).to_parquet(path)
    calendar = pd.DataFrame([{'date': '2024-01-02', 'minute_offsets': '[555, 556, 557]', 'kind': 'test'}])
    output = io.StringIO()
    result = reconcile(path, calendar, pd.Timestamp('2024-01-02'), pd.Timestamp('2024-01-03'), csv.writer(output))
    assert result['missing_minutes'] == 1
    assert result['duplicates'] == 1
    assert result['invalid_ohlc'] == 1
    assert result['bad_volume'] == 1
    assert '09:16' in output.getvalue()
