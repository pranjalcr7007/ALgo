import numpy as np
import pandas as pd

from nifty_strategy.fundamental_screen import apply_screen, load_quarters, quarterly_eligibility


def quarters():
    frame = pd.DataFrame(
        {"symbol": ["TEST"] * 6,
         "quarter": ["Jun 2023", "Sep 2023", "Dec 2023", "Mar 2024", "Jun 2024", "Sep 2024"],
         "sales": [100, 110, 120, 130, 120, 130],
         "net_profit": [10, 11, 12, 13, 14, 15],
         "available_date": ["2023-08-29", "2023-11-29", "2024-02-29",
                            "2024-05-30", "2024-08-29", "2024-11-29"]}
    )
    frame["quarter_end"] = pd.to_datetime(frame.quarter, format="%b %Y") + pd.offsets.MonthEnd(0)
    frame["available_date"] = pd.to_datetime(frame.available_date)
    frame["period"] = frame.quarter_end.dt.to_period("Q-DEC")
    return frame


def test_quarterly_gates_require_consecutive_history_and_yoy_growth():
    eligible = quarterly_eligibility(quarters())
    assert eligible.profitable.tolist() == [False, False, False, True, True, True]
    assert eligible.profit_growth.tolist() == [False, False, False, False, True, True]
    changed = quarters().copy()
    changed.loc[changed.quarter.eq("Dec 2023"), "net_profit"] = -1
    eligible = quarterly_eligibility(changed)
    assert eligible.profitable.tolist() == [False, False, False, False, False, False]


def test_screen_cannot_use_future_quarter():
    index = pd.DatetimeIndex(["2024-08-28 15:15", "2024-08-29 09:30",
                              "2024-08-29 15:15"], tz="Asia/Kolkata")
    decisions = pd.DataFrame({"close": [100., 100., 100.], "buy": [True] * 3}, index=index)
    result = apply_screen(decisions, pd.DataFrame(), quarters(), "profit_growth")
    assert result.buy.tolist() == [True, True, True]
    assert result.entry_fundamental_status.iloc[0] == "skipped_missing"
    assert result.entry_fundamental_quarter.iloc[0] == "Mar 2024"
    assert result.entry_fundamental_quarter.iloc[1] == "Jun 2024"


def test_missing_incomplete_and_stale_fundamentals_do_not_veto_entries():
    index = pd.DatetimeIndex(["2023-08-28 15:15", "2023-11-30 15:15",
                              "2024-08-30 15:15", "2025-08-30 15:15"], tz="Asia/Kolkata")
    decisions = pd.DataFrame({"close": [100.] * 4, "buy": [True] * 4}, index=index)
    result = apply_screen(decisions, pd.DataFrame(), quarters(), "profit_growth", max_age_days=180)
    assert result.buy.tolist() == [True, True, True, True]
    assert result.entry_fundamental_status.tolist() == ["skipped_missing", "skipped_missing",
                                                        "approved", "skipped_missing"]
    missing_symbol = apply_screen(decisions, pd.DataFrame(), pd.DataFrame(), "profit_growth")
    assert missing_symbol.buy.all()
    assert missing_symbol.entry_fundamental_status.eq("skipped_missing").all()


def test_complete_but_bad_fundamentals_veto_entry():
    changed = quarters().copy()
    changed.loc[changed.quarter.eq("Jun 2024"), "sales"] = 90
    when = pd.DatetimeIndex(["2024-08-30 15:15"], tz="Asia/Kolkata")
    decisions = pd.DataFrame({"close": [100.], "buy": [True]}, index=when)
    result = apply_screen(decisions, pd.DataFrame(), changed, "profit_growth")
    assert not result.buy.iloc[0]
    assert result.entry_fundamental_status.iloc[0] == "rejected"


def test_correction_uses_prior_completed_sessions():
    days = pd.bdate_range("2024-01-01", periods=210)
    index = pd.DatetimeIndex(
        [t for day in days for t in pd.date_range(f"{day.date()} 09:15", periods=375,
                                               freq="min", tz="Asia/Kolkata")], name="timestamp"
    )
    minutes = pd.DataFrame({"open": 100., "high": 100., "low": 100.,
                            "close": 100., "volume": 1000.}, index=index)
    signal_time = days[-1].strftime("%Y-%m-%d") + " 15:30"
    signal_index = pd.DatetimeIndex([signal_time], tz="Asia/Kolkata")
    decisions = pd.DataFrame({"close": [80.], "buy": [True]}, index=signal_index)
    result = apply_screen(decisions, minutes, quarters(), "quality_reversion")
    assert result.buy.iloc[0]
    assert np.isclose(result.entry_discount_from_high.iloc[0], .20)


