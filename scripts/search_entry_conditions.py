"""Rank entry-filter combinations by out-of-sample-like forward-return labels.

This is a signal-research tool, not a portfolio backtest. It deliberately keeps
position sizing, stops, targets and capital allocation out of the measurement so
that each condition can be evaluated on the same base entries.
"""
import argparse
from itertools import combinations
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
    gain, loss = rma(change.clip(lower=0), period), rma((-change).clip(lower=0), period)
    return 100 - 100 / (1 + gain / loss.replace(0, np.nan))


def weekly_51_high(daily, index):
    """Prior 51 fully completed Friday-ended week highs, aligned to signal bars."""
    weekly = daily.high.resample("W-FRI").max()
    reference = weekly.shift(1).rolling(51, min_periods=51).max()
    week_key = index.tz_localize(None).to_period("W-FRI").end_time.normalize().tz_localize(TZ)
    return pd.Series(reference.reindex(week_key).to_numpy(), index=index)


def forward_labels(minutes, timestamps, horizons, cost_bps):
    """Fill at the next observed minute open; exit at each later session close."""
    positions = minutes.index.searchsorted(timestamps)
    rows = []
    all_dates = pd.Index(pd.unique(minutes.index.date))
    for timestamp, pos in zip(timestamps, positions):
        if pos >= len(minutes):
            continue
        entry = minutes.iloc[pos]
        entry_date = minutes.index[pos].date()
        date_pos = all_dates.get_indexer([entry_date])[0]
        row = {"timestamp": timestamp, "entry_time": minutes.index[pos], "entry_open": entry.open}
        for horizon in horizons:
            exit_date_pos = date_pos + horizon
            if exit_date_pos >= len(all_dates):
                row[f"return_{horizon}d_bps"] = np.nan
                continue
            end = all_dates[exit_date_pos]
            exit_close = minutes.loc[minutes.index.date == end, "close"].iloc[-1]
            row[f"return_{horizon}d_bps"] = (exit_close / entry.open - 1) * 10_000 - cost_bps
        rows.append(row)
    return pd.DataFrame(rows).set_index("timestamp") if rows else pd.DataFrame()


def conditions(minutes, cfg):
    decision = signals(minutes, cfg)
    low = resample_closed(minutes, cfg.signal_minutes)
    daily = resample_closed(minutes, 375)
    result = decision.copy()
    # Each condition is known at the decision timestamp. Daily values become
    # available only after the completed daily session closes at 15:30.
    result["rsi_14"] = rsi(low.close, 14)
    result["prior_20_bar_volume"] = low.volume.shift(1).rolling(20, min_periods=20).mean()
    result["volume_spike_150pct"] = low.volume.ge(result.prior_20_bar_volume * 1.5)
    daily_sma_50 = daily.close.rolling(50, min_periods=50).mean()
    daily_ref = pd.merge_asof(result[["close"]], daily_sma_50.rename("daily_sma_50"),
                              left_index=True, right_index=True, direction="backward")
    result["daily_close_above_sma50"] = result.close.gt(daily_ref.daily_sma_50)
    result["near_51_week_high_5pct"] = result.close.ge(weekly_51_high(daily, result.index) * .95)
    result["rsi_55_to_70"] = result.rsi_14.between(55, 70, inclusive="both")
    result["bullish_supertrend"] = result.direction.eq(1)
    result["adx_at_least_20"] = result.adx.ge(20)
    result["di_plus_leads_by_5"] = (result.di_plus-result.di_minus).ge(5)
    result["rising_hourly_ema"] = result.ema.gt(result.previous_ema)
    result["close_in_top_30pct"] = ((result.close-result.low)/(result.high-result.low).replace(0, np.nan)).ge(.7)
    result["donchian_20_bar_breakout"] = result.close.gt(low.high.shift(1).rolling(20, min_periods=20).max())
    # This is the unchanged technical-only entry event before experimental gates.
    result["base_signal"] = result.cross & result.trend_ok & result.supertrend.gt(0)
    return result


