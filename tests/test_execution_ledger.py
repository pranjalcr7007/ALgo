from dataclasses import replace
import json
from pathlib import Path

import pytest

from nifty_strategy.execution import ExecutionLedger, Fill
from nifty_strategy.production import OrderIntent

ROOT = Path(__file__).resolve().parents[1]
TIME = '2026-10-07T10:15:00+05:30'


def config():
    return json.loads((ROOT/'config/rupeezy-production.json').read_text())


def book(tmp_path):
    result = ExecutionLedger(tmp_path/'ledger.sqlite3',config())
    result.reconcile_paper()
    return result


def buy(ledger, quantity=100):
    order = OrderIntent('buy-1','swing','TEST','BUY',quantity,100)
    ledger.reserve(order,margin_fraction=.25,fee_reserve=20,planned_stop=94,created_at=TIME,
        support=dict(lower=95,upper=96,atr=2))
    return order


def fill(quantity=100, key='trade-1'):
    return Fill(key,'buy-1',quantity,100,10,TIME)


def test_reservations_are_real_contribution_not_virtual_cash(tmp_path):
    ledger = book(tmp_path)
    buy(ledger)
    state = ledger.snapshot()
    assert state['cash'] == 100000 and state['reserve'] == 2520
    assert state['debt'] == 0 and state['positions'] == []
    assert state['available_contribution'] == 97480
    with pytest.raises(ValueError,match='Already'):
        ledger.reserve(OrderIntent('buy-2','swing','TEST','BUY',100,100),margin_fraction=.25,
            fee_reserve=20,planned_stop=94,created_at=TIME)
    ledger.close()


def test_naive_intent_timestamp_is_rejected_without_reservation(tmp_path):
    ledger = book(tmp_path)
    with pytest.raises(ValueError,match='timezone'):
        ledger.reserve(OrderIntent('bad-time','swing','TEST','BUY',100,100),
            planned_stop=94,created_at='2026-10-07T10:15:00')
    assert ledger.orders()==[]
    ledger.close()


def test_fill_driven_balances_and_immediate_sale_principal_repayment(tmp_path):
    ledger = book(tmp_path)
    buy(ledger)
    ledger.apply_fill(fill())
    state = ledger.snapshot()
    assert state['cash'] == 97490 and state['debt'] == 7500
    assert state['nav'] == 99990 and state['reserve'] == 0
    ledger.reserve(OrderIntent('sell-1','swing','TEST','SELL',100,110),position_id='buy-1',created_at=TIME)
    ledger.apply_fill(Fill('sell-trade','sell-1',100,110,10,TIME))
    state = ledger.snapshot()
    assert state['positions'] == [] and state['debt'] == 0
    assert state['cash'] == state['nav'] == 100980
    assert state['reconciliation_error'] == 0
    ledger.close()


def test_partial_fill_protection_replacement_requires_cancel_ack(tmp_path):
    ledger = book(tmp_path)
    buy(ledger)
    ledger.apply_fill(fill(25))
    command = ledger.protection_commands()[0]
    assert command['quantity'] == 25
    ledger.acknowledge_protection('buy-1',command['generation'],'paper:oco-1')
    ledger.apply_fill(fill(25,'trade-2'))
    replacement = ledger.protection_commands()[0]
    assert replacement['quantity'] == 50 and replacement['cancel_before_replace'] == 'paper:oco-1'
    with pytest.raises(ValueError,match='cancellation'):
        ledger.acknowledge_protection('buy-1',replacement['generation'],'paper:oco-2')
    ledger.confirm_protection_cancelled('buy-1','paper:oco-1')
    ledger.acknowledge_protection('buy-1',replacement['generation'],'paper:oco-2')
    ledger.close()


