"""Screen percentage barriers and condition exits on point-in-time entry signals."""
import argparse
from dataclasses import dataclass
import hashlib
from itertools import product
import json
from pathlib import Path
import sys

import numpy as np
import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from nifty_strategy.config import load_config
from nifty_strategy.data import read_symbol
from nifty_strategy.strategy import TZ, signals


CONDITION_NAMES = (
    "none",
    "signal_close_below_supertrend",
    "hourly_supertrend_bearish",
    "rsi_below_50",
)


@dataclass(frozen=True)
class Event:
    position: int
    phase: int
    price: float
    reason: str


@dataclass
class EntryCandidate:
    symbol: str
    entry_time: pd.Timestamp
    entry_fill: float
    timestamps: pd.DatetimeIndex
    highs: np.ndarray
    lows: np.ndarray
    session_numbers: np.ndarray
    stop_events: dict
    target_events: dict
    condition_events: dict
    holding_events: dict
    end_event: Event

    def outcome(self, policy, fee_rate, slippage_rate):
        events = [self.stop_events[(policy.stop_loss_pct, policy.trailing_stop_pct)],
                  self.target_events[policy.target_pct],
                  self.holding_events.get(policy.max_holding_sessions)]
        if policy.condition_exit != "none":
            events.append(self.condition_events.get(policy.condition_exit))
        events = [event for event in events if event is not None]
        event = min(events, key=lambda item: (item.position, item.phase)) if events else self.end_event
        if (event.position, event.phase) > (self.end_event.position, self.end_event.phase):
            event = self.end_event
        exit_fill = event.price * (1 - slippage_rate)
        net_return = exit_fill * (1 - fee_rate) / (self.entry_fill * (1 + fee_rate)) - 1
        exit_time = self.timestamps[event.position]
        if event.phase >= 3:
            exit_time += pd.Timedelta(minutes=1)
        return {
            "symbol": self.symbol,
            "entry_time": self.entry_time,
            "exit_time": exit_time,
            "return_bps": net_return * 10_000,
            "exit_reason": event.reason,
            "holding_sessions": int(self.session_numbers[event.position] - self.session_numbers[0]),
            "valid": event.reason != "end_of_data",
        }


@dataclass(frozen=True)
class Policy:
    stop_loss_pct: float
    target_pct: float
    trailing_stop_pct: float
    condition_exit: str
    max_holding_sessions: int

    @property
    def policy_id(self):
        payload = json.dumps(self.as_dict(), sort_keys=True).encode()
        return hashlib.sha256(payload).hexdigest()[:12]

    def as_dict(self):
        return {
            "stop_loss_pct": self.stop_loss_pct,
            "target_pct": self.target_pct,
            "trailing_stop_pct": self.trailing_stop_pct,
            "condition_exit": self.condition_exit,
            "max_holding_sessions": self.max_holding_sessions,
        }


def parse_floats(value):
    values = [float(item) for item in value.split(",")]
    if not values or any(item < 0 for item in values):
        raise argparse.ArgumentTypeError("Expected comma-separated nonnegative numbers")
    return values


def parse_ints(value):
    values = [int(item) for item in value.split(",")]
    if not values or any(item < 1 for item in values):
        raise argparse.ArgumentTypeError("Expected comma-separated positive integers")
    return values


def first_position(mask):
    positions = np.flatnonzero(mask)
    return int(positions[0]) if len(positions) else None


def stop_event(opens, highs, lows, entry_fill, stop_pct, trailing_pct):
    hard_stop = entry_fill * (1 - stop_pct)
    if trailing_pct:
        high_water = np.maximum.accumulate(np.maximum(highs, entry_fill))
        active_stop = np.maximum(hard_stop, high_water * (1 - trailing_pct))
    else:
        active_stop = np.full(len(opens), hard_stop)
    prior_stop = np.r_[hard_stop, active_stop[:-1]]
    gap = opens <= prior_stop
    gap[0] = False
    intrabar = lows <= active_stop
    gap_position, intrabar_position = first_position(gap), first_position(intrabar)
    choices = []
    if gap_position is not None:
        choices.append(Event(gap_position, 0, opens[gap_position], "gap_stop"))
    if intrabar_position is not None:
        reason = "trailing_stop" if trailing_pct and active_stop[intrabar_position] > hard_stop else "stop"
        choices.append(Event(intrabar_position, 3, active_stop[intrabar_position], reason))
    return min(choices, key=lambda item: (item.position, item.phase)) if choices else None


