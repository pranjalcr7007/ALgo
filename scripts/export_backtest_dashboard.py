"""Write scripts/dashboard.html and chosen reports as a static page that needs no local server.

The run list is a JSON file: [{"id", "label", "path" (report folder), "notice"}, ...]. Entries with a "summary" instead of
a "path" are saved results that appear only in the comparison table.
"""
import argparse
import json
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from scripts import backtest_dashboard as dashboard

TRADE_COLUMNS = ['symbol', 'strategy', 'entry_time', 'exit_time', 'quantity', 'entry_price', 'exit_price', 'pnl', 'fees',
                 'return_bps', 'holding_calendar_days', 'exit_reason', 'cash_funded']


def rounded(value):
    if isinstance(value, dict):
        return {k: rounded(v) for k, v in value.items()}
    if isinstance(value, list):
        return [rounded(v) for v in value]
    return round(value, 6) if isinstance(value, float) else value


def static_page(html):
    """Read saved files in place of the local API, and copy trades because a hosted page cannot start a download."""
    swaps = [("get('/api/runs')", "get('runs.json')"),
             ("get('/api/run?id='+encodeURIComponent($('run').value))", "get('run-'+$('run').value+'.json')"),
             ('<button id="refresh" title="Refresh report list">Refresh</button>', '<button id="refresh" hidden>Refresh</button>'),
             ('title="Download selected trade ledger">Export trades', 'title="Copy the trade list as CSV">Copy trades'),
             ("const url=URL.createObjectURL(new Blob([csv],{type:'text/csv'})),a=document.createElement('a');a.href=url;a.download='trades.csv';a.click();setTimeout(()=>URL.revokeObjectURL(url),1000)",
              "navigator.clipboard.writeText(csv).then(()=>{$('download').textContent='Copied'},()=>{$('download').textContent='Copy failed'});setTimeout(()=>{$('download').textContent='Copy trades'},2000)"),
             ('Local, read-only reports.', 'Saved backtest results.'),
             (':root{font-family', ':root{color-scheme:light;font-family')]
    for old, new in swaps:
        if html.count(old) != 1:
            raise ValueError(f'dashboard.html changed; cannot make a static copy: {old[:50]}')
        html = html.replace(old, new)
    return html


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--runs', type=Path, required=True)
    parser.add_argument('--out', type=Path, required=True)
    args = parser.parse_args()
    args.out.mkdir(parents=True, exist_ok=True)
    listing = []
    for run in json.loads(args.runs.read_text()):
        entry = {k: run[k] for k in ('id', 'label', 'preselect') if k in run}
        if 'summary' in run:
            listing.append(dict(entry, reference=True, summary=run['summary']))
            continue
        folder = Path(run['path'])
        detail = dashboard.cached_detail(str(folder), 0)
        detail['summary']['notice'] = run.get('notice')
        detail['trades'] = [{k: t.get(k) for k in TRADE_COLUMNS} for t in detail['trades']]
        detail['path'] = run['label']
        (args.out/f"run-{run['id']}.json").write_text(json.dumps(rounded(detail), allow_nan=False, separators=(',', ':')))
        listing.append(dict(entry, summary=rounded(detail['summary'])))
    (args.out/'runs.json').write_text(json.dumps(listing, allow_nan=False))
    (args.out/'index.html').write_text(static_page(dashboard.PAGE.read_text()))


if __name__ == '__main__':
    main()
