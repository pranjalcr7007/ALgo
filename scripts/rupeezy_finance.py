"""Prepare and reconcile the user's supplied initial delivery-only account ledger."""
import argparse
import hashlib
import json
from pathlib import Path
import sys

import pandas as pd

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))
from nifty_strategy.broker_statements import reconcile_exports,export_table,TRADES
from nifty_strategy.execution import decimal
from nifty_strategy.live_execution import LiveOrderJournal,fingerprint
from nifty_strategy.live_finance import AccountFillLedger
from nifty_strategy.live_market_data import atomic_json
from nifty_strategy.rupeezy_readonly import RupeezyReadOnly,BrokerCheckError,load_settings
from nifty_strategy.runtime_supervisor import RuntimeLease
from scripts.rupeezy_live import private_object


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('command',choices=['bootstrap','reconcile','rollover'])
    p.add_argument('--opening-statement',type=Path,
        help='Private reconciled opening cash/debt/inventory JSON with broker source hashes')
    p.add_argument('--ledger',type=Path)
    p.add_argument('--trades',type=Path)
    args=p.parse_args()
    if args.command=='bootstrap' and (args.ledger is None or args.trades is None):p.error('Original ledger and trade exports required')
    if args.command=='rollover' and args.opening_statement is None:p.error('Reconciled opening statement required')
    client=book=None
    root=ROOT/'runtime/rupeezy/live'
    try:
        config=json.loads((ROOT/'config/rupeezy-production.json').read_text())
        rollout=json.loads((ROOT/'config/rupeezy-rollout.json').read_text())
        approval=rollout.get('owner_approval',{})
        if approval.get('estimated_fees_accepted') is not True:raise ValueError('Accepted fee estimates required')
        app,secret,_=load_settings(ROOT/'runtime/rupeezy/login.local.json')
        client=RupeezyReadOnly(secret)
        client.restore_session(ROOT/'runtime/rupeezy/session.local.json',app)
        with RuntimeLease(ROOT/'runtime/rupeezy','live-shadow'):
            book=LiveOrderJournal(root/'owned-orders.sqlite3',fingerprint(client),config)
            now=pd.Timestamp.now(tz='Asia/Kolkata')
            funds=client.request('GET','/user/funds')
            positions=client.request('GET','/trading/portfolio/positions')
            holdings=client.request('GET','/trading/portfolio/holdings')
            orders=client.request('GET','/trading/orders')
            trades=client.request('GET','/trading/trades')
            ledger=AccountFillLedger(book)
            path=root/'finance-anchor.local.json'
            if args.command=='bootstrap':
                if path.exists():raise ValueError('Existing opening anchor cannot be overwritten')
                expected=client._identity['expected_user']
                intake=reconcile_exports(args.ledger,args.trades,expected)
                rows,_,source=export_table(args.trades,TRADES,expected)
                date=pd.Timestamp(intake['report_date']).tz_localize('Asia/Kolkata')
                # This bootstrap is scoped to the explicitly supplied new account,
                # whose only opening holding was the user's one delivery share.
                if (date.date()!=now.date() or len(rows)!=1 or rows[0]['Stock Name']!='BERGEPAINT'
                        or rows[0]['Quantity']!='1' or decimal(intake['opening_balance'])!=0
                        or decimal(intake['cash_credits'])!=100000
                        or decimal(intake['equity_settlement_debit'])<decimal(intake['equity_buy_notional'])
                        or any(r.get('product')=='MTF' and r.get('quantity') for r in positions.get('data',{}).get('net',[]))):
                    raise ValueError('Initial delivery-only account evidence does not match this bootstrap')
                anchor=dict(account=book.account,source_verified=True,as_of=date.isoformat(),
                    cash_balance=intake['cash_balance'],loan_principal='0',
                    opening_debt_basis='user_confirmed_new_delivery_only_account_and_full_purchase_settlement',
                    estimated_fees_accepted=True,fee_reserve_inr=500,
                    positions=[dict(symbol='BERGEPAINT',product='DELIVERY',quantity=1,average_price=rows[0]['Price'],
                        entry_at=pd.Timestamp(rows[0]['Trade Date']).tz_localize('Asia/Kolkata').isoformat())],
                    source_documents=intake['sources'])
                ledger.initialize(anchor)
                atomic_json(path,anchor)
            else:ledger.initialize(private_object(path))
            if args.command=='rollover':
                ledger.rollover(private_object(args.opening_statement),now=pd.Timestamp.now(tz='Asia/Kolkata'))
            snapshot=ledger.reconcile(orders,trades,positions,holdings,funds,now=pd.Timestamp.now(tz='Asia/Kolkata'))
            atomic_json(root/'finance-reconciliation.local.json',snapshot)
            review_path=root/'review.local.json'
            review=private_object(review_path)
            review['finance_anchor_file']=str(path)
            atomic_json(review_path,review)
            print(json.dumps(dict(status='account_fill_ledger_reconciled',
                net_cash_before_charges=snapshot['net_cash_before_charges'],
                estimated_charge_reserve=snapshot['estimated_charges'],positions=snapshot['positions'],
                loan_principal=snapshot['loan_principal'],funding_status=snapshot['funding_status'],
                broker_mutations_sent=0,report=str(root/'finance-reconciliation.local.json')),indent=2))
        return 0
    except (BrokerCheckError,ValueError,OSError,KeyError,TypeError) as exc:
        print(json.dumps(dict(status='finance_reconciliation_stopped',reason=type(exc).__name__,broker_mutations_sent=0)))
        return 2
    finally:
        if book:book.close()
        if client:client.close()


if __name__=='__main__':raise SystemExit(main())
