import pytest

from scripts.backtest_zerodha_2021_2026 import ResearchRateZerodhaCosts


def test_research_rate_keeps_principal_validation():
    broker = ResearchRateZerodhaCosts({'ABC'}, {'ABC': .25}, .10)
    assert broker.daily_rate(100000) == pytest.approx(.10 / 365)
    with pytest.raises(ValueError):
        broker.daily_rate(-1)
    assert broker.margins['ABC'] == .25
