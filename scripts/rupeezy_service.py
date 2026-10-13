"""Supervised strategy service. Default is read-only; --execute requires a human TTY."""
import argparse
import hashlib
import json
from pathlib import Path
import signal
import sys
import threading
import time

import pandas as pd

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))
from nifty_strategy.canonical import QUARTERS,UNIVERSE
from nifty_strategy.fundamental_screen import load_quarters
from nifty_strategy.live_coordinator import LiveStrategyCoordinator
from nifty_strategy.live_execution import LiveOrderJournal,fingerprint
from nifty_strategy.live_execution import RupeezyMutationTransport
from nifty_strategy.live_executor import OperatorExecutionLoop
from nifty_strategy.live_market_data import atomic_json
from nifty_strategy.live_market_data import validate_fresh_manifest
from nifty_strategy.live_market_data import LiveMarketCache
from nifty_strategy.etf_rotation import UNIVERSE as ETF_UNIVERSE
from nifty_strategy.live_service import SupervisedStrategyService
from nifty_strategy.live_signals import LiveSignalEngine,SessionCalendar
from nifty_strategy.rupeezy_readonly import RupeezyReadOnly,BrokerCheckError,load_settings
from nifty_strategy.runtime_supervisor import RuntimeLease
from scripts.rupeezy_live import private_object,load_live_quotes,collect_context,collect_candidate_context
from scripts.rupeezy_strategy import read_inputs


def arm_operator(config,account,*,input_fn=input):
    if not sys.stdin.isatty():
        raise ValueError('User-armed execution requires an interactive terminal')
    print('REAL BROKER REQUESTS: this supervised session may place entries, protective GTTs and owned exits/cancellations.')
    print('Manual holdings are not adopted or sold. Stopping this process does not close broker positions.')
    print(json.dumps(dict(initial_real_capital=config['initial_real_capital'],virtual_capital=config['virtual_capital'],
        swing_risk_fraction_virtual=config['swing_risk_fraction_virtual'],
        swing_position_fraction_virtual=config['swing_position_fraction_virtual'],
        swing_aggregate_stop_risk_fraction_nav=config['swing_aggregate_stop_risk_fraction_nav'],
        etf_review_frequency=config['etf_review_frequency'],etf_exit_sma=config['etf_exit_sma'],
        etf_cash_only_nav_threshold=config['etf_cash_only_nav_threshold']),indent=2))
    phrase='START SUPERVISED '+account[:12]
    if input_fn('Type '+phrase+' to arm this session: ').strip()!=phrase:
        raise ValueError('Session not armed; no requests sent')


