"""Audit saved SR exits and cost sensitivity without changing trading rules."""
import argparse
import hashlib
import json
from pathlib import Path
import sys

import numpy as np
import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from nifty_strategy.data import read_symbol
from nifty_strategy.strategy import resample_closed
from nifty_strategy.support_resistance import SRSettings, build_level_book


def audit_changes(source, data):
    metadata = json.loads((source/"metadata.json").read_text())
    settings = SRSettings(**metadata["settings"])
    cfg = metadata["config"]
    baseline = pd.read_csv(source/"baseline/trades.csv")
    support = pd.read_csv(source/"support_only/trades.csv")
    joined = baseline.merge(support, on=["symbol", "entry_time"], suffixes=("_base", "_support"),
                            how="outer", indicator=True, validate="one_to_one")
    if not joined["_merge"].eq("both").all():
        raise ValueError("Entry cohorts differ; this audit requires matched executed entries")
    changed = joined.loc[joined.exit_time_base.ne(joined.exit_time_support)
                         | joined.exit_reason_base.ne(joined.exit_reason_support)]
    cache, results = {}, []
    for row in changed.itertuples():
        symbol, entry = row.symbol, pd.Timestamp(row.entry_time)
        if symbol not in cache:
            cache[symbol] = read_symbol(data, symbol, end=metadata["arguments"]["end"])
        minutes = cache[symbol]
        end = pd.Timestamp(row.exit_time_base)
        support_exit = pd.Timestamp(row.exit_time_support)
        levels = pd.read_csv(source/f"levels-{symbol}.csv")
        level = levels.loc[levels.zone_id.eq(row.support_zone_id_support)].iloc[0]
        # Rebuild from a physically truncated input, not only a timestamp filter.
        prefix = minutes.loc[minutes.index < entry]
        recovered = build_level_book(prefix, settings).nearest(entry, row.entry_price_base, "support")
        prefix_match = bool(recovered is not None and recovered.zone_id == level.zone_id
                            and np.isclose(recovered.lower, level.lower)
                            and np.isclose(recovered.upper, level.upper)
                            and recovered.reactions == level.reactions)
        threshold = level.lower-settings.break_buffer*level.atr
        hourly = resample_closed(minutes, 60)
        breaches = hourly.loc[(hourly.index > entry) & (hourly.index <= support_exit)
                              & hourly.close.lt(threshold)]
        first_break = breaches.index[0] if len(breaches) else None
        expected_fill = (minutes.index[minutes.index.searchsorted(first_break)]
                         if first_break is not None else None)
        raw_open = float(minutes.loc[support_exit, "open"])
        fill_match = np.isclose(raw_open*(1-cfg["slippage_bps"]/10000), row.exit_price_support)
        confirmations = [pd.Timestamp(t) for t in level.confirmation_times.split("|")]
        prior_confirmed = all(t <= entry for t in confirmations)
        path = minutes.loc[(minutes.index >= support_exit) & (minutes.index < end)]
        daily = resample_closed(minutes, 375)
        daily_path = daily.loc[(daily.index >= entry) & (daily.index <= end)]
        fixed_quantity_delta = row.quantity_base*(row.exit_price_support-row.exit_price_base)*(1-cfg["fee_bps_per_side"]/10000)
        results.append({
            "symbol": symbol, "entry": str(entry), "entry_price": row.entry_price_base,
            "support_exit": str(support_exit), "baseline_exit": str(end),
            "baseline_reason": row.exit_reason_base,
            "baseline_net_pct": row.return_bps_base/100,
            "support_net_pct": row.return_bps_support/100,
            "delta_bps": row.return_bps_support-row.return_bps_base,
            "fixed_baseline_quantity_delta": fixed_quantity_delta,
            "baseline_quantity": row.quantity_base,
            "support_lower": level.lower, "support_upper": level.upper,
            "zone_atr": level.atr, "break_threshold": threshold,
            "zone_available_at": level.available_at, "reactions": int(level.reactions),
            "first_confirmed_break": str(first_break),
            "break_close": float(breaches.iloc[0].close) if len(breaches) else None,
            "support_fill": row.exit_price_support,
            "checks": {"prefix_level_match": prefix_match, "pivots_confirmed_before_entry": prior_confirmed,
                       "first_break_next_open": expected_fill == support_exit, "fill_matches_cost_model": bool(fill_match)},
            "censored_baseline": row.exit_reason_base == "end_of_data",
            "post_exit_low": float(path.low.min()) if len(path) else None,
            "post_exit_high": float(path.high.max()) if len(path) else None,
            "daily_closes": {str(t.date()): float(v) for t, v in daily_path.close.items()},
        })
    return results


