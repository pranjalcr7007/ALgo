"""Private real-account observations, deliberately separate from paper capital."""
from datetime import datetime, timezone
import hashlib
import json
import math
from pathlib import Path
import sqlite3

from .rupeezy_events import normalized_trades
from .rupeezy_readonly import BrokerCheckError, numeric_fields


TERMINAL = {'COMPLETE', 'COMPLETED', 'EXECUTED', 'CANCELLED', 'CANCELED', 'REJECTED'}
UNIMPLEMENTED_LIVE_CAPABILITIES = (
    'real_order_transport', 'ownership_reconciled_real_nav_and_debt',
    'broker_installed_partial_fill_protection', 'whole_universe_live_scheduler',
    'contract_note_and_funding_charge_reconciliation', 'market_hours_forward_certification',
)


def encode(value):
    return json.dumps(value, sort_keys=True, allow_nan=False)


def aware(value):
    result = datetime.fromisoformat(value)
    if result.tzinfo is None or result.utcoffset() is None:
        raise ValueError('Timezone-aware evidence timestamp required')
    return result


def integer(value, *, minimum=None):
    if isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(value) or int(value)!=value:
        raise BrokerCheckError('broker_quantity_invalid')
    if minimum is not None and value<minimum:
        raise BrokerCheckError('broker_quantity_invalid')
    return int(value)


def records(body, field='data'):
    value = body.get(field)
    if not isinstance(value, list) or any(not isinstance(r, dict) for r in value):
        raise BrokerCheckError('broker_records_invalid')
    return value


def holdings(body):
    output=[]
    for r in records(body):
        if not isinstance(r.get('isin'), str) or not r['isin']:
            raise BrokerCheckError('holding_identity_invalid')
        quantities={k:integer(r.get(k),minimum=0) for k in
            ('total_free','dp_free','pool_free','collateral_quantity')}
        quantities['t1_quantity']=integer(r['t1_quantity'],minimum=0) if 't1_quantity' in r else None
        nse=r.get('nse',{})
        if not isinstance(nse,dict):
            raise BrokerCheckError('holding_exchange_invalid')
        output.append(dict(isin=r['isin'],symbol=nse.get('symbol'),token=nse.get('token'),
            exchange=nse.get('exchange'),**quantities,ownership='UNASSIGNED',
            settlement_quantity_reported=quantities['t1_quantity'] is not None,
            note='Free, unsettled and collateral quantities are not added to net positions.'))
    return output


def positions(body):
    data=body.get('data')
    if not isinstance(data,dict):
        raise BrokerCheckError('position_schema_invalid')
    output=[]
    for r in records(data,'net'):
        if any(not isinstance(r.get(k),str) or not r[k] for k in ('symbol','exchange','product')):
            raise BrokerCheckError('position_identity_invalid')
        output.append(dict(symbol=r['symbol'],exchange=r['exchange'],product=r['product'],
            token=integer(r.get('token'),minimum=1),quantity=integer(r.get('quantity')),
            ownership='UNASSIGNED',not_assumed_incremental_to_holdings=True))
    return output


def orders(body):
    output=[]
    for r in records(body,'orders'):
        if not isinstance(r.get('order_id'),str) or not r['order_id'] or not isinstance(r.get('status'),str):
            raise BrokerCheckError('order_identity_invalid')
        quantity=integer(r.get('total_quantity'),minimum=1)
        filled=integer(r.get('traded_quantity'),minimum=0)
        pending=integer(r.get('pending_quantity'),minimum=0)
        if filled+pending>quantity:
            raise BrokerCheckError('order_quantities_inconsistent')
        status=r['status'].upper()
        if status in {'COMPLETE','COMPLETED','EXECUTED'} and (filled!=quantity or pending):
            raise BrokerCheckError('executed_order_quantities_inconsistent')
        output.append(dict(broker_order_id=r['order_id'],status=status,terminal=status in TERMINAL,
            symbol=r.get('symbol'),product=r.get('product'),side=r.get('transaction_type'),
            quantity=quantity,filled=filled,pending=pending,ownership='UNASSIGNED'))
    return output


