"""Allowlisted projections for the local operator dashboard. No order transport."""
from datetime import datetime,timezone
from contextlib import closing
import hashlib
import json
from pathlib import Path
import sqlite3

from .broker_observations import UNIMPLEMENTED_LIVE_CAPABILITIES
from .runtime_supervisor import heartbeat_status


def read_json(path):
    path=Path(path)
    if path.is_symlink():
        raise ValueError('Symlink report refused')
    value=json.loads(path.read_text())
    if not isinstance(value,dict):
        raise ValueError('Object report required')
    return value


def newest(directory,filename):
    paths=[p for p in Path(directory).glob('*/'+filename) if p.is_file() and not p.is_symlink()]
    return max(paths,key=lambda p:p.parent.name) if paths else None


def evidence(value,now,seconds=300):
    try:
        when=datetime.fromisoformat(value)
        if when.tzinfo is None:
            raise ValueError
        age=(now-when).total_seconds()
        return dict(as_of=value,age_seconds=age,fresh=0<=age<=seconds)
    except (ValueError,TypeError):
        return dict(as_of=None,age_seconds=None,fresh=False)


def select(row,fields):
    return {key:row.get(key) for key in fields}


def paper_books(root):
    rows=[]
    directory=root/'runtime/rupeezy/paper-live'
    for path in sorted(directory.glob('*.sqlite3')):
        if path.is_symlink() or not path.resolve().is_relative_to(directory.resolve()):
            continue
        try:
            with closing(sqlite3.connect(path.resolve().as_uri()+'?mode=ro',uri=True,timeout=1)) as db:
                db.execute('BEGIN')
                account=json.loads(db.execute('SELECT payload FROM rt_account WHERE id=1').fetchone()[0])
                positions=[json.loads(r[0]) for r in db.execute('SELECT payload FROM rt_positions')]
                orders=[json.loads(r[0]) for r in db.execute('SELECT payload FROM rt_orders')]
                fills=[json.loads(r[0]) for r in db.execute('SELECT payload FROM rt_fills ORDER BY rowid DESC LIMIT 100')]
                charges=[json.loads(r[0]) for r in db.execute('SELECT payload FROM rt_charges')]
                tables={r[0] for r in db.execute("SELECT name FROM sqlite_master WHERE type='table'")}
                risk=None
                if 'paper_session_risk' in tables:
                    row=db.execute("SELECT payload FROM paper_session_risk WHERE id='latest'").fetchone()
                    risk=json.loads(row[0]) if row else None
                gross=sum(float(p['mark'])*p['quantity'] for p in positions)
                debt=sum(float(p['principal']) for p in positions)
                interest=sum(float(c['amount']) for c in charges if c['category']=='interest')
                financing_gst=sum(float(c['amount']) for c in charges if c['category']=='financing_gst')
                rows.append(dict(id=path.name,status='ok',cash=float(account['cash']),nav=float(account['cash'])+gross-debt,
                    gross=gross,debt=debt,charges=float(account['charges']),interest=interest,financing_gst=financing_gst,
                    entry_halt=account['entry_halt'],risk=risk,
                    positions=[select(p,('id','symbol','strategy','product','quantity','average_price','mark','mark_at',
                        'principal','stop','target','protection_state')) for p in positions],
                    orders=[select(o,('intent_id','symbol','strategy','side','product','quantity','filled','limit_price',
                        'state','created_at','reason')) for o in orders],fills=fills,
                    pending=sum(o['state'] in {'PAPER_PENDING','PARTIAL','UNKNOWN'} for o in orders)))
        except (sqlite3.Error,ValueError,KeyError,TypeError,IndexError):
            rows.append(dict(id=path.name,status='unreadable',positions=[],orders=[],fills=[]))
    return rows


def live_book(root):
    result=dict(status='not_started',nav=None,debt=None,positions=[],actions=[],fills=[],charges=[])
    path=root/'runtime/rupeezy/live/owned-orders.sqlite3'
    if not path.exists() or path.is_symlink():
        return result
    try:
        with closing(sqlite3.connect(path.resolve().as_uri()+'?mode=ro',uri=True,timeout=1)) as db:
            db.execute('BEGIN')
            def rows(table):
                return [json.loads(r[0]) for r in db.execute(f'SELECT payload FROM {table}')]
            result['positions']=[select(p,('id','symbol','strategy','product','quantity','average_price',
                'stop','target','protection_id','protection_uncertain')) for p in rows('live_positions')]
            for action in rows('live_actions'):
                intent=action.get('metadata',{}).get('intent',{})
                result['actions'].append(dict(**select(action,('kind','state','created_at','expires_at')),
                    **select(intent,('symbol','strategy','side','quantity','limit_price','product'))))
            result['fills']=[select(f,('symbol','strategy','side','product','quantity','price','timestamp','fees'))
                for f in rows('live_fills')]
            result['charges']=[select(c,('category','amount')) for c in rows('live_charges')]
            result['status']='owned_evidence_not_a_reconciled_nav'
    except (sqlite3.Error,ValueError,TypeError,KeyError):
        result.update(status='unreadable',positions=[],actions=[],fills=[],charges=[])
    return result


