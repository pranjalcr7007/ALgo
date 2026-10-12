from copy import deepcopy
from decimal import Decimal
import hashlib

import pandas as pd
import pytest

from nifty_strategy.live_finance import AccountFillLedger
from nifty_strategy.live_pretrade import reconciled_finances
from test_live_execution import setup, ACCOUNT

NOW='2026-10-08T10:15:02+05:30'


def opened(tmp_path):
    book,_=setup(tmp_path)
    doc=tmp_path/'source.txt'
    doc.write_text('Synthetic broker opening statement')
    anchor=dict(account=ACCOUNT,source_verified=True,estimated_fees_accepted=True,
        as_of='2026-10-08T09:00:00+05:30',cash_balance='99531.28',loan_principal='0',
        positions=[dict(symbol='MANUAL',product='DELIVERY',quantity=1,average_price='468.15')],
        source_documents=[dict(path=str(doc),sha256=hashlib.sha256(doc.read_bytes()).hexdigest())])
    ledger=AccountFillLedger(book)
    ledger.initialize(anchor)
    return book,ledger,anchor


def books(side='SELL',product='DELIVERY',quantity=1,symbol='MANUAL',price=469.8):
    order=dict(order_id='broker-1',symbol=symbol,exchange='NSE_EQ',product=product,
        transaction_type=side,traded_quantity=quantity)
    trade=dict(order_id='broker-1',trade_no='fill-1',traded_at='2026-10-08 10:15:01',
        trade_quantity=quantity,trade_price=price)
    position=dict(symbol=symbol,exchange='NSE_EQ',product=product,quantity=quantity if side=='BUY' else -quantity)
    holdings=[dict(nse=dict(symbol='MANUAL'),total_free=0 if side=='SELL' else 1,
        dp_free=0 if side=='SELL' else 1,pool_free=0,collateral_quantity=0)]
    funds=dict(nse=dict(net_available=99531.28,collateral=0,funds_transferred=0,
        funds_withdrawn=0,option_credit_for_sale=0))
    return dict(orders=[order]),dict(trades=[trade]),dict(data=dict(net=[position],day=[position])),dict(data=holdings),funds


def test_manual_delivery_sale_reconciles_without_creating_a_short_or_owned_position(tmp_path):
    book,ledger,_=opened(tmp_path)
    result=ledger.reconcile(*books(),now=NOW)
    assert result['positions']==[]
    assert Decimal(result['net_cash_before_charges'])==Decimal('100001.08')
    assert result['loan_principal'] is None
    assert book.rows('live_positions')==[] and book.rows('live_fills')==[]
    assert ledger.reconcile(*books(),now=NOW)==result
    assert len([r for r in book.rows('live_events') if r.get('type')=='account_fill'])==1
    context=dict(finance=result,account_positions=[],quotes={})
    balance=reconciled_finances(book,context,now=NOW)
    assert balance['nav']<Decimal('100001.08') and balance['fees_estimated']
    assert balance['debt'] is None
    book.close()


def test_opening_holdings_plus_negative_daily_sale_is_also_reconciled(tmp_path):
    book,ledger,_=opened(tmp_path)
    args=list(books())
    args[3]['data'][0].update(total_free=1,dp_free=1)
    assert ledger.reconcile(*args,now=NOW)['positions']==[]
    book.close()


def test_mtf_purchase_uses_full_cashflow_without_inventing_a_funding_split(tmp_path):
    book,ledger,_=opened(tmp_path)
    result=ledger.reconcile(*books('BUY','MTF',10,'TEST',100),now=NOW)
    assert Decimal(result['net_cash_before_charges'])==Decimal('98531.28')
    assert Decimal(result['funding_upper_bound'])==1000
    assert result['loan_principal'] is None
    quotes={s:dict(as_of=NOW,bid=99.9,ask=100.1,band_low=80,band_high=120) for s in ('MANUAL','TEST')}
    context=dict(finance=result,account_positions=result['positions'],quotes=quotes)
    assert reconciled_finances(book,context,now=NOW)['nav']<Decimal('99631.28')
    book.close()


