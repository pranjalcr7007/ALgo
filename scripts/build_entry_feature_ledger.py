"""Build a point-in-time 15-minute entry-feature ledger for rule research."""
import argparse
import json
from pathlib import Path
import sys

import numpy as np
import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from nifty_strategy.config import load_config
from nifty_strategy.data import read_symbol
from nifty_strategy.indicators import rma
from nifty_strategy.strategy import TZ, resample_closed, signals


def rsi(close, period=14):
    change = close.diff()
    gain = rma(change.clip(lower=0), period)
    loss = rma((-change).clip(lower=0), period)
    relative = gain / loss.replace(0, np.nan)
    return 100 - 100 / (1 + relative)


def aligned_51_week_high(daily, index):
    weekly = daily.high.resample("W-FRI").max()
    reference = weekly.shift(1).rolling(51, min_periods=51).max()
    keys = index.tz_localize(None).to_period("W-FRI").end_time.normalize().tz_localize(TZ)
    return pd.Series(reference.reindex(keys).to_numpy(), index=index)


def sparse_table(values, reducer):
    tables = [np.asarray(values, dtype=float)]
    width = 2
    while width <= len(values):
        half = width // 2
        previous = tables[-1]
        tables.append(reducer(previous[:-half], previous[half:]))
        width *= 2
    return tables


def range_query(tables, left, right, reducer):
    output = np.full(len(left), np.nan)
    valid = (left >= 0) & (right >= left) & (right < len(tables[0]))
    if not valid.any():
        return output
    length = right[valid] - left[valid] + 1
    power = np.floor(np.log2(length)).astype(int)
    valid_positions = np.flatnonzero(valid)
    for level in np.unique(power):
        chosen = valid_positions[power == level]
        width = 1 << level
        output[chosen] = reducer(tables[level][left[chosen]], tables[level][right[chosen]-width+1])
    return output


def add_outcomes(frame, minutes, horizons, round_trip_cost_bps):
    entry_position = minutes.index.searchsorted(frame.index)
    valid_entry = entry_position < len(minutes)
    entry_open = np.full(len(frame), np.nan)
    entry_open[valid_entry] = minutes.open.to_numpy()[entry_position[valid_entry]]
    entry_time = pd.Series(pd.NaT, index=frame.index, dtype=f"datetime64[ns, {TZ}]")
    entry_time.loc[valid_entry] = minutes.index[entry_position[valid_entry]]
    frame["entry_time"] = entry_time
    frame["entry_open"] = entry_open

    dates = pd.Index(pd.unique(minutes.index.date))
    date_number = {date: number for number, date in enumerate(dates)}
    entry_date_number = np.array([date_number.get(stamp.date(), -1) if pd.notna(stamp) else -1
                                  for stamp in entry_time], dtype=int)
    minute_dates = np.asarray(minutes.index.date)
    session_end = np.array([np.flatnonzero(minute_dates == date)[-1] for date in dates], dtype=int)
    highs = sparse_table(minutes.high.to_numpy(), np.maximum)
    lows = sparse_table(minutes.low.to_numpy(), np.minimum)
    close_values = minutes.close.to_numpy()
    for horizon in horizons:
        exit_date_number = entry_date_number + horizon
        valid = valid_entry & (entry_date_number >= 0) & (exit_date_number < len(dates))
        right = np.full(len(frame), -1, dtype=int)
        right[valid] = session_end[exit_date_number[valid]]
        exit_close = np.full(len(frame), np.nan)
        exit_close[valid] = close_values[right[valid]]
        exit_time = pd.Series(pd.NaT, index=frame.index, dtype=f"datetime64[ns, {TZ}]")
        exit_time.loc[valid] = minutes.index[right[valid]] + pd.Timedelta(minutes=1)
        frame[f"exit_time_{horizon}d"] = exit_time
        frame[f"return_{horizon}d_net_bps"] = (exit_close / entry_open - 1) * 10_000 - round_trip_cost_bps
        best = range_query(highs, entry_position, right, np.maximum)
        worst = range_query(lows, entry_position, right, np.minimum)
        frame[f"mfe_{horizon}d_pct"] = (best / entry_open - 1) * 100
        frame[f"mae_{horizon}d_pct"] = (worst / entry_open - 1) * 100
    return frame


