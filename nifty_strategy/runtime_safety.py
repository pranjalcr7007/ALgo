"""Persistent PAPER risk controls; never observes or manages real broker capital."""
from decimal import Decimal

import pandas as pd

from .execution import decimal
from .live_signals import stamp


class PaperSessionRiskGuard:
    PREFIX='paper_session_risk:'

    def __init__(self,ledger,calendar,loss_fraction):
        self.ledger,self.calendar=ledger,calendar
        self.limit=None if loss_fraction is None else decimal(loss_fraction)
        if self.limit is not None and not 0<self.limit<1:
            raise ValueError('Session loss fraction must be between zero and one')
        ledger.db.execute('CREATE TABLE IF NOT EXISTS paper_session_risk (id TEXT PRIMARY KEY,payload TEXT NOT NULL)')
        ledger.db.commit()
        policy=dict(loss_fraction=None if self.limit is None else str(self.limit),opening_window_seconds=60,
            nav_source='paper_ledger_not_broker_nav',action='halt_new_entries_keep_normal_exits')
        with ledger.db:
            ledger.db.execute('BEGIN IMMEDIATE')
            previous=ledger._get('paper_session_risk','policy')
            if previous is not None and previous!=policy:
                raise ValueError('Persisted risk policy changed; explicit migration required')
            if self.limit is not None:
                ledger._put('paper_session_risk','policy',policy)

    def observe(self,asof):
        now=stamp(asof)
        if not self.calendar.is_open(now):
            return dict(status='outside_verified_session',entry_permission=False,nav_source='paper')
        key=str(now.date())
        ledger=self.ledger
        with ledger.db:
            ledger.db.execute('BEGIN IMMEDIATE')
            latest=ledger._get('paper_session_risk','latest')
            if latest and now<stamp(latest['as_of']):
                raise ValueError('Risk observation clock moved backwards')
            record=ledger._get('paper_session_risk',key) or dict(session=key,start_nav=None,breached=False)
            balance=ledger._balance()
            account=ledger._account()
            stale=any(not 0<=(now-stamp(p['mark_at'])).total_seconds()<=2 for p in ledger.positions())
            valid=(not stale and account['reconciled'] and abs(balance['reconciliation_error'])<=Decimal('.00000001')
                and balance['nav']>0)
            opening=now.normalize()+pd.Timedelta(hours=9,minutes=15)
            if record['start_nav'] is None and valid and 0<=(now-opening).total_seconds()<=60:
                record['start_nav']=str(balance['nav'])
                record['baseline_at']=now.isoformat()
            loss=None
            if record['start_nav'] is not None and valid:
                loss=max(Decimal(0),decimal(record['start_nav'])-balance['nav'])/decimal(record['start_nav'])
                if self.limit is not None and loss>=self.limit:
                    record['breached']=True
            reason=('daily_loss_limit' if record['breached'] else 'policy_not_selected' if self.limit is None
                else 'held_marks_stale' if stale else 'nav_unreconciled' if not valid
                else 'opening_baseline_missing' if record['start_nav'] is None else None)
            previous=account['entry_halt']
            if previous is None or previous.startswith(self.PREFIX):
                halt=self.PREFIX+reason if reason else None
                if halt!=previous:
                    account['entry_halt']=halt
                    ledger._save_account(account)
                    ledger._event('SESSION_RISK_HALT_CHANGED',reason=halt,session=key)
            report=dict(**record,as_of=now.isoformat(),current_nav=str(balance['nav']),
                loss_fraction=None if loss is None else str(loss),limit_fraction=None if self.limit is None else str(self.limit),
                status=reason or 'within_session_budget',entry_permission=reason is None and account['entry_halt'] is None,
                nav_source='paper_ledger_not_broker_nav')
            ledger._put('paper_session_risk',key,record)
            ledger._put('paper_session_risk','latest',report)
            return report