def paired_deltas(source):
    frame = pd.read_csv(source/"paired_entries.csv")
    base = frame.loc[frame.policy.eq("baseline")]
    support = frame.loc[frame.policy.eq("support_only")]
    joined = base.merge(support, on=["symbol", "entry_time"], suffixes=("_base", "_support"), validate="one_to_one")
    joined = joined.loc[joined.complete_base & joined.complete_support].copy()
    joined["delta_bps"] = joined.return_bps_support-joined.return_bps_base
    joined["date"] = pd.to_datetime(joined.entry_time).dt.date
    return joined


def block_intervals(pairs, dates, repetitions=5000):
    daily = pairs.groupby("date").delta_bps.agg(["sum", "count"]).reindex(dates, fill_value=0)
    values, n = daily.to_numpy(), len(daily)
    if n < 20 or repetitions < 1:
        raise ValueError("Bootstrap requires at least 20 session dates and a positive replication count")
    results = []
    for length in (5, 10, 20):
        rng = np.random.default_rng(20260928)
        estimates = []
        for _ in range(repetitions):
            starts = rng.integers(0, n-length+1, size=int(np.ceil(n/length)))
            indices = (starts[:, None]+np.arange(length)).ravel()[:n]
            total, count = values[indices].sum(axis=0)
            if count:
                estimates.append(total/count)
        lower, upper = np.quantile(estimates, [.025, .975])
        results.append({"block_sessions": length, "replicates": len(estimates),
                        "mean_delta_bps": float(pairs.delta_bps.mean()),
                        "ci95_lower_bps": float(lower), "ci95_upper_bps": float(upper)})
    return results


def data_inventory(data, source):
    records = []
    for symbol in pd.read_csv(source/"universe.csv").symbol:
        files = sorted((data/symbol).glob("*.parquet"))
        first = pd.read_parquet(files[0], columns=[]).index.min()
        last = pd.read_parquet(files[-1], columns=[]).index.max()
        records.append({"symbol": symbol, "first": str(first), "last": str(last)})
    return records