def warm_signal_cache(engine, stocks, root, now,*,allow_partial=False):
    """Prepare completed-session aggregates before any execution is armed.

    This is computation only: it grants no data-coverage or trading permission.
    """
    path=root/'catalog.local.json'
    if not path.exists():
        return 0
    catalog=private_object(path)
    count=0
    engine.warmup_omissions=[]
    for symbol in stocks:
        item=catalog['stocks'].get(symbol)
        if item is None:
            continue
        try:
            source=Path(item['path'])
            if (source.is_symlink() or not source.resolve().is_relative_to(root.resolve())
                    or hashlib.sha256(source.read_bytes()).hexdigest()!=item['sha256']):
                raise ValueError('Warmup cache identity changed')
            _,bars=engine.features.prepare(symbol,pd.read_parquet(source),now)
            for interval in {engine.config.signal_minutes,engine.config.trend_minutes,60,375}:
                bars(interval,now)
            count+=1
        except (ValueError,OSError,KeyError,TypeError,IndexError) as exc:
            if not allow_partial:raise
            engine.warmup_omissions.append(dict(category='stocks',symbol=symbol,reason=type(exc).__name__))
    return count


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--duration',type=int,default=21600)
    p.add_argument('--interval',type=float,default=5)
    p.add_argument('--once',action='store_true')
    p.add_argument('--execute',action='store_true',help='Human-only session arming; NEVER run this option through an agent')
    p.add_argument('--enable-broker-mutations',action='store_true')
    p.add_argument('--entry-halt-file',type=Path,default=ROOT/'runtime/rupeezy/live/ENTRY_HALT')
    p.add_argument('--manifest',type=Path,default=ROOT/'runtime/rupeezy/market-cache/manifest.local.json')
    p.add_argument('--refresh-local-manifest',action='store_true',
        help='Publish usable completed sources before each scan; never downloads history')
    p.add_argument('--data-policy',choices=['available','strict'],default='available',
        help='Available evaluates usable symbols independently; strict requires the full universe')
    p.add_argument('--review',type=Path,default=ROOT/'runtime/rupeezy/live/review.local.json')
    args=p.parse_args()
    if args.execute and (not args.enable_broker_mutations or not sys.stdin.isatty() or args.once):
        p.error('Execution requires explicit opt-in, a human TTY, and a continuous supervised session')
    if args.enable_broker_mutations and not args.execute:p.error('Mutation opt-in requires --execute')
    if not 1<=args.duration<=21600 or args.interval<5:p.error('One to six supervised hours; cycle interval at least five seconds')
    root=ROOT/'runtime/rupeezy/service'
    root.mkdir(parents=True,exist_ok=True,mode=0o700)
    client=book=executor=None
    stop=threading.Event()
    for name in (signal.SIGINT,signal.SIGTERM):signal.signal(name,lambda *_:stop.set())
    cycles=0
    stage='configuration'
    try:
        config=json.loads((ROOT/'config/rupeezy-production.json').read_text())
        if config.get('live_enabled') is not False or config.get('mode')!='paper':
            raise ValueError('Live order routing must remain disabled')
        stage='review_and_instruments'
        review=private_object(args.review)
        calendar_data=private_object(review['calendar_file'])
        if calendar_data.get('verified') is not True:
            raise ValueError('Reviewed primary-source calendar required')
        calendar=SessionCalendar(calendar_data['sessions'],source=calendar_data['source'])
        specs=private_object(review['instrument_file'])
        stage='saved_broker_session'
        app,secret,_=load_settings(ROOT/'runtime/rupeezy/login.local.json')
        client=RupeezyReadOnly(secret)
        client.restore_session(ROOT/'runtime/rupeezy/session.local.json',app)
        stage='journal_and_strategy'
        book=LiveOrderJournal(ROOT/'runtime/rupeezy/live/owned-orders.sqlite3',fingerprint(client),config)
        engine=LiveSignalEngine(config,ROOT/config['signal_config'],calendar,load_quarters(QUARTERS))
        stocks=pd.read_csv(UNIVERSE).symbol.astype(str).tolist()
        partial=args.data_policy=='available'
        stage='historical_warmup'
        warmed=warm_signal_cache(engine,stocks,args.manifest.parent,pd.Timestamp.now(tz='Asia/Kolkata'),
            allow_partial=partial)
        print(f'Prepared historical aggregates for {warmed}/{len(stocks)} stocks; live coverage still checked separately.',flush=True)
        coordinator=LiveStrategyCoordinator(book,engine,stocks,allow_partial_data=partial)
        cache=(LiveMarketCache(args.manifest.parent,calendar,stocks,
            [s for s in ETF_UNIVERSE if s not in config['etf_excluded_symbols']],calendar_verified=True)
            if args.refresh_local_manifest else None)
        def market(now):
            if args.refresh_local_manifest:
                manifest=cache.publish(asof=now,data_policy=args.data_policy)
            else:
                manifest=private_object(args.manifest)
            validate_fresh_manifest(manifest,now=now)
            frames,availability,when=read_inputs(manifest,now=now,allow_partial=partial)
            return manifest,frames,availability,when
        current=lambda:pd.Timestamp.now(tz='Asia/Kolkata')
        halted=lambda:stop.is_set() or args.entry_halt_file.exists()
        executor=None
        if args.execute:
            stage='operator_arming'
            if review.get('network_permissions_reviewed') is not True or review.get('mtf_terms_reviewed') is not True:
                raise ValueError('Account network/MTF operator review required')
            arm_operator(config,book.account)
            executor=OperatorExecutionLoop(coordinator,specs,
                lambda signal,now:collect_candidate_context(client,book,signal,specs,review,now=now),
                lambda action,now:collect_context(client,book,action,review,now=now),
                RupeezyMutationTransport(client,operator_enabled=True),operator_enabled=True,clock=current,entry_halt=halted)
        def owned_quotes(now):
            wanted={p['symbol']:specs[p['symbol']] for p in book.rows('live_positions') if p['quantity']}
            return load_live_quotes(review['quote_file'],book.account,wanted,now=now)
        service=SupervisedStrategyService(coordinator,market,
            owned_quotes,clock=current,executor=executor,entry_halt=halted)
        deadline=time.monotonic()+args.duration
        # Read-only reconciliation also writes ownership state, so it must not
        # race an armed service or an individually reviewed operator request.
        lease_root=ROOT/'runtime/rupeezy'
        stage='runtime_lease'
        with RuntimeLease(lease_root,'operator-live' if args.execute else 'live-shadow') as lease:
            lease.update(status='observing')
            while not stop.is_set() and time.monotonic()<deadline:
                lease.update(status='observing')
                stage='service_cycle'
                report=service.cycle(client,now=current())
                cycles+=1
                atomic_json(root/'status.local.json',{**report,'cycles':cycles})
                if args.once:break
                stop.wait(args.interval)
            if executor:
                drain_until=time.monotonic()+30
                while time.monotonic()<drain_until:
                    stage='shutdown_drain'
                    report=service.cycle(client,now=current(),draining=True)
                    cycles+=1
                    atomic_json(root/'status.local.json',{**report,'cycles':cycles,'shutdown_draining':True})
                    if not report['execution']['blocks_entries']:break
                    time.sleep(args.interval)
        print(json.dumps(dict(status='supervised_service_stopped',cycles=cycles,
            broker_mutations_sent=executor.attempts if executor else 0,report=str(root/'status.local.json'),
            warning='Stopping does not close positions or cancel verified protective GTTs; inspect remaining broker orders.')))
        return 0
    except (BrokerCheckError,ValueError,OSError,KeyError,TypeError) as exc:
        attempts=executor.attempts if executor else 0
        atomic_json(root/'status.local.json',dict(status='supervised_service_blocked',cycles=cycles,
            as_of=pd.Timestamp.now(tz='Asia/Kolkata').isoformat(),broker_mutations_sent=attempts,
            entry_permission=False,failure_stage=stage,error_type=type(exc).__name__,
            blockers=['reviewed_inputs_saved_session_or_source_schema_unavailable']))
        print(f'Service stopped at {stage} ({type(exc).__name__}). No private exception details logged.')
        return 2
    finally:
        if book:book.close()
        if client:client.close()
        if client:client.close()


if __name__=='__main__':raise SystemExit(main())
