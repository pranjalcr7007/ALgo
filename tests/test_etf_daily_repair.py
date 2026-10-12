import importlib.util
from pathlib import Path

import pandas as pd

spec=importlib.util.spec_from_file_location('repair',Path(__file__).parents[1]/'scripts/repair_etf_daily.py')
repair=importlib.util.module_from_spec(spec)
spec.loader.exec_module(repair)


def test_empty_provider_response_is_safe():
    frame=pd.DataFrame(columns=repair.COLS)
    assert not repair.bad_rows(frame).any()
    result=repair.audit(frame,pd.DatetimeIndex(['2024-01-02']),pd.Timestamp('2024-01-02'))
    assert result['missing_count']==1


def test_invalid_price_is_not_counted_as_coverage():
    frame=pd.DataFrame([dict(date=pd.Timestamp('2024-01-02'),open=100,high=90,low=80,close=100,volume=10)])
    result=repair.audit(frame,pd.DatetimeIndex(['2024-01-02']),pd.Timestamp('2024-01-02'))
    assert result['invalid_rows']==1
    assert result['missing_count']==1


def test_zero_volume_is_a_warning_not_price_corruption():
    frame=pd.DataFrame([dict(date=pd.Timestamp('2024-01-02'),open=100,high=100,low=100,close=100,volume=0)])
    result=repair.audit(frame,pd.DatetimeIndex(['2024-01-02']),pd.Timestamp('2024-01-02'))
    assert result['zero_volume_rows']==1
    assert result['invalid_rows']==0
    assert result['missing_count']==0