def report(source, output, data, stress):
    output.mkdir(parents=True, exist_ok=True)
    audit_path = output/"trade_audit.json"
    audits = audit_changes(source, data)
    for trade in audits:
        trade["corporate_action_review"] = (
            trade["symbol"] == "ITC" and trade["entry"][:10] <= "2025-01-06" <= trade["support_exit"][:10])
    audit_path.write_text(json.dumps(audits, indent=2, allow_nan=False))
    inventory = data_inventory(data, source)
    pairs = paired_deltas(source)
    dates = pd.read_parquet(source/"execution/RELIANCE.parquet", columns=["timestamp"]).timestamp.dt.date.unique()
    intervals = block_intervals(pairs, dates)
    metadata = json.loads((source/"metadata.json").read_text())
    root = Path(__file__).resolve().parents[1]
    source_matches = {name: hashlib.sha256((root/name).read_bytes()).hexdigest() == digest
                      for name, digest in metadata["source_sha256"].items()}
    sensitivity, statuses = [], []
    for folder in [source, *stress]:
        meta_path = folder/"metadata.json"
        if not meta_path.exists():
            statuses.append({"report": str(folder), "status": "missing"})
            continue
        meta = json.loads(meta_path.read_text())
        statuses.append({"report": str(folder), "status": meta["status"]})
        if meta["status"] != "complete":
            continue
        if meta["settings"] != metadata["settings"]:
            raise ValueError("Cost run changed SR settings")
        if {k:v for k,v in meta["config"].items() if k != "slippage_bps"} != {k:v for k,v in metadata["config"].items() if k != "slippage_bps"}:
            raise ValueError("Cost run changed more than slippage")
        if meta["source_sha256"] != metadata["source_sha256"]:
            raise ValueError("Cost run used different simulator source")
        comparison = pd.read_csv(folder/"comparison.csv")
        baseline = comparison.loc[comparison.policy.eq("baseline")].iloc[0]
        for row in comparison.to_dict("records"):
            sensitivity.append({"slippage_bps_per_side": meta["config"]["slippage_bps"],
                                "policy": row["policy"], "total_return_pct": 100*row["total_return"],
                                "drawdown_pct": 100*row["max_drawdown_minute_marks"],
                                "delta_vs_baseline_currency": row["final_equity"]-baseline.final_equity,
                                "trades": row["trades"], "profit_factor": row["profit_factor"]})
    hdfc_delta = sum(r["fixed_baseline_quantity_delta"] for r in audits if r["symbol"] == "HDFCBANK")
    all_delta = sum(r["fixed_baseline_quantity_delta"] for r in audits)
    action_event = pairs.symbol.eq("ITC") & pairs.entry_time.str.startswith("2024-12-23")
    other_clean = pairs.loc[~action_event & pairs.symbol.ne("HDFCBANK")]
    facts = {"source": str(source), "statuses": statuses, "source_hash_matches": source_matches,
             "data_inventory": inventory, "paired_complete_entries": len(pairs),
             "block_bootstrap": intervals,
             "delta_bps_excluding_hdfcbank": float(pairs.loc[pairs.symbol.ne("HDFCBANK"), "delta_bps"].mean()),
             "fixed_quantity_delta": all_delta, "hdfcbank_fixed_quantity_delta": hdfc_delta,
             "delta_bps_excluding_hdfcbank_and_flagged_itc": float(other_clean.delta_bps.mean()),
             "cost_sensitivity": sensitivity,
             "bootstrap_caveat": "Conditional exploratory intervals for selected rules, not multiple-testing adjusted or fresh OOS evidence."}
    (output/"validation.json").write_text(json.dumps(facts, indent=2, allow_nan=False))
    lines = ["# Support-only validation audit", "", "Research only. No strategy rules or baseline reports changed.",
             "", "## Cost sensitivity", "", "Slippage is per side; the existing 12 bps fee per side is unchanged.",
             "", "| Slippage (bps) | Policy | Net return | Drawdown | Extra P&L vs same-cost baseline | Trades |",
             "| --- | --- | ---: | ---: | ---: | ---: |"]
    for r in sensitivity:
        lines.append(f"| {r['slippage_bps_per_side']:g} | {r['policy']} | {r['total_return_pct']:.2f}% | {r['drawdown_pct']:.2f}% | {r['delta_vs_baseline_currency']:+.2f} | {r['trades']} |")
    lines.extend(["", "Job status: "+"; ".join(f"{r['report']}: {r['status']}" for r in statuses),
                  "", "## Material qualification: ITC corporate action", "",
                  "The 2024-12-23 ITC position crossed the 2025-01-06 ITC Hotels demerger record/ex date. The company specified one ITC Hotels share per ten ITC shares, and NSE scheduled a special pre-open session that day.",
                  "Sources: [NSE cash-market circular](https://nsearchives.nseindia.com/content/circulars/CMTR65845.pdf), [NSE entitlement circular](https://nsearchives.nseindia.com/content/circulars/FAOP65846.pdf).",
                  "The saved path moves from a 483.95 close on January 3 to the 450-area support exit on January 6. The simulator has no child-share entitlement ledger or verified structural-level adjustment. This is not a clean ordinary support-break example. Passing timing checks does not establish economic P&L correctness.",
                  "Do not infer a corrected return or subtract the adjustment mechanically: reconcile consistent prices, entitlements, stop/zone adjustments and session handling first. Both exits occur after the entitlement date, so missing entitlement value does not automatically explain their entire incremental difference. The ITC improvement remains qualified, not a validated gain.",
                  "", "## Changed exits", "", "Returns below are net trade returns, not portfolio percentages. Dates are IST.",
                  "Fixed-quantity attribution uses baseline shares, excluding later compounding and sizing changes.",
                  "", "| Stock | Entry | Baseline | Support-only | Increment | Fixed-share P&L difference | Censored baseline |",
                  "| --- | --- | ---: | ---: | ---: | ---: | --- |"])
    for r in audits:
        lines.append(f"| {r['symbol']} | {r['entry'][:10]} | {r['baseline_net_pct']:.2f}% | {r['support_net_pct']:.2f}% | {r['delta_bps']/100:+.2f} pp | {r['fixed_baseline_quantity_delta']:+.2f} | {r['censored_baseline']} |")
    for r in audits:
        lines.extend(["", f"### {r['symbol']} / {r['entry'][:10]}", "",
                      f"Support {r['support_lower']:.4f}-{r['support_upper']:.4f}; frozen daily ATR {r['zone_atr']:.4f}; break threshold {r['break_threshold']:.4f}.",
                      f"Zone available {r['zone_available_at']}, with {r['reactions']} completed independent reactions.",
                      f"First hourly break: {r['first_confirmed_break']}, close {r['break_close']:.4f}. Support exit {r['support_exit']}, fill {r['support_fill']:.4f}.",
                      f"Original exit: {r['baseline_exit']} ({r['baseline_reason']}).",
                      "Checks: "+", ".join(f"{k}={v}" for k,v in r['checks'].items())+".",
                      f"Post-exit observed range until original exit: {r['post_exit_low']:.4f}-{r['post_exit_high']:.4f}. Hindsight diagnostic only, not a signal.",
                      "Daily closing-price path: "+"; ".join(f"{day}: {price:.2f}" for day,price in r['daily_closes'].items())+"."])
    lines.extend(["", "## Sparse-event uncertainty", "",
                  f"{len(pairs)} complete paired entry opportunities; {int(pairs.delta_bps.abs().gt(.01).sum())} have changed returns.",
                  "Moving-block bootstrap resamples observed session dates, keeping same-date stocks together. Seed 20260928; 5,000 draws; zeros retained on no-entry dates.",
                  "Intervals describe mean incremental net basis points per paired entry, not portfolio return. They do not adjust for historical policy selection.",
                  "", "| Block sessions | Mean increment (bps) | 95% interval (bps) |", "| --- | ---: | --- |"])
    for r in intervals:
        lines.append(f"| {r['block_sessions']} | {r['mean_delta_bps']:.3f} | [{r['ci95_lower_bps']:.3f}, {r['ci95_upper_bps']:.3f}] |")
    lines.extend(["", f"At fixed baseline quantities, HDFCBANK contributes {hdfc_delta:.2f} of {all_delta:.2f} incremental currency units. This excludes later portfolio compounding and includes the qualified ITC and censored JIOFIN comparisons.",
                  f"Removing all HDFCBANK entries leaves mean paired increment {facts['delta_bps_excluding_hdfcbank']:.3f} bps. This is a concentration diagnostic, not a new stock exclusion rule.",
                  f"Also removing the specifically flagged ITC corporate-action event leaves {len(other_clean)} paired entries with mean increment {other_clean.delta_bps.mean():.3f} bps. This sensitivity is not a corrected portfolio backtest or authorization to exclude either stock.",
                  "", "## Coverage and fresh validation", "",
                  "All 50 cached histories start on 2024-06-03. The pre-backtest segment was indicator warm-up, not a clean new holdout."])
    endpoints = pd.Series([r["last"] for r in inventory]).value_counts()
    lines.extend(f"- {count} stocks end at {date}." for date,count in endpoints.items())
    latest = max(r["last"] for r in inventory)
    lines.extend(f"- Stale history: {r['symbol']} ends {r['last']}. Repair this before describing the results as complete Nifty 50 coverage." for r in inventory if r["last"] < latest)
    lines.extend(["", "No cached post-study validation period was found. Both earlier and later study periods have already been examined during strategy development.",
                  "", "## Frozen prospective protocol", "",
                  "1. Repair missing history, verify corporate actions and exchange-session coverage; rerun the fixed policies without tuning. A repaired past sample remains development data.",
                  "2. Freeze baseline versus support-only, entry conditions, sizing, 6% stop, 6% target, ten-session cap and current SR settings. Archive source hashes, data versions and the universe policy before collecting validation outcomes.",
                  "3. Start on the first complete NSE session after the freeze. Use historical bars only for warm-up; paper-record newly occurring entries and time-stamped support decisions. No live orders are authorized by this audit.",
                  "4. Use one predeclared 12-month evaluation date. Review data/execution failures during collection, not strategy rankings. If fewer than 20 support-specific exit decisions occur, label the result sparse/inconclusive; any extension must keep rules unchanged. Twenty events is not a power guarantee.",
                  "5. Compare net paired expectancy and the shared-cash portfolios, including drawdown, tail losses, holding time, exposure, realistic fees and liquidity/gap stress. Report uncertainty and concentration, not just the best return.",
                  "6. Do not promote on this development sample alone. No automatic live deployment, stock exclusions, support extensions or averaging down.",
                  "", "Full machine-readable evidence is in trade_audit.json and validation.json beside this report."])
    (output/"report.md").write_text("\n".join(lines)+"\n")
    print(json.dumps({"audited_trades": len(audits), "all_checks_pass": all(all(r["checks"].values()) for r in audits),
                      "bootstrap": intervals, "statuses": statuses, "report": str(output/"report.md")}, indent=2))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--source", type=Path, default=Path("reports/nifty50-sr-exits-v1"))
    parser.add_argument("--out", type=Path, default=Path("reports/nifty50-sr-validation-v1"))
    parser.add_argument("--data", type=Path, default=Path("data/canonical/stocks/minute"))
    parser.add_argument("--stress", type=Path, nargs="*", default=[Path("reports/nifty50-sr-exits-slip10-v1"), Path("reports/nifty50-sr-exits-slip20-v1")])
    args = parser.parse_args()
    report(args.source, args.out, args.data, args.stress)
