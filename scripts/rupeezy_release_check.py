"""Read-only production release check; never starts an order-capable process."""
import argparse
from datetime import datetime,timezone
import fcntl
import hashlib
import json
import os
from pathlib import Path
import sys

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))

from nifty_strategy.broker_observations import BrokerObservationLedger,collect_account,release_check
from nifty_strategy.rupeezy_readonly import BrokerCheckError,RupeezyReadOnly,load_settings
from scripts.rupeezy_preflight import private_json


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--preflight',type=Path,required=True,help='Fresh read-only preflight summary.json')
    parser.add_argument('--config',type=Path,default=ROOT/'config/rupeezy-production.json')
    parser.add_argument('--rollout',type=Path,default=ROOT/'config/rupeezy-rollout.json')
    parser.add_argument('--credentials-file',type=Path,default=ROOT/'runtime/rupeezy/login.local.json')
    parser.add_argument('--session-file',type=Path,default=ROOT/'runtime/rupeezy/session.local.json')
    args=parser.parse_args()
    config=json.loads(args.config.read_text())
    rollout=json.loads(args.rollout.read_text())
    if config.get('mode')!='paper' or config.get('live_enabled') is not False or rollout.get('order_transport_enabled') is not False:
        parser.error('Real order execution is not implemented/certified; configuration cannot override this')
    preflight=json.loads(args.preflight.read_text())
    root=ROOT/'runtime/rupeezy'
    root.mkdir(mode=0o700,parents=True,exist_ok=True)
    fd=os.open(root/'release-check.lock',os.O_WRONLY|os.O_CREAT|os.O_NOFOLLOW,0o600)
    with os.fdopen(fd,'w') as lock:
        try:
            fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
        except BlockingIOError:
            parser.error('Another account release check is active')
        out=root/'release'/datetime.now(timezone.utc).strftime('%Y%m%d-%H%M%S-%f')
        out.mkdir(parents=True,mode=0o700,exist_ok=False)
        client,ledger=None,None
        try:
            app,secret,_=load_settings(args.credentials_file)
            client=RupeezyReadOnly(secret)
            identity=client.restore_session(args.session_file,app)
            if identity.get('expected_account') is not True:
                raise BrokerCheckError('expected_account_not_verified')
            snapshot=collect_account(client)
            fingerprint=hashlib.sha256((app+'|'+client._identity['expected_user']).encode()).hexdigest()
            path=ROOT/rollout['broker_observation_ledger']
            if path.resolve()!=(root/'broker-observations.sqlite3').resolve():
                raise ValueError('Separate broker observation database required')
            ledger=BrokerObservationLedger(path,fingerprint)
            recorded=ledger.record(snapshot)
            report=release_check(config,preflight,snapshot,recorded,rollout)
            private_json(out/'account-observations.json',snapshot)
        except BrokerCheckError as error:
            report=dict(status='production_release_blocked',live_enabled=False,broker_orders_sent=0,
                entry_permission=False,blockers=[str(error)])
        except (ValueError,OSError,TypeError,KeyError):
            report=dict(status='production_release_blocked',live_enabled=False,broker_orders_sent=0,
                entry_permission=False,blockers=['local_file_ledger_or_schema_validation_failed'])
        finally:
            if ledger:
                ledger.close()
            if client:
                client.close()
        private_json(out/'readiness.json',report)
        private_json(out/'configuration.json',config)
        print(json.dumps(report,indent=2,allow_nan=False))
        print('Private release report:',out)
        return 2


if __name__=='__main__':
    raise SystemExit(main())
