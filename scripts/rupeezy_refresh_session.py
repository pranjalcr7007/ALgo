"""Save a fresh Rupeezy session from the private callback file; never sends orders."""
import argparse
import json
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from nifty_strategy.rupeezy_readonly import BrokerCheckError, RupeezyReadOnly, load_settings
from nifty_strategy.runtime_supervisor import RuntimeLease


def refresh_session(credentials_file, session_file, *, client_factory=RupeezyReadOnly,
                    lease_factory=RuntimeLease):
    app, secret, auth = load_settings(credentials_file)
    with lease_factory(Path(session_file).parent, 'live-shadow'):
        client = client_factory(secret)
        try:
            identity = client.authenticate(app, auth)
            client.request('GET', '/user/funds')
            client.save_session(session_file)
            return dict(status='session_saved', **identity,
                        session_file=str(session_file), broker_orders_sent=0)
        finally:
            client.close()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--credentials-file', type=Path,
                        default=ROOT / 'runtime/rupeezy/login.local.json')
    parser.add_argument('--session-file', type=Path,
                        default=ROOT / 'runtime/rupeezy/session.local.json')
    args = parser.parse_args()
    try:
        print(json.dumps(refresh_session(args.credentials_file, args.session_file), indent=2))
        return 0
    except BrokerCheckError as exc:
        print(f'Session refresh blocked: {exc}. No orders sent.')
        print('For a fresh callback, log in at https://flow.rupeezy.in?applicationId=dev_Zh8UGNrE')
        print('Replace callback_url in your private login.local.json, then retry this command.')
        return 2
    except (ValueError, OSError, KeyError, TypeError):
        print('Session refresh blocked: check private files and stop any active runtime first. No orders sent.')
        return 2


if __name__ == '__main__':
    raise SystemExit(main())