def target_event(opens, highs, entry_fill, target_pct):
    target = entry_fill * (1 + target_pct)
    gap = opens >= target
    gap[0] = False
    intrabar = highs >= target
    gap_position, intrabar_position = first_position(gap), first_position(intrabar)
    choices = []
    if gap_position is not None:
        choices.append(Event(gap_position, 1, target, "target"))
    if intrabar_position is not None:
        choices.append(Event(intrabar_position, 4, target, "target"))
    return min(choices, key=lambda item: (item.position, item.phase)) if choices else None


def condition_event(flags, opens, name):
    flags = np.asarray(flags, dtype=bool).copy()
    flags[0] = False
    position = first_position(flags)
    return Event(position, 2, opens[position], name) if position is not None else None


def holding_event(session_numbers, session_last, closes, sessions):
    eligible = (session_numbers - session_numbers[0] >= sessions) & session_last
    position = first_position(eligible)
    return Event(position, 5, closes[position], "max_holding") if position is not None else None


def map_decisions(minutes, decisions):
    mapped = pd.DataFrame({
        "buy": decisions.buy.astype(bool),
        "signal_close_below_supertrend": decisions.close.lt(decisions.supertrend),
        "hourly_supertrend_bearish": decisions.trend_close.lt(decisions.supertrend),
        "rsi_below_50": decisions.rsi.lt(50),
    }, index=decisions.index)
    positions = minutes.index.searchsorted(mapped.index)
    valid = positions < len(minutes)
    mapped = mapped.loc[valid].copy()
    mapped.index = minutes.index[positions[valid]]
    return mapped.loc[~mapped.index.duplicated(keep="last")]


def build_candidates(root, universe, cfg, start, end, stop_values, target_values,
                     trailing_values, holding_values):
    start_time = pd.Timestamp(start, tz=TZ)
    end_time = pd.Timestamp(end, tz=TZ) + pd.Timedelta(days=1)
    max_holding = max(holding_values)
    candidates = []
    coverage = []
    for symbol in universe.symbol:
        minutes = read_symbol(root, symbol, end=end)
        decisions = signals(minutes, cfg)
        mapped = map_decisions(minutes, decisions)
        frame = minutes.copy()
        for column in mapped:
            frame[column] = False
            frame.loc[mapped.index, column] = mapped[column]
        frame = frame.loc[(frame.index >= start_time) & (frame.index < end_time)]
        dates = np.asarray(frame.index.date)
        _, session_numbers = np.unique(dates, return_inverse=True)
        session_last = np.r_[session_numbers[1:] != session_numbers[:-1], True]
        buy_positions = np.flatnonzero(frame.buy.to_numpy(dtype=bool))
        built = 0
        for entry_position in buy_positions:
            entry_session = session_numbers[entry_position]
            possible_end = np.flatnonzero(session_numbers <= entry_session + max_holding)
            path_end = int(possible_end[-1]) if len(possible_end) else entry_position
            path = frame.iloc[entry_position:path_end + 1]
            opens = path.open.to_numpy(dtype=float)
            highs = path.high.to_numpy(dtype=float)
            lows = path.low.to_numpy(dtype=float)
            closes = path.close.to_numpy(dtype=float)
            local_sessions = session_numbers[entry_position:path_end + 1]
            local_last = session_last[entry_position:path_end + 1]
            entry_fill = opens[0] * (1 + cfg.slippage_bps / 10_000)
            stops = {(stop, trailing): stop_event(opens, highs, lows, entry_fill, stop, trailing)
                     for stop in stop_values for trailing in trailing_values}
            targets = {target: target_event(opens, highs, entry_fill, target) for target in target_values}
            conditions = {name: condition_event(path[name].to_numpy(), opens, name)
                          for name in CONDITION_NAMES if name != "none"}
            holdings = {holding: holding_event(local_sessions, local_last, closes, holding)
                        for holding in holding_values}
            candidates.append(EntryCandidate(
                symbol=symbol,
                entry_time=path.index[0],
                entry_fill=entry_fill,
                timestamps=path.index,
                highs=highs,
                lows=lows,
                session_numbers=local_sessions,
                stop_events=stops,
                target_events=targets,
                condition_events=conditions,
                holding_events=holdings,
                end_event=Event(len(path) - 1, 6, closes[-1], "end_of_data"),
            ))
            built += 1
        coverage.append({"symbol": symbol, "entry_candidates": built,
                         "first": str(frame.index.min()), "last": str(frame.index.max())})
        print(f"Prepared {symbol}: {built} raw entries", flush=True)
    candidates.sort(key=lambda item: (item.symbol, item.entry_time))
    return candidates, pd.DataFrame(coverage)


