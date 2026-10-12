from copy import deepcopy
from datetime import datetime,timezone
import json

import pytest

from nifty_strategy.broker_observations import (
    BrokerObservationLedger,collect_account,funds,holdings,orders,positions,release_check,
)
from nifty_strategy.rupeezy_events import normalized_trades
from nifty_strategy.rupeezy_readonly import BrokerCheckError


NOW=datetime(2026,10,7,4,30,tzinfo=timezone.utc)
CONFIG=dict(mode='paper',live_enabled=False,initial_real_capital=100000,virtual_capital=2000000)


def preflight():
    checks={name:dict(status='ok') for name in
        ('authentication','instruments','funds','holdings','positions','orders','quotes','sample_margins')}
    checks['authentication'].update(expected_account=True,trading_active=True,mtf_reported=True)
    checks['funds']['nse']=dict(net_available=100000)
    checks['holdings']['records']=0
    checks['positions']['open_records']=0
    checks['orders']['nonterminal_records']=0
    checks['sample_margins']['failed_or_skipped']=0
    return dict(as_of=NOW.isoformat(),checks=checks)


def snapshot():
    checks={name:dict(status='ok',value=[]) for name in ('holdings','positions','orders','trades','protection')}
    checks['funds']=dict(status='ok',value=dict(net_available=100000,nav=None,loan_principal=None))
    return dict(started_at='2026-10-07T04:29:50+00:00',as_of=NOW.isoformat(),checks=checks)


def trade(price=100):
    return normalized_trades(dict(trades=[dict(order_id='o1',trade_no='t1',exchange='NSE_EQ',
        symbol='TEST',product='MTF',traded_at='2026-10-07 10:00:00',trade_quantity=2,
        trade_price=price,transaction_type='BUY')]))[0]


def test_real_trade_observations_survive_restart_without_paper_balances(tmp_path):
    path=tmp_path/'broker.sqlite3'
    ledger=BrokerObservationLedger(path,'a'*64)
    data=snapshot()
    data['checks']['trades']['value']=[trade()]
    assert ledger.record(data)['new_observed_trades']==1
    ledger.close()
    ledger=BrokerObservationLedger(path,'a'*64)
    result=ledger.record(data)
    assert result['new_observed_trades']==0
    assert result['broker_nav'] is None and result['loan_principal'] is None
    assert result['paper_ledger_modified'] is False
    stored=json.loads(ledger.db.execute('SELECT payload FROM observed_trades').fetchone()[0])
    assert stored['fees'] is None and stored['source']=='BROKER_READ_ONLY_NOT_APPLIED_TO_PAPER_LEDGER'
    ledger.close()


def test_conflicting_broker_trade_quarantines_persistently_without_overwrite(tmp_path):
    path=tmp_path/'broker.sqlite3'
    ledger=BrokerObservationLedger(path,'a'*64)
    data=snapshot()
    data['checks']['trades']['value']=[trade()]
    ledger.record(data)
    changed=deepcopy(data)
    changed['checks']['trades']['value']=[trade(101)]
    assert ledger.record(changed)['trade_conflict_quarantine'] is True
    assert json.loads(ledger.db.execute('SELECT payload FROM observed_trades').fetchone()[0])['price']==100
    ledger.close()
    ledger=BrokerObservationLedger(path,'a'*64)
    assert ledger.record(snapshot())['trade_conflict_quarantine'] is True
    ledger.close()


def test_real_ledger_cannot_be_reused_for_another_account(tmp_path):
    path=tmp_path/'broker.sqlite3'
    ledger=BrokerObservationLedger(path,'a'*64)
    ledger.close()
    with pytest.raises(ValueError,match='different account'):
        BrokerObservationLedger(path,'b'*64)


def test_holdings_and_net_positions_are_not_added_or_claimed_owned():
    held=holdings(dict(data=[dict(isin='TESTISIN',nse=dict(symbol='TEST',exchange='NSE_EQ',token=1),
        total_free=10,dp_free=10,pool_free=0,t1_quantity=2,collateral_quantity=5)]))
    net=positions(dict(data=dict(net=[dict(symbol='TEST',exchange='NSE_EQ',product='MTF',token=1,quantity=10)])))
    assert held[0]['total_free']==10 and held[0]['ownership']=='UNASSIGNED'
    assert net[0]['quantity']==10 and net[0]['not_assumed_incremental_to_holdings'] is True
    assert 'total_quantity' not in held[0]