def summarize(frame, condition_names, horizons, min_samples):
    rows = []
    for size in range(0, min(3, len(condition_names)) + 1):
        for combo in combinations(condition_names, size):
            passed = frame.loc[frame[list(combo)].all(axis=1)] if combo else frame
            for horizon in horizons:
                returns = passed[f"return_{horizon}d_bps"].dropna()
                if len(returns) < min_samples:
                    continue
                wins, losses = returns[returns > 0].sum(), -returns[returns < 0].sum()
                rows.append({"conditions": " + ".join(combo) if combo else "base_signal_only",
                             "condition_count": size, "horizon_days": horizon, "signals": len(returns),
                             "win_rate": (returns > 0).mean(), "mean_net_bps": returns.mean(),
                             "median_net_bps": returns.median(), "profit_factor": wins/losses if losses else np.nan,
                             "total_net_bps": returns.sum()})
    output = pd.DataFrame(rows)
    return output.sort_values(["horizon_days", "mean_net_bps", "profit_factor", "signals"],
                              ascending=[True, False, False, False]) if len(output) else output


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--config", default="config/technical-only.json")
    parser.add_argument("--universe", default="reports/fyers-nifty500-technical-two-years-no-dummyheg/universe.csv")
    parser.add_argument("--data", default="data/canonical/stocks/minute")
    parser.add_argument("--start", default="2024-09-26")
    parser.add_argument("--end", default="2026-09-25")
    parser.add_argument("--horizons", default="1,5,10", help="Later session closes used for labels")
    parser.add_argument("--min-samples", type=int, default=50)
    parser.add_argument("--out", default="reports/entry-condition-search-v1")
    args = parser.parse_args()
    cfg = load_config(args.config)
    universe = pd.read_csv(args.universe)
    horizons = [int(value) for value in args.horizons.split(",")]
    if not horizons or min(horizons) < 1 or len(set(horizons)) != len(horizons):
        raise ValueError("--horizons must be unique positive integers")
    cost_bps = 2 * (cfg.slippage_bps + cfg.fee_bps_per_side)
    all_signals = []
    start = pd.Timestamp(args.start, tz=TZ)
    end = pd.Timestamp(args.end, tz=TZ)
    for symbol in sorted(universe.symbol.unique()):
        minutes = read_symbol(args.data, symbol, end=args.end)
        decisions = conditions(minutes, cfg)
        candidates = decisions.loc[(decisions.index >= start) & (decisions.index < end) & decisions.base_signal].copy()
        labels = forward_labels(minutes, candidates.index, horizons, cost_bps)
        if not labels.empty:
            candidates = candidates.join(labels, how="inner")
            candidates.insert(0, "symbol", symbol)
            all_signals.append(candidates)
        print(f"Scored {symbol}", flush=True)
    if not all_signals:
        raise ValueError("No base signals with usable forward-return labels")
    candidate_frame = pd.concat(all_signals).reset_index(names="signal_time")
    condition_names = ["bullish_supertrend", "adx_at_least_20", "di_plus_leads_by_5",
                       "rising_hourly_ema", "close_in_top_30pct", "donchian_20_bar_breakout",
                       "rsi_55_to_70", "volume_spike_150pct", "daily_close_above_sma50",
                       "near_51_week_high_5pct"]
    mixes = summarize(candidate_frame, condition_names, horizons, args.min_samples)
    out = Path(args.out)
    out.mkdir(parents=True, exist_ok=True)
    candidate_frame.to_csv(out / "base_signals_and_labels.csv", index=False)
    mixes.to_csv(out / "condition_mixes.csv", index=False)
    metadata = {"base_signal": "15-minute Supertrend crossover plus existing hourly trend conditions",
                "horizons_sessions": horizons, "round_trip_cost_bps": cost_bps,
                "min_samples": args.min_samples, "conditions": condition_names,
                "interpretation": "Forward returns use the next observed minute open and later session close. No stop, target, sizing, portfolio, or fill model is applied."}
    (out / "metadata.json").write_text(json.dumps(metadata, indent=2))
    print("\nTop five mixes at each horizon:")
    for horizon in horizons:
        print(f"\n{horizon}-session horizon")
        print(mixes.loc[mixes.horizon_days.eq(horizon)].head(5).to_string(index=False))


if __name__ == "__main__":
    main()
