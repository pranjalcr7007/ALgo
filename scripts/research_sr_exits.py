"""Compare fixed-risk support/resistance exits, without changing live strategy configs."""
import argparse
from dataclasses import asdict, replace
import hashlib
import json
from pathlib import Path
import sys
import time

import numpy as np
import pandas as pd
from pandas.errors import EmptyDataError
import pyarrow.parquet as pq

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from nifty_strategy.backtest import execution_frame
from nifty_strategy.config import load_config
from nifty_strategy.data import read_symbol
from nifty_strategy.fundamental_screen import SCREENS, apply_screen, load_quarters, quarterly_eligibility
from nifty_strategy.sr_backtest import POLICIES, SR_COLUMNS, simulate_sr, validate_baseline
from nifty_strategy.strategy import TZ, signals
from nifty_strategy.support_resistance import SRSettings, Zone, LevelBook, add_hourly_features, build_level_book


PREPARED_CONFIG_KEYS = (
    "entry_rule_set", "signal_minutes", "trend_minutes", "supertrend_period",
    "supertrend_multiplier", "ema_period", "di_period", "min_turnover",
    "supertrend_filter", "fundamentals_enabled", "fundamental_screen",
    "fundamental_min_score", "shares_rule", "fundamental_max_age_days",
    "previous_day_high", "previous_month_high", "previous_51_week_high",
    "donchian_entry_period", "min_adx", "min_di_gap", "require_rising_ema",
    "min_signal_close_location", "rsi_period", "rsi_min", "rsi_max",
    "weekday_entries_only",
)


def prepared_config(config):
    """Return only configuration fields baked into prepared entry streams."""
    values = asdict(config)
    return {key: values[key] for key in PREPARED_CONFIG_KEYS}


def parquet_rows(path, start=None, end=None, read_batch_groups=1, keep_rows=None, columns=None):
    columns = SR_COLUMNS if columns is None else columns
    # Close each reader before yielding: every stock's iterator can stay suspended.
    if not isinstance(read_batch_groups, int) or read_batch_groups < 1:
        raise ValueError('read_batch_groups must be a positive integer')
    with pq.ParquetFile(path) as reader:
        groups = reader.num_row_groups
        offsets = np.r_[0, np.cumsum([reader.metadata.row_group(i).num_rows for i in range(groups)])]
        bounds = [(reader.metadata.row_group(i).column(0).statistics.min,
                   reader.metadata.row_group(i).column(0).statistics.max) for i in range(groups)]
    pending = None
    for block in range(0, groups, read_batch_groups):
        selected = [group for group in range(block, min(block+read_batch_groups, groups))
                    if start is None or not (pd.Timestamp(bounds[group][1]) < start
                                             or pd.Timestamp(bounds[group][0]) >= end)]
        if not selected:
            continue
        retained = None
        if keep_rows is not None:
            retained, offset = [], 0
            for group in selected:
                low, high = np.searchsorted(keep_rows, [offsets[group], offsets[group+1]])
                retained.extend(keep_rows[low:high]-offsets[group]+offset)
                offset += offsets[group+1]-offsets[group]
            if not retained:
                continue
        with pq.ParquetFile(path) as reader:
            frame = reader.read_row_groups(selected, columns=columns).to_pandas()
        if retained is not None:
            frame = frame.iloc[retained]
        if start is None:
            yield from frame[columns].itertuples(index=False, name=None)
            continue
        frame = frame.loc[(frame.timestamp >= start) & (frame.timestamp < end)]
        for row in frame[columns].itertuples(index=False, name=None):
            if pending is not None:
                yield pending
            values = list(row)
            values[10] = False
            pending = tuple(values)
    if pending is not None:
        values = list(pending)
        values[10] = True
        yield tuple(values)


