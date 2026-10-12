"""Compare executed winners and losers and validate simple entry filters."""
import argparse
import json
from pathlib import Path

import numpy as np
import pandas as pd


LEDGER_COLUMNS = [
    "symbol", "signal_time", "entry_time", "close", "trend_close",
    "previous_trend_close", "ema", "previous_ema", "adx", "atr",
    "direction", "di_plus", "di_minus", "turnover", "rsi_14",
    "volume_ratio_20", "signal_close_location", "daily_sma_50",
    "distance_from_51_week_high_pct",
]


def metrics(frame):
    wins = frame.loc[frame.pnl > 0, "pnl"].sum()
    losses = -frame.loc[frame.pnl < 0, "pnl"].sum()
    return {
        "trades": int(len(frame)),
        "winners": int(frame.pnl.gt(0).sum()),
        "losers": int(frame.pnl.lt(0).sum()),
        "win_rate": float(frame.pnl.gt(0).mean()) if len(frame) else None,
        "pnl": float(frame.pnl.sum()),
        "profit_factor": float(wins / losses) if losses else None,
        "mean_return_bps": float(frame.return_bps.mean()) if len(frame) else None,
        "median_return_bps": float(frame.return_bps.median()) if len(frame) else None,
    }


def candidate_filters(frame):
    result = {
        "hourly_supertrend_bullish": frame.direction.eq(1),
        "hour_close_above_ema200": frame.trend_close.gt(frame.ema),
        "rising_hourly_ema": frame.ema.gt(frame.previous_ema),
        "hour_close_gt_previous": frame.trend_close.gt(frame.previous_trend_close),
        "daily_close_above_sma50": frame.close.gt(frame.daily_sma_50),
        "di_positive_gt_negative": frame.di_gap.gt(0),
    }
    for threshold in (20, 25, 30, 35):
        result[f"adx_ge_{threshold}"] = frame.adx.ge(threshold)
    for threshold in (0, 5, 10, 15):
        result[f"di_gap_ge_{threshold}"] = frame.di_gap.ge(threshold)
    for threshold in (-20, -15, -10, -5, 0):
        result[f"distance_from_51w_high_ge_{threshold}pct"] = frame.distance_from_51_week_high_pct.ge(threshold)
    for threshold in (65, 67, 68, 69):
        result[f"rsi_le_{threshold}"] = frame.rsi_14.le(threshold)
    for threshold in (.7, .8, .9):
        result[f"close_location_ge_{threshold}"] = frame.signal_close_location.ge(threshold)
    for threshold in (.25, .5, 1):
        result[f"hour_return_ge_{threshold}pct"] = frame.hour_return_pct.ge(threshold)
    for threshold in (1, 1.25, 1.5):
        result[f"volume_ratio_le_{threshold}"] = frame.volume_ratio_20.le(threshold)
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--trades", default="reports/nifty50-rsi-supertrend-fixed-10d-v1/trades.csv")
    parser.add_argument("--ledger", default="reports/nifty50-entry-feature-ledger-v1/ledger")
    parser.add_argument("--split-date", default="2025-09-26")
    parser.add_argument("--min-trades", type=int, default=35)
    parser.add_argument("--out", default="reports/nifty50-losing-entry-analysis-v1")
    args = parser.parse_args()

    paths = sorted(Path(args.ledger).glob("*.parquet"))
    if not paths:
        raise FileNotFoundError(f"No ledger parquet files found under {args.ledger}")
    trades = pd.read_csv(args.trades, parse_dates=["entry_time", "exit_time"])
    ledger = pd.concat([pd.read_parquet(path, columns=LEDGER_COLUMNS) for path in paths], ignore_index=True)
    ledger["entry_time"] = pd.to_datetime(ledger.entry_time)
    if ledger.duplicated(["symbol", "entry_time"]).any():
        raise ValueError("Ledger has duplicate symbol/entry_time keys")
    frame = trades.merge(ledger, on=["symbol", "entry_time"], how="left", validate="one_to_one", indicator=True)
    unmatched = frame.loc[frame._merge.ne("both"), ["symbol", "entry_time"]]
    if len(unmatched):
        raise ValueError(f"Could not match {len(unmatched)} trades to the feature ledger")
    frame = frame.drop(columns="_merge")

    split = pd.Timestamp(args.split_date, tz="Asia/Kolkata")
    frame["period"] = np.where(frame.entry_time < split, "train", "test")
    frame["winner"] = frame.pnl.gt(0)
    frame["return_bps"] = frame.pnl / frame.cost * 10_000
    frame["di_gap"] = frame.di_plus - frame.di_minus
    frame["ema_distance_pct"] = (frame.trend_close / frame.ema - 1) * 100
    frame["ema_slope_pct"] = (frame.ema / frame.previous_ema - 1) * 100
    frame["hour_return_pct"] = (frame.trend_close / frame.previous_trend_close - 1) * 100
    frame["atr_pct"] = frame.atr / frame.trend_close * 100

    periods = {"train": frame.loc[frame.period.eq("train")],
               "test": frame.loc[frame.period.eq("test")], "all": frame}
    baseline = {name: metrics(rows) for name, rows in periods.items()}
    results = []
    for name, gate in candidate_filters(frame).items():
        row = {"filter": name}
        for period, rows in periods.items():
            kept = rows.loc[gate.reindex(rows.index).fillna(False)]
            values = metrics(kept)
            for key, value in values.items():
                row[f"{period}_{key}"] = value
            row[f"{period}_retained_pct"] = len(kept) / len(rows) if len(rows) else None
            row[f"{period}_excluded_winners"] = int(rows.pnl.gt(0).sum() - kept.pnl.gt(0).sum())
            row[f"{period}_excluded_losers"] = int(rows.pnl.lt(0).sum() - kept.pnl.lt(0).sum())
        results.append(row)
    results = pd.DataFrame(results)
    eligible = results.train_trades.ge(args.min_trades) & results.test_trades.ge(args.min_trades)
    results["train_rank"] = np.nan
    ranked = results.loc[eligible].sort_values(["train_profit_factor", "train_pnl"], ascending=False).index
    results.loc[ranked, "train_rank"] = np.arange(1, len(ranked) + 1)
    results["positive_in_both_periods"] = results.train_pnl.gt(0) & results.test_pnl.gt(0)
    results = results.sort_values(["train_rank", "filter"], na_position="last")

    comparison_features = [
        "adx", "di_gap", "signal_close_location", "volume_ratio_20",
        "distance_from_51_week_high_pct", "rsi_14", "turnover",
        "ema_distance_pct", "ema_slope_pct", "hour_return_pct", "atr_pct",
    ]
    comparisons = []
    for period, rows in periods.items():
        for feature in comparison_features:
            comparisons.append({
                "period": period,
                "feature": feature,
                "winner_median": rows.loc[rows.winner, feature].median(),
                "loser_median": rows.loc[~rows.winner, feature].median(),
            })
    comparisons = pd.DataFrame(comparisons)
    comparisons["winner_minus_loser"] = comparisons.winner_median - comparisons.loser_median

    recommendation = results.loc[results["filter"].eq("hourly_supertrend_bullish")].iloc[0].to_dict()
    summary = {
        "trades_file": args.trades,
        "ledger": args.ledger,
        "split_date": args.split_date,
        "baseline": baseline,
        "recommended_filter": "hourly_supertrend_bullish",
        "recommended_filter_metrics": recommendation,
        "method": "Simple gates are ranked by training profit factor only; the later period is reported unchanged as a holdout check.",
        "caveats": [
            "The holdout has now informed filter selection and is no longer pristine for future tuning.",
            "Subset P&L preserves original position sizes; run a fresh portfolio backtest before accepting a filter.",
            "A profitable sample does not establish statistical significance or future profitability.",
        ],
    }

    out = Path(args.out)
    out.mkdir(parents=True, exist_ok=True)
    frame.to_csv(out / "trades_with_entry_features.csv", index=False)
    results.to_csv(out / "single_filter_results.csv", index=False)
    comparisons.to_csv(out / "winner_loser_feature_medians.csv", index=False)
    (out / "summary.json").write_text(json.dumps(summary, indent=2, allow_nan=False))

    columns = ["filter", "train_rank", "train_trades", "train_pnl", "train_profit_factor",
               "test_trades", "test_pnl", "test_profit_factor", "positive_in_both_periods"]
    print(results.loc[results.positive_in_both_periods, columns].to_string(index=False))


if __name__ == "__main__":
    main()
