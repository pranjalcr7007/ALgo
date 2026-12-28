import pandas as pd

from scripts.build_indianmarkets_canonical import IST, collapse_near_duplicates, correct


def bars(day, count=2, price=100.0, volume=10):
    index = pd.date_range(f'{day} 09:15', periods=count, freq='min', tz=IST, name='timestamp')
    return pd.DataFrame(dict(open=price, high=price, low=price, close=price, volume=volume), index=index)


def test_rounding_duplicates_collapse_but_real_conflicts_stay():
    first = bars('2025-01-01').reset_index()
    second = first.copy()
    second.loc[0, 'open'] = 99.95
    second.loc[1, 'close'] = 90.0
    result = collapse_near_duplicates(pd.concat([first, second]))
    assert result.timestamp.value_counts().sort_index().tolist() == [1, 2]
    assert result.open.iloc[0] == 100.0


def test_split_rescales_only_earlier_bars():
    frame = pd.concat([bars('2025-01-01'), bars('2025-01-02', price=50.0, volume=20)])
    kept, removed = correct(frame, 'X', dict(excluded={}, adjustments={'X': [['2025-01-02', 2]]}))
    assert removed.empty
    assert kept.close.eq(50).all() and kept.volume.eq(20).all()


def test_mock_weekend_and_listed_days_are_removed():
    frame = pd.concat([bars('2025-02-01', 375), bars('2025-11-08', 87), bars('2025-11-10'), bars('2025-11-11')])
    kept, removed = correct(frame, 'X', dict(excluded={'X': [['2025-11-10', '2025-11-10']]}, adjustments={}))
    assert sorted({str(d) for d in kept.index.date}) == ['2025-02-01', '2025-11-11']
    assert removed._reason.value_counts().to_dict() == {'short_weekend_session': 87, 'wrong_price_basis': 2}
