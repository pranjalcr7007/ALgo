"""Create a backtest config from one ranked exit-research policy."""
import argparse
import json
from pathlib import Path
import sys

import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from nifty_strategy.config import Config


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--results", default="reports/nifty50-exit-rule-search-v1/eligible_ranked_by_train.csv")
    parser.add_argument("--rank", type=int, default=1)
    parser.add_argument("--base-config", default="config/rsi-supertrend-bullish-weekday-turnover-fixed-10d.json")
    parser.add_argument("--out", required=True)
    args = parser.parse_args()

    if args.rank < 1:
        raise ValueError("Rank must be positive")
    results = pd.read_csv(args.results)
    chosen = results.loc[results.train_rank.eq(args.rank)]
    if len(chosen) != 1:
        raise ValueError(f"Could not find exactly one policy with train rank {args.rank}")
    row = chosen.iloc[0]
    config = json.loads(Path(args.base_config).read_text())
    condition = row.condition_exit
    config.update({
        "stop_loss_pct": float(row.stop_loss_pct),
        "target_pct": float(row.target_pct),
        "trailing_stop_pct": float(row.trailing_stop_pct) if row.trailing_stop_pct > 0 else config.get("trailing_stop_pct", .07),
        "stop_loss_enabled": True,
        "target_enabled": True,
        "trailing_stop_enabled": bool(row.trailing_stop_pct > 0),
        "trend_exit": condition != "none",
        "trend_exit_condition": condition if condition != "none" else "hourly_supertrend_bearish",
        "max_holding_sessions": int(row.max_holding_sessions),
    })
    Config(**config)
    output = Path(args.out)
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(json.dumps(config, indent=2) + "\n")
    print(f"Saved training rank {args.rank} ({row.policy_id}) to {output}")
    print(row[["stop_loss_pct", "target_pct", "trailing_stop_pct", "condition_exit",
               "max_holding_sessions", "train_signals", "train_mean_net_bps",
               "test_signals", "test_mean_net_bps"]].to_string())


if __name__ == "__main__":
    main()
