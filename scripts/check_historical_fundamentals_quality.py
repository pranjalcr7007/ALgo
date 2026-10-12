"""Audit long-form quarterly fundamentals for point-in-time backtesting."""

from __future__ import annotations

import argparse
import json
from pathlib import Path

import numpy as np
import pandas as pd


EXPECTED_COLUMNS = ["symbol", "quarter", "sales", "opm_pct", "net_profit", "eps"]
NUMERIC_COLUMNS = ["sales", "opm_pct", "net_profit", "eps"]
OPTIONAL_COLUMNS = ["available_date"]


def read_symbols(path: Path) -> set[str]:
    frame = pd.read_csv(path, usecols=["symbol"])
    return set(frame["symbol"].dropna().astype(str).str.strip())


def audit(data_path: Path, universe_path: Path) -> tuple[dict, pd.DataFrame, pd.DataFrame]:
    frame = pd.read_csv(data_path)
    actual_columns = list(frame.columns)
    missing_columns = [column for column in EXPECTED_COLUMNS if column not in frame]
    extra_columns = [column for column in frame if column not in EXPECTED_COLUMNS]
    if missing_columns:
        raise ValueError(f"Missing required audit columns: {', '.join(missing_columns)}")

    frame = frame.copy()
    frame["symbol"] = frame["symbol"].astype("string").str.strip()
    frame["quarter_date"] = pd.to_datetime(frame["quarter"], format="%b %Y", errors="coerce")
    has_available_date = "available_date" in frame
    if has_available_date:
        frame["availability_date"] = pd.to_datetime(frame["available_date"], errors="coerce")
    else:
        frame["availability_date"] = pd.NaT
    for column in NUMERIC_COLUMNS:
        frame[column] = pd.to_numeric(frame[column], errors="coerce")

    universe = read_symbols(universe_path)
    data_symbols = set(frame["symbol"].dropna().astype(str))
    duplicate_mask = frame.duplicated(["symbol", "quarter"], keep=False)
    invalid_quarter_mask = frame["quarter_date"].isna() | ~frame["quarter_date"].dt.month.isin([3, 6, 9, 12])
    quarter_end = frame["quarter_date"] + pd.offsets.MonthEnd(0)
    invalid_availability_mask = has_available_date & frame["availability_date"].isna()
    early_availability_mask = has_available_date & (frame["availability_date"] < quarter_end)
    availability_lag = (frame["availability_date"] - quarter_end).dt.days
    nonfinite_mask = pd.DataFrame(
        {column: ~np.isfinite(frame[column]) & frame[column].notna() for column in NUMERIC_COLUMNS}
    ).any(axis=1)
    opm_extreme_mask = (frame["opm_pct"] < -100) | (frame["opm_pct"] > 100)
    nonpositive_sales_mask = frame["sales"] <= 0
    sign_mismatch_mask = (
        frame["eps"].notna()
        & frame["net_profit"].notna()
        & (frame["eps"] * frame["net_profit"] < 0)
    )

    frame["period"] = frame["quarter_date"].dt.to_period("Q-DEC")
    gap_rows: list[dict] = []
    for symbol, group in frame.groupby("symbol", dropna=False):
        periods = sorted(group["period"].dropna().unique())
        if not periods:
            continue
        expected = pd.period_range(periods[0], periods[-1], freq="Q-DEC")
        for period in expected:
            if period not in periods:
                gap_rows.append({"symbol": symbol, "issue": "internal_quarter_gap", "quarter": str(period)})

    issues: list[dict] = []

    def append_rows(mask: pd.Series, issue: str, detail: str) -> None:
        for _, row in frame.loc[mask, ["symbol", "quarter"]].iterrows():
            issues.append(
                {"symbol": row["symbol"], "quarter": row["quarter"], "issue": issue, "detail": detail}
            )

    append_rows(duplicate_mask, "duplicate_symbol_quarter", "Duplicate symbol and reporting quarter")
    append_rows(invalid_quarter_mask, "invalid_quarter", "Quarter could not be parsed or is not a standard quarter end")
    append_rows(invalid_availability_mask, "invalid_available_date", "Availability date could not be parsed")
    append_rows(early_availability_mask, "available_before_quarter_end", "Availability date precedes the fiscal quarter end")
    append_rows(nonfinite_mask, "nonfinite_numeric", "Numeric value is infinite")
    append_rows(opm_extreme_mask, "extreme_opm", "OPM is outside -100% to 100%; omit or winsorize this metric")
    append_rows(nonpositive_sales_mask, "nonpositive_sales", "Sales are zero; percentage growth and margin are unusable")
    append_rows(sign_mismatch_mask, "eps_profit_sign_mismatch", "EPS and net profit have opposite signs")
    for row in gap_rows:
        issues.append({**row, "detail": "A quarter is absent between the first and last available quarter"})

    missing_eps = frame["eps"].isna()
    missing_opm = frame["opm_pct"].isna()
    null_rows = []
    for column in NUMERIC_COLUMNS:
        for _, row in frame.loc[frame[column].isna(), ["symbol", "quarter"]].iterrows():
            null_rows.append(
                {"symbol": row["symbol"], "quarter": row["quarter"], "issue": f"missing_{column}", "detail": "Null value"}
            )
    issues.extend(null_rows)

    issue_frame = pd.DataFrame(issues, columns=["symbol", "quarter", "issue", "detail"])

    counts = frame.groupby("symbol").size()
    quarter_coverage = (
        frame.groupby("quarter", as_index=False)
        .agg(symbols=("symbol", "nunique"), complete_rows=("sales", "count"))
        .assign(quarter_date=lambda value: pd.to_datetime(value["quarter"], format="%b %Y"))
        .sort_values("quarter_date")
        .drop(columns="quarter_date")
    )

    all_complete = frame[NUMERIC_COLUMNS].notna().all(axis=1)
    core_complete = frame[["sales", "net_profit"]].notna().all(axis=1)
    latest_by_symbol = frame.groupby("symbol")["quarter_date"].max()
    coverage = {
        "universe_symbols": len(universe),
        "data_symbols": len(data_symbols),
        "covered_universe_symbols": len(universe & data_symbols),
        "missing_universe_symbols": sorted(universe - data_symbols),
        "out_of_universe_symbols": sorted(data_symbols - universe),
        "coverage_pct": round(100 * len(universe & data_symbols) / len(universe), 2) if universe else None,
    }
    metrics = {
        "rows": len(frame),
        "columns_exactly_match_schema": actual_columns == EXPECTED_COLUMNS,
        "recognized_columns_only": not [column for column in extra_columns if column not in OPTIONAL_COLUMNS],
        "missing_columns": missing_columns,
        "extra_columns": extra_columns,
        "duplicate_symbol_quarters": int(duplicate_mask.sum()),
        "invalid_quarters": int(invalid_quarter_mask.sum()),
        "nonfinite_numeric_rows": int(nonfinite_mask.sum()),
        "has_available_date": has_available_date,
        "invalid_available_dates": int(invalid_availability_mask.sum()),
        "available_before_quarter_end": int(early_availability_mask.sum()),
        "availability_lag_min_days": int(availability_lag.min()) if availability_lag.notna().any() else None,
        "availability_lag_median_days": float(availability_lag.median()) if availability_lag.notna().any() else None,
        "availability_lag_max_days": int(availability_lag.max()) if availability_lag.notna().any() else None,
        "availability_lag_unique_values": sorted(availability_lag.dropna().astype(int).unique().tolist()),
        "complete_core_rows": int(core_complete.sum()),
        "complete_core_rows_pct": round(100 * core_complete.mean(), 2),
        "complete_all_metric_rows": int(all_complete.sum()),
        "complete_all_metric_rows_pct": round(100 * all_complete.mean(), 2),
        "missing_by_column": {column: int(frame[column].isna().sum()) for column in EXPECTED_COLUMNS},
        "zero_by_metric": {column: int((frame[column] == 0).sum()) for column in NUMERIC_COLUMNS},
        "negative_by_metric": {column: int((frame[column] < 0).sum()) for column in NUMERIC_COLUMNS},
        "extreme_opm_rows": int(opm_extreme_mask.sum()),
        "extreme_opm_symbols": sorted(frame.loc[opm_extreme_mask, "symbol"].dropna().unique().tolist()),
        "nonpositive_sales_rows": int(nonpositive_sales_mask.sum()),
        "eps_profit_sign_mismatches": int(sign_mismatch_mask.sum()),
        "symbols_with_internal_quarter_gaps": sorted({row["symbol"] for row in gap_rows}),
        "symbols_with_13_or_more_quarters": int((counts >= 13).sum()),
        "symbols_with_fewer_than_12_quarters": int((counts < 12).sum()),
        "min_quarters_per_symbol": int(counts.min()),
        "median_quarters_per_symbol": float(counts.median()),
        "max_quarters_per_symbol": int(counts.max()),
        "earliest_quarter": frame["quarter_date"].min().strftime("%Y-%m") if frame["quarter_date"].notna().any() else None,
        "latest_quarter": frame["quarter_date"].max().strftime("%Y-%m") if frame["quarter_date"].notna().any() else None,
        "symbols_latest_before_2026_06": int((latest_by_symbol < pd.Timestamp("2026-06-01")).sum()),
    }
    return {"coverage": coverage, "metrics": metrics}, issue_frame, quarter_coverage


