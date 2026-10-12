import numpy as np
import pandas as pd

from nifty_strategy.entry_stretch import entry_features, gated_rows, hourly_stretch


def test_only_completed_hour_available_including_exact_close():
    times = pd.to_datetime(['2024-01-01 10:15', '2024-01-01 11:15']).tz_localize('Asia/Kolkata')
    features = pd.DataFrame({'stretch': [1., 9.]}, index=times.as_unit('us'))
    entries = pd.DataFrame({'timestamp': [times[0]-pd.Timedelta(minutes=1), times[0], times[1]-pd.Timedelta(minutes=1)]})
    entries['timestamp'] = entries.timestamp.dt.as_unit('ms')
    result = entry_features(entries, features)
    assert np.isnan(result.stretch.iloc[0])
    assert result.stretch.iloc[1:].tolist() == [1., 1.]


def test_gate_boundary_and_missing_data_only_change_buy_flag():
    times = pd.date_range('2024-01-01', periods=3, tz='Asia/Kolkata')
    rows = [(t, 100., 101., 99., 100., 500., True, False, 1., 500., False, 100., 99.) for t in times]
    values = {times[0]: 1.5, times[1]: 1.50001}
    result = list(gated_rows(iter(rows), values, 1.5))
    assert [r[6] for r in result] == [True, False, False]
    for before, after in zip(rows, result):
        assert before[:6]+before[7:] == after[:6]+after[7:]


def test_future_candles_do_not_change_past_features():
    dates = pd.bdate_range('2024-01-01', periods=6)
    stamps = pd.DatetimeIndex([t+pd.Timedelta(hours=9, minutes=15)+pd.Timedelta(minutes=m) for t in dates for m in range(375)]).tz_localize('Asia/Kolkata')
    close = np.arange(len(stamps))*.01+100
    frame = pd.DataFrame({'open': close, 'high': close+1, 'low': close-1, 'close': close, 'volume': 100.}, index=stamps)
    old = hourly_stretch(frame)
    cutoff = stamps[1500]
    frame.loc[frame.index >= cutoff, ['open', 'high', 'low', 'close']] += 1000
    new = hourly_stretch(frame)
    pd.testing.assert_frame_equal(old.loc[old.index <= cutoff], new.loc[new.index <= cutoff])
