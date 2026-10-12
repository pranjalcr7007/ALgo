from datetime import datetime, timezone

import pytest

from nifty_strategy.production import setup_readiness


def evidence():
    checks = {k: dict(status='ok') for k in ('authentication', 'instruments', 'funds',
        'holdings', 'positions', 'orders', 'quotes', 'sample_margins')}
    checks['authentication'].update(expected_account=True, trading_active=True, mtf_reported=True)
    checks['funds']['nse'] = dict(net_available=100000)
    checks['holdings']['records'] = 0
    checks['positions']['open_records'] = 0
    checks['orders']['nonterminal_records'] = 0
    checks['sample_margins']['failed_or_skipped'] = 0
    return dict(as_of='2026-10-07T10:00:00+05:30', checks=checks)


CONFIG = dict(mode='paper', live_enabled=False, initial_real_capital=100000)
NOW = datetime(2026, 10, 7, 4, 30, tzinfo=timezone.utc)


def test_connectivity_success_is_never_live_authorization():
    result = setup_readiness(CONFIG, evidence(), now=NOW)
    assert result['broker_blockers'] == []
    assert result['live_enabled'] is False and result['orders_sent'] == 0
    assert result['operational_gaps']


def test_failed_holdings_cannot_be_treated_as_empty():
    report = evidence()
    report['checks']['holdings'] = dict(status='failed')
    result = setup_readiness(CONFIG, report, now=NOW)
    assert 'holdings_not_verified' in result['broker_blockers']
    assert 'holdings_reconciliation_incomplete' in result['broker_blockers']


def test_broker_funds_not_assumed_from_config_capital():
    report = evidence()
    report['checks']['funds']['nse']['net_available'] = 50000
    result = setup_readiness(CONFIG, report, now=NOW)
    assert result['intended_capital_shortfall'] == 50000
    assert 'intended_pilot_capital_not_fully_available' in result['broker_blockers']


def test_unknown_positions_and_pending_orders_block_clean_start():
    report = evidence()
    report['checks']['orders']['nonterminal_records'] = 1
    report['checks']['positions']['open_records'] = 2
    result = setup_readiness(CONFIG, report, now=NOW)
    assert 'orders_require_ledger_adoption_or_reconciliation' in result['broker_blockers']
    assert 'positions_require_ledger_adoption_or_reconciliation' in result['broker_blockers']


@pytest.mark.parametrize('stamp', ['2026-10-07T09:00:00+05:30', '2026-10-07T11:00:00+05:30'])
def test_stale_and_future_snapshots_block_current_readiness(stamp):
    report = evidence()
    report['as_of'] = stamp
    assert 'preflight_snapshot_not_current' in setup_readiness(CONFIG, report, now=NOW)['broker_blockers']


def test_live_config_is_refused():
    with pytest.raises(ValueError, match='Live routing'):
        setup_readiness({**CONFIG, 'live_enabled': True}, evidence(), now=NOW)