def build_features(minutes, cfg):
    result = signals(minutes, cfg).copy()
    bars = resample_closed(minutes, cfg.signal_minutes)
    daily = resample_closed(minutes, 375)
    result["rsi_14"] = rsi(bars.close)
    result["prior_20_bar_volume"] = bars.volume.shift(1).rolling(20, min_periods=20).mean()
    result["volume_ratio_20"] = bars.volume / result.prior_20_bar_volume
    result["signal_close_location"] = (result.close-result.low)/(result.high-result.low).replace(0, np.nan)
    result["donchian_20_high"] = bars.high.shift(1).rolling(20, min_periods=20).max()

    daily_sma = daily.close.rolling(50, min_periods=50).mean().rename("daily_sma_50")
    result["daily_sma_50"] = pd.merge_asof(result[["close"]], daily_sma, left_index=True,
                                            right_index=True, direction="backward").daily_sma_50
    previous_day = daily.high.copy()
    previous_day.index = previous_day.index.normalize() + pd.Timedelta(days=1)
    result["previous_day_high"] = pd.merge_asof(result[["close"]], previous_day.rename("previous_day_high"),
                                                 left_index=True, right_index=True).previous_day_high
    monthly = daily.high.groupby(daily.index.strftime("%Y-%m")).max()
    month_key = (result.index.tz_localize(None).to_period("M") - 1).astype(str)
    result["previous_month_high"] = monthly.reindex(month_key).to_numpy()
    result["previous_51_week_high"] = aligned_51_week_high(daily, result.index)
    result["distance_from_51_week_high_pct"] = (result.close/result.previous_51_week_high-1)*100

    result["rule_supertrend_cross"] = result.cross
    result["rule_hour_close_above_ema200"] = result.trend_close.gt(result.ema)
    result["rule_supertrend_line_positive"] = result.supertrend.gt(0)
    result["rule_supertrend_bullish"] = result.direction.eq(1)
    result["rule_di_positive_gt_negative"] = result.di_plus.gt(result.di_minus)
    result["rule_hour_close_gt_previous"] = result.trend_close.gt(result.previous_trend_close)
    result["rule_turnover_gt_1cr"] = result.turnover.gt(10_000_000)
    result["rule_turnover_gt_100cr"] = result.turnover.gt(1_000_000_000)
    result["rule_previous_day_high"] = result.close.ge(result.previous_day_high)
    result["rule_previous_month_high"] = result.close.ge(result.previous_month_high)
    result["rule_adx_ge_20"] = result.adx.ge(20)
    result["rule_di_gap_ge_5"] = (result.di_plus-result.di_minus).ge(5)
    result["rule_rising_hourly_ema"] = result.ema.gt(result.previous_ema)
    result["rule_close_in_top_30pct"] = result.signal_close_location.ge(.7)
    result["rule_donchian_20_breakout"] = result.close.gt(result.donchian_20_high)
    result["rule_rsi_55_to_70"] = result.rsi_14.between(55, 70, inclusive="both")
    result["rule_volume_spike_150pct"] = result.volume_ratio_20.ge(1.5)
    result["rule_daily_close_above_sma50"] = result.close.gt(result.daily_sma_50)
    result["rule_within_5pct_51_week_high"] = result.close.ge(result.previous_51_week_high*.95)
    result["rule_cross_51_week_high"] = (result.close > result.previous_51_week_high) & (result.close.shift() <= result.previous_51_week_high)
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--config", default="config/technical-only.json")
    parser.add_argument("--universe", default="config/nifty50-2026-09-25.csv")
    parser.add_argument("--data", default="data/canonical/stocks/minute")
    parser.add_argument("--start", default="2024-09-26")
    parser.add_argument("--end", default="2026-09-25")
    parser.add_argument("--horizons", default="1,5,10")
    parser.add_argument("--out", default="reports/nifty50-entry-feature-ledger-v1")
    args = parser.parse_args()
    cfg = load_config(args.config)
    universe = pd.read_csv(args.universe)
    horizons = [int(item) for item in args.horizons.split(",")]
    if not horizons or min(horizons) < 1:
        raise ValueError("Horizons must be positive session counts")
    out = Path(args.out)
    ledger = out / "ledger"
    ledger.mkdir(parents=True, exist_ok=True)
    start, end = pd.Timestamp(args.start, tz=TZ), pd.Timestamp(args.end, tz=TZ)+pd.Timedelta(days=1)
    cost_bps = 2*(cfg.slippage_bps+cfg.fee_bps_per_side)
    counts = []
    for symbol in universe.symbol:
        minutes = read_symbol(args.data, symbol, end=args.end)
        frame = build_features(minutes, cfg).loc[lambda x: (x.index >= start) & (x.index < end)].copy()
        frame = add_outcomes(frame, minutes, horizons, cost_bps)
        frame.insert(0, "symbol", symbol)
        frame.reset_index(names="signal_time").to_parquet(ledger/f"{symbol}.parquet", index=False)
        counts.append({"symbol": symbol, "rows": len(frame), "first": str(frame.index.min()), "last": str(frame.index.max())})
        print(f"Recorded {symbol}: {len(frame):,} bars", flush=True)
    pd.DataFrame(counts).to_csv(out/"coverage.csv", index=False)
    metadata = {"universe_file": args.universe, "universe_size": len(universe), "start": args.start,
                "end": args.end, "horizons_sessions": horizons, "round_trip_cost_bps": cost_bps,
                "entry_fill": "next observed minute open", "outcomes": "fixed later-session close plus minute-path MFE/MAE",
                "caveat": "Current Nifty 50 snapshot creates survivorship bias over historical dates."}
    (out/"metadata.json").write_text(json.dumps(metadata, indent=2))


if __name__ == "__main__":
    main()
