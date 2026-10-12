import pandas as pd
from scripts.audit_data_inventory import check_file


def test_invalid_prices_volume_and_duplicates(tmp_path):
    path = tmp_path / 'candles.csv'
    pd.DataFrame({'timestamp': ['2026-01-05T09:15:00+05:30'] * 2,
                  'open': [10, 10], 'high': [11, 8], 'low': [9, 9],
                  'close': [10, 10], 'volume': [0, -1]}).to_csv(path, index=False)
    result = check_file(path)
    assert result['invalid_ohlc'] == 1
    assert result['bad_volume'] == 1
    assert result['zero_volume'] == 1
    assert result['duplicate_timestamps'] == 1


def test_observed_session_gaps(tmp_path):
    path = tmp_path / 'minutes.csv'
    dates = pd.date_range('2026-01-05 09:15', periods=375, freq='min', tz='Asia/Kolkata').delete(20)
    pd.DataFrame({'timestamp': dates, 'open': 10, 'high': 11,
                  'low': 9, 'close': 10, 'volume': 100}).to_csv(path, index=False)
    result = check_file(path)
    assert result['short_regular_sessions'] == 1
    assert result['missing_regular_minute_slots_observed_days'] == 1
