import numpy as np
import pandas as pd
from .indicators import rma, trend_indicators

TZ = "Asia/Kolkata"
OHLCV = ["open", "high", "low", "close", "volume"]


def validate_minutes(frame):
    frame = frame.copy()
    if "timestamp" in frame:
        frame = frame.set_index("timestamp")
    parsed = pd.DatetimeIndex(pd.to_datetime(frame.index))
    if parsed.tz is None:
        raise ValueError("Candle timestamps must include a timezone, e.g. +05:30")
    frame.index = parsed.tz_convert(TZ)
    frame.index.name = "timestamp"
    if frame.index.has_duplicates:
        raise ValueError("Duplicate candle timestamps")
    frame = frame.sort_index()[OHLCV].astype(float)
    if not np.isfinite(frame.to_numpy()).all():
        raise ValueError("Non-finite OHLCV data")
    if (frame[OHLCV[:4]] <= 0).any().any() or (frame.volume < 0).any():
        raise ValueError("Prices must be positive and volume nonnegative")
    if ((frame.high < frame[["open", "close", "low"]].max(axis=1)) |
        (frame.low > frame[["open", "close", "high"]].min(axis=1))).any():
        raise ValueError("Invalid candle price bounds")
    mins = frame.index.hour*60 + frame.index.minute
    if ((mins < 555) | (mins >= 930) | (frame.index.second != 0)).any():
        raise ValueError("Expected minute-start timestamps during 09:15–15:29 IST")
    return frame


