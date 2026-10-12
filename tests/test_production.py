from dataclasses import replace
import pytest
from nifty_strategy.production import OrderIntent, PaperOrderJournal, swing_quantity


def funding_config():
    return dict(strategy_id='weekly-cash20l', etf_cash_only_nav_threshold=2000000,
        etf_allocation_reference=4, etf_slots=6,
        etf_cash_only_transition='permanent_new_entries_only_grandfather_existing_mtf')


def test_journal_survives_restart_and_rejects_conflicting_duplicate(tmp_path):
    path = tmp_path / "orders.sqlite3"
    intent = OrderIntent("signal-1", "swing", "SBIN", "BUY", 10, 800)
    journal = PaperOrderJournal(path)
    assert journal.record(intent) == "PAPER_PENDING"
    journal.close()
    journal = PaperOrderJournal(path)
    assert journal.record(intent) == "PAPER_PENDING"
    with pytest.raises(ValueError, match="reused"):
        journal.record(replace(intent, quantity=20))
    assert journal.db.execute("SELECT COUNT(*) FROM orders").fetchone()[0] == 1
    journal.close()


@pytest.mark.parametrize("changes", [{"quantity": True}, {"quantity": 0},
                                      {"limit_price": float("nan")}, {"side": "SHORT"}])
def test_invalid_intents(changes):
    with pytest.raises(ValueError):
        replace(OrderIntent("a", "etf", "GOLDBEES", "BUY", 10, 100), **changes).validate()


def test_shared_real_risk_and_margin_cap():
    args = dict(nav=500000, available_contribution=100000, margin_fraction=.25,
                entry_price=100, stop_price=94, existing_stop_risk=45000)
    assert swing_quantity(**args) == 833
    assert swing_quantity(**{**args, "existing_stop_risk": 50000}) == 0
    assert swing_quantity(**{**args, "available_contribution": 1000}) == 40


def test_cash20l_latch_survives_restart_and_nav_decline(tmp_path):
    path = tmp_path/'orders.sqlite3'
    journal = PaperOrderJournal(path)
    config = funding_config()
    policy = journal.etf_funding(config, nav=100000, observed_at='2026-10-07T10:00:00+05:30')
    assert policy['product'] == 'MTF'
    assert policy['target_notional'] == pytest.approx(400000/6)
    policy = journal.etf_funding(config, nav=2000000, observed_at='2026-10-07T11:00:00+05:30')
    since = policy['cash_only_since']
    assert policy['product'] == 'DELIVERY'
    assert policy['target_notional'] == pytest.approx(2000000/6)
    assert policy['existing_mtf_holdings_action'] == 'retain_until_normal_exit'
    journal.close()
    journal = PaperOrderJournal(path)
    policy = journal.etf_funding(config, nav=1900000, observed_at='2026-10-08T10:00:00+05:30')
    assert policy['cash_only_since'] == since
    assert policy['product'] == 'DELIVERY'
    assert policy['target_notional'] == pytest.approx(1900000/6)
    assert journal.db.execute('SELECT COUNT(*) FROM orders').fetchone()[0] == 0
    journal.close()


def test_persisted_funding_policy_cannot_be_reset_silently(tmp_path):
    journal = PaperOrderJournal(tmp_path/'orders.sqlite3')
    config = funding_config()
    journal.etf_funding(config, nav=2000000, observed_at='2026-10-07T10:00:00+05:30')
    with pytest.raises(ValueError, match='policy changed'):
        journal.etf_funding({**config, 'etf_cash_only_nav_threshold': 3000000},
            nav=1900000, observed_at='2026-10-08T10:00:00+05:30')
    journal.close()


def test_funding_observation_rejects_naive_time_or_invalid_nav(tmp_path):
    journal = PaperOrderJournal(tmp_path/'orders.sqlite3')
    with pytest.raises(ValueError, match='timezone'):
        journal.etf_funding(funding_config(), nav=100000, observed_at='2026-10-07T10:00:00')
    with pytest.raises(ValueError, match='NAV'):
        journal.etf_funding(funding_config(), nav=float('nan'), observed_at='2026-10-07T10:00:00+05:30')
    journal.close()


def test_one_lakh_pilot_keeps_real_risk_binding():
    assert swing_quantity(nav=100000, available_contribution=100000, margin_fraction=.25,
        entry_price=100, stop_price=94, existing_stop_risk=0) == 1666


def test_twenty_lakh_virtual_sizing_default_and_explicit_override():
    args = dict(nav=2000000, available_contribution=1000000, margin_fraction=.25,
        entry_price=100, stop_price=90, existing_stop_risk=0)
    assert swing_quantity(**args) == 4800
    assert swing_quantity(**args, virtual_capital=5000000) == 12000
    assert swing_quantity(**{**args, 'stop_price': 95}) == 8000
