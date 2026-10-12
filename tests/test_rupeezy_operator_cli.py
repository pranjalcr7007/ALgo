import json
from pathlib import Path
import sys

import pytest

from nifty_strategy.execution import ExecutionLedger
from scripts import rupeezy_operator

CONFIG=Path(__file__).resolve().parents[1]/'config/rupeezy-production.json'


def test_halt_command_changes_only_existing_isolated_paper_book(tmp_path,monkeypatch,capsys):
    cfg=json.loads(CONFIG.read_text())
    path=tmp_path/'runtime/rupeezy/paper-live/pilot.sqlite3'
    ledger=ExecutionLedger(path,cfg)
    ledger.reconcile_paper()
    before=ledger.snapshot()
    ledger.close()
    monkeypatch.setattr(rupeezy_operator,'ROOT',tmp_path)
    monkeypatch.setattr(sys,'argv',['rupeezy_operator.py','halt-paper-entries',
        '--config',str(CONFIG),'--paper-journal',str(path)])
    assert rupeezy_operator.main()==0
    result=json.loads(capsys.readouterr().out)
    assert result['broker_orders_sent']==0 and not result['real_holdings_modified']
    ledger=ExecutionLedger(path,cfg)
    after=ledger.snapshot()
    assert after['cash']==before['cash'] and after['positions']==before['positions']
    assert after['account']['entry_halt']=='operator_kill_paper_entries'
    ledger.close()


@pytest.mark.parametrize('relative',['runtime/rupeezy/broker-observations.sqlite3','runtime/rupeezy/paper-live/missing.sqlite3'])
def test_halt_command_refuses_real_or_nonexistent_journal(tmp_path,monkeypatch,relative):
    monkeypatch.setattr(rupeezy_operator,'ROOT',tmp_path)
    path=tmp_path/relative
    if path.name=='broker-observations.sqlite3':
        ledger=ExecutionLedger(path,json.loads(CONFIG.read_text()))
        ledger.close()
    monkeypatch.setattr(sys,'argv',['rupeezy_operator.py','halt-paper-entries',
        '--config',str(CONFIG),'--paper-journal',str(path)])
    with pytest.raises(SystemExit) as error:
        rupeezy_operator.main()
    assert error.value.code==2
