"""Operator-run live request tool. Default operations are local or read-only.

Only execute + explicit mutation opt-in + exact interactive review can send a
broker request. The agent must not run that command with real credentials.
"""
import argparse
from decimal import DecimalException
import hashlib
import json
from pathlib import Path
import sys

import pandas as pd

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))
from nifty_strategy.broker_observations import positions
from nifty_strategy.live_execution import LiveOrderJournal,RupeezyMutationTransport,fingerprint
from nifty_strategy.live_pretrade import check_request,load_financial_statement
from nifty_strategy.live_signals import SessionCalendar,stamp
from nifty_strategy.production import OrderIntent
from nifty_strategy.operator_workflow import regular_payload
from nifty_strategy.rupeezy_readonly import BrokerCheckError,RupeezyReadOnly,load_settings,margin_payload,numeric_fields
from nifty_strategy.rupeezy_events import InstrumentQuoteUnavailable
from nifty_strategy.runtime_supervisor import RuntimeLease
from nifty_strategy.quote_policy import book_values
from scripts.rupeezy_preflight import private_json


def private_object(path):
    path=Path(path)
    if path.is_symlink() or path.stat().st_mode&0o077:
        raise ValueError('Private reviewed input required')
    value=json.loads(path.read_text())
    if not isinstance(value,dict):
        raise ValueError('Object input required')
    return value


def inputs_template(root):
    folder=root/'runtime/rupeezy/live'
    folder.mkdir(parents=True,exist_ok=True,mode=0o700)
    files={
        'review.local.json':dict(network_permissions_reviewed=False,mtf_terms_reviewed=False,
            calendar_file=str(folder/'calendar.local.json'),instrument_file=str(folder/'instruments.local.json'),
            quote_file=str(root/'runtime/rupeezy/quote-bridge/quotes.local.json'),
            financial_statement_file=str(folder/'financial-statement.local.json')),
        'financial-statement.local.json':dict(source='operator_reviewed_broker_cash_and_loan_statement',
            account=None,as_of=None,source_document=None,source_sha256=None,cash_balance=None,
            loan_principal=None,unreconciled_fees=True,positions=[]),
        'intent.local.json':dict(intent_id='OPERATOR_REPLACE_ID',strategy='swing',symbol='OPERATOR_SELECT_SYMBOL',
            side='BUY',quantity=1,limit_price=None,product='MTF'),
        'calendar.local.json':dict(verified=False,source=None,sessions=[]),
        'instruments.local.json':{},
    }
    for name,value in files.items():
        if not (folder/name).exists():
            private_json(folder/name,value)
    return dict(status='private_templates_created_not_trading_permission',directory=str(folder),broker_orders_sent=0)