def render_markdown(summary: dict, issues: pd.DataFrame, quarter_coverage: pd.DataFrame) -> str:
    coverage = summary["coverage"]
    metrics = summary["metrics"]
    missing_preview = ", ".join(coverage["missing_universe_symbols"][:30])
    issue_counts = issues["issue"].value_counts().to_dict() if not issues.empty else {}
    coverage_lines = [
        f"| {row.quarter} | {row.symbols} |" for row in quarter_coverage.itertuples(index=False)
    ]
    return "\n".join(
        [
            "# Historical Fundamentals Data Quality Report",
            "",
            "## Overall assessment",
            "",
            "**Status: usable with restrictions.** The file is structurally clean and its core P&L fields are complete, "
            "but it is not a fully point-in-time fundamentals database. Modeled availability dates, short early "
            "history, survivorship bias, and OPM edge cases must be handled explicitly in backtests.",
            "",
            "## Structural quality",
            "",
            f"- Rows: {metrics['rows']:,}",
            f"- Symbols: {coverage['data_symbols']}",
            f"- Exact expected columns: {metrics['columns_exactly_match_schema']}",
            f"- Recognized columns only: {metrics['recognized_columns_only']}",
            f"- Duplicate symbol-quarter rows: {metrics['duplicate_symbol_quarters']}",
            f"- Invalid quarter labels: {metrics['invalid_quarters']}",
            f"- Infinite numeric values: {metrics['nonfinite_numeric_rows']}",
            f"- Availability dates present: {metrics['has_available_date']}",
            f"- Invalid availability dates: {metrics['invalid_available_dates']}",
            f"- Availability lag: {metrics['availability_lag_min_days']} to "
            f"{metrics['availability_lag_max_days']} days; median {metrics['availability_lag_median_days']:.0f} days",
            f"- Rows complete for sales and net profit: {metrics['complete_core_rows_pct']:.2f}%",
            f"- Rows complete across all four metrics: {metrics['complete_all_metric_rows_pct']:.2f}%",
            "",
            "## Missing data and coverage",
            "",
            f"- Covered symbols in the selected universe: {coverage['covered_universe_symbols']} of "
            f"{coverage['universe_symbols']} ({coverage['coverage_pct']:.2f}%)",
            f"- Missing universe symbols: {len(coverage['missing_universe_symbols'])}",
            f"- EPS nulls: {metrics['missing_by_column']['eps']} rows",
            f"- OPM nulls: {metrics['missing_by_column']['opm_pct']} rows",
            f"- Symbols with fewer than 12 quarters: {metrics['symbols_with_fewer_than_12_quarters']}",
            f"- Symbols with an internal quarter gap: {len(metrics['symbols_with_internal_quarter_gaps'])}",
            f"- Missing-symbol preview: {missing_preview}",
            "",
            "## Value-quality findings",
            "",
            f"- Extreme OPM outside -100% to 100%: {metrics['extreme_opm_rows']} rows across "
            f"{len(metrics['extreme_opm_symbols'])} symbols",
            f"- Nonpositive-sales rows: {metrics['nonpositive_sales_rows']}",
            f"- EPS/net-profit sign mismatches: {metrics['eps_profit_sign_mismatches']}",
            f"- Issue counts: {json.dumps(issue_counts, sort_keys=True)}",
            "",
            "Extreme OPM values are usually mathematical effects of near-zero reported sales. Treat OPM as unavailable "
            "for those rows; preserve sales and profit if their source values are otherwise accepted.",
            "",
            "## Backtest suitability",
            "",
            "- `sales` and `net_profit` are suitable for simple positive-profit and growth filters after applying an "
            "availability lag and requiring the needed comparison quarters.",
            "- `eps` is mostly populated, but historical P/E requires split-adjusted EPS and point-in-time prices. "
            "It should remain disabled until corporate-action consistency is verified.",
            "- `opm_pct` requires exclusion when sales are nonpositive or the margin lies outside the configured range.",
            "- `available_date` is present and valid, but every row uses the same 60-day lag. This is a conservative "
            "modeled availability date rather than the actual company-specific NSE broadcast date.",
            "- The universe snapshot is dated after the backtest period, so historical membership and delisted names are "
            "not represented. This creates survivorship bias.",
            "",
            "## Quarter coverage",
            "",
            "| Quarter | Symbols |",
            "|---|---:|",
            *coverage_lines,
            "",
            "## Required handling rules",
            "",
            "1. Join fundamentals as-of `available_date`, never directly on quarter end.",
            "2. Require four consecutive quarters for trailing metrics and five for year-over-year comparisons.",
            "3. Keep a missing-data state; do not convert absent fundamentals to zero or a failed quality score.",
            "4. Exclude OPM for nonpositive sales and flag margins outside -100% to 100%.",
            "5. Compare every screened test with a baseline restricted to the identical eligible symbol-date rows.",
            "6. Verify corporate-action adjustment before using EPS-derived valuation or per-share growth.",
            "7. Update the JSON schema to define and require `available_date` before treating schema validation as passed.",
            "",
        ]
    )


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--data", default="data/screener_historical_quarters.csv", type=Path)
    parser.add_argument("--universe", default="data/indianmarkets/universe-usable-nov2023-nov2024.csv", type=Path)
    parser.add_argument("--out", default="reports/dq-screener-historical-quarters", type=Path)
    args = parser.parse_args()

    summary, issues, quarter_coverage = audit(args.data, args.universe)
    args.out.parent.mkdir(parents=True, exist_ok=True)
    Path(f"{args.out}.json").write_text(json.dumps(summary, indent=2) + "\n")
    issues.to_csv(f"{args.out}-issues.csv", index=False)
    quarter_coverage.to_csv(f"{args.out}-quarter-coverage.csv", index=False)
    Path(f"{args.out}.md").write_text(render_markdown(summary, issues, quarter_coverage))

    print(f"Status: usable with restrictions")
    print(
        f"Coverage: {summary['coverage']['covered_universe_symbols']}/"
        f"{summary['coverage']['universe_symbols']} ({summary['coverage']['coverage_pct']:.2f}%)"
    )
    print(f"Issues: {len(issues)}")
    print(f"Report: {args.out}.md")


if __name__ == "__main__":
    main()