def select_non_overlapping(candidates, policy, fee_rate, slippage_rate):
    selected = []
    previous_symbol = None
    free_at = None
    for candidate in candidates:
        if candidate.symbol != previous_symbol:
            previous_symbol = candidate.symbol
            free_at = None
        if free_at is not None and candidate.entry_time < free_at:
            continue
        outcome = candidate.outcome(policy, fee_rate, slippage_rate)
        free_at = outcome["exit_time"]
        if outcome["valid"]:
            selected.append(outcome)
    return selected


def metrics(outcomes, prefix):
    if not outcomes:
        return {f"{prefix}_signals": 0}
    frame = pd.DataFrame(outcomes)
    returns = frame.return_bps
    gains = returns[returns > 0].sum()
    losses = -returns[returns < 0].sum()
    standard_error = returns.std(ddof=1) / np.sqrt(len(returns)) if len(returns) > 1 else np.nan
    reasons = frame.exit_reason.value_counts()
    return {
        f"{prefix}_signals": len(frame),
        f"{prefix}_win_rate": float(returns.gt(0).mean()),
        f"{prefix}_mean_net_bps": float(returns.mean()),
        f"{prefix}_median_net_bps": float(returns.median()),
        f"{prefix}_total_net_bps": float(returns.sum()),
        f"{prefix}_profit_factor": float(gains / losses) if losses else np.nan,
        f"{prefix}_t_stat": float(returns.mean() / standard_error) if standard_error > 0 else np.nan,
        f"{prefix}_average_holding_sessions": float(frame.holding_sessions.mean()),
        f"{prefix}_target_exits": int(reasons.get("target", 0)),
        f"{prefix}_stop_exits": int(reasons.get("stop", 0) + reasons.get("gap_stop", 0)),
        f"{prefix}_trailing_exits": int(reasons.get("trailing_stop", 0)),
        f"{prefix}_condition_exits": int(sum(count for reason, count in reasons.items()
                                              if reason in CONDITION_NAMES)),
        f"{prefix}_time_exits": int(reasons.get("max_holding", 0)),
    }