def collect_context(client,book,action,review,*,now):
    calendar_data=private_object(review['calendar_file'])
    if calendar_data.get('verified') is not True:
        raise ValueError('Exchange calendar provenance needs review')
    calendar=SessionCalendar(calendar_data['sessions'],source=calendar_data['source'])
    if not calendar.is_open(now):
        raise ValueError('Market closed or session unverified; no mutation permitted')
    funds_body=client.request('GET','/user/funds')
    account_as_of=pd.Timestamp.now(tz='Asia/Kolkata').isoformat()
    funds=funds_body.get('data',funds_body)
    if not isinstance(funds.get('nse'),dict):
        raise ValueError('Broker available-funds schema invalid')
    positionbook=client.request('GET','/trading/portfolio/positions')
    net=positions(positionbook)
    orderbook=client.request('GET','/trading/orders')
    gttbook=client.request('GET','/trading/orders/gtt')
    protection_as_of=pd.Timestamp.now(tz='Asia/Kolkata').isoformat()
    protected=[]
    if action['kind']=='entry':
        for position in book.rows('live_positions'):
            if position['quantity'] and position['strategy']=='swing':
                protective=[a for a in book.rows('live_actions') if a['position_id']==position['id']
                    and a['kind']=='protect' and a['state']=='PROTECTED' and a['broker_id']==position.get('protection_id')]
                if len(protective)!=1:
                    raise ValueError('Owned broker protection needs reconciliation')
                book.reconcile_protection(protective[0]['id'],gttbook,now=protection_as_of)
                protected.append(position['id'])
    active=next((a for a in book.rows('live_actions') if a['position_id']==action['position_id'] and a['kind']=='entry'),None)
    spec=(action['metadata'].get('spec') or (active['metadata']['spec'] if active else None))
    if spec is None:
        raise ValueError('Owned reviewed instrument required')
    if action['kind'] in {'cancel_entry','cancel_exit','cancel_protection'}:
        return calendar,dict(account=book.account,as_of=pd.Timestamp.now(tz='Asia/Kolkata').isoformat(),
            account_as_of=account_as_of,
            network_permissions_reviewed=review.get('network_permissions_reviewed'))
    finance=None
    required_margin=None
    if action['kind']=='entry':
        if review.get('finance_anchor_file'):
            from nifty_strategy.live_finance import AccountFillLedger
            ledger=AccountFillLedger(book)
            ledger.initialize(private_object(review['finance_anchor_file']))
            tradebook=client.request('GET','/trading/trades')
            holdingbook=client.request('GET','/trading/portfolio/holdings')
            finance=ledger.reconcile(orderbook,tradebook,positionbook,holdingbook,funds_body,
                now=pd.Timestamp.now(tz='Asia/Kolkata'))
            net=finance['positions']
        else:
            finance=load_financial_statement(review['financial_statement_file'],book.account,now=now)
        request=action['payload']
        margin=client.request('POST','/margins/order',payload=margin_payload(spec['token'],request['price'],request['product'],spec['tick_inr'],request['quantity']))
        required_margin=numeric_fields(margin.get('data',margin),['required_margin']).get('required_margin')
    wanted={action['metadata']['intent']['symbol']:spec} if 'intent' in action['metadata'] else {book.get('live_positions',action['position_id'])['symbol']:spec}
    for position in net if action['kind']=='entry' else []:
        if position['quantity']:
            instruments=private_object(review['instrument_file'])
            if position['symbol'] not in instruments:
                raise ValueError('Every real account mark needs reviewed identity')
            wanted[position['symbol']]=instruments[position['symbol']]
    current=pd.Timestamp.now(tz='Asia/Kolkata')
    quotes=load_live_quotes(review['quote_file'],book.account,wanted,now=current)
    if action['kind'] in {'protect','exit'}:
        spec_token=spec['token']
        conflicts=[o for o in orderbook.get('orders',[]) if o.get('token')==spec_token and o.get('transaction_type')=='SELL'
            and str(o.get('status','')).upper() not in {'COMPLETE','COMPLETED','EXECUTED','CANCELLED','CANCELED','REJECTED'}]
        if conflicts:
            raise ValueError('Competing active broker sell requires reconciliation')
    return calendar,dict(account=book.account,as_of=current.isoformat(),quotes=quotes,finance=finance,
        account_as_of=account_as_of,protection_as_of=protection_as_of,verified_protected_positions=protected,
        account_positions=net,required_margin=required_margin,available_funds=funds['nse']['net_available'],
        collateral=funds['nse'].get('collateral',0),network_permissions_reviewed=review.get('network_permissions_reviewed'),
        mtf_terms_reviewed=review.get('mtf_terms_reviewed'))


def collect_candidate_context(client,book,signal,specs,review,*,now):
    spec=specs[signal['symbol']]
    quotes=load_live_quotes(review['quote_file'],book.account,{signal['symbol']:spec},now=now)
    owned=book.get('live_positions',signal.get('position_id'))
    product=(owned['product'] if owned else 'DELIVERY' if signal['strategy']=='etf'
        and book.get('live_meta','etf_cash_only_since') else 'MTF')
    intent=OrderIntent(signal['signal_id'],signal['strategy'],signal['symbol'],signal['side'],
        spec['lot_size'],quotes[signal['symbol']]['ask'] if signal['side']=='BUY' else quotes[signal['symbol']]['bid'],product)
    proto=dict(kind='entry' if signal['side']=='BUY' else 'exit',position_id=signal.get('position_id'),
        payload=regular_payload(intent,spec),metadata=dict(spec=spec,intent=dict(symbol=signal['symbol'])))
    _,context=collect_context(client,book,proto,review,now=now)
    context['unit_margin']=context['required_margin']/spec['lot_size'] if signal['side']=='BUY' else None
    return context