def resample_closed(minutes, interval, asof=None):
    """Session anchored; reject incomplete bins, including missing source minutes.

    Final shortened session bar is included only when all its minutes exist.
    Input timestamps are starts; output timestamps are availability/close times.
    """
    idx = minutes.index.tz_convert(TZ)
    # Integer arithmetic avoids repeated timezone/unit conversions over minute
    # history. Session anchoring and final shortened-bin semantics are unchanged.
    minute_ns = 60_000_000_000
    offset = idx.hour * 60 + idx.minute - 555
    slot = np.asarray(offset // interval)
    expected = np.minimum(interval, 375-slot*interval)
    remaining = np.minimum((slot+1)*interval, 375)-offset
    epoch = idx.as_unit('ns').asi8
    ends = pd.to_datetime(epoch - epoch % minute_ns + np.asarray(remaining,dtype=np.int64)*minute_ns,
                          utc=True).tz_convert(TZ)
    grouped = minutes.groupby(ends)
    out = grouped.agg({"open":"first", "high":"max", "low":"min", "close":"last", "volume":"sum"})
    expected_by_end = pd.Series(expected, index=ends).groupby(level=0).first()
    out = out[grouped.size().eq(expected_by_end)]
    if asof is not None:
        out = out.loc[out.index <= pd.Timestamp(asof).tz_convert(TZ)]
    out.index.name = "timestamp"
    return out


FUND_FIELDS = ["net_profit", "operating_cash_flow", "roa", "previous_roa",
               "unsecured_loans", "previous_unsecured_loans", "current_ratio", "previous_current_ratio",
               "gross_margin", "previous_gross_margin", "asset_turnover", "previous_asset_turnover",
               "shares", "previous_shares"]


def fundamental_scores(records, cfg):
    required = [f for f in FUND_FIELDS if f != "previous_shares" or cfg.shares_rule != "literal_self_equality"]
    absent = set(required) - set(records.columns)
    if absent:
        raise ValueError(f"Missing fundamental columns: {sorted(absent)}")
    r = records.copy()
    r[required] = r[required].apply(pd.to_numeric, errors="raise")
    valid = np.isfinite(r[required]).all(axis=1)
    shares = r.shares.eq(r.shares)
    if cfg.shares_rule == "unchanged_yoy":
        shares = r.shares.eq(r.previous_shares)
    elif cfg.shares_rule == "no_dilution":
        shares = r.shares.le(r.previous_shares)
    rules = [r.net_profit.gt(0), r.operating_cash_flow.gt(0), r.roa.gt(r.previous_roa),
             r.unsecured_loans.lt(r.previous_unsecured_loans), r.current_ratio.gt(r.previous_current_ratio),
             r.gross_margin.gt(r.previous_gross_margin), r.asset_turnover.gt(r.previous_asset_turnover),
             shares, r.operating_cash_flow.gt(r.net_profit)]
    return sum(x.astype(int) for x in rules).where(valid)


def signals(minutes, cfg, fundamentals=None, membership=None, asof=None, quarterly=None, *, resampler=None):
    bars = resampler or (lambda interval, asof=None: resample_closed(minutes, interval, asof))
    low = bars(cfg.signal_minutes, asof).copy()
    change = low.close.diff()
    average_gain = rma(change.clip(lower=0), cfg.rsi_period)
    average_loss = rma((-change).clip(lower=0), cfg.rsi_period)
    low["rsi"] = 100 - 100/(1 + average_gain/average_loss.replace(0, np.nan))
    # Exclude the signal candle itself from the breakout reference.
    low["donchian_entry_high"] = low.high.shift(1).rolling(cfg.donchian_entry_period).max() if cfg.donchian_entry_period else np.nan
    high = trend_indicators(bars(cfg.trend_minutes, asof), cfg)
    # Never forward-fill an hourly candle before its close.
    result = pd.merge_asof(low, high, left_index=True, right_index=True, direction="backward")
    result["cross"] = (result.close > result.supertrend) & (result.close.shift() <= result.supertrend.shift())
    result["trend_ok"] = ((result.trend_close > result.ema) & (result.di_plus > result.di_minus) &
                          (result.trend_close > result.previous_trend_close) & (result.turnover > cfg.min_turnover))
    st_ok = result.supertrend.gt(0) if cfg.supertrend_filter == "positive_line" else result.direction.eq(1)
    result["score"] = np.nan
    if cfg.fundamentals_enabled:
        if fundamentals is None or fundamentals.empty:
            raise ValueError("Dated fundamental records required; explicitly disable fundamentals for technical-only research")
        f = fundamentals.copy()
        publication = pd.DatetimeIndex(pd.to_datetime(f.published_at))
        if publication.tz is None:
            raise ValueError("Fundamental publication timestamps must include a timezone")
        f["published_at"] = publication.tz_convert(TZ)
        if f.published_at.duplicated().any():
            raise ValueError("Duplicate fundamental publication timestamps")
        f["score"] = fundamental_scores(f, cfg)
        f = f.sort_values("published_at").set_index("published_at")
        score = pd.merge_asof(result[["close"]], f[["score"]], left_index=True, right_index=True,
                              direction="backward", tolerance=pd.Timedelta(days=cfg.fundamental_max_age_days))
        result["score"] = score.score
        fundamental_ok = result.score.ge(cfg.fundamental_min_score)
    else:
        fundamental_ok = pd.Series(True, index=result.index)
    breakout_ok = pd.Series(True, index=result.index)
    if cfg.previous_day_high or cfg.previous_month_high or cfg.previous_51_week_high:
        # Only use complete regular sessions for optional breakout references.
        daily = bars(375, asof)
        if cfg.previous_day_high:
            ref = daily.high.copy()
            ref.index = ref.index.normalize() + pd.Timedelta(days=1)
            aligned = pd.merge_asof(result[["close"]], ref.rename("ref"), left_index=True, right_index=True)
            breakout_ok &= result.close.ge(aligned.ref)
        if cfg.previous_month_high:
            monthly = daily.high.groupby(daily.index.strftime("%Y-%m")).max()
            key = (result.index.tz_localize(None).to_period("M") - 1).astype(str)
            breakout_ok &= result.close.ge(pd.Series(monthly.reindex(key).to_numpy(), index=result.index))
        if cfg.previous_51_week_high:
            # Label each signal with its Friday-ended calendar week. The reference
            # uses only the preceding 51 fully completed weeks.
            weekly = daily.high.resample("W-FRI").max()
            reference = weekly.shift(1).rolling(51, min_periods=51).max()
            week_key = result.index.tz_localize(None).to_period("W-FRI").end_time.normalize().tz_localize(TZ)
            result["previous_51_week_high"] = pd.Series(reference.reindex(week_key).to_numpy(), index=result.index)
            crossed = (result.close > result.previous_51_week_high) & (result.close.shift() <= result.previous_51_week_high)
            breakout_ok &= crossed
    member_ok = pd.Series(True, index=result.index)
    if membership is not None:
        member_ok[:] = False
        for row in membership.itertuples():
            start = pd.Timestamp(row.effective_from).tz_localize(TZ)
            end = pd.Timestamp(row.effective_to).tz_localize(TZ) if pd.notna(row.effective_to) else pd.Timestamp.max.tz_localize("UTC").tz_convert(TZ)
            member_ok |= (result.index >= start) & (result.index < end)
    result["entry_adx_ok"] = result.adx.ge(cfg.min_adx) if cfg.min_adx > 0 else True
    result["entry_di_gap_ok"] = (result.di_plus-result.di_minus).ge(cfg.min_di_gap) if cfg.min_di_gap > 0 else True
    result["entry_ema_slope_ok"] = result.ema.gt(result.previous_ema) if cfg.require_rising_ema else True
    span = (result.high-result.low).replace(0, np.nan)
    result["signal_close_location"] = (result.close-result.low)/span
    result["entry_close_location_ok"] = result.signal_close_location.ge(cfg.min_signal_close_location) if cfg.min_signal_close_location > 0 else True
    result["entry_quality_ok"] = result[["entry_adx_ok", "entry_di_gap_ok", "entry_ema_slope_ok", "entry_close_location_ok"]].all(axis=1)
    result["entry_donchian_ok"] = result.close.gt(result.donchian_entry_high) if cfg.donchian_entry_period else True
    result["entry_51_week_high_ok"] = breakout_ok if cfg.previous_51_week_high else True
    result["entry_calendar_ok"] = result.index.dayofweek < 5 if cfg.weekday_entries_only else True
    if cfg.entry_rule_set == "rsi_supertrend_turnover":
        result["buy"] = (result.cross & result.rsi.between(cfg.rsi_min, cfg.rsi_max, inclusive="both") &
                         result.turnover.gt(cfg.min_turnover) & st_ok & member_ok & result.entry_calendar_ok)
    else:
        result["buy"] = (result.cross & result.trend_ok & st_ok & fundamental_ok & breakout_ok &
                         member_ok & result.entry_quality_ok & result.entry_donchian_ok & result.entry_calendar_ok)
    if not cfg.trend_exit:
        result["exit"] = False
    elif cfg.trend_exit_condition == "signal_close_below_supertrend":
        result["exit"] = result.close < result.supertrend
    elif cfg.trend_exit_condition == "rsi_below_50":
        result["exit"] = result.rsi < 50
    else:
        result["exit"] = result.trend_close < result.supertrend
    if cfg.fundamental_screen != "none":
        if quarterly is None:
            raise ValueError("Quarterly records required for the configured fundamental screen")
        from .fundamental_screen import apply_screen
        result = apply_screen(result, minutes, quarterly, cfg.fundamental_screen,
                              max_age_days=cfg.fundamental_max_age_days)
    return result
