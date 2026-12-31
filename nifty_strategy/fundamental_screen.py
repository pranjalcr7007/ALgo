"""Point-in-time quarterly entry gates for the technical swing strategy."""

import json
from pathlib import Path

import numpy as np
import pandas as pd

from .strategy import TZ, resample_closed


SCREENS = ("none", "profitable", "profit_growth", "quality_reversion")


def load_quarters(path, statement_scope="Non-Consolidated"):
    frame = pd.read_csv(path)
    filings = "published_at" in frame
    required = ({"symbol", "quarter_end", "published_at", "statement_scope", "revenue_cr", "net_profit_cr"}
                if filings else {"symbol", "quarter", "sales", "net_profit", "available_date"})
    if not required.issubset(frame.columns):
        raise ValueError(f"Historical quarters missing columns: {sorted(required - set(frame))}")
    frame = frame.copy()
    if filings:
        frame = frame.loc[frame.statement_scope.eq(statement_scope)].copy()
        frame["quarter_end"] = pd.to_datetime(frame.quarter_end, errors="coerce")
        frame["available_date"] = pd.to_datetime(frame.published_at, errors="coerce", utc=True).dt.tz_convert(TZ).dt.as_unit("ns")
        frame = frame.rename(columns={"revenue_cr": "sales", "net_profit_cr": "net_profit"})
        frame["quarter"] = frame.quarter_end.dt.strftime("%b %Y")
    else:
        frame["quarter_end"] = pd.to_datetime(frame.quarter, format="%b %Y", errors="coerce") + pd.offsets.MonthEnd(0)
        frame["available_date"] = pd.to_datetime(frame.available_date, errors="coerce").dt.tz_localize(TZ)
    if frame.quarter_end.isna().any() or frame.available_date.isna().any():
        raise ValueError("Invalid historical quarter or availability date")
    if (frame.available_date.dt.tz_localize(None) < frame.quarter_end).any():
        raise ValueError("A quarter is available before it ended")
    if not filings and frame.duplicated(["symbol", "quarter"]).any():
        raise ValueError("Duplicate historical symbol-quarter")
    for column in ("sales", "net_profit"):
        frame[column] = pd.to_numeric(frame[column], errors="coerce")
    frame["period"] = frame.quarter_end.dt.to_period("Q-DEC")
    return frame


def quarterly_eligibility(quarters):
    """Re-evaluate the latest quarter after every published filing or revision."""
    rows = quarters.sort_values("available_date")
    if rows.available_date.dt.tz is None:
        rows = rows.assign(available_date=rows.available_date.dt.tz_localize(TZ))
    by_period = {}
    evaluated = []
    for available_date, new_rows in rows.groupby("available_date", sort=True):
        for row in new_rows.itertuples(index=False):
            by_period[row.period] = row
        latest = max(by_period)
        row = by_period[latest]
        recent = [by_period.get(latest - step) for step in range(4)]
        prior_year = by_period.get(latest - 4)
        recent_history = all(r is not None and pd.notna(r.net_profit) and np.isfinite(r.net_profit)
                             for r in recent)
        history = all(r is not None and pd.notna(r.sales) and pd.notna(r.net_profit)
                      and np.isfinite(r.sales) and np.isfinite(r.net_profit)
                      for r in [*recent, prior_year])
        profitable = all(
            r is not None and pd.notna(r.net_profit) and np.isfinite(r.net_profit) and r.net_profit > 0
            for r in recent
        )
        growth = (
            profitable and prior_year is not None
            and all(pd.notna(v) and np.isfinite(v) for v in
                    (row.sales, prior_year.sales, row.net_profit, prior_year.net_profit))
            and prior_year.sales > 0 and prior_year.net_profit > 0
            and row.sales > prior_year.sales and row.net_profit > prior_year.net_profit
        )
        evaluated.append({"available_date": available_date, "quarter": row.quarter,
                          "has_recent_history": recent_history, "has_history": history,
                          "profitable": profitable, "profit_growth": growth})
    return pd.DataFrame(evaluated)


