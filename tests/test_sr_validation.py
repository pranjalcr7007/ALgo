import pandas as pd
import pytest

from scripts.audit_sr_validation import block_intervals


def test_block_bootstrap_preserves_same_day_pairs_and_no_entry_days():
    dates = pd.bdate_range("2025-01-01", periods=40).date
    pairs = pd.DataFrame({"date": [dates[5], dates[5], dates[25], dates[25]],
                          "delta_bps": [-50., 50., -20., 20.]})
    intervals = block_intervals(pairs, dates, repetitions=100)
    assert len(intervals) == 3
    for row in intervals:
        assert row["mean_delta_bps"] == 0
        assert row["ci95_lower_bps"] == 0
        assert row["ci95_upper_bps"] == 0


def test_bootstrap_rejects_too_short_calendar():
    dates = pd.bdate_range("2025-01-01", periods=10).date
    pairs = pd.DataFrame({"date": [dates[0]], "delta_bps": [2.]})
    with pytest.raises(ValueError, match="20 session"):
        block_intervals(pairs, dates)
