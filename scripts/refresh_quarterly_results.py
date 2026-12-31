"""Add newly published quarterly results to the file the paper trading check reads.

Fetches with build_quarterly_results.py --update into a separate file, and replaces the one
in use only when the new file is readable and has not lost stocks or filings.
"""
from datetime import datetime
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from nifty_strategy.fundamental_screen import load_quarters

BUILD = ROOT/'scripts/build_quarterly_results.py'
FOLDER = ROOT/'data/fundamentals'
FETCHED, STATUS = FOLDER/'quarterly_results.csv', FOLDER/'refresh.json'
IN_USE = ROOT/'data/canonical/fundamentals/screener_historical_quarters.csv'


def ready():
    """The check is on, and its downloads are here to add to."""
    return BUILD.exists() and IN_USE.exists() and (FOLDER/'nse-filings/last-update.txt').exists()


def last_success():
    return datetime.fromisoformat(json.loads(STATUS.read_text())['at']) if STATUS.exists() else None


def replace(fetched=None, in_use=None):
    """Put the fetched file into use. Returns the number of added filings."""
    fetched, in_use = fetched or FETCHED, in_use or IN_USE
    new, old = load_quarters(fetched), load_quarters(in_use)
    missing = set(old.symbol)-set(new.symbol)
    if missing or len(new) < .99*len(old) or new.available_date.max() < old.available_date.max():
        raise ValueError(f'The new file lost data ({len(old)} to {len(new)} filings, {len(missing)} stocks missing); kept the old one')
    temporary = in_use.with_name(in_use.name+'.part')
    shutil.copyfile(fetched, temporary)
    os.replace(temporary, in_use)
    return len(new)-len(old)


def main():
    if not ready():
        print('Nothing to refresh: the results check or its downloads are not set up.')
        return 2
    code = subprocess.run([sys.executable, str(BUILD), '--update', '--out', str(FETCHED)], cwd=ROOT).returncode
    if code:
        print('The results could not be fetched; the old file stays in use.')
        return code
    try:
        added = replace()
    except ValueError as exc:
        print(exc)
        return 3
    STATUS.write_text(json.dumps(dict(at=datetime.now().isoformat(timespec='seconds'), added=added)))
    print(f'Quarterly results refreshed: {added} more filings than before.')
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