def evaluate(candidates, policy, split, fee_rate, slippage_rate):
    selected = select_non_overlapping(candidates, policy, fee_rate, slippage_rate)
    train = [item for item in selected if item["entry_time"] < split and item["exit_time"] <= split]
    test = [item for item in selected if item["entry_time"] >= split]
    row = {"policy_id": policy.policy_id, **policy.as_dict()}
    row.update(metrics(train, "train"))
    row.update(metrics(test, "test"))
    return row


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--config", default="config/rsi-supertrend-bullish-weekday-turnover-fixed-10d.json")
    parser.add_argument("--universe", default="config/nifty50-2026-09-25.csv")
    parser.add_argument("--data", default="data/canonical/stocks/minute")
    parser.add_argument("--start", default="2024-09-26")
    parser.add_argument("--end", default="2026-09-25")
    parser.add_argument("--split-date", default="2025-09-26")
    parser.add_argument("--stops", type=parse_floats, default=parse_floats(".02,.03,.04,.05,.06,.08"))
    parser.add_argument("--targets", type=parse_floats, default=parse_floats(".04,.06,.08,.10,.12,.15"))
    parser.add_argument("--trailing", type=parse_floats, default=parse_floats("0,.03,.05,.07,.10"))
    parser.add_argument("--conditions", default=",".join(CONDITION_NAMES))
    parser.add_argument("--holding-sessions", type=parse_ints, default=parse_ints("5,10,15,20"))
    parser.add_argument("--min-train", type=int, default=30)
    parser.add_argument("--min-test", type=int, default=30)
    parser.add_argument("--out", default="reports/nifty50-exit-rule-search-v1")
    args = parser.parse_args()

    conditions = tuple(item.strip() for item in args.conditions.split(",") if item.strip())
    unknown = set(conditions) - set(CONDITION_NAMES)
    if unknown:
        raise ValueError(f"Unknown exit conditions: {sorted(unknown)}")
    cfg = load_config(args.config)
    universe = pd.read_csv(args.universe)
    candidates, coverage = build_candidates(args.data, universe, cfg, args.start, args.end,
                                            args.stops, args.targets, args.trailing,
                                            args.holding_sessions)
    policies = [Policy(*values) for values in product(args.stops, args.targets, args.trailing,
                                                       conditions, args.holding_sessions)]
    split = pd.Timestamp(args.split_date, tz=TZ)
    fee_rate = cfg.fee_bps_per_side / 10_000
    slippage_rate = cfg.slippage_bps / 10_000
    output = []
    for number, policy in enumerate(policies, 1):
        output.append(evaluate(candidates, policy, split, fee_rate, slippage_rate))
        if number % 250 == 0:
            print(f"Evaluated {number:,}/{len(policies):,} exit policies", flush=True)
    results = pd.DataFrame(output)
    eligible = results.loc[(results.train_signals >= args.min_train) &
                           (results.test_signals >= args.min_test)].copy()
    eligible = eligible.sort_values(["train_t_stat", "train_mean_net_bps"], ascending=False)
    eligible.insert(0, "train_rank", np.arange(1, len(eligible) + 1))

    out = Path(args.out)
    out.mkdir(parents=True, exist_ok=True)
    coverage.to_csv(out / "coverage.csv", index=False)
    results.to_csv(out / "all_policies.csv", index=False)
    eligible.to_csv(out / "eligible_ranked_by_train.csv", index=False)
    metadata = {
        "config": args.config,
        "universe": args.universe,
        "data": args.data,
        "start": args.start,
        "end": args.end,
        "split_date": args.split_date,
        "raw_entry_candidates": len(candidates),
        "policies": len(policies),
        "ranking": "Training return t-statistic, then training mean net bps. Test results never affect rank.",
        "fill_model": "Next-minute open; stop-first for same-minute OHLC ambiguity; configured fees and slippage on both sides.",
        "scope": "Per-symbol non-overlapping signal screen. Shared cash and cross-symbol position limits require a final portfolio backtest.",
    }
    (out / "metadata.json").write_text(json.dumps(metadata, indent=2))
    columns = ["train_rank", "policy_id", "stop_loss_pct", "target_pct", "trailing_stop_pct",
               "condition_exit", "max_holding_sessions", "train_signals", "train_mean_net_bps",
               "train_profit_factor", "test_signals", "test_mean_net_bps", "test_profit_factor"]
    print("\nTop training-ranked exit policies")
    print(eligible[columns].head(20).to_string(index=False))


if __name__ == "__main__":
    main()
