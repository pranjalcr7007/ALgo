"""Evaluate transitions of entry-rule combinations on a prepared feature ledger."""
import argparse
from itertools import combinations
import json
from pathlib import Path

import numpy as np
import pandas as pd


NAMED_SETS = {
    "screenshot_100cr": (
        "rule_supertrend_cross", "rule_hour_close_above_ema200", "rule_supertrend_line_positive",
        "rule_di_positive_gt_negative", "rule_hour_close_gt_previous", "rule_turnover_gt_100cr"),
    "current_code_1cr": (
        "rule_supertrend_cross", "rule_hour_close_above_ema200", "rule_supertrend_line_positive",
        "rule_di_positive_gt_negative", "rule_hour_close_gt_previous", "rule_turnover_gt_1cr"),
    "selective_v1": (
        "rule_supertrend_cross", "rule_hour_close_above_ema200", "rule_supertrend_bullish",
        "rule_di_positive_gt_negative", "rule_hour_close_gt_previous", "rule_turnover_gt_1cr",
        "rule_adx_ge_20", "rule_di_gap_ge_5", "rule_rising_hourly_ema", "rule_close_in_top_30pct"),
}


def transition_events(frame, rules):
    matched = frame[list(rules)].all(axis=1).to_numpy(dtype=bool)
    symbols = frame.symbol.to_numpy()
    previous = np.zeros(len(frame), dtype=bool)
    previous[1:] = matched[:-1] & (symbols[1:] == symbols[:-1])
    return matched & ~previous


def non_overlapping(frame, candidates, exit_column):
    candidates = np.flatnonzero(np.asarray(candidates, dtype=bool))
    if not len(candidates):
        return np.array([], dtype=int)
    symbols = frame.symbol.to_numpy()[candidates]
    signals = frame.signal_time.dt.tz_convert("UTC").dt.tz_localize(None).to_numpy(dtype="datetime64[ns]").astype(np.int64)[candidates]
    exits = frame[exit_column].dt.tz_convert("UTC").dt.tz_localize(None).to_numpy(dtype="datetime64[ns]").astype(np.int64)[candidates]
    selected = []
    free_at = np.iinfo(np.int64).min
    previous_symbol = None
    nat = np.iinfo(np.int64).min
    for index, symbol, signal, exit_time in zip(candidates, symbols, signals, exits):
        if symbol != previous_symbol:
            free_at = nat
            previous_symbol = symbol
        if exit_time != nat and signal >= free_at:
            selected.append(index)
            free_at = exit_time
    return np.asarray(selected, dtype=int)


def metrics(returns, mfe, mae, prefix):
    if len(returns) == 0:
        return {f"{prefix}_signals": 0}
    wins, losses = returns[returns > 0].sum(), -returns[returns < 0].sum()
    standard_error = returns.std(ddof=1)/np.sqrt(len(returns)) if len(returns) > 1 else np.nan
    return {f"{prefix}_signals": len(returns), f"{prefix}_win_rate": (returns > 0).mean(),
            f"{prefix}_mean_net_bps": returns.mean(), f"{prefix}_median_net_bps": returns.median(),
            f"{prefix}_profit_factor": wins/losses if losses else np.nan,
            f"{prefix}_mean_mfe_pct": mfe.mean(), f"{prefix}_mean_mae_pct": mae.mean(),
            f"{prefix}_t_stat": returns.mean()/standard_error if standard_error > 0 else np.nan}


