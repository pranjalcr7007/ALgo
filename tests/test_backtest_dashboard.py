import importlib.util
import json
from pathlib import Path

import pandas as pd
import pytest


spec = importlib.util.spec_from_file_location('dashboard', Path(__file__).parents[1] / 'scripts/backtest_dashboard.py')
dashboard = importlib.util.module_from_spec(spec)
spec.loader.exec_module(dashboard)


def test_monthly_returns_and_interest_reconcile(tmp_path, monkeypatch):
    report = tmp_path / 'run' / 'policy'
    report.mkdir(parents=True)
    (report / 'summary.json').write_text(json.dumps(dict(initial_cash=1000, final_equity=1100, interest_paid=10)))
    pd.DataFrame([dict(symbol='ABC', pnl=110, exit_reason='target')]).to_csv(report / 'trades.csv', index=False)
    pd.DataFrame([dict(date='2024-01-05', equity=900, cash=100),
                  dict(date='2024-02-05', equity=1100, cash=1100)]).to_csv(report / 'equity.csv', index=False)
    monkeypatch.setattr(dashboard, 'REPORTS', tmp_path)
    result = dashboard.detail('run/policy')
    assert result['reconciliation'] == 0
    assert sum(row['pnl'] for row in result['monthly']) == 100
    assert result['monthly'][0]['return_pct'] == pytest.approx(-10)
    assert result['equity'][0]['drawdown'] == pytest.approx(-.1)
    assert result['stocks'][0]['pnl'] == 110


def test_report_path_cannot_escape_root(tmp_path, monkeypatch):
    monkeypatch.setattr(dashboard, 'REPORTS', tmp_path)
    with pytest.raises(ValueError):
        dashboard.resolve('../outside')


def test_nonfinite_values_are_json_null():
    assert dashboard.clean(dict(a=float('inf'), b=float('-inf'), c=float('nan'))) == dict(a=None, b=None, c=None)


def test_open_positions_included_in_reconciliation(tmp_path, monkeypatch):
    report=tmp_path/'etf'
    report.mkdir()
    (report/'summary.json').write_text(json.dumps(dict(initial_cash=1000,final_equity=1150,open_position_pnl=50,interest_paid=0)))
    pd.DataFrame([dict(symbol='ETF',pnl=100)]).to_csv(report/'trades.csv',index=False)
    monkeypatch.setattr(dashboard,'REPORTS',tmp_path)
    assert dashboard.detail('etf')['reconciliation']==0


def test_combined_fees_include_open_etf_entry_costs():
    summary = dict(interest_paid=15, sleeves=dict(
        swing=dict(initial_cash=100, final_equity=110, interest_paid=5),
        etf=dict(initial_cash=100, final_equity=120, interest_paid=10,
                 total_transaction_fees=9, open_position_pnl=20)))
    trades = pd.DataFrame([dict(strategy='swing', fees=3), dict(strategy='etf', fees=4)])
    result = dashboard.charges(summary, trades)
    assert result['fees'] == 12
    assert result['interest'] == 15
    assert result['sleeves'][1]['total'] == 19


def test_unreported_fees_are_not_zero():
    result = dashboard.charges(dict(initial_cash=100, final_equity=100), pd.DataFrame())
    assert result['fees'] is None
    assert result['sleeves'][0]['total'] is None
