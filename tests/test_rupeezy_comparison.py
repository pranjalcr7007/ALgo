import pandas as pd

from scripts.compare_rupeezy_fyers import compare_frames, valid_frame


def test_matched_comparison_counts_coverage_and_price_volume_disagreement():
    index = pd.date_range('2023-05-02 09:15', periods=3, freq='min', tz='Asia/Kolkata')
    f = pd.DataFrame(dict(open=[10.,10.,10.], high=[11.,11.,11.], low=[9.,9.,9.],
                          close=[10.,10.,10.], volume=[5,5,5]), index=index)
    r = f.copy()
    r.loc[index[1], 'close'] = 10.5
    r.loc[index[1], 'volume'] = 0
    q = compare_frames(f.iloc[:2], r.iloc[1:])
    assert q['matched_rows'] == 1
    assert q['fyers_only_minutes'] == q['rupeezy_only_minutes'] == 1
    assert q['ohlc_over_10bps_rows'] == 1
    assert q['volume_equal_rows'] == 0


def test_invalid_and_duplicate_minutes_removed_without_filling():
    f = pd.DataFrame(dict(timestamp=pd.to_datetime(['2023-05-02 09:15+05:30']*2 + ['2023-05-02 09:16+05:30']),
        open=[10,10,10], high=[11,11,8], low=[9,9,9], close=[10,10,10], volume=[5,5,5]))
    clean, invalid, duplicate = valid_frame(f)
    assert clean.empty and invalid == 1 and duplicate == 2
