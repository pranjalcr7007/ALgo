import pandas as pd

from scripts import research_sr_exits as runner
from nifty_strategy.config import Config


def test_parquet_stream_closes_readers_before_yield(tmp_path, monkeypatch):
    frame = pd.DataFrame({column: [1, 2, 3] for column in runner.SR_COLUMNS})
    path = tmp_path / "bars.parquet"
    frame.to_parquet(path, index=False, row_group_size=2)
    original = runner.pq.ParquetFile
    active = []

    class TrackedReader:
        def __init__(self, path):
            self.reader = original(path)

        def __enter__(self):
            active.append(self)
            return self.reader

        def __exit__(self, *args):
            self.reader.close()
            active.remove(self)

    monkeypatch.setattr(runner.pq, "ParquetFile", TrackedReader)
    stream = runner.parquet_rows(path)
    assert next(stream) == tuple([1] * len(runner.SR_COLUMNS))
    assert active == []
    assert list(stream) == [tuple([2] * len(runner.SR_COLUMNS)), tuple([3] * len(runner.SR_COLUMNS))]
    assert active == []


def test_prepared_config_ignores_portfolio_sizing():
    baseline = Config()
    resized = Config(risk_per_trade=.02, max_position_fraction=.3, max_positions=5)

    assert runner.prepared_config(baseline) == runner.prepared_config(resized)


def test_prepared_config_detects_signal_change():
    baseline = Config()
    changed = Config(rsi_min=60)

    assert runner.prepared_config(baseline) != runner.prepared_config(changed)


def test_cached_window_discards_outside_rows_and_marks_new_final_bar(tmp_path):
    frame = pd.DataFrame({column: [0, 0, 0, 0] for column in runner.SR_COLUMNS})
    frame['timestamp'] = pd.date_range('2025-07-31 09:15', periods=4, freq='D', tz='Asia/Kolkata')
    frame['last'] = [False, False, False, True]
    path = tmp_path/'window.parquet'
    frame.to_parquet(path, index=False, row_group_size=1)
    rows = list(runner.parquet_rows(path, pd.Timestamp('2025-08-01', tz='Asia/Kolkata'),
                                   pd.Timestamp('2025-08-03', tz='Asia/Kolkata')))
    assert len(rows) == 2
    assert rows[0][0] == frame.timestamp.iloc[1]
    assert rows[0][10] is False
    assert rows[-1][10] is True