def snapshot(root,*,now=None):
    root=Path(root)
    now=now or datetime.now(timezone.utc)
    runtime=root/'runtime/rupeezy'
    config=read_json(root/'config/rupeezy-production.json')
    rollout=read_json(root/'config/rupeezy-rollout.json')
    raw_approval=rollout.get('owner_approval') or {}
    if not isinstance(raw_approval,dict):raw_approval={}
    approval=select(raw_approval,('approved','as_of','scope','initial_real_capital','virtual_capital','estimated_fees_accepted'))
    approval['current_config_approved']=(raw_approval.get('approved') is True
        and raw_approval.get('scope')=='user_started_supervised_pilot'
        and raw_approval.get('config_sha256')==hashlib.sha256((root/'config/rupeezy-production.json').read_bytes()).hexdigest())
    pre_path=newest(runtime/'preflight','summary.json')
    release_path=newest(runtime/'release','readiness.json')
    pre=read_json(pre_path) if pre_path else {}
    release=read_json(release_path) if release_path else {}
    prep_path=newest(runtime/'go-live-check','summary.json')
    prep=read_json(prep_path) if prep_path else {}
    def private_projection(path,fields):
        try:
            return select(read_json(path),fields)
        except (OSError,ValueError,TypeError):
            return {}
    statement=private_projection(runtime/'live/statement-intake.local.json',('status','report_date',
        'reconciled_at','broker_snapshot_as_of','cash_balance','equity_buy_notional','equity_settlement_debit',
        'implied_settlement_charges','charges_itemization_certified','broker_available_matches_export','loan_principal'))
    finance=private_projection(runtime/'live/finance-reconciliation.local.json',
        ('as_of','source','net_cash_before_charges','estimated_charges',
         'estimated_interest_upper_bound','funding_upper_bound','loan_principal','funding_status'))
    finance.update(evidence(finance.get('as_of'),now,10))
    live_data=private_projection(runtime/'live-data/status.local.json',
        ('as_of','status','reason','mapped_symbols','rejected_ticks',
         'provisional_bars_are_not_execution_inputs'))
    live_data.update(evidence(live_data.get('as_of'),now,10))
    service=private_projection(runtime/'service/status.local.json',('status','as_of','cycles','data_status',
        'quote_status','broker_mutations_sent','entry_permission','blockers','data_policy',
        'usable_sources','omitted_source_count','omitted_calculation_count'))
    execution=private_projection(runtime/'service/status.local.json',('execution',)).get('execution') or {}
    if not isinstance(execution,dict):execution={}
    service['execution']=select(execution,('status','kind','state','broker_mutations_sent','blocks_entries','dispatch_attempts_total'))
    observation_path=release_path.parent/'account-observations.json' if release_path else None
    observation=read_json(observation_path) if observation_path and observation_path.exists() else {}
    checks=pre.get('checks',{})
    available=checks.get('funds',{}).get('nse',{}).get('net_available') if checks.get('funds',{}).get('status')=='ok' else None
    observed=observation.get('checks',{})
    def records(name,fields):
        check=observed.get(name,{})
        return [select(row,fields) for row in check.get('value',[]) or []] if check.get('status')=='ok' else []
    try:
        heartbeat=heartbeat_status(runtime/'heartbeat.local.json',now=now)
    except (ValueError,OSError,KeyError,TypeError):
        heartbeat=dict(status='unverified',running=False)
    blocked=[dict(id=name,title=title,detail=detail) for name,title,detail in (
        ('account','Reconciled account','Real NAV, borrowing and strategy ownership are not certified.'),
        ('protection','Broker protection','Partial-fill stops, targets and cancellation recovery are not certified.'),
        ('data','Whole-universe live data','Current candles, exchange sessions, ticks and price bands need verification.'),
        ('fees','Account charges','Current Trader tariff, financing debits and settlement timing need verification.'),
        ('execution','Real execution certification','Operator-only request and fill tools exist; full-strategy live operation is not certified.'),
        ('forward','Market-hours validation','A complete strategy forward-paper session remains outstanding.'))]
    if (rollout.get('daily_loss_limit_fraction_session_start_nav') is None
            and rollout.get('daily_loss_control')!='baseline_without_added_daily_cutoff'):
        blocked.append(dict(id='daily_loss',title='Daily loss budget',detail='Select a daily entry-halt threshold.'))
    if available is None or available<config['initial_real_capital']:
        blocked.append(dict(id='capital',title='Pilot capital',detail='Reported available funds do not meet the intended pilot; available funds are not NAV.'))
    if not evidence(pre.get('as_of'),now)['fresh']:
        blocked.append(dict(id='freshness',title='Fresh account check',detail='Refresh broker evidence; the last snapshot is missing or stale.'))
    failed=[name for name,value in checks.items() if value.get('status') not in {'ok',None}]
    if pre.get('status')=='blocked' or failed:
        blocked.append(dict(id='broker_read',title='Broker check failed',detail='A failed or incomplete read cannot inherit earlier successful evidence.'))
    integrations=[]
    for path in sorted((runtime/'integration').glob('*/result.json'),key=lambda p:p.stat().st_mtime,reverse=True)[:14]:
        try:
            result=read_json(path)
            integrations.append(dict(id=path.parent.name,status=result.get('status'),
                synthetic=result.get('synthetic_fixture',False),as_of=datetime.fromtimestamp(path.stat().st_mtime,timezone.utc).isoformat(),
                fills=result.get('simulated_quote_fills',result.get('simulated_fills',0)),
                accounting_error=result.get('accounting_error'),valid_books=result.get('valid_books'),
                rejected_books=result.get('stale_or_unverified_books'),orders_sent=result.get('broker_orders_sent',0)))
        except (ValueError,OSError):
            continue
    broker=dict(status=pre.get('status','not_checked'),**evidence(pre.get('as_of'),now),
        available_funds=available,nav=None,debt=None,fees=None,
        intended_capital=config['initial_real_capital'],shortfall=None if available is None else max(0,config['initial_real_capital']-available),
        checks=[dict(name=name,status=value.get('status','unknown')) for name,value in checks.items()],
        holdings=records('holdings',('symbol','exchange','total_free','dp_free','t1_quantity','collateral_quantity','ownership')),
        positions=records('positions',('symbol','exchange','product','quantity','ownership')),
        orders=records('orders',('symbol','side','product','quantity','filled','pending','status','ownership')),
        trades=records('trades',('symbol','side','product','quantity','price','timestamp','fees')),
        protection=records('protection',('symbol','product','trigger_type','installed_protection_certified')),
        observations=evidence(observation.get('as_of'),now,60))
    tickets=[]
    ticket_path=runtime/'operator.sqlite3'
    if ticket_path.exists() and not ticket_path.is_symlink():
        with closing(sqlite3.connect(ticket_path.resolve().as_uri()+'?mode=ro',uri=True,timeout=1)) as db:
            for payload,state in db.execute('SELECT payload,state FROM operator_tickets LIMIT 100'):
                ticket=json.loads(payload)
                tickets.append(dict(**select(ticket['intent'],('symbol','side','strategy','product','quantity','limit_price')),
                    state=state,expires_at=ticket['expires_at']))
    return dict(as_of=now.isoformat(),timezone='Asia/Kolkata',live_enabled=False,order_transport=False,
        status='live_trading_locked',broker=broker,heartbeat=heartbeat,blockers=blocked,
        recorded_release=dict(status=release.get('status','not_checked'),**evidence(release.get('as_of'),now,60)),
        strategy=select(config,('initial_real_capital','virtual_capital','swing_risk_fraction_virtual',
            'swing_position_fraction_virtual','swing_aggregate_stop_risk_fraction_nav','swing_entry_stretch_atr',
            'etf_allocation_reference','etf_slots','etf_review_frequency','etf_exit_sma','etf_exit_confirmations',
            'etf_cash_only_nav_threshold','fundamental_mode','annual_interest_before_gst','financing_gst','etf_excluded_symbols')),
        rollout={**select(rollout,('deployment_host','daily_loss_limit_fraction_session_start_nav','on_daily_loss_limit','daily_loss_control')),
            'owner_approval':approval},
        paper=paper_books(root),live_book=live_book(root),tickets=tickets,activity=integrations,
        preparation=dict(status=prep.get('status','not_checked'),**evidence(prep.get('as_of'),now),
            statement_intake=statement,finance_ledger=finance,live_data=live_data,
            service={**service,**evidence(service.get('as_of'),now,30)},
            free_disk_gib=None if not prep.get('local') else round(prep['local'].get('free_disk_bytes',0)/1024**3,2),
            blockers=prep.get('local',{}).get('blockers',[]),
            user_confirmation=select(prep.get('user_confirmations',{}),('source','trader_plan_requested','mtf_active_reported','ddpi_active_reported')),
            broker_checks=[dict(name=name,status=row.get('status')) for name,row in prep.get('broker',{}).get('checks',{}).items()]),
        software=dict(operator_cli_available=True,dashboard_has_mutation_endpoint=False,
            autonomous_strategy_certified=False,runbook='docs/rupeezy-operator-live.md'),
        capabilities=list(UNIMPLEMENTED_LIVE_CAPABILITIES))