def evaluate(frame, rules, horizon, train_end, test_start):
    event = transition_events(frame, rules)
    return_column = f"return_{horizon}d_net_bps"
    exit_column = f"exit_time_{horizon}d"
    valid = event & frame[return_column].notna().to_numpy()
    train_candidates = valid & (frame[exit_column] <= train_end).to_numpy()
    test_candidates = valid & (frame.signal_time >= test_start).to_numpy()
    train_idx = non_overlapping(frame, train_candidates, exit_column)
    test_idx = non_overlapping(frame, test_candidates, exit_column)
    row = {"rules": " + ".join(rules), "rule_count": len(rules), "horizon_sessions": horizon}
    for name, index in (("train", train_idx), ("test", test_idx)):
        rows = frame.loc[index]
        row.update(metrics(rows[return_column], rows[f"mfe_{horizon}d_pct"], rows[f"mae_{horizon}d_pct"], name))
    return row


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--ledger", default="reports/nifty50-entry-feature-ledger-v1")
    parser.add_argument("--train-end", default="2025-09-25")
    parser.add_argument("--test-start", default="2025-09-26")
    parser.add_argument("--max-rules", type=int, default=3)
    parser.add_argument("--min-train", type=int, default=30)
    parser.add_argument("--min-test", type=int, default=20)
    parser.add_argument("--out", default="reports/nifty50-entry-rule-search-v1")
    args = parser.parse_args()
    paths = sorted((Path(args.ledger)/"ledger").glob("*.parquet"))
    if not paths:
        raise FileNotFoundError("No ledger parquet files found")
    sample = pd.read_parquet(paths[0])
    rule_names = sorted(column for column in sample if column.startswith("rule_"))
    metadata = json.loads((Path(args.ledger)/"metadata.json").read_text())
    horizons = metadata["horizons_sessions"]
    columns = ["symbol", "signal_time", *rule_names]
    for horizon in horizons:
        columns += [f"exit_time_{horizon}d", f"return_{horizon}d_net_bps",
                    f"mfe_{horizon}d_pct", f"mae_{horizon}d_pct"]
    frame = pd.concat([pd.read_parquet(path, columns=columns) for path in paths], ignore_index=True)
    frame["signal_time"] = pd.to_datetime(frame.signal_time)
    for horizon in horizons:
        frame[f"exit_time_{horizon}d"] = pd.to_datetime(frame[f"exit_time_{horizon}d"])
    frame = frame.sort_values(["symbol", "signal_time"]).reset_index(drop=True)
    train_end = pd.Timestamp(args.train_end, tz="Asia/Kolkata")+pd.Timedelta(days=1)
    test_start = pd.Timestamp(args.test_start, tz="Asia/Kolkata")

    candidates = []
    for size in range(1, min(args.max_rules, len(rule_names))+1):
        candidates.extend((None, combo) for combo in combinations(rule_names, size))
    for name, rules in NAMED_SETS.items():
        if all(rule in rule_names for rule in rules):
            candidates.append((name, rules))
    output = []
    total = len(candidates)*len(horizons)
    completed = 0
    for name, rules in candidates:
        for horizon in horizons:
            row = evaluate(frame, rules, horizon, train_end, test_start)
            row["named_set"] = name
            output.append(row)
            completed += 1
        if completed % 300 == 0:
            print(f"Evaluated {completed:,}/{total:,} combinations/horizons", flush=True)
    results = pd.DataFrame(output)
    eligible = results.loc[(results.train_signals >= args.min_train) & (results.test_signals >= args.min_test)].copy()
    eligible = eligible.sort_values(["horizon_sessions", "train_t_stat", "train_mean_net_bps"],
                                    ascending=[True, False, False])
    eligible["train_rank"] = eligible.groupby("horizon_sessions").cumcount()+1
    prevalence = frame[rule_names].mean().rename_axis("rule").reset_index(name="pass_rate")
    out = Path(args.out)
    out.mkdir(parents=True, exist_ok=True)
    results.to_csv(out/"all_combinations.csv", index=False)
    eligible.to_csv(out/"eligible_ranked_by_train.csv", index=False)
    prevalence.to_csv(out/"rule_prevalence.csv", index=False)
    run = {"ledger": args.ledger, "train_end": args.train_end, "test_start": args.test_start,
           "max_rules": args.max_rules, "min_train": args.min_train, "min_test": args.min_test,
           "ranking": "Within each horizon, training t-stat then training mean. Test metrics are never used for ranking.",
           "entry_event": "A trade candidate occurs only when the complete rule combination changes false-to-true.",
           "overlap": "No second entry in a symbol before the prior fixed-horizon exit."}
    (out/"metadata.json").write_text(json.dumps(run, indent=2))
    for horizon in horizons:
        print(f"\nTop training-ranked combinations: {horizon} sessions")
        columns = ["train_rank", "rules", "train_signals", "train_mean_net_bps", "train_profit_factor",
                   "test_signals", "test_mean_net_bps", "test_profit_factor"]
        print(eligible.loc[eligible.horizon_sessions.eq(horizon), columns].head(10).to_string(index=False))


if __name__ == "__main__":
    main()
