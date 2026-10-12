import json
from pathlib import Path

import pytest

from nifty_strategy.execution import ExecutionLedger,Fill
from nifty_strategy.live_signals import SessionCalendar
from nifty_strategy.production import OrderIntent
from nifty_strategy.runtime_safety import PaperSessionRiskGuard

ROOT=Path(__file__).resolve().parents[1]
OPEN='2026-10-08T09:15:00+05:30'


def setup(tmp_path,limit=.01):
    cfg=json.loads((ROOT/'config/rupeezy-production.json').read_text())
    ledger=ExecutionLedger(tmp_path/'paper.sqlite3',cfg)
    ledger.reconcile_paper()
    calendar=SessionCalendar(['2026-10-08','2026-10-09'],source='synthetic test')
    return ledger,PaperSessionRiskGuard(ledger,calendar,limit)


def test_daily_budget_denominator_is_opening_nav_including_fees(tmp_path):
    ledger,guard=setup(tmp_path)
    assert guard.observe(OPEN)['start_nav']=='100000'
    ledger.charge('cost',1000,'broker_adjustment')
    report=guard.observe('2026-10-08T09:16:00+05:30')
    assert report['loss_fraction']=='0.01' and report['breached']
    assert not report['entry_permission']
    assert ledger.snapshot()['account']['entry_halt']=='paper_session_risk:daily_loss_limit'
    guard=PaperSessionRiskGuard(ledger,guard.calendar,.01)
    assert guard.observe('2026-10-08T09:17:00+05:30')['breached']
    ledger.close()


def test_new_session_can_clear_only_this_guards_halt(tmp_path):
    ledger,guard=setup(tmp_path)
    guard.observe(OPEN)
    ledger.charge('cost',1000,'broker_adjustment')
    guard.observe('2026-10-08T09:16:00+05:30')
    result=guard.observe('2026-10-09T09:15:00+05:30')
    assert result['entry_permission'] and result['start_nav']=='99000' and not result['breached']
    ledger.halt_entries('operator_kill')
    assert not guard.observe('2026-10-09T09:15:01+05:30')['entry_permission']
    assert ledger._account()['entry_halt']=='operator_kill'
    ledger.close()


def test_late_bootstrap_cannot_rebase_daily_loss_to_late_nav(tmp_path):
    ledger,guard=setup(tmp_path)
    first=guard.observe('2026-10-08T10:00:00+05:30')
    assert first['start_nav'] is None and first['status']=='opening_baseline_missing'
    assert not first['entry_permission']
    guard=PaperSessionRiskGuard(ledger,guard.calendar,.01)
    assert not guard.observe('2026-10-08T10:01:00+05:30')['entry_permission']
    assert guard.observe('2026-10-09T09:15:00+05:30')['entry_permission']
    ledger.close()


def test_stale_position_marks_never_claim_current_daily_loss(tmp_path):
    ledger,guard=setup(tmp_path)
    guard.observe(OPEN)
    ledger.reserve(OrderIntent('entry','swing','TEST','BUY',10,100),margin_fraction=.25,
        fee_reserve=50,planned_stop=94,created_at=OPEN)
    ledger.apply_fill(Fill('fill','entry',10,100,10,OPEN))
    result=guard.observe('2026-10-08T09:15:03+05:30')
    assert result['status']=='held_marks_stale' and result['loss_fraction'] is None
    ledger.mark('TEST',100,'2026-10-08T09:15:04+05:30')
    assert guard.observe('2026-10-08T09:15:04+05:30')['entry_permission']
    ledger.close()


def test_missing_threshold_halts_and_risk_policy_cannot_silently_change(tmp_path):
    ledger,guard=setup(tmp_path,None)
    assert guard.observe(OPEN)['status']=='policy_not_selected'
    guard=PaperSessionRiskGuard(ledger,guard.calendar,.01)
    assert guard.observe('2026-10-08T09:15:01+05:30')['entry_permission']
    with pytest.raises(ValueError,match='migration'):
        PaperSessionRiskGuard(ledger,guard.calendar,.02)
    with pytest.raises(ValueError,match='migration'):
        PaperSessionRiskGuard(ledger,guard.calendar,None)
    ledger.close()


@pytest.mark.parametrize('limit',[True,False,0,-.01,1,float('nan')])
def test_invalid_daily_loss_limit_is_not_a_default(tmp_path,limit):
    ledger,guard=setup(tmp_path,None)
    with pytest.raises(ValueError):
        PaperSessionRiskGuard(ledger,guard.calendar,limit)
    ledger.close()


def test_backward_clock_and_after_hours_are_not_new_session_evidence(tmp_path):
    ledger,guard=setup(tmp_path)
    assert not guard.observe('2026-10-08T08:59:00+05:30')['entry_permission']
    guard.observe(OPEN)
    guard.observe('2026-10-08T09:15:01+05:30')
    with pytest.raises(ValueError,match='clock'):
        guard.observe(OPEN)
    ledger.close()
