"""Strict Rupeezy CSV intake. Cash reconciliation is not loan certification."""
import csv
from decimal import Decimal
import hashlib
from pathlib import Path

import pandas as pd

from .execution import decimal


LEDGER=('Date','Segment','Particulars','Debit','Credit','Net','Balance')
TRADES=('Stock Name','Exchange','Segment','Trade Date','Order ID','Trade ID','Trade Type','Quantity','Price','Order Tags')


def export_table(path,header,expected_user):
    path=Path(path)
    if path.is_symlink() or not path.is_file():
        raise ValueError('Original broker export file required')
    with path.open(newline='',encoding='utf-8-sig') as f:
        rows=[[s.strip() for s in row] for row in csv.reader(f)]
    metadata={r[0]:r[1] for r in rows if len(r)>1 and r[0] in {'Client Code','Report Date','Opening Balance'}}
    if metadata.get('Client Code')!=expected_user:
        raise ValueError('Export account identity mismatch')
    starts=[i for i,r in enumerate(rows) if tuple(r)==header]
    if len(starts)!=1:
        raise ValueError('Known broker table header absent or ambiguous')
    records=[]
    for row in rows[starts[0]+1:]:
        if not any(row):
            continue
        if len(row)!=len(header):
            raise ValueError('Malformed broker table row')
        records.append(dict(zip(header,row)))
    return records,metadata,dict(path=str(path.resolve()),sha256=hashlib.sha256(path.read_bytes()).hexdigest())


def reconcile_exports(ledger_path,trades_path,expected_user,*,broker_available=None):
    rows,meta,ledger_source=export_table(ledger_path,LEDGER,expected_user)
    if not rows or 'Opening Balance' not in meta:
        raise ValueError('Opening balance and cash rows required')
    ordered=sorted(rows,key=lambda r:pd.Timestamp(r['Date']))
    cash=decimal(meta['Opening Balance'])
    deposits=debits=Decimal(0)
    for r in ordered:
        when=pd.Timestamp(r['Date'])
        if when.tzinfo is None or r['Segment']!='NSE CAPITAL':
            raise ValueError('Timezone-aware NSE cash ledger required')
        debit,credit,net,balance=[decimal(r[k]) for k in ('Debit','Credit','Net','Balance')]
        if min(debit,credit)<0 or credit-debit!=net or cash+net!=balance:
            raise ValueError('Ledger debit/credit/running balance does not reconcile')
        cash=balance
        deposits+=credit
        debits+=debit
    trades,trade_meta,trade_source=export_table(trades_path,TRADES,expected_user)
    buys=Decimal(0)
    seen=set()
    for r in trades:
        if r['Trade ID'] in seen:
            raise ValueError('Duplicate broker trade identifier')
        seen.add(r['Trade ID'])
        if r['Exchange']!='NSE' or r['Segment']!='EQ' or r['Trade Type'].casefold()!='buy':
            raise ValueError('This initial-account intake requires separate reconciliation for other trade types')
        quantity=int(r['Quantity'])
        if quantity<=0 or decimal(r['Price'])<=0:
            raise ValueError('Invalid broker trade quantity/price')
        buys+=quantity*decimal(r['Price'])
    match=None if broker_available is None else abs(cash-decimal(broker_available))<=Decimal('.01')
    settlement=sum((decimal(r['Debit']) for r in rows if r['Particulars'].startswith('Net settlement for Equity')),Decimal(0))
    return dict(status='cash_ledger_reconciled_loan_statement_still_required',
        report_date=meta['Report Date'],trade_report_period=trade_meta['Report Date'],
        cash_balance=str(cash),opening_balance=meta['Opening Balance'],cash_credits=str(deposits),cash_debits=str(debits),
        equity_buy_notional=str(buys),equity_settlement_debit=str(settlement),
        implied_settlement_charges=str(settlement-buys),charges_itemization_certified=False,
        broker_available_matches_export=match,loan_principal=None,settled_cash_scope_operator_review_required=True,
        reported_trades=len(trades),sources=[ledger_source,trade_source],
        real_trading_authorized=False,broker_mutations_sent=0)