def paired_screen(symbol, frame, book, cfg, settings):
    """Independent identical entries; deliberately NOT a shared-capital portfolio."""
    output = []
    rows = list(frame[SR_COLUMNS].itertuples(index=False, name=None))
    dates = np.array(frame.timestamp.dt.date)
    _, sessions = np.unique(dates, return_inverse=True)
    for position in np.flatnonzero(frame.buy.to_numpy()):
        last = int(np.searchsorted(sessions, sessions[position]+cfg.max_holding_sessions, side="right"))
        path = []
        for i, row in enumerate(rows[position:last]):
            values = list(row)
            values[6] = i == 0
            values[10] = position+i == len(rows)-1
            path.append(tuple(values))
        for policy in POLICIES:
            _, trades, _, _, _ = simulate_sr({symbol: path}, {symbol: book}, cfg, settings, policy)
            if len(trades):
                trade = trades.iloc[0]
                output.append({"symbol": symbol, "entry_time": trade.entry_time, "policy": policy.name,
                               "exit_time": trade.exit_time, "exit_reason": trade.exit_reason,
                               "return_bps": trade.return_bps, "pnl": trade.pnl,
                               "holding_sessions": trade.holding_sessions,
                               "support_zone_id": trade.support_zone_id,
                               "resistance_zone_id": trade.resistance_zone_id,
                               "complete": trade.exit_reason != "end_of_data"})
    return output


def paired_summary(frame, split):
    if frame.empty:
        return pd.DataFrame()
    # Evaluate exactly the same complete opportunity set in every policy.
    keys = ["symbol", "entry_time"]
    group = frame.groupby(keys)
    complete = group.complete.all() & group.policy.nunique().eq(len(POLICIES))
    max_exit = group.exit_time.max()
    permitted = complete[complete].index
    frame = frame.set_index(keys).loc[lambda f: f.index.isin(permitted)].reset_index()
    baseline = frame.loc[frame.policy.eq("baseline"), keys+["return_bps"]].rename(columns={"return_bps": "baseline_bps"})
    frame = frame.merge(baseline, on=keys, validate="many_to_one")
    frame["delta_bps"] = frame.return_bps-frame.baseline_bps
    frame["last_policy_exit"] = [max_exit.loc[(s, t)] for s, t in zip(frame.symbol, frame.entry_time)]
    output = []
    for name, part in (("development_early", frame.loc[(frame.entry_time < split) & (frame.last_policy_exit <= split)]),
                       ("development_later", frame.loc[frame.entry_time >= split])):
        for policy, rows in part.groupby("policy", sort=False):
            output.append({"period": name, "policy": policy, "entries": len(rows),
                           "mean_net_bps": rows.return_bps.mean(), "median_net_bps": rows.return_bps.median(),
                           "mean_delta_vs_baseline_bps": rows.delta_bps.mean(),
                           "win_rate": rows.return_bps.gt(0).mean(),
                           "worst_net_bps": rows.return_bps.min(),
                           "mean_holding_sessions": rows.holding_sessions.mean()})
    return pd.DataFrame(output)


def load_level_book(path):
    try:
        frame = pd.read_csv(path)
    except EmptyDataError:
        return LevelBook()
    snapshots = {}
    if frame.empty:
        return LevelBook()
    for row in frame.itertuples(index=False):
        zone = Zone(
            row.zone_id, row.side, float(row.lower), float(row.upper), float(row.atr),
            pd.Timestamp(row.available_at), None if pd.isna(row.invalid_at) else pd.Timestamp(row.invalid_at),
            int(row.reactions), pd.Timestamp(row.last_reaction),
            tuple(pd.Timestamp(value) for value in str(row.pivot_times).split("|") if value and value != "nan"),
            tuple(pd.Timestamp(value) for value in str(row.confirmation_times).split("|") if value and value != "nan"),
        )
        snapshots.setdefault(zone.available_at, []).append(zone)
    return LevelBook(snapshots)


