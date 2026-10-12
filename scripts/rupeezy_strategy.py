"""Whole-universe causal strategy scans and operator previews; no broker mutations."""
import argparse
import hashlib
import json
from pathlib import Path
import sys

import pandas as pd

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))
from nifty_strategy.canonical import UNIVERSE,QUARTERS
from nifty_strategy.fundamental_screen import load_quarters
from nifty_strategy.live_coordinator import LiveStrategyCoordinator
from nifty_strategy.live_execution import LiveOrderJournal,fingerprint
from nifty_strategy.live_signals import LiveSignalEngine,SessionCalendar,stamp
from nifty_strategy.operator_workflow import regular_payload
from nifty_strategy.production import OrderIntent
from nifty_strategy.rupeezy_readonly import RupeezyReadOnly,BrokerCheckError,load_settings
from nifty_strategy.runtime_supervisor import RuntimeLease
from scripts.rupeezy_live import private_object,collect_context,load_live_quotes


def read_inputs(manifest,*,now,allow_partial=False):
    when=stamp(manifest['as_of'])
    if when>stamp(now) or manifest.get('qa_status')!='passed':
        raise ValueError('No future-dated or unqualified market snapshot')
    output,availability={},{}
    if allow_partial:
        manifest.setdefault('skipped_sources',[])
    for category in ('stocks','etfs'):
        output[category]={}
        for symbol,item in manifest[category].items():
            try:
                path=Path(item['path'])
                if path.is_symlink() or hashlib.sha256(path.read_bytes()).hexdigest()!=item['sha256']:
                    raise ValueError('Market snapshot source hash changed')
                available=stamp(item['available_at'])
                if available>when:
                    raise ValueError('Market file unavailable at the requested scan time')
                frame=pd.read_parquet(path) if category=='stocks' else pd.read_csv(path)
                if category=='stocks':
                    if not isinstance(frame.index,pd.DatetimeIndex) or frame.index.tz is None:
                        raise ValueError('Timezone-aware minute index required')
                    eligible=frame.loc[frame.index+pd.Timedelta(minutes=1)<=when]
                    if eligible.empty or eligible.index[-1]+pd.Timedelta(minutes=1)>available:
                        raise ValueError('Completed-minute availability is unverified')
                    frame=eligible
                else:
                    availability[symbol]=available.isoformat()
                output[category][symbol]=frame
            except (ValueError,OSError,KeyError,TypeError) as exc:
                if not allow_partial:raise
                omission=dict(category=category,symbol=symbol,reason=type(exc).__name__)
                if omission not in manifest['skipped_sources']:
                    manifest['skipped_sources'].append(omission)
    if allow_partial and not any(output.values()):
        raise ValueError('No usable market sources')
    return output,availability,when


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('command',choices=['scan','status','prepare-next'])
    parser.add_argument('--manifest',type=Path)
    parser.add_argument('--data-policy',choices=['available','strict'],default='available')
    parser.add_argument('--review',type=Path,default=ROOT/'runtime/rupeezy/live/review.local.json')
    parser.add_argument('--config',type=Path,default=ROOT/'config/rupeezy-production.json')
    parser.add_argument('--credentials-file',type=Path,default=ROOT/'runtime/rupeezy/login.local.json')
    parser.add_argument('--session-file',type=Path,default=ROOT/'runtime/rupeezy/session.local.json')
    args=parser.parse_args()
    book=client=None
    try:
        config=json.loads(args.config.read_text())
        session=private_object(args.session_file)
        if session.get('expected_account') is not True:
            raise ValueError('Verified account binding required')
        account=hashlib.sha256((session['application_id']+'|'+session['expected_user']).encode()).hexdigest()
        book=LiveOrderJournal(ROOT/'runtime/rupeezy/live/owned-orders.sqlite3',account,config)
        if args.command=='status':
            result=dict(broker_mutations_sent=0,signals=[r for r in book.rows('live_events') if r.get('type')=='strategy_signal'],
                autonomous_live_ready=False)
        else:
            review=private_object(args.review)
            calendar_data=private_object(review['calendar_file'])
            if calendar_data.get('verified') is not True:
                raise ValueError('Primary-source exchange calendar needs verification')
            calendar=SessionCalendar(calendar_data['sessions'],source=calendar_data['source'])
            engine=LiveSignalEngine(config,ROOT/config['signal_config'],calendar,load_quarters(QUARTERS))
            coordinator=LiveStrategyCoordinator(book,engine,pd.read_csv(UNIVERSE).symbol.astype(str).tolist(),
                allow_partial_data=args.data_policy=='available')
            now=pd.Timestamp.now(tz='Asia/Kolkata')
            if args.command=='scan':
                if not args.manifest:
                    raise ValueError('Explicit reconciled whole-universe manifest required')
                manifest=private_object(args.manifest)
                inputs,availability,when=read_inputs(manifest,now=now,allow_partial=args.data_policy=='available')
                signals=coordinator.scan(inputs['stocks'],inputs['etfs'],asof=when,availability=availability)
                result=dict(status='strategy_scan_complete_not_trading',signals=signals,
                    safety_plan=coordinator.safety_plan(),broker_mutations_sent=0,data_policy=args.data_policy,
                    skipped_sources=manifest.get('skipped_sources',[]),skipped_calculations=coordinator.data_omissions)
            else:
                signal=coordinator.next_signal(now=now)
                if signal is None:
                    result=dict(status='no_executable_strategy_signal',broker_mutations_sent=0)
                else:
                    specs=private_object(review['instrument_file'])
                    spec=specs[signal['symbol']]
                    quotes=load_live_quotes(review['quote_file'],account,{signal['symbol']:spec},now=now)
                    owned=book.get('live_positions',signal.get('position_id'))
                    intent=OrderIntent(signal['signal_id'],signal['strategy'],signal['symbol'],signal['side'],
                        spec['lot_size'],quotes[signal['symbol']]['ask'] if signal['side']=='BUY' else quotes[signal['symbol']]['bid'],
                        owned['product'] if owned else 'MTF')
                    proto=dict(kind='entry' if signal['side']=='BUY' else 'exit',position_id=signal.get('position_id'),
                        payload=regular_payload(intent,spec),metadata=dict(spec=spec,intent=dict(symbol=signal['symbol'])))
                    app,secret,_=load_settings(args.credentials_file)
                    client=RupeezyReadOnly(secret)
                    client.restore_session(args.session_file,app)
                    if fingerprint(client)!=account:
                        raise ValueError('Account binding changed')
                    with RuntimeLease(ROOT/'runtime/rupeezy','live-shadow'):
                        _,context=collect_context(client,book,proto,review,now=pd.Timestamp.now(tz='Asia/Kolkata'))
                        context['unit_margin']=context['required_margin']/spec['lot_size'] if signal['side']=='BUY' else None
                        result=coordinator.prepare_next(specs,context,now=pd.Timestamp.now(tz='Asia/Kolkata'))
        print(json.dumps(result,indent=2,allow_nan=False))
        return 0
    except (BrokerCheckError,ValueError,OSError,KeyError,TypeError):
        print(json.dumps(dict(status='strategy_preparation_blocked',broker_mutations_sent=0,
            reason='current_data_calendar_finance_or_owned_protection_not_verified')))
        return 2
    finally:
        if book:book.close()
        if client:client.close()


if __name__=='__main__':
    raise SystemExit(main())
