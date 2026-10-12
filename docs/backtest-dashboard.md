# Backtest dashboard

Start from the repository root:

```bash
.venv/bin/python scripts/backtest_dashboard.py --port 8765
```

Open http://127.0.0.1:8765. The service listens on localhost only and reads reports without modifying them. Use another port if 8765 is occupied.

The report selector discovers folders beneath `reports/` containing `summary.json` and `trades.csv`, with initial and final equity recorded in the summary. Unsupported report formats are not listed. Daily charts and monthly returns additionally require `equity.csv` with `date` and `equity` columns. Refresh discovers newly completed reports.

Views include daily account equity and drawdown, monthly marked-to-market account returns, financing and reconciliation, searchable trade ledgers with outcome/date filters and CSV export, stock contributions, exit reasons, run comparisons, and configuration metadata.

## Accounting conventions

- Account equity and monthly account returns include interest already debited by the simulator and marked-to-market positions.
- Trade, stock, and exit-reason P&L reflect the recorded trade ledger, before account-level funding interest. Recorded trade fees are already deducted from trade P&L; do not subtract them again.
- Reconciliation checks trade P&L minus reported interest against final equity minus initial cash. A discrepancy warrants inspecting the source report, open positions, and any external cash flows.
- Daily chart drawdown uses daily closing equity and the initial capital reference. The headline minute-mark drawdown is taken from the summary and can be worse.
- Monthly returns use previous month-end equity, with initial capital as the first month's denominator. Missing calendar months are omitted, not invented.
- Profit factor and trade win rate are ledger statistics, not interest-adjusted account statistics.
- Comparisons do not standardize periods, universes, execution costs, or leverage. Review configuration before interpreting differences.
- This dashboard does not validate broker realism, corporate-action adjustments, historical fundamentals, or out-of-sample validity.

Focused tests:

```bash
.venv/bin/python -m pytest -q tests/test_backtest_dashboard.py
```
