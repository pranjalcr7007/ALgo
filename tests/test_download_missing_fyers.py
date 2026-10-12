import pandas as pd

from scripts.download_missing_fyers import missing_ranges


def test_missing_ranges_merges_overlapping_coverage():
    date = pd.Timestamp
    covered = [(date("2024-01-04"), date("2024-01-07")),
               (date("2024-01-06"), date("2024-01-09")),
               (date("2024-01-12"), date("2024-02-01"))]
    assert list(missing_ranges(date("2024-01-01"), date("2024-01-15"), covered)) == [
        (date("2024-01-01"), date("2024-01-03")),
        (date("2024-01-10"), date("2024-01-11")),
    ]


def test_missing_ranges_empty_and_full_coverage():
    start, end = pd.Timestamp("2023-05-01"), pd.Timestamp("2024-11-30")
    assert list(missing_ranges(start, end, [])) == [(start, end)]
    assert list(missing_ranges(start, end, [(start, end)])) == []
