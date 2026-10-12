"""Inspect, prepare, approve and export individual requests; no live submission CLI."""
import argparse
import hashlib
import json
from pathlib import Path
import sys

import pandas as pd

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))

from nifty_strategy.operator_workflow import OperatorQueue,swing_protection_preview
from nifty_strategy.execution import ExecutionLedger
from nifty_strategy.production import OrderIntent
from nifty_strategy.runtime_supervisor import heartbeat_status
from scripts.rupeezy_preflight import private_json


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('command',choices=['status','prepare','approve','export','protection-preview','halt-paper-entries'])
    parser.add_argument('--config',type=Path,default=ROOT/'config/rupeezy-production.json')
    parser.add_argument('--journal',type=Path,default=ROOT/'runtime/rupeezy/operator.sqlite3')
    parser.add_argument('--session-file',type=Path,default=ROOT/'runtime/rupeezy/session.local.json')
    parser.add_argument('--intent',type=Path,help='Explicit OrderIntent JSON; treated only as hypothetical paper sizing')
    parser.add_argument('--instrument-review',type=Path)
    parser.add_argument('--position',type=Path,help='Single filled swing position JSON for a protection preview')
    parser.add_argument('--paper-journal',type=Path,help='Existing isolated paper-live journal; never a real broker ledger')
    parser.add_argument('--ticket')
    parser.add_argument('--digest')
    parser.add_argument('--out',type=Path)
    args=parser.parse_args()
    config=json.loads(args.config.read_text())
    if config.get('mode')!='paper' or config.get('live_enabled') is not False:
        parser.error('Current operator CLI supports review only; live execution is not certified')
    queue=OperatorQueue(args.journal)
    try:
        if args.command=='status':
            result=dict(status='operator_review_only_no_order_transport',live_enabled=False,
                intended_real_capital=config['initial_real_capital'],virtual_sizing_reference=config['virtual_capital'],
                actual_nav=None,broker_orders_sent=0,tickets=queue.list(),
                runtime=heartbeat_status(ROOT/'runtime/rupeezy/heartbeat.local.json'))
        elif args.command=='halt-paper-entries':
            path=args.paper_journal
            if (not path or path.is_symlink() or not path.is_file()
                    or not path.resolve().is_relative_to(ROOT/'runtime/rupeezy/paper-live')
                    or path.stat().st_mode&0o077):
                parser.error('An existing private isolated paper-live journal is required')
            ledger=ExecutionLedger(path,config)
            try:
                ledger.halt_entries('operator_kill_paper_entries')
                result=dict(status='paper_entries_halted_normal_exits_retained',broker_orders_sent=0,
                    real_holdings_modified=False,pending_paper_buys_cancel_on_next_valid_quote=True)
            finally:
                ledger.close()
        elif args.command=='prepare':
            if not args.intent or not args.instrument_review:
                parser.error('Prepare requires --intent and --instrument-review')
            if args.session_file.is_symlink() or args.session_file.stat().st_mode&0o077:
                parser.error('Private verified session metadata required')
            session=json.loads(args.session_file.read_text())
            if session.get('expected_account') is not True:
                parser.error('Verified account metadata required; no identity inference')
            fingerprint=hashlib.sha256((session['application_id']+'|'+session['expected_user']).encode()).hexdigest()
            intent=OrderIntent(**json.loads(args.intent.read_text()))
            specs=json.loads(args.instrument_review.read_text())
            result=queue.prepare(intent,specs[intent.symbol],now=pd.Timestamp.now(tz='Asia/Kolkata'),
                config=config,account_fingerprint=fingerprint)
        elif args.command=='approve':
            if not args.ticket or not args.digest:
                parser.error('Approval requires --ticket and the exact --digest')
            ticket=queue.get(args.ticket)
            print(json.dumps(ticket,indent=2))
            if not sys.stdin.isatty():
                parser.error('Approval requires operator interaction, not a pipe or automated job')
            if input('Type the exact digest to approve this packet once: ').strip()!=args.digest:
                parser.error('Approval not confirmed')
            result=queue.approve(args.ticket,args.digest,now=pd.Timestamp.now(tz='Asia/Kolkata'))
        elif args.command=='export':
            if not args.ticket or not args.out:
                parser.error('Export requires --ticket and --out')
            result=queue.get(args.ticket)
        else:
            if not args.position or not args.instrument_review or not args.out:
                parser.error('Protection preview requires --position, --instrument-review and --out')
            position=json.loads(args.position.read_text())
            specs=json.loads(args.instrument_review.read_text())
            result=dict(status='protection_preview_not_broker_installed',
                request=swing_protection_preview(position,specs[position['symbol']]),broker_orders_sent=0,
                warning='Stop-limit may not fill through a gap; product/OCO persistence remains to be certified.')
        if args.out:
            args.out.parent.mkdir(mode=0o700,parents=True,exist_ok=True)
            private_json(args.out,result)
        print(json.dumps(result,indent=2,allow_nan=False))
        return 0
    except (ValueError,OSError,KeyError,TypeError):
        print('Operator operation refused: review private inputs, expiry and exact packet digest. No order sent.')
        return 2
    finally:
        queue.close()


if __name__=='__main__':
    raise SystemExit(main())
