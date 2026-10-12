import csv

import pytest

from nifty_strategy.broker_statements import LEDGER,TRADES,reconcile_exports


def exports(tmp_path):
    ledger=tmp_path/'ledger.csv'
    trades=tmp_path/'trades.csv'
    metadata=[['Client Code','FIXTURE'],['Report Date','2026-10-09'],['Opening Balance','0']]
    with ledger.open('w',newline='') as f:
        csv.writer(f).writerows(metadata+[list(LEDGER),
            ['2026-10-08T00:00:00Z','NSE CAPITAL','Net settlement for Equity','468.72','0','-468.72','99531.28'],
            ['2026-10-07T00:00:00Z','NSE CAPITAL','Deposit','0','100000','100000','100000']])
    with trades.open('w',newline='') as f:
        csv.writer(f).writerows(metadata+[list(TRADES),['TEST','NSE','EQ','2026-10-07','order','trade','Buy','1','468.15','']])
    return ledger,trades


def test_cash_running_balance_is_reconciled_but_borrowing_stays_unknown(tmp_path):
    ledger,trades=exports(tmp_path)
    result=reconcile_exports(ledger,trades,'FIXTURE',broker_available=99531.28)
    assert result['cash_balance']=='99531.28'
    assert result['implied_settlement_charges']=='0.57'
    assert result['loan_principal'] is None and result['real_trading_authorized'] is False
    assert result['broker_available_matches_export']


def test_wrong_account_or_invalid_running_balance_never_becomes_a_statement(tmp_path):
    ledger,trades=exports(tmp_path)
    with pytest.raises(ValueError,match='identity'):
        reconcile_exports(ledger,trades,'OTHER')
    ledger.write_text(ledger.read_text().replace('99531.28','99999'))
    with pytest.raises(ValueError,match='does not reconcile'):
        reconcile_exports(ledger,trades,'FIXTURE')


def test_available_funds_difference_is_reported_not_overwritten(tmp_path):
    ledger,trades=exports(tmp_path)
    result=reconcile_exports(ledger,trades,'FIXTURE',broker_available=123)
    assert result['broker_available_matches_export'] is False and result['cash_balance']=='99531.28'
