import json
import sys

import pandas as pd

from scripts import backtest_dashboard as dashboard, export_backtest_dashboard as export


def test_static_export_needs_no_server_and_keeps_the_ledger(tmp_path, monkeypatch):
    report = tmp_path/'report'
    report.mkdir()
    (report/'summary.json').write_text(json.dumps(dict(initial_cash=1000, final_equity=1100, interest_paid=10, total_transaction_fees=5)))
    pd.DataFrame([dict(symbol='ABC', pnl=110., fees=5., exit_reason='target', stop=1.)]).to_csv(report/'trades.csv', index=False)
    pd.DataFrame([dict(date='2024-01-05', equity=1100, cash=1100)]).to_csv(report/'equity.csv', index=False)
    saved = dict(id='old', label='Saved', summary=dict(total_return=1.))
    (tmp_path/'runs.json').write_text(json.dumps([dict(id='new', label='New', path=str(report), notice='Note'), saved]))
    monkeypatch.setattr(sys, 'argv', ['x', '--runs', str(tmp_path/'runs.json'), '--out', str(tmp_path/'site')])
    export.main()
    page = (tmp_path/'site/index.html').read_text()
    assert '/api/' not in page and 'a.download' not in page
    detail = json.loads((tmp_path/'site/run-new.json').read_text())
    assert detail['reconciliation'] == 0 and detail['summary']['notice'] == 'Note'
    assert 'stop' not in detail['trades'][0] and str(tmp_path) not in json.dumps(detail)
    listing = json.loads((tmp_path/'site/runs.json').read_text())
    assert [bool(r.get('reference')) for r in listing] == [False, True]


def test_original_page_still_uses_the_local_server():
    assert "/api/runs" in dashboard.PAGE.read_text()