def protection(body):
    output=[]
    for r in records(body):
        if not isinstance(r.get('id'),str) or not r['id']:
            raise BrokerCheckError('gtt_identity_invalid')
        legs=[]
        for leg in records(r,'orders'):
            if not isinstance(leg.get('status'),str):
                raise BrokerCheckError('gtt_status_invalid')
            legs.append(dict(status=leg['status'],quantity=integer(leg.get('quantity'),minimum=1),
                **numeric_fields(leg,['price','trigger_price'])))
        output.append(dict(group_id=r['id'],symbol=r.get('symbol'),product=r.get('product'),
            trigger_type=r.get('trigger_type'),legs=legs,ownership='UNASSIGNED',
            installed_protection_certified=False))
    return output


def funds(body):
    data=body.get('data',body)
    if not isinstance(data,dict) or not isinstance(data.get('nse'),dict):
        raise BrokerCheckError('funds_schema_invalid')
    values=numeric_fields(data['nse'],['net_available','total_utilization','collateral','withdrawable_balance'])
    if 'net_available' not in values:
        raise BrokerCheckError('available_funds_unknown')
    return dict(**values,nav=None,loan_principal=None,
        note='Available funds and trading power are not reconciled NAV or confirmed debt.')


def collect_account(client):
    snapshot=dict(started_at=datetime.now(timezone.utc).isoformat(),checks={},broker_orders_sent=0)
    orderbook=None
    for name,path,normalize in (
        ('funds','/user/funds',funds), ('holdings','/trading/portfolio/holdings',holdings),
        ('positions','/trading/portfolio/positions',positions), ('orders','/trading/orders',orders),
        ('trades','/trading/trades',normalized_trades), ('protection','/trading/orders/gtt',protection),
    ):
        try:
            body=client.request('GET',path)
            value=normalized_trades(body,orderbook=orderbook) if name=='trades' else normalize(body)
            if name=='orders':
                orderbook=body
            snapshot['checks'][name]=dict(status='ok',value=value)
        except BrokerCheckError:
            snapshot['checks'][name]=dict(status='failed',value=None,reason='broker_read_or_schema_rejected')
        except (ValueError,TypeError,KeyError,AttributeError):
            snapshot['checks'][name]=dict(status='failed',value=None,reason='broker_schema_invalid')
    snapshot['as_of']=datetime.now(timezone.utc).isoformat()
    snapshot['non_atomic_reads']=True
    return snapshot


class BrokerObservationLedger:
    """Append-only trade evidence, NOT a cash simulator or executable position book."""
    def __init__(self,path,account_fingerprint):
        if (not isinstance(account_fingerprint,str) or len(account_fingerprint)!=64
                or any(c not in '0123456789abcdef' for c in account_fingerprint)):
            raise ValueError('Verified account fingerprint required')
        path=Path(path)
        if path.is_symlink():
            raise ValueError('Observation database symlink refused')
        path.parent.mkdir(parents=True,exist_ok=True,mode=0o700)
        self.db=sqlite3.connect(path)
        path.chmod(0o600)
        self.db.execute('PRAGMA journal_mode=WAL')
        self.db.execute('PRAGMA synchronous=FULL')
        self.db.execute('CREATE TABLE IF NOT EXISTS observation_account (id INTEGER PRIMARY KEY,fingerprint TEXT NOT NULL)')
        self.db.execute('CREATE TABLE IF NOT EXISTS observed_trades (id TEXT PRIMARY KEY,payload TEXT NOT NULL)')
        self.db.execute('CREATE TABLE IF NOT EXISTS observed_snapshots (id TEXT PRIMARY KEY,payload TEXT NOT NULL)')
        self.db.execute('CREATE TABLE IF NOT EXISTS observation_conflicts (id TEXT PRIMARY KEY)')
        row=self.db.execute('SELECT fingerprint FROM observation_account WHERE id=1').fetchone()
        if row and row[0]!=account_fingerprint:
            self.db.close()
            raise ValueError('Observation ledger belongs to a different account')
        with self.db:
            self.db.execute('BEGIN IMMEDIATE')
            row=self.db.execute('SELECT fingerprint FROM observation_account WHERE id=1').fetchone()
            if row and row[0]!=account_fingerprint:
                raise ValueError('Observation ledger belongs to a different account')
            self.db.execute('INSERT OR IGNORE INTO observation_account VALUES (1,?)',(account_fingerprint,))

    def record(self,snapshot):
        aware(snapshot['as_of'])
        trade_check=snapshot['checks'].get('trades',{})
        trades=trade_check['value'] if trade_check.get('status')=='ok' else []
        conflicts=[]
        inserted=0
        with self.db:
            self.db.execute('BEGIN IMMEDIATE')
            pending={}
            for trade in trades:
                key,payload=trade['fill_id'],encode(trade)
                row=self.db.execute('SELECT payload FROM observed_trades WHERE id=?',(key,)).fetchone()
                previous=row[0] if row else pending.get(key)
                if previous is not None and previous!=payload:
                    conflicts.append(key)
                else:
                    pending[key]=payload
            for key in conflicts:
                self.db.execute('INSERT OR IGNORE INTO observation_conflicts VALUES (?)',(key,))
            if not conflicts:
                for key,payload in pending.items():
                    inserted+=self.db.execute('INSERT OR IGNORE INTO observed_trades VALUES (?,?)',(key,payload)).rowcount
            payload=encode(snapshot)
            key=hashlib.sha256(payload.encode()).hexdigest()
            self.db.execute('INSERT OR IGNORE INTO observed_snapshots VALUES (?,?)',(key,payload))
        return dict(new_observed_trades=inserted,trade_conflict_quarantine=bool(
            self.db.execute('SELECT 1 FROM observation_conflicts LIMIT 1').fetchone()),
            broker_nav=None,loan_principal=None,paper_ledger_modified=False)

    def close(self):
        self.db.close()