def load_live_quotes(path,account,instruments,*,now):
    data=private_object(path)
    if (data.get('account')!=account or data.get('source')!='rupeezy_full_websocket'
            or not 0<=(stamp(now)-stamp(data['as_of'])).total_seconds()<=2):
        raise ValueError('Fresh matching-account websocket snapshot required')
    output={}
    for symbol,spec in instruments.items():
        quote=data['quotes'].get(symbol)
        if (not quote or quote.get('token')!=spec['token'] or quote.get('exchange')!=spec['exchange']
                or quote.get('tick_inr')!=spec['tick_inr'] or quote.get('price_band_scale')!=spec.get('price_band_scale')
                or spec.get('verified') is not True):
            raise InstrumentQuoteUnavailable('Quote and reviewed instrument identity/units disagree')
        if not 0<=(stamp(now)-stamp(quote['as_of'])).total_seconds()<=2:
            raise InstrumentQuoteUnavailable('Websocket quote stale or future-dated')
        try:book_values(quote)
        except (ValueError,KeyError,TypeError,DecimalException):
            raise InstrumentQuoteUnavailable('Invalid executable quote or missing-band policy') from None
        output[symbol]=quote
    return output


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('command',choices=['init-inputs','status','prepare','prepare-protection','prepare-cancel','check','execute','reconcile','import-fee','abandon-preview','bind-triggered-exit'])
    parser.add_argument('--config',type=Path,default=ROOT/'config/rupeezy-production.json')
    parser.add_argument('--journal',type=Path,default=ROOT/'runtime/rupeezy/live/owned-orders.sqlite3')
    parser.add_argument('--credentials-file',type=Path,default=ROOT/'runtime/rupeezy/login.local.json')
    parser.add_argument('--session-file',type=Path,default=ROOT/'runtime/rupeezy/session.local.json')
    parser.add_argument('--review',type=Path,default=ROOT/'runtime/rupeezy/live/review.local.json')
    parser.add_argument('--intent',type=Path)
    parser.add_argument('--position-id')
    parser.add_argument('--action')
    parser.add_argument('--digest')
    parser.add_argument('--valid-until')
    parser.add_argument('--gtt-group',help='Explicit operator association only when response and GTT group IDs differ')
    parser.add_argument('--child-order',help='Exact broker regular-order ID from a reviewed native GTT mapping')
    parser.add_argument('--gtt-leg',type=int,help='Exact broker GTT leg ID; never a symbol/price guess')
    parser.add_argument('--mapping-source',type=Path,help='Reviewed broker document identifying the native GTT child')
    parser.add_argument('--fill-id')
    parser.add_argument('--fee-amount')
    parser.add_argument('--fee-source',type=Path)
    parser.add_argument('--charge-id')
    parser.add_argument('--charge-category',choices=['interest','financing_gst','dp','pledge','other'])
    parser.add_argument('--enable-broker-mutations',action='store_true')
    args=parser.parse_args()
    if args.enable_broker_mutations and args.command!='execute':
        parser.error('Mutation opt-in is only valid for an individually reviewed execute command')
    if args.command=='execute' and (not args.enable_broker_mutations or not sys.stdin.isatty()):
        parser.error('Execute requires explicit opt-in and an interactive human operator')
    if args.command=='init-inputs':
        print(json.dumps(inputs_template(ROOT),indent=2))
        return 0
    if (args.journal.is_symlink() or not args.journal.resolve().is_relative_to(ROOT/'runtime/rupeezy/live')):
        parser.error('Separate private live journal required')
    client=book=None
    try:
        config=json.loads(args.config.read_text())
        if args.command in {'status','prepare','prepare-cancel','import-fee','abandon-preview'}:
            session=private_object(args.session_file)
            if session.get('expected_account') is not True:
                raise ValueError('Verified saved account metadata required')
            account=hashlib.sha256((session['application_id']+'|'+session['expected_user']).encode()).hexdigest()
        else:
            app,secret,_=load_settings(args.credentials_file)
            client=RupeezyReadOnly(secret)
            client.restore_session(args.session_file,app)
            account=fingerprint(client)
        book=LiveOrderJournal(args.journal,account,config)
        now=pd.Timestamp.now(tz='Asia/Kolkata')
        if args.command=='status':
            result=book.status()
        elif args.command=='abandon-preview':
            result=book.abandon_preview(args.action)
        elif args.command=='prepare':
            if not args.intent:
                raise ValueError('Explicit operator-selected intent required')
            review=private_object(args.review)
            intent=OrderIntent(**private_object(args.intent))
            specs=private_object(review['instrument_file'])
            result=book.regular(intent,specs[intent.symbol],now=now,position_id=args.position_id)
        elif args.command=='prepare-protection':
            gtt=client.request('GET','/trading/orders/gtt')
            if not isinstance(gtt.get('data'),list):
                raise ValueError('Fresh GTT book required')
            result=book.protection(args.position_id,now=now,valid_until=args.valid_until,before_ids=[r['id'] for r in gtt['data']])
        elif args.command=='prepare-cancel':
            result=book.cancellation(args.action,now=now)
        elif args.command=='import-fee':
            if not args.fee_source or args.fee_source.is_symlink():
                raise ValueError('Actual broker charge source required')
            source=hashlib.sha256(args.fee_source.read_bytes()).hexdigest()
            if args.charge_id:
                book.import_actual_charge(args.charge_id,args.fee_amount,args.charge_category,source)
            else:
                book.import_actual_fees(args.fill_id,args.fee_amount,source)
            result=dict(status='actual_fee_imported',broker_requests_sent=0)
        elif args.command=='reconcile':
            action=book.get('live_actions',args.action)
            if not action:
                raise ValueError('Known action required')
            orders=client.request('GET','/trading/orders')
            trades=client.request('GET','/trading/trades')
            if action['kind'] in {'entry','exit'}:
                result=book.reconcile_regular(args.action,orders,trades)
            else:
                gtt=client.request('GET','/trading/orders/gtt')
                result=(book.reconcile_protection(args.action,gtt,now=now,confirmed_group_id=args.gtt_group)
                    if action['kind']=='protect' else book.reconcile_cancel(args.action,orders,gtt,trades))
        elif args.command=='bind-triggered-exit':
            if not args.mapping_source or args.mapping_source.is_symlink() or not args.mapping_source.is_file():
                raise ValueError('Reviewed broker native-child mapping document required')
            orders=client.request('GET','/trading/orders')
            gtt=client.request('GET','/trading/orders/gtt')
            result=book.bind_native_child(args.action,args.child_order,args.gtt_leg,orders,gtt,
                now=pd.Timestamp.now(tz='Asia/Kolkata'),source_sha256=hashlib.sha256(args.mapping_source.read_bytes()).hexdigest())
        else:
            action=book.get('live_actions',args.action)
            if not action:
                raise ValueError('Known action required')
            review=private_object(args.review)
            if args.command=='execute':
                if args.digest!=action['digest']:
                    raise ValueError('Exact reviewed action digest required')
                print(json.dumps(action,indent=2))
                if input('Type SEND '+action['digest']+' to send exactly this real broker request: ').strip()!='SEND '+action['digest']:
                    raise ValueError('Human review not confirmed; no request sent')
            with RuntimeLease(ROOT/'runtime/rupeezy','operator-live' if args.command=='execute' else 'live-shadow'):
                calendar,context=collect_context(client,book,action,review,now=pd.Timestamp.now(tz='Asia/Kolkata'))
                def validate(_action):
                    return check_request(_action,book,context,calendar=calendar,now=pd.Timestamp.now(tz='Asia/Kolkata'))
                if args.command=='check':
                    result={**validate(action), 'broker_mutations_sent':0,'status':'pretrade_checks_passed_not_a_production_certificate'}
                else:
                    result=book.execute(args.action,args.digest,now=pd.Timestamp.now(tz='Asia/Kolkata'),validate=validate,
                        transport=RupeezyMutationTransport(client,operator_enabled=True))
        print(json.dumps(result,indent=2,allow_nan=False))
        return 0
    except (BrokerCheckError,ValueError,OSError,KeyError,TypeError,DecimalException) as error:
        print(json.dumps(dict(status='operator_operation_stopped',reason=str(error) if isinstance(error,ValueError) and not isinstance(error,json.JSONDecodeError)
            else 'private_input_broker_schema_or_transport_validation_failed',warning='Inspect the durable journal before retrying any uncertain send.')))
        return 2
    finally:
        if book:
            book.close()
        if client:
            client.close()


if __name__=='__main__':
    raise SystemExit(main())
