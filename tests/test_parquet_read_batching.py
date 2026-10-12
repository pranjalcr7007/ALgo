import numpy as np
import pandas as pd
import pytest

from nifty_strategy.sr_backtest import SR_COLUMNS
from scripts.research_sr_exits import parquet_rows


@pytest.mark.parametrize('clipped', [False, True])
@pytest.mark.parametrize('batch', [2, 8])
def test_batching_preserves_every_event(tmp_path, clipped, batch):
    timestamps = pd.date_range('2021-01-01 09:15', periods=13, freq='min', tz='Asia/Kolkata')
    frame = pd.DataFrame({c: np.arange(13, dtype=float) for c in SR_COLUMNS if c != 'timestamp'})
    frame['timestamp'] = timestamps
    for c in ('buy', 'exit', 'last'):
        frame[c] = False
    frame.loc[[2, 7], 'buy'] = True
    frame.loc[12, 'last'] = True
    frame['hour_close'] = np.nan
    path = tmp_path/'ABC.parquet'
    frame[SR_COLUMNS].to_parquet(path, row_group_size=2, index=False)
    bounds = (timestamps[3], timestamps[11]) if clipped else (None, None)
    reference = pd.DataFrame(list(parquet_rows(path, *bounds)), columns=SR_COLUMNS)
    actual = pd.DataFrame(list(parquet_rows(path, *bounds, read_batch_groups=batch)), columns=SR_COLUMNS)
    pd.testing.assert_frame_equal(actual, reference)


def test_batching_rejects_zero(tmp_path):
    with pytest.raises(ValueError, match='positive integer'):
        list(parquet_rows(tmp_path/'unused.parquet', read_batch_groups=0))