def release_check(config,preflight,snapshot,observations,rollout,*,now=None):
    from .production import setup_readiness
    now=now or datetime.now(timezone.utc)
    base=setup_readiness(config,preflight,now=now)
    blockers=list(base['broker_blockers'])
    try:
        end,start=aware(snapshot['as_of']),aware(snapshot['started_at'])
        if not 0<=(now-end).total_seconds()<=60 or not 0<=(end-start).total_seconds()<=30:
            blockers.append('broker_observations_stale_or_not_tightly_bounded')
    except (ValueError,TypeError,KeyError):
        blockers.append('broker_observation_timestamp_invalid')
    for name in ('funds','holdings','positions','orders','trades','protection'):
        if snapshot.get('checks',{}).get(name,{}).get('status')!='ok':
            blockers.append(name+'_current_read_unverified')
    checks=snapshot.get('checks',{})
    available=checks.get('funds',{}).get('value') or {}
    value=available.get('net_available')
    if isinstance(value,(int,float)) and value<config['initial_real_capital']:
        blockers.append('intended_pilot_capital_not_fully_available')
    for name in ('holdings','positions','orders','trades','protection'):
        rows=checks.get(name,{}).get('value')
        if rows:
            blockers.append(name+'_ownership_and_reconciliation_required')
    if observations.get('trade_conflict_quarantine'):
        blockers.append('conflicting_broker_trade_quarantine')
    for field in ('deployment_host','daily_loss_limit_fraction_session_start_nav'):
        if field=='daily_loss_limit_fraction_session_start_nav' and rollout.get('daily_loss_control')=='baseline_without_added_daily_cutoff':
            continue
        if rollout.get(field) is None:
            blockers.append(field+'_not_selected')
    blockers.extend(name+'_not_implemented_or_certified' for name in UNIMPLEMENTED_LIVE_CAPABILITIES)
    blockers.extend(['current_trader_tariff_and_funding_unverified','tick_units_and_price_bands_unverified',
        'exchange_calendar_and_algo_network_permissions_unverified'])
    return dict(status='production_release_blocked',as_of=now.isoformat(),live_enabled=False,
        broker_orders_sent=0,intended_real_capital=config['initial_real_capital'],
        virtual_sizing_reference=config['virtual_capital'],broker_available_funds=value,
        broker_nav=None,loan_principal=None,blockers=sorted(set(blockers)),
        entry_permission=False,next_stage='resolve_evidence_then_market_hours_shadow',
        observation_ledger=observations,software_cannot_enable_orders_by_changing_configuration=True)
