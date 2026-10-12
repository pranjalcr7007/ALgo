import json
from pathlib import Path

import pandas as pd
import pytest

from scripts.summarize_production_backtest import summarize


def fixture(tmp_path):
    root = Path(__file__).resolve().parents[1]
    config = json.loads((root/'config/rupeezy-production.json').read_text())
    summary = dict(initial_cash=100000., final_equity=100010., open_unrealized_pnl=5.,
        total_transaction_fees=2., interest_paid=15., financing_interest_before_gst=15/1.18,
        financing_gst=15*18/118, mtf=dict(virtual_capital=2000000., annual_rate=.1499*1.18),
        start='2023-05-02', end='2026-08-31', total_return=.0001, cagr=.00003,
        max_drawdown_daily=0., max_drawdown_minute_marks=0., win_rate=1., margin_liquidations=0)
    for name, value in [('production-config.json', config), ('summary.json', summary),
        ('metadata.json', dict(status='complete', production_config=config,
            config=dict(canonical_dataset_id='test-only')))]:
        (tmp_path/name).write_text(json.dumps(value))
    pd.DataFrame([dict(strategy='swing', pnl=20., return_bps=200., holding_calendar_days=2.)]).to_csv(tmp_path/'trades.csv', index=False)
    pd.DataFrame([dict(strategy='swing', fees=2.)]).to_csv(tmp_path/'fills.csv', index=False)
    pd.DataFrame([dict(total=2., brokerage=2.)]).to_csv(tmp_path/'charges.csv', index=False)
    pd.DataFrame([dict(date='2023-05-02', equity=100010.)]).to_csv(tmp_path/'equity.csv', index=False)
    for name in ('stock-qa.csv', 'etf-qa.csv'):
        pd.DataFrame([dict(status='accepted')]).to_csv(tmp_path/name, index=False)
    return summary


def test_combined_metrics_and_unrealized_pnl_reconcile(tmp_path):
    fixture(tmp_path)
    summary = summarize(tmp_path)
    assert summary['open_position_pnl'] == 5.
    assert summary['expectancy_pnl'] == 20.
    assert summary['tail_5pct_mean_pnl'] == 20.
    assert 'not a live-execution certificate' in (tmp_path/'report.md').read_text()
    validation = json.loads((tmp_path/'validation.json').read_text())
    assert all(abs(value) < .001 for value in validation['reconciliation_errors'].values())


def test_report_refuses_non_reconciling_fees(tmp_path):
    fixture(tmp_path)
    pd.DataFrame([dict(total=99.)]).to_csv(tmp_path/'charges.csv', index=False)
    with pytest.raises(ValueError, match='reconciliation'):
        summarize(tmp_path)