def price_scale_starts(path):
    """First day of each listed stock's history that is on today's price scale."""
    return {k: pd.Timestamp(v, tz=TZ) for k, v in json.loads(Path(path).read_text())["starts"].items()}


def daily_highs(minutes, least_minutes):
    """Daily highs of sessions with at least this many one-minute candles."""
    days = minutes.index.tz_convert(TZ).tz_localize(None).as_unit("ns").asi8//86_400_000_000_000
    grouped = pd.Series(minutes.high.to_numpy()).groupby(days)
    highs = grouped.max()[grouped.size() >= least_minutes]
    highs.index = pd.to_datetime(highs.index.to_numpy()*86_400_000_000_000).tz_localize(TZ).as_unit("ns")
    return highs


def apply_screen(decisions, minutes, quarters, screen, min_discount=.15, max_discount=.40,
                 max_age_days=None, *, resampler=None, reference_minutes=None):
    """`reference_minutes` lets sessions with a few missing candles count towards the price reference.

    Many stocks have had no candles in the last 15 minutes since NSE's closing auction began,
    so a one-year live history can hold fewer than 200 full sessions.
    """
    if screen not in SCREENS:
        raise ValueError(f"Unknown fundamental screen: {screen}")
    result = decisions.copy()
    if screen == "none":
        return result
    if not 0 <= min_discount < max_discount < 1:
        raise ValueError("Discount bounds must satisfy 0 <= minimum < maximum < 1")
    if quarters is None or quarters.empty:
        result["entry_fundamental_ok"] = True
        result["entry_fundamental_status"] = "skipped_missing"
        result["entry_fundamental_quarter"] = pd.NA
        result["entry_discount_from_high"] = np.nan
        return result
    result.index = result.index.as_unit("ns")

    eligible = quarterly_eligibility(quarters)
    eligible = eligible.set_index("available_date")
    eligible.index = eligible.index.as_unit("ns")
    aligned = pd.merge_asof(result[["close"]], eligible, left_index=True,
                            right_index=True, direction="backward",
                            tolerance=pd.Timedelta(days=max_age_days) if max_age_days is not None else None)
    history_column = "has_recent_history" if screen == "profitable" else "has_history"
    evaluable = aligned[history_column].fillna(False).astype(bool)
    financial_ok = aligned["profitable"].fillna(False).astype(bool)
    if screen in ("profit_growth", "quality_reversion"):
        financial_ok &= aligned["profit_growth"].fillna(False).astype(bool)
    gate = pd.Series(True, index=result.index)
    gate.loc[evaluable] = financial_ok.loc[evaluable]
    status = pd.Series("skipped_missing", index=result.index)
    status.loc[evaluable] = "approved"

    result["entry_fundamental_quarter"] = aligned["quarter"]
    result["entry_discount_from_high"] = np.nan
    if screen == "quality_reversion":
        # The signal's reference uses only fully completed earlier sessions.
        if reference_minutes is None:
            daily = resampler(375) if resampler is not None else resample_closed(minutes, 375)
            reference = daily.high.shift(1).rolling(252, min_periods=200).max()
            reference.index = reference.index.normalize().as_unit("ns")
        else:
            reference = daily_highs(minutes, reference_minutes).rolling(252, min_periods=200).max()
        dates = pd.DatetimeIndex(result.index.normalize(), name="date")
        dated = pd.DataFrame(index=dates)
        prior_high = pd.merge_asof(dated, reference.rename("prior_high"),
                                   left_index=True, right_index=True, direction="backward",
                                   allow_exact_matches=reference_minutes is None)
        discount = 1 - result.close.to_numpy() / prior_high.prior_high.to_numpy()
        result["entry_discount_from_high"] = discount
        discount = pd.Series(discount, index=result.index)
        has_price_reference = discount.notna()
        gate.loc[evaluable & has_price_reference] &= discount.between(min_discount, max_discount)
        gate.loc[evaluable & ~has_price_reference] = False
    status.loc[evaluable & ~gate] = "rejected"
    result["entry_fundamental_ok"] = gate
    result["entry_fundamental_status"] = status
    result["buy"] = result.buy & gate
    return result