@pytest.mark.parametrize('fault',['conflicting_fill','missing_trade','day_quantity','holdings','external_cash','future','new_day'])
def test_ambiguous_cash_inventory_or_trade_evidence_cannot_advance_ledger(tmp_path,fault):
    book,ledger,_=opened(tmp_path)
    original=ledger.reconcile(*books(),now=NOW)
    args=list(books())
    now=NOW
    if fault=='conflicting_fill':args[1]['trades'][0]['trade_price']=999
    if fault=='missing_trade':args[1]['trades']=[]
    if fault=='day_quantity':args[2]['data']['day'][0]['quantity']=-2
    if fault=='holdings':args[3]['data'][0].update(total_free=3,dp_free=3)
    if fault=='external_cash':args[4]['nse']['funds_transferred']=5000
    if fault=='future':args[1]['trades'][0]['traded_at']='2026-10-08 15:00:00'
    if fault=='new_day':
        now='2026-10-09T09:15:00+05:30'
        args[0]['orders']=[];args[1]['trades']=[];args[2]['data']['day']=[]
    with pytest.raises(ValueError):ledger.reconcile(*args,now=now)
    assert book.get('live_meta','finance_snapshot')==original
    book.close()


def test_missing_or_rewritten_source_anchor_rejected(tmp_path):
    book,ledger,anchor=opened(tmp_path)
    changed=deepcopy(anchor);changed['cash_balance']='999999'
    with pytest.raises(ValueError,match='rewritten'):ledger.initialize(changed)
    from pathlib import Path
    Path(anchor['source_documents'][0]['path']).write_text('Changed source')
    with pytest.raises(ValueError,match='source changed'):ledger.initialize(anchor)
    book.close()


def test_fabricated_or_stale_finance_snapshot_is_not_accepted(tmp_path):
    book,ledger,_=opened(tmp_path)
    result=ledger.reconcile(*books(),now=NOW)
    ctx=dict(finance=deepcopy(result),account_positions=[],quotes={})
    ctx['finance']['net_cash_before_charges']='100000000'
    with pytest.raises(ValueError,match='committed'):reconciled_finances(book,ctx,now=NOW)
    ctx['finance']=result
    with pytest.raises(ValueError,match='Fresh'):reconciled_finances(book,ctx,now=pd.Timestamp(NOW)+pd.Timedelta(seconds=11))
    book.close()


def next_opening(anchor,tmp_path):
    source=tmp_path/'next-day-source.txt';source.write_text('Synthetic next-day cash and debt reconciliation')
    return dict(anchor,as_of='2026-10-09T00:00:00+05:30',cash_balance='100000.50',
        source_documents=[dict(path=str(source),sha256=hashlib.sha256(source.read_bytes()).hexdigest())],
        positions=[],statement_scope='settled_cash_and_mtf_principal',
        opening_inventory_reconciled=True,prior_session_fills_reconciled=True)


def test_explicit_rollover_preserves_prior_fills_without_counting_them_twice(tmp_path):
    book,ledger,anchor=opened(tmp_path)
    ledger.reconcile(*books(),now=NOW)
    opening=next_opening(anchor,tmp_path)
    now='2026-10-09T09:15:02+05:30'
    ledger.rollover(opening,now=now)
    assert ledger.rollover(opening,now=now)==opening
    args=list(books())
    args[0]['orders']=[];args[1]['trades']=[]
    args[2]['data']=dict(net=[],day=[])
    result=ledger.reconcile(*args,now=now)
    assert Decimal(result['net_cash_before_charges'])==Decimal('100000.50')
    assert len(ledger._fills())==1
    assert book.get('live_meta','finance_anchor')==anchor
    assert len([r for r in book.rows('live_events') if r.get('type')=='finance_rollover'])==1
    book.close()


@pytest.mark.parametrize('fault',['future','same_day','no_debt','unreconciled','source_changed','owned_missing','old_statement','pending_native'])
def test_rollover_requires_independent_opening_evidence(tmp_path,fault):
    book,ledger,anchor=opened(tmp_path)
    opening=next_opening(anchor,tmp_path)
    if fault=='future':opening['as_of']='2026-10-10T00:00:00+05:30'
    if fault=='same_day':opening['as_of']=anchor['as_of']
    if fault=='no_debt':opening['loan_principal']=None
    if fault=='unreconciled':opening['prior_session_fills_reconciled']=False
    if fault=='source_changed':opening['source_documents']=[dict(path=anchor['source_documents'][0]['path'],sha256='0'*64)]
    if fault=='old_statement':opening['source_documents']=anchor['source_documents']
    if fault=='pending_native':
        with book.db:book.put('live_actions','pending-native',dict(state='NATIVE_CHILD_RECONCILE'))
    if fault=='owned_missing':
        with book.db:book.put('live_positions','owned',dict(symbol='TEST',product='MTF',quantity=1))
    with pytest.raises(ValueError):ledger.rollover(opening,now='2026-10-09T09:15:00+05:30')
    assert ledger.anchor()==anchor
    book.close()
