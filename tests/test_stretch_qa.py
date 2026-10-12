import pandas as pd

from scripts.qa_stretch_inputs import invalid_count, price_flags


def sample():
    return pd.DataFrame(dict(open=[100., 102.], high=[105., 106.], low=[99., 101.],
                             close=[103., 104.], volume=[10., 20.]),
                        index=pd.date_range('2023-05-02 09:15', periods=2, freq='D', tz='Asia/Kolkata'))


def test_normal_prices_pass():
    assert invalid_count(sample()) == 0
    assert price_flags(sample()).empty


def test_price_halving_flagged_without_adjusting_values():
    frame = sample()
    frame.iloc[1, :4] /= 2
    flags = price_flags(frame)
    assert len(flags) == 1
    assert frame.open.iloc[1] == 51


def test_bad_price_bounds_rejected():
    frame = sample()
    frame.loc[frame.index[0], 'high'] = 90
    assert invalid_count(frame) == 1