def assert_reusable_cache(args, metadata, cfg, settings, source_sha256, fundamentals_sha256):
    if metadata.get("status") != "complete":
        raise ValueError("Prepared cache is not complete")
    mismatches = []
    prior_config = metadata.get("config", {})
    if {key: prior_config.get(key) for key in PREPARED_CONFIG_KEYS} != prepared_config(cfg):
        mismatches.append("signal preparation config")
    if metadata.get("settings") != asdict(settings):
        mismatches.append("support/resistance settings")
    prior_hashes = metadata.get("source_sha256", {})
    preparation_sources = {
        "nifty_strategy/support_resistance.py", "nifty_strategy/backtest.py",
        "nifty_strategy/strategy.py", "nifty_strategy/indicators.py",
        "nifty_strategy/config.py", "nifty_strategy/data.py",
        "nifty_strategy/fundamental_screen.py",
    }
    core_hashes = {k: v for k, v in source_sha256.items() if k in preparation_sources}
    prior_core_hashes = {k: v for k, v in prior_hashes.items() if k in preparation_sources}
    if prior_core_hashes != core_hashes:
        mismatches.append("core source code hashes")
    if fundamentals_sha256 is not None and metadata.get("fundamentals_sha256") != fundamentals_sha256:
        mismatches.append("fundamentals file hash")
    for key in (
        "universe", "data", "symbols", "exclude_symbols",
        "fundamentals_file", "filing_scope", "require_complete_fundamentals",
        "exclude_action_symbols", "skip_missing_candles", "warmup_days",
    ):
        if metadata.get("arguments", {}).get(key) != getattr(args, key):
            mismatches.append(f"argument --{key.replace('_', '-')}")
    old_args = metadata.get('arguments', {})
    if not (pd.Timestamp(old_args['start']) <= pd.Timestamp(args.start)
            <= pd.Timestamp(args.end) <= pd.Timestamp(old_args['end'])):
        mismatches.append('requested dates outside cached range')
    if args.require_complete_fundamentals and old_args['start'] != args.start:
        mismatches.append('complete-fundamental selection date')
    if metadata.get("fundamental_screens") != args.fundamental_screens:
        mismatches.append("fundamental screens")
    if mismatches:
        raise ValueError("Prepared cache mismatch: " + ", ".join(mismatches))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--config", default="config/exit-candidate-rank-44.json")
    parser.add_argument("--universe", default="config/nifty50-2026-09-25.csv")
    parser.add_argument("--data", default="data/canonical/stocks/minute")
    parser.add_argument("--start", default="2024-09-26")
    parser.add_argument("--end", default="2026-09-25")
    parser.add_argument("--split-date", default="2025-09-26")
    parser.add_argument("--symbols", help="Optional comma-separated subset for a smoke test")
    parser.add_argument("--exclude-symbols", default="", help="Explicit comma-separated exclusions, recorded in metadata")
    parser.add_argument("--policy", choices=[p.name for p in POLICIES],
                        help="Run one portfolio policy; requires --skip-paired")
    parser.add_argument("--skip-paired", action="store_true", help="Skip the independent-entry diagnostic")
    parser.add_argument("--fundamental-screens", nargs="+", choices=SCREENS,
                        help="Entry gates to compare; defaults to the configured fundamental screen")
    parser.add_argument("--fundamentals-file", default="data/screener_historical_quarters.csv")
    parser.add_argument("--filing-scope", choices=["Consolidated", "Non-Consolidated"],
                        default="Non-Consolidated")
    parser.add_argument("--require-complete-fundamentals", action="store_true",
                        help="Use only symbols with five consecutive published quarters by --start")
    parser.add_argument("--exclude-action-symbols", help="Corporate-action CSV; exclude affected symbols during warmup and test")
    parser.add_argument("--skip-missing-candles", action="store_true",
                        help="Exclude symbols without execution candles; record exclusions in metadata")
    parser.add_argument("--warmup-days", type=int, help="Load this many calendar days before --start for indicators and zones")
    parser.add_argument("--slippage-bps", type=float, help="Override costs for a separately labelled stress run")
    parser.add_argument("--fee-bps", type=float)
    parser.add_argument("--risk-per-trade", type=float,
                        help="Override portfolio risk budget per new position (fraction of NAV)")
    parser.add_argument("--max-position-fraction", type=float,
                        help="Override maximum allocation to one position (fraction of NAV)")
    parser.add_argument("--max-positions", type=int,
                        help="Override maximum simultaneous positions")
    parser.add_argument('--mtf-own-capital', type=float)
    parser.add_argument('--mtf-virtual-capital', type=float, default=2000000)
    parser.add_argument('--mtf-leverage', type=float, default=4)
    parser.add_argument('--mtf-annual-rate', type=float, default=.10)
    parser.add_argument('--mtf-risk-fraction', type=float, default=.10,
                        help='Aggregate planned stop risk as fraction of real equity')
    parser.add_argument('--stop-loss-pct', type=float,
                        help='Override hard stop fraction for an MTF sensitivity run')
    parser.add_argument("--zone-width", type=float, default=.25)
    parser.add_argument("--break-buffer", type=float, default=.1)
    parser.add_argument("--profit-buffer", type=float, default=.1)
    parser.add_argument("--min-profit", type=float, default=.02)
    parser.add_argument("--partial-fraction", type=float, default=.5)
    parser.add_argument("--confirmation-minutes", type=int, default=120)
    parser.add_argument("--reuse-prepared-from",
                        help="Reuse prepared execution parquet and level files from a completed compatible report")
    parser.add_argument("--out", default="reports/nifty50-sr-exits-v1")
    args = parser.parse_args()
    if args.policy and not args.skip_paired:
        parser.error("A single --policy requires --skip-paired; paired diagnostics compare all policies")
    if args.reuse_prepared_from and not args.skip_paired:
        parser.error("--reuse-prepared-from requires --skip-paired")
    if args.warmup_days is not None and args.warmup_days < 400:
        parser.error("--warmup-days must be at least 400 for the 52-week high reference")
    policies = tuple(p for p in POLICIES if args.policy is None or p.name == args.policy)
    cfg = load_config(args.config)
    overrides = {}
    if args.slippage_bps is not None:
        overrides["slippage_bps"] = args.slippage_bps
    if args.fee_bps is not None:
        overrides["fee_bps_per_side"] = args.fee_bps
    if args.risk_per_trade is not None:
        overrides["risk_per_trade"] = args.risk_per_trade
    if args.max_position_fraction is not None:
        overrides["max_position_fraction"] = args.max_position_fraction
    if args.max_positions is not None:
        overrides["max_positions"] = args.max_positions
    mtf = None
    if args.mtf_own_capital is not None:
        if (args.mtf_own_capital <= 0 or args.mtf_virtual_capital <= 0
                or args.mtf_leverage < 1 or args.mtf_annual_rate < 0
                or not 0 < args.mtf_risk_fraction <= 1 or not args.skip_paired):
            parser.error('Invalid MTF parameters; MTF requires --skip-paired')
        overrides['initial_cash'] = args.mtf_own_capital
        mtf = dict(virtual_capital=args.mtf_virtual_capital, leverage=args.mtf_leverage,
                   annual_rate=args.mtf_annual_rate, risk_fraction=args.mtf_risk_fraction)
    if args.stop_loss_pct is not None:
        if mtf is None:
            parser.error('--stop-loss-pct requires an MTF run')
        overrides['stop_loss_pct'] = args.stop_loss_pct
    cfg = replace(cfg, **overrides)
    if args.fundamental_screens is None:
        args.fundamental_screens = [cfg.fundamental_screen]
    if len(set(args.fundamental_screens)) != len(args.fundamental_screens):
        parser.error("Duplicate fundamental screens")
    if len(args.fundamental_screens) > 1 and not args.skip_paired:
        parser.error("Multiple fundamental screens require --skip-paired")
    validate_baseline(cfg, allow_stop_override=mtf is not None)
    if cfg.fundamentals_enabled:
        parser.error("The legacy 9-point fundamental score must be disabled for quarterly screening")
    quarters = load_quarters(args.fundamentals_file, args.filing_scope) if any(s != "none" for s in args.fundamental_screens) else None
    if args.require_complete_fundamentals and quarters is None:
        parser.error("--require-complete-fundamentals needs a fundamental screen")
    settings = SRSettings(zone_width=args.zone_width, break_buffer=args.break_buffer,
                          profit_buffer=args.profit_buffer, min_profit=args.min_profit,
                          partial_fraction=args.partial_fraction, confirmation_minutes=args.confirmation_minutes)
    start, end = pd.Timestamp(args.start, tz=TZ), pd.Timestamp(args.end, tz=TZ)+pd.Timedelta(days=1)
    warmup_start = (start-pd.Timedelta(days=args.warmup_days)).date().isoformat() if args.warmup_days else None
    split = pd.Timestamp(args.split_date, tz=TZ)
    if start >= end:
        parser.error("Start must not follow end")
    universe = pd.read_csv(args.universe)
    if "symbol" not in universe or universe.symbol.isna().any() or universe.symbol.duplicated().any() or universe.empty:
        parser.error("Universe requires nonempty, unique symbols")
    excluded = {s.strip() for s in args.exclude_symbols.split(",") if s.strip()}
    if not excluded.issubset(set(universe.symbol)):
        parser.error("Every excluded symbol must belong to the supplied universe")
    universe = universe.loc[~universe.symbol.isin(excluded)].copy()
    if args.symbols:
        selected = set(args.symbols.split(","))
        if not selected.issubset(set(universe.symbol)):
            parser.error("Every selected symbol must belong to the supplied universe")
        universe = universe.loc[universe.symbol.isin(selected)].copy()
    if universe.empty:
        parser.error("No symbols remain after selection")
    incomplete_symbols = []
    if args.require_complete_fundamentals:
        complete = set()
        for symbol, history in quarters.groupby("symbol"):
            eligible = quarterly_eligibility(history)
            prior = eligible.loc[eligible.available_date.le(start)]
            if not prior.empty and bool(prior.has_history.iloc[-1]):
                complete.add(symbol)
        incomplete_symbols = sorted(set(universe.symbol)-complete)
        universe = universe.loc[universe.symbol.isin(complete)].copy()
    action_excluded = []
    if args.exclude_action_symbols:
        actions = pd.read_csv(args.exclude_action_symbols)
        required = {"symbol", "action_type", "ex_date"}
        if not required.issubset(actions):
            parser.error(f"Corporate actions missing columns: {sorted(required-set(actions))}")
        dates = pd.to_datetime(actions.ex_date, errors="coerce")
        relevant = (actions.action_type.isin(["SPLIT", "BONUS", "DEMERGER", "RIGHTS"])
                    & dates.between(pd.Timestamp(warmup_start or args.start), pd.Timestamp(args.end)))
        action_excluded = sorted(set(universe.symbol) & set(actions.loc[relevant, "symbol"]))
        universe = universe.loc[~universe.symbol.isin(action_excluded)].copy()
    if universe.empty:
        parser.error("No symbols remain after fundamental and action filters")
    root = Path(__file__).resolve().parents[1]
    source_paths = [Path(__file__).resolve(), *[(root/"nifty_strategy"/f"{name}.py")
                    for name in ("support_resistance", "sr_backtest", "backtest", "strategy",
                                 "indicators", "config", "data", "fundamental_screen")]]
    source_sha256 = {str(path.relative_to(root)): hashlib.sha256(path.read_bytes()).hexdigest()
                     for path in source_paths}
    fundamentals_sha256 = (hashlib.sha256(Path(args.fundamentals_file).read_bytes()).hexdigest()
                           if quarters is not None else None)
    out = Path(args.out)
    out.mkdir(parents=True, exist_ok=False)
    reuse_source = Path(args.reuse_prepared_from) if args.reuse_prepared_from else None
    prepared = (reuse_source/"execution") if reuse_source else out/"execution"
    if not reuse_source:
        prepared.mkdir()
    metadata = {
        "status": "running", "config": asdict(cfg), "config_id": cfg.fingerprint,
        "settings": asdict(settings), "settings_id": settings.fingerprint,
        "policies": [asdict(p) for p in policies], "arguments": vars(args),
        "fundamental_screens": args.fundamental_screens,
        "incomplete_fundamental_symbols": incomplete_symbols,
        "action_excluded_symbols": action_excluded,
        "caveats": [
            "Development comparison, not fresh out-of-sample evidence; no automatic winner selection.",
            "Current universe introduces survivorship bias; corporate actions are externally unverified.",
            "Observed-session holding clock; incomplete sessions are counted in coverage.",
            "Configured percentage fees/slippage; no bid/ask, circuit-limit or exit-liquidity model.",
            "Stop-first intrabar ambiguity; stop changes cannot use the same bar's future high or low.",
            "Daily zone clusters use bounded full price diameter, not a fitted strength score.",
            "Independent paired entries may overlap and are not a tradable portfolio.",
            "Quarterly availability comes from the supplied source: modeled quarter-end + 60 days for Screener history, or filing timestamps for NSE filings.",
            "The fundamental entry gate is a veto: missing, incomplete, or stale quarterly records do not block technical entries; coverage reports count skipped checks.",
            "When quarterly data is evaluable, quality reversion requires enough completed sessions for its prior-high reference; absent price history blocks entry.",
            "Historical ROE, ROCE and P/E are unavailable; the quality-reversion screen uses profit growth and a 52-week price discount.",
            "NSE filing timestamps are used when supplied, but financial values mapped from Screener may not reflect filing-specific revisions or statement scopes.",
            "Corporate-action exclusion is based on the supplied ledger and does not verify that surviving candles are consistently adjusted.",
        ],
    }
    metadata["source_sha256"] = source_sha256
    if fundamentals_sha256 is not None:
        metadata["fundamentals_sha256"] = fundamentals_sha256
    if reuse_source:
        prior = json.loads((reuse_source/"metadata.json").read_text())
        assert_reusable_cache(args, prior, cfg, settings, source_sha256, fundamentals_sha256)
        metadata["reused_prepared_from"] = str(reuse_source.resolve())
    (out/"metadata.json").write_text(json.dumps(metadata, indent=2, allow_nan=False))
    universe.to_csv(out/"universe.csv", index=False)
    books, coverage, paired = {}, [], []
    skipped_symbols = []
    multi_screen = len(args.fundamental_screens) > 1 or args.fundamental_screens[0] != "none"
    screen_dirs = {name: prepared/name if multi_screen else prepared for name in args.fundamental_screens}
    if not reuse_source:
        for path in screen_dirs.values():
            path.mkdir(exist_ok=True)
    began = time.monotonic()
    if reuse_source:
        prior = json.loads((reuse_source/"metadata.json").read_text())
        skipped_symbols = prior.get("skipped_symbols", [])
        for symbol in prior.get("included_symbols", []):
            if symbol not in set(universe.symbol):
                continue
            books[symbol] = load_level_book(reuse_source/f"levels-{symbol}.csv")
        prior_coverage = reuse_source/"coverage.csv"
        if prior_coverage.exists():
            pd.read_csv(prior_coverage).to_csv(out/"coverage.csv", index=False)
        print(f"Reused prepared cache for {len(books)} symbols from {reuse_source}", flush=True)
    else:
        for number, symbol in enumerate(sorted(universe.symbol), 1):
            print(f"[{number}/{len(universe)}] Loading {symbol}", flush=True)
            try:
                minutes = read_symbol(args.data, symbol, start=warmup_start, end=args.end)
            except (FileNotFoundError, ValueError) as exc:
                if not args.skip_missing_candles:
                    raise
                skipped_symbols.append({"symbol": symbol, "reason": str(exc)})
                print(f"  {symbol}: excluded ({exc})", flush=True)
                continue
            decisions = signals(minutes, replace(cfg, fundamental_screen="none"))
            if not ((minutes.index >= start) & (minutes.index < end)).any():
                if not args.skip_missing_candles:
                    raise ValueError(f"No execution data for {symbol}")
                skipped_symbols.append({"symbol": symbol, "reason": "No execution data in requested range"})
                continue
            print(f"  {symbol}: building confirmed daily zones", flush=True)
            book = build_level_book(minutes, settings)
            books[symbol] = book
            records = pd.DataFrame(book.records())
            records.to_csv(out/f"levels-{symbol}.csv", index=False)
            screen_signals = {}
            screen_audit = {}
            candidates = decisions.buy & (decisions.index >= start) & (decisions.index < end)
            for name in args.fundamental_screens:
                filtered = apply_screen(decisions, minutes,
                                        quarters.loc[quarters.symbol.eq(symbol)] if quarters is not None else None,
                                        name, max_age_days=cfg.fundamental_max_age_days)
                frame = add_hourly_features(execution_frame(minutes, filtered), minutes)
                frame = frame.loc[(frame.timestamp >= start) & (frame.timestamp < end)].reset_index(drop=True)
                if frame.empty:
                    raise ValueError(f"No execution data for {symbol}")
                frame.loc[frame.index[-1], "last"] = True
                frame[SR_COLUMNS].to_parquet(screen_dirs[name]/f"{symbol}.parquet", index=False, row_group_size=2048)
                screen_signals[name] = int(frame.buy.sum())
                if name != "none":
                    statuses = filtered.loc[candidates, "entry_fundamental_status"]
                    screen_audit[f"entry_gate_skipped_{name}"] = int(statuses.str.startswith("skipped").sum())
                    screen_audit[f"entry_gate_rejected_{name}"] = int(statuses.eq("rejected").sum())
                if not args.skip_paired:
                    print(f"  {symbol}: paired exits for {int(frame.buy.sum())} identical entry signals", flush=True)
                    paired.extend(paired_screen(symbol, frame, book, cfg, settings))
                    pd.DataFrame(paired).to_csv(out/"paired_entries.csv", index=False)
            counts = minutes.groupby(minutes.index.date).size()
            coverage.append({"symbol": symbol, **{f"entry_signals_{k}": v for k, v in screen_signals.items()},
                             **screen_audit,
                             **({"entry_signals": screen_signals["none"]} if not multi_screen else {}),
                             "zone_versions": len(records), "incomplete_sessions": int((counts != 375).sum()),
                             "warmup_sessions": int((counts.index < start.date()).sum()),
                             "first": str(frame.timestamp.iloc[0]), "last": str(frame.timestamp.iloc[-1])})
            pd.DataFrame(coverage).to_csv(out/"coverage.csv", index=False)
            print(f"  {symbol}: prepared; elapsed {(time.monotonic()-began)/60:.1f} minutes", flush=True)
    metadata["skipped_symbols"] = skipped_symbols
    metadata["included_symbols"] = sorted(books)
    (out/"metadata.json").write_text(json.dumps(metadata, indent=2, allow_nan=False))
    if not books:
        raise ValueError("No symbols have execution data in the requested range")
    summaries = []
    for screen in args.fundamental_screens:
        for policy in policies:
            print(f"Portfolio: {screen} / {policy.name}", flush=True)
            streams = {symbol: parquet_rows(screen_dirs[screen]/f"{symbol}.parquet", start, end) for symbol in sorted(books)}
            summary, trades, curve, fills, audit = simulate_sr(
                streams, books, cfg, settings, policy, progress=lambda msg: print(msg, flush=True), mtf=mtf)
            summary["fundamental_screen"] = screen
            dest = out/screen/policy.name if multi_screen else out/policy.name
            dest.mkdir(parents=True)
            (dest/"summary.json").write_text(json.dumps(summary, indent=2, allow_nan=False))
            trades.to_csv(dest/"trades.csv", index=False)
            curve.to_csv(dest/"equity.csv", index=False)
            fills.to_csv(dest/"fills.csv", index=False)
            audit.to_csv(dest/"decisions.csv", index=False)
            summaries.append(summary)
            pd.DataFrame(summaries).to_csv(out/"comparison.csv", index=False)
            print(f"  {screen} / {policy.name}: return {summary['total_return']:.2%}, drawdown {summary['max_drawdown_minute_marks']:.2%}, trades {summary['trades']}", flush=True)
    if paired:
        paired_summary(pd.DataFrame(paired), split).to_csv(out/"paired_summary.csv", index=False)
    metadata["status"] = "complete"
    metadata["elapsed_seconds"] = time.monotonic()-began
    (out/"metadata.json").write_text(json.dumps(metadata, indent=2, allow_nan=False))
    print(f"\nResults: {out.resolve()}/comparison.csv", flush=True)
    print("No policy has been selected or deployed. Review paired outcomes and fresh-period validation next.")


if __name__ == "__main__":
    main()