def test_trade_id_replay_survives_restart_without_double_counting(tmp_path):
    ledger = book(tmp_path)
    buy(ledger)
    ledger.apply_fill(fill(25))
    before = ledger.snapshot()
    ledger.close()
    ledger = ExecutionLedger(tmp_path/'ledger.sqlite3',config())
    assert ledger.apply_fill(fill(25)) == 'DUPLICATE'
    assert ledger.snapshot() == before
    with pytest.raises(ValueError,match='Conflicting'):
        ledger.apply_fill(replace(fill(25),fees=11))
    ledger.close()


def test_uncertainty_keeps_reservations_and_requires_reconciliation(tmp_path):
    ledger = book(tmp_path)
    buy(ledger)
    ledger.set_order_state('buy-1','UNKNOWN')
    assert ledger.snapshot()['reserve'] == 2520
    with pytest.raises(ValueError,match='Uncertain'):
        ledger.reconcile_paper()
    with pytest.raises(ValueError,match='cumulative'):
        ledger.set_order_state('buy-1','CANCELLED',confirmed_filled=10)
    ledger.set_order_state('buy-1','CANCELLED',confirmed_filled=0)
    assert ledger.snapshot()['reserve'] == 0
    ledger.reconcile_paper()
    assert ledger.snapshot()['account']['entry_halt'] is None
    ledger.close()


def test_cancelled_entry_and_late_unreconciled_fill_are_not_silently_applied(tmp_path):
    ledger = book(tmp_path)
    buy(ledger)
    ledger.apply_fill(fill(25))
    ledger.set_order_state('buy-1','CANCELLED',confirmed_filled=25)
    before = ledger.snapshot()
    with pytest.raises(ValueError,match='reconcile'):
        ledger.apply_fill(fill(25,'late-trade'))
    assert ledger.snapshot() == before
    ledger.close()


def test_competing_exits_cannot_oversell_or_bypass_installed_protection(tmp_path):
    ledger = book(tmp_path)
    buy(ledger)
    ledger.apply_fill(fill())
    ledger.acknowledge_protection('buy-1',1,'paper:oco')
    sell = OrderIntent('sell-1','swing','TEST','SELL',100,100)
    with pytest.raises(ValueError,match='Cancel'):
        ledger.reserve(sell,position_id='buy-1',created_at=TIME)
    ledger.confirm_protection_cancelled('buy-1','paper:oco')
    ledger.reserve(sell,position_id='buy-1',created_at=TIME)
    with pytest.raises(ValueError,match='oversell'):
        ledger.reserve(replace(sell,intent_id='sell-2',quantity=1),position_id='buy-1',created_at=TIME)
    assert ledger.protection_commands() == []
    ledger.close()


def test_explicit_interest_gst_debits_are_idempotent(tmp_path):
    ledger = book(tmp_path)
    ledger.charge('interest-1',100,'interest')
    ledger.charge('gst-1',18,'financing_gst')
    ledger.charge('interest-1',100,'interest')
    assert ledger.snapshot()['nav'] == 99882
    assert ledger.snapshot()['reconciliation_error'] == 0
    ledger.close()


def test_live_mode_and_broker_fills_cannot_leak_into_paper_book(tmp_path):
    with pytest.raises(ValueError,match='Live'):
        ExecutionLedger(tmp_path/'live.sqlite3',{**config(),'live_enabled':True})
    ledger = book(tmp_path)
    buy(ledger)
    with pytest.raises(ValueError,match='paper fills'):
        ledger.apply_fill(replace(fill(),source='BROKER'))
    ledger.close()


def test_cash20l_latch_observes_marked_net_nav_and_survives_restart(tmp_path):
    cfg = {**config(),'initial_real_capital':2000000}
    ledger = ExecutionLedger(tmp_path/'ledger.sqlite3',cfg)
    ledger.reconcile_paper()
    assert ledger.funding(TIME)['product'] == 'DELIVERY'
    ledger.charge('loss',100000,'broker_adjustment')
    ledger.close()
    ledger = ExecutionLedger(tmp_path/'ledger.sqlite3',cfg)
    assert ledger.funding(TIME)['product'] == 'DELIVERY'
    assert float(ledger.funding(TIME)['target_notional']) == pytest.approx(1900000/6)
    ledger.close()
