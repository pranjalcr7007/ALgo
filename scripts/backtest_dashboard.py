"""Read-only local report dashboard. Run with .venv/bin/python scripts/backtest_dashboard.py."""
from __future__ import annotations

import argparse
import json
import math
from functools import lru_cache
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlparse

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
REPORTS = ROOT / "reports"
PAGE = ROOT / "scripts" / "dashboard.html"


def clean(value):
    if isinstance(value, dict):
        return {key: clean(item) for key, item in value.items()}
    if isinstance(value, (list, tuple)):
        return [clean(item) for item in value]
    if isinstance(value, float) and not math.isfinite(value):
        return None
    return value


def inventory():
    runs = []
    for path in REPORTS.rglob('summary.json'):
        if not (path.parent / 'trades.csv').exists():
            continue
        try:
            summary = json.loads(path.read_text())
            if 'final_equity' not in summary or 'initial_cash' not in summary:
                continue
            runs.append(dict(id=str(path.parent.relative_to(REPORTS)),
                             modified=path.stat().st_mtime, summary=clean(summary)))
        except (ValueError, OSError):
            continue
    return sorted(runs, key=lambda row: row['modified'], reverse=True)


def resolve(run):
    path = (REPORTS / run).resolve()
    if not path.is_relative_to(REPORTS.resolve()) or not (path / 'summary.json').is_file():
        raise ValueError('Unknown report')
    return path


def detail(run):
    path = resolve(run)
    files = [path / name for name in ('summary.json', 'trades.csv', 'equity.csv')]
    version = tuple(f.stat().st_mtime_ns if f.exists() else 0 for f in files)
    return cached_detail(str(path), version)


def charges(summary, trades):
    sleeves = summary.get('sleeves') or {'portfolio': summary}
    rows = []
    for name, item in sleeves.items():
        ledger = trades[trades.strategy == name] if 'strategy' in trades else trades
        closed_fees = float(ledger.fees.sum()) if 'fees' in ledger else None
        fees = item.get('total_transaction_fees', closed_fees)
        complete = 'total_transaction_fees' in item or not item.get('open_position_pnl')
        interest = item.get('interest_paid')
        rows.append(dict(strategy=name, initial=item['initial_cash'], final=item['final_equity'],
                         net_pnl=item['final_equity']-item['initial_cash'], fees=fees,
                         fee_coverage='All recorded fills' if complete else 'Closed trades only',
                         interest=interest, total=fees+interest if fees is not None and interest is not None else None,
                         virtual=item.get('mtf', {}).get('virtual_capital'),
                         leverage=item.get('mtf', {}).get('leverage'),
                         rate=item.get('mtf', {}).get('annual_rate'),
                         liquidations=item.get('margin_liquidations'), trades=item.get('trades')))
    return dict(sleeves=rows, fees=sum(r['fees'] for r in rows) if all(r['fees'] is not None for r in rows) else None,
                interest=summary.get('interest_paid'),
                fee_coverage='All recorded fills' if all(r['fee_coverage']=='All recorded fills' for r in rows) else 'Includes closed-trade-only totals')


@lru_cache(maxsize=16)
def cached_detail(location, version):
    path = Path(location)
    summary = json.loads((path / 'summary.json').read_text())
    trades = pd.read_csv(path / 'trades.csv')
    if not trades.empty and 'pnl' in trades:
        summary.setdefault('worst_trade_pnl', float(trades.pnl.min()))
        count = max(1, math.ceil(len(trades)*.05))
        summary.setdefault('tail_5pct_mean_pnl', float(trades.pnl.nsmallest(count).mean()))
    equity = pd.read_csv(path / 'equity.csv') if (path / 'equity.csv').exists() else pd.DataFrame()
    monthly = []
    if not equity.empty and {'date', 'equity'} <= set(equity):
        equity['date'] = pd.to_datetime(equity['date'])
        equity = equity.sort_values('date').drop_duplicates('date', keep='last')
        equity['drawdown'] = equity.equity / equity.equity.cummax().clip(lower=summary['initial_cash']) - 1
        equity['gross_exposure'] = equity.equity - equity.cash if 'cash' in equity else np.nan
        if 'cash' in equity:
            exposure = equity.gross_exposure / equity.equity.where(equity.equity > 0)
            summary.setdefault('average_gross_exposure', float(exposure.mean()))
            summary.setdefault('peak_gross_exposure', float(exposure.max()))
        ends = equity.set_index('date').equity.resample('ME').last().dropna()
        previous = float(summary['initial_cash'])
        for stamp, nav in ends.items():
            monthly.append(dict(month=stamp.strftime('%Y-%m'), equity=nav,
                                pnl=nav-previous, return_pct=(nav/previous-1)*100 if previous > 0 else None))
            previous = nav
        equity['date'] = equity.date.dt.strftime('%Y-%m-%d')
    stocks, exits = [], []
    if not trades.empty and {'pnl', 'symbol'} <= set(trades):
        trades['win'] = trades.pnl > 0
        stocks = trades.groupby('symbol').agg(trades=('pnl', 'size'), pnl=('pnl', 'sum'),
                    win_rate=('win', 'mean'), worst=('pnl', 'min')).reset_index().sort_values('pnl').to_dict('records')
        if 'exit_reason' in trades:
            exits = trades.groupby('exit_reason').agg(trades=('pnl', 'size'), pnl=('pnl', 'sum')).reset_index().to_dict('records')
        trades = trades.drop(columns='win')
    metadata = {}
    for ancestor in (path, *path.parents):
        if not ancestor.is_relative_to(REPORTS):
            break
        if (ancestor / 'metadata.json').exists():
            metadata = json.loads((ancestor / 'metadata.json').read_text())
            break
    interest = summary.get('interest_paid', 0) or 0
    trade_pnl = float(trades.pnl.sum()) if 'pnl' in trades else None
    open_pnl = summary.get('open_position_pnl', 0) or 0
    reconciliation = trade_pnl + open_pnl - interest - (summary['final_equity']-summary['initial_cash']) if trade_pnl is not None else None
    return clean(dict(summary=summary, trades=trades.replace({np.nan: None}).to_dict('records'),
                      equity=equity.replace({np.nan: None}).to_dict('records'), monthly=monthly,
                      stocks=stocks, exits=exits, metadata=metadata,
                      charges=charges(summary, trades),
                      reconciliation=reconciliation, path=str(path)))


class Handler(BaseHTTPRequestHandler):
    def do_GET(self):
        request = urlparse(self.path)
        try:
            if request.path in ('/', '/index.html'):
                data, kind = PAGE.read_bytes(), 'text/html; charset=utf-8'
            elif request.path == '/api/runs':
                data, kind = json.dumps(inventory()).encode(), 'application/json'
            elif request.path == '/api/run':
                data, kind = json.dumps(detail(parse_qs(request.query)['id'][0])).encode(), 'application/json'
            else:
                self.send_error(404)
                return
            self.send_response(200)
            self.send_header('Content-Type', kind)
            self.send_header('Cache-Control', 'no-store')
            self.send_header('Content-Length', str(len(data)))
            self.end_headers()
            self.wfile.write(data)
        except (ValueError, KeyError, OSError) as exc:
            self.send_error(400, str(exc))


if __name__ == '__main__':
    parser = argparse.ArgumentParser()
    parser.add_argument('--port', type=int, default=8765)
    args = parser.parse_args()
    server = ThreadingHTTPServer(('127.0.0.1', args.port), Handler)
    print(f'Backtest dashboard: http://127.0.0.1:{args.port}', flush=True)
    server.serve_forever()
