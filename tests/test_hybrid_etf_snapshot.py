import pandas as pd
import pytest
from scripts.build_hybrid_etf_snapshot import validated_fill


def test_gap_fill_requires_both_neighbor_price_scales():
    dates = pd.date_range('2024-08-26', periods=3)
    donor = pd.DataFrame({'open': 10., 'high': 11., 'low': 9., 'close': 10., 'volume': 100}, index=dates)
    yahoo = donor.drop(dates[1])
    assert len(validated_fill(yahoo, donor, dates[1])) == 1
    changed = donor.copy()
    changed.loc[dates[0], 'open'] = 100
    with pytest.raises(ValueError, match='scale'):
        validated_fill(yahoo, changed, dates[1])
    with pytest.raises(ValueError, match='donor candle'):
        validated_fill(yahoo, yahoo, dates[1])


def test_hybrid_snapshot_is_not_overridden_by_fyers_repair(tmp_path, monkeypatch):
    from scripts import backtest_qa_stretch as runner
    folder = tmp_path / 'etf-evidence' / 'MIDSELIETF'
    folder.mkdir(parents=True)
    (folder / 'daily.csv').touch()
    monkeypatch.setattr(runner, 'REPAIR', tmp_path)
    assert len(runner.etf_repair_evidence('MIDSELIETF', 'FYERS')) == 1
    assert runner.etf_repair_evidence('MIDSELIETF', 'Yahoo daily primary + validated FYERS donor dates') == []