def test_no_available_funds_to_nav_or_debt_substitution():
    result=funds(dict(data=dict(nse=dict(net_available=50000,total_trading_power=200000))))
    assert result['net_available']==50000
    assert result['nav'] is None and result['loan_principal'] is None
    assert 'total_trading_power' not in result


def test_missing_settlement_quantity_remains_unknown_not_zero():
    row=dict(isin='TESTISIN',nse=dict(symbol='TEST',exchange='NSE_EQ',token=1),
        total_free=1,dp_free=0,pool_free=1,collateral_quantity=0)
    result=holdings(dict(data=[row]))[0]
    assert result['total_free']==1 and result['t1_quantity'] is None
    assert result['settlement_quantity_reported'] is False
    assert result['ownership']=='UNASSIGNED'


def test_failed_holdings_are_unknown_not_empty_and_reasons_are_redacted():
    class Client:
        def request(self,method,path):
            assert method=='GET'
            if path.endswith('holdings'):
                raise BrokerCheckError('private message secret')
            if path.endswith('funds'):
                return dict(data=dict(nse=dict(net_available=50000)))
            if path.endswith('positions'):
                return dict(data=dict(net=[]))
            if path.endswith('trades'):
                return dict(trades=[])
            if path.endswith('gtt'):
                return dict(data=[])
            return dict(orders=[])
    data=collect_account(Client())
    assert data['checks']['holdings']['value'] is None
    assert data['checks']['holdings']['status']=='failed'
    assert 'secret' not in json.dumps(data)
    assert data['broker_orders_sent']==0


@pytest.mark.parametrize('quantity',[float('inf'),float('nan'),True,1.5])
def test_invalid_broker_quantity_is_never_interpreted_as_flat(quantity):
    with pytest.raises(BrokerCheckError,match='quantity'):
        positions(dict(data=dict(net=[dict(symbol='TEST',exchange='NSE_EQ',product='MTF',token=1,quantity=quantity)])))


def test_terminal_order_status_does_not_create_an_inferred_fill():
    result=orders(dict(orders=[dict(order_id='o1',status='EXECUTED',total_quantity=2,traded_quantity=2,pending_quantity=0)]))
    assert result[0]['filled']==2 and result[0]['terminal'] is True
    assert 'price' not in result[0]
    with pytest.raises(BrokerCheckError,match='inconsistent'):
        orders(dict(orders=[dict(order_id='o1',status='EXECUTED',total_quantity=2,traded_quantity=1,pending_quantity=1)]))


def test_successful_connectivity_never_enables_unimplemented_trading():
    result=release_check(CONFIG,preflight(),snapshot(),{},dict(deployment_host='test-vps',
        daily_loss_limit_fraction_session_start_nav=.02),now=NOW)
    assert result['entry_permission'] is False and result['live_enabled'] is False
    assert 'real_order_transport_not_implemented_or_certified' in result['blockers']


def test_explicit_backtested_baseline_does_not_require_a_new_daily_cutoff():
    result=release_check(CONFIG,preflight(),snapshot(),{},dict(deployment_host='local_mac_supervised',
        daily_loss_limit_fraction_session_start_nav=None,daily_loss_control='baseline_without_added_daily_cutoff'),now=NOW)
    assert 'daily_loss_limit_fraction_session_start_nav_not_selected' not in result['blockers']
    assert result['entry_permission'] is False
    assert 'ownership_reconciled_real_nav_and_debt_not_implemented_or_certified' in result['blockers']


def test_later_bad_snapshot_cannot_fall_back_to_earlier_good_read():
    data=snapshot()
    data['checks']['holdings']=dict(status='failed',value=None)
    data['checks']['funds']['value']['net_available']=50000
    report=release_check(CONFIG,preflight(),data,{},dict(deployment_host=None,
        daily_loss_limit_fraction_session_start_nav=None),now=NOW)
    assert 'holdings_current_read_unverified' in report['blockers']
    assert 'intended_pilot_capital_not_fully_available' in report['blockers']
    assert 'deployment_host_not_selected' in report['blockers']


@pytest.mark.parametrize('timestamp',['2026-10-07T04:28:00+00:00','2026-10-07T04:31:00+00:00','2026-10-07T04:30:00'])
def test_stale_future_and_naive_observations_block_release(timestamp):
    data=snapshot()
    data['as_of']=timestamp
    report=release_check(CONFIG,preflight(),data,{}, {},now=NOW)
    assert any('timestamp' in b or 'stale' in b for b in report['blockers'])