def test_missing_price_history_does_not_bypass_evaluable_fundamentals():
    day = pd.Timestamp("2024-08-30")
    index = pd.date_range(f"{day.date()} 09:15", periods=375, freq="min", tz="Asia/Kolkata")
    minutes = pd.DataFrame({"open": 100., "high": 100., "low": 100.,
                            "close": 100., "volume": 1000.}, index=index)
    decisions = pd.DataFrame({"close": [80.], "buy": [True]},
                             index=pd.DatetimeIndex(["2024-08-30 15:30"], tz="Asia/Kolkata"))
    result = apply_screen(decisions, minutes, quarters(), "quality_reversion")
    assert not result.buy.iloc[0]
    assert result.entry_fundamental_status.iloc[0] == "rejected"


def test_load_quarters_rejects_future_or_duplicate_reports(tmp_path):
    frame = quarters().drop(columns=["quarter_end", "period"])
    frame.loc[0, "available_date"] = "2023-05-01"
    path = tmp_path / "quarters.csv"
    frame.to_csv(path, index=False)
    try:
        load_quarters(path)
    except ValueError as exc:
        assert "before it ended" in str(exc)
    else:
        raise AssertionError("Accepted a prematurely available quarter")


def test_filing_timestamp_and_revision_change_eligibility_as_of_publication(tmp_path):
    frame = quarters().drop(columns=["available_date", "period", "quarter"])
    frame["published_at"] = ["2023-08-29 15:00:00+05:30", "2023-11-29 15:00:00+05:30",
                             "2024-02-29 15:00:00+05:30", "2024-05-30 15:00:00+05:30",
                             "2024-08-29 15:00:00+05:30", "2024-11-29 15:00:00+05:30"]
    frame["statement_scope"] = "Non-Consolidated"
    frame = frame.rename(columns={"sales": "revenue_cr", "net_profit": "net_profit_cr"})
    revision = frame.loc[frame.quarter_end.eq(pd.Timestamp("2023-12-31"))].copy()
    revision["net_profit_cr"] = -1
    revision["published_at"] = "2024-08-29 15:10:00+05:30"
    frame = pd.concat([frame, revision], ignore_index=True)
    path = tmp_path / "filings.csv"
    frame.to_csv(path, index=False)
    loaded = load_quarters(path)
    index = pd.DatetimeIndex(["2024-08-29 15:00", "2024-08-29 15:05",
                              "2024-08-29 15:15"], tz="Asia/Kolkata")
    decisions = pd.DataFrame({"close": [100.] * 3, "buy": [True] * 3}, index=index)
    screened = apply_screen(decisions, pd.DataFrame(), loaded, "profit_growth")
    assert screened.buy.tolist() == [True, True, False]
    assert quarterly_eligibility(loaded).has_history.iloc[-1]


def test_live_reference_counts_sessions_without_a_closing_quarter_hour():
    days = pd.bdate_range("2023-01-02", periods=203, tz="Asia/Kolkata")
    frames = []
    for n, day in enumerate(days):
        index = pd.date_range(day + pd.Timedelta(hours=9, minutes=15), periods=375 if n < 100 else 360, freq="min")
        frames.append(pd.DataFrame(dict(open=80., high=100. if n < 202 else 500., low=79., close=80., volume=10), index=index))
    frames[201]["high"] = 110.  # The session just before the decision counts; the decision's own never does.
    minutes = pd.concat(frames)
    decisions = pd.DataFrame(dict(close=[88.], buy=[True]), index=minutes.index[-1:])
    published = quarters()
    published["available_date"] = days[-1] - pd.Timedelta(days=1)
    strict = apply_screen(decisions, minutes, published, "quality_reversion").iloc[0]
    live = apply_screen(decisions, minutes, published, "quality_reversion", reference_minutes=300).iloc[0]
    assert pd.isna(strict.entry_discount_from_high) and not strict.buy
    assert abs(live.entry_discount_from_high-.2) < 1e-9 and live.entry_fundamental_status == "approved" and live.buy


def test_live_check_ignores_prices_on_an_older_scale(monkeypatch):
    from pathlib import Path
    from nifty_strategy.fundamental_screen import price_scale_starts
    import nifty_strategy.live_signals as live
    from tests.test_live_signals import engine, minutes
    starts = price_scale_starts(Path(__file__).resolve().parents[1]/"config/price-scale-starts.json")
    assert starts["KOTAKBANK"] == pd.Timestamp("2025-12-22", tz="Asia/Kolkata")
    data, seen = minutes(), []
    def screen(rows, history, *args, **options):
        seen.append((history.index[0], options["reference_minutes"]))
        return apply_screen(rows, history, *args, **options)
    monkeypatch.setattr(live, "apply_screen", screen)
    since, now = pd.Timestamp("2026-09-07", tz="Asia/Kolkata"), pd.Timestamp("2026-09-08 10:15:02", tz="Asia/Kolkata")
    runner = engine()
    runner.swing("TEST", data, now)
    runner.price_scale_starts = {"TEST": since}
    runner.swing("TEST", data, now)
    assert seen[0][0] == data.index[0] and seen[1][0] >= since and seen[1][1] == 300
