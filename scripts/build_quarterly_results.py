#!/usr/bin/env python3
"""Rebuild the quarterly results file from company filings published by NSE.

Every row carries the moment NSE published that filing, so a backtest only sees results
that were public at the time. Later corrections are separate rows with their own time.
Figures come from the filing's XBRL file: standalone, three months, in Rs crore.

The figure_source column says where a row's figures come from:
  filing    the quarter's own filing
  filing_units_fixed  the same, but the company entered it in the wrong unit (10, 100, ... times
            too small or large), shown by both its sales and its share count against nearby quarters
  year_sum  NSE has no usable file for the quarter, so it is the year-to-date figure of a
            later filing minus the other quarters. Dated by the group (consolidated) filing of
            that quarter when there is one, otherwise by the later filing.
  screener  Screener's standalone figure, for insurers and other gaps, from about 2023 on.
            Dated by NSE's list. date_source is "estimated" (quarter end + 60 days) without one.

First run:   python scripts/build_quarterly_results.py --out data/fundamentals/quarterly_results.csv
Later runs:  add --update to fetch only filings published since the last run.
"""
import argparse
import csv
import json
import os
import re
import sys
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta
from pathlib import Path

import numpy as np
import pandas as pd
import requests

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

SITE = 'https://www.nseindia.in'
PAGE = SITE + '/companies-listing/corporate-integrated-filing'
OLD_LIST = SITE + '/api/corporates-financial-results'       # filings up to the Dec 2024 quarter
NEW_LIST = SITE + '/api/integrated-filing-results'          # filings since then
NEW_TYPE = 'Integrated Filing- Financials'
FACT = re.compile(rb'<[\w-]+:(\w+)\s[^>]*contextRef="(OneD|FourD)"[^>]*>([^<]{0,200})</')
REVENUE = ('RevenueFromOperations', 'InterestEarned')
PROFIT = ('ProfitLossForPeriod', 'ProfitLossForThePeriod')
COLUMNS = ['isin', 'symbol', 'quarter_end', 'published_at', 'filing_id', 'statement_scope', 'revenue_cr',
           'revenue_basis', 'net_profit_cr', 'eps_inr', 'source_url', 'figure_source', 'date_source']
FIRST_QUARTER = '2019-09-30'                                # the year-earlier quarter for January 2021
OLD_SYMBOLS = {'ICICILIFE': 'ICICIPRULI'}                   # price archives still use the old name
_local = threading.local()


def _session(fresh=False):
    if fresh or not hasattr(_local, 'session'):
        _local.session = requests.Session()
        _local.session.headers.update({'User-Agent': 'Mozilla/5.0', 'Referer': PAGE})
        _local.session.get(PAGE, timeout=30)
    return _local.session


def _get(url, params=None, attempts=5):
    error = None
    for attempt in range(attempts):
        try:
            response = _session(fresh=attempt > 0).get(url, params=params, timeout=40)
            if response.status_code in (200, 404):
                return response
            error = f'HTTP {response.status_code}'
        except requests.RequestException as problem:
            error = type(problem).__name__
        time.sleep(5 * (attempt + 1))
    raise RuntimeError(f'{url}: {error}')


def _json(url, params):
    response = _get(url, params)
    if response.status_code != 200:
        raise RuntimeError(f'{url}: HTTP {response.status_code}')
    return response.json()


def _save(path, text):
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_name(path.name + '.part')
    temporary.write_text(text)
    os.replace(temporary, path)


def fetch_listing(symbol, cache, pause=.7):
    path = cache/'listings'/f'{symbol}.json'
    if path.exists():
        return
    old = _json(OLD_LIST, dict(index='equities', symbol=symbol, period='Quarterly'))
    time.sleep(pause)
    new = _json(NEW_LIST, dict(index='equities', symbol=symbol, period_ended='all', type=NEW_TYPE, page=1, size=200))
    time.sleep(pause)
    if new.get('totalCount', 0) > len(new['data']):
        raise RuntimeError(f'{symbol}: listing is longer than one page')
    _save(path, json.dumps(dict(legacy=old, integrated=new)))


def update_listings(cache, since, symbols, today=None):
    """Add filings published from `since` on, using NSE's market-wide list."""
    today = today or datetime.now()
    rows, page = [], 1
    while True:
        reply = _json(NEW_LIST, dict(index='equities', from_date=since.strftime('%d-%m-%Y'),
                                     to_date=today.strftime('%d-%m-%Y'), type=NEW_TYPE, page=page, size=500))
        rows += reply['data']
        if not reply['data'] or len(rows) >= reply.get('totalCount', 0):
            break
        page += 1
        time.sleep(.7)
    added = 0
    for symbol in sorted({row['symbol'] for row in rows} & set(symbols)):
        path = cache/'listings'/f'{symbol}.json'
        listing = json.loads(path.read_text())
        known = {row['seq_Id'] for row in listing['integrated']['data']}
        fresh = [row for row in rows if row['symbol'] == symbol and row['seq_Id'] not in known]
        if fresh:
            listing['integrated']['data'] = fresh + listing['integrated']['data']
            _save(path, json.dumps(listing))
            added += len(fresh)
    return added


def _stamp(*values):
    """The latest of the times NSE gives for a filing: never earlier than it was public."""
    times = [datetime.strptime(v.title(), '%d-%b-%Y %H:%M:%S') for v in values if v and v != '-']
    return max(times) if times else None


def listed_filings(listing, symbol, isin, first_quarter=FIRST_QUARTER):
    """Quarterly filings in one common shape; `standalone` tells company from group results."""
    rows = []
    for row in listing['legacy']:
        if not row.get('toDate') or row.get('period') != 'Quarterly':
            continue
        rows.append((row['consolidated'] == 'Non-Consolidated', row['toDate'], _stamp(row.get('exchdisstime'), row.get('broadCastDate')), row['seqNumber'], row.get('xbrl')))
    for row in listing['integrated']['data']:
        rows.append((row['consolidated'] == 'Standalone', row['qe_Date'], _stamp(row.get('broadcast_Date'), row.get('revised_Date'), row.get('creation_Date')),
                     row['seq_Id'], row.get('xbrl')))
    result = []
    for standalone, end, published, number, url in rows:
        end = datetime.strptime(end.title(), '%d-%b-%Y')
        if end.strftime('%Y-%m-%d') < first_quarter or published is None:
            continue
        result.append(dict(symbol=symbol, isin=isin, quarter_end=end.strftime('%Y-%m-%d'), published_at=published,
                           filing_id=number, standalone=standalone, url=url if url and url.endswith('.xml') else None))
    return result


def facts_path(url, cache):
    return cache/'facts'/(url.rsplit('/', 1)[1] + '.json')


def read_facts(content):
    """The current-quarter column of a filing, plus the year-to-date column prefixed YTD:."""
    facts = {}
    for name, column, value in FACT.findall(content):
        facts.setdefault(('YTD:' if column == b'FourD' else '') + name.decode(), value.decode('utf8', 'replace').strip())
    return facts


def fetch_facts(url, cache):
    path = facts_path(url, cache)
    if path.exists():
        return
    # The list names nsearchives.nseindia.in; the .com host serves the same files.
    response = _get(url.replace('//nsearchives.nseindia.in/', '//nsearchives.nseindia.com/'))
    _save(path, json.dumps(read_facts(response.content) if response.status_code == 200 else {'_404': 1}))


def _number(facts, *names):
    for name in names:
        try:
            return float(facts[name]), name
        except (KeyError, ValueError):
            pass
    return None, None


def result_from_facts(filing, facts):
    """Figures of one filing, or the reason it cannot be used."""
    if not facts or '_404' in facts:
        return None, 'file missing'
    end, start = facts.get('DateOfEndOfReportingPeriod'), facts.get('DateOfStartOfReportingPeriod')
    if end != filing['quarter_end']:
        return None, 'different quarter in file'
    if start and not 80 <= (pd.Timestamp(end) - pd.Timestamp(start)).days <= 100:
        return None, 'not a three-month period'
    if facts.get('NatureOfReportStandaloneConsolidated', 'Standalone') == 'Consolidated':
        return None, 'consolidated file'
    revenue, basis = _number(facts, *REVENUE)
    profit, _ = _number(facts, *PROFIT)
    if profit is None and _number(facts, 'ProfitLossFromDiscontinuedOperationsAfterTax')[0] == 0:
        profit, _ = _number(facts, 'ProfitLossForPeriodFromContinuingOperations')
    if revenue is None or profit is None:
        return None, 'figures missing'
    if revenue == 0 and profit == 0:
        return None, 'figures are zero'
    eps, _ = _number(facts, 'BasicEarningsLossPerShareFromContinuingAndDiscontinuedOperations',
                     'BasicEarningsPerShareAfterExtraordinaryItems')
    return dict(isin=filing['isin'], symbol=filing['symbol'], quarter_end=filing['quarter_end'],
                published_at=filing['published_at'].strftime('%Y-%m-%d %H:%M:%S+05:30'), filing_id=filing['filing_id'],
                statement_scope='Non-Consolidated', revenue_cr=round(revenue/1e7, 4),
                revenue_basis='interest_earned' if basis == 'InterestEarned' else 'sales',
                net_profit_cr=round(profit/1e7, 4), eps_inr=eps, source_url=filing['url'],
                figure_source='filing', date_source='nse'), None


def _shares(row):
    """Shares implied by profit and earnings per share."""
    return row['net_profit_cr']/row['eps_inr'] if row['eps_inr'] and row['net_profit_cr'] else np.nan


def fix_units(rows, around=4):
    """Undo filings entered in the wrong unit. Returns the power of ten applied to each filing."""
    first = {}
    for row in sorted(rows, key=lambda r: r['published_at']):
        first.setdefault(row['quarter_end'], row)
    # Copies, so that one correction cannot influence the test of the next filing.
    past = [(end, row['revenue_cr'], _shares(row)) for end, row in sorted(first.items())]
    ends = [end for end, _, _ in past]
    powers = {}
    for row in rows:
        at = ends.index(row['quarter_end'])
        near = [past[i] for i in range(max(0, at - around), min(len(past), at + around + 1)) if i != at]
        sales = np.array([n[1] for n in near])
        shares = np.array([n[2] for n in near])
        shares = shares[shares > 0]
        own = _shares(row)
        if len(sales) < 3 or len(shares) < 3 or np.median(sales) <= 0 or row['revenue_cr'] <= 0 or not own > 0:
            continue
        by_sales = np.log10(row['revenue_cr']/np.median(sales))
        by_shares = np.log10(own/np.median(shares))
        power = round(by_shares)
        if power and abs(by_shares - power) < .25 and abs(by_sales - power) < .45:
            for name in ('revenue_cr', 'net_profit_cr'):
                row[name] = round(row[name]/10**power, 4)
            row['figure_source'] = 'filing_units_fixed'
            powers[row['source_url']] = power
    return powers


def year_sum_rows(rows, filings, load, powers=None):
    """Quarters without a usable file, worked out from a later filing's year-to-date column."""
    first = {}
    for row in sorted(rows, key=lambda r: r['published_at']):
        first.setdefault(row['quarter_end'], row)
    group = {}
    for filing in filings:
        if not filing['standalone']:
            group[filing['quarter_end']] = min(filing['published_at'], group.get(filing['quarter_end'], filing['published_at']))
    added = []
    for row in list(first.values()):
        facts = load(row['source_url']) or {}
        start, end = facts.get('YTD:DateOfStartOfReportingPeriod'), facts.get('YTD:DateOfEndOfReportingPeriod')
        if not start or end != row['quarter_end']:
            continue
        ends = [e.strftime('%Y-%m-%d') for e in pd.date_range(start, end, freq='QE-DEC')]
        missing = [e for e in ends if e not in first and e not in {a['quarter_end'] for a in added}]
        if not 2 <= len(ends) <= 4 or len(missing) != 1 or missing[0] < FIRST_QUARTER:
            continue
        others = [first.get(e) or next(a for a in added if a['quarter_end'] == e) for e in ends if e != missing[0]]
        name = 'InterestEarned' if row['revenue_basis'] == 'interest_earned' else 'RevenueFromOperations'
        revenue, _ = _number(facts, 'YTD:' + name)
        profit, _ = _number(facts, *('YTD:' + n for n in PROFIT))
        if revenue is None or profit is None:
            continue
        unit = 1e7*10**(powers or {}).get(row['source_url'], 0)
        revenue = revenue/unit - sum(o['revenue_cr'] for o in others)
        if revenue <= 0:                                    # the filer repeated the quarter in the year column
            continue
        public = group.get(missing[0])
        added.append(dict(row, quarter_end=missing[0], revenue_cr=round(revenue, 4), eps_inr=None,
                          net_profit_cr=round(profit/unit - sum(o['net_profit_cr'] for o in others), 4),
                          published_at=public.strftime('%Y-%m-%d %H:%M:%S+05:30') if public else row['published_at'],
                          figure_source='year_sum', date_source='nse' if public else 'nse_later_filing'))
    return added


def screener_rows(symbol, isin, rows, filings, quarters, tolerance=.02):
    """Fill quarters still missing. Beside NSE figures, only where Screener's sales agree with them."""
    known = {}
    for row in rows:
        known[row['quarter_end']] = row                     # latest correction wins
    wanted = {q['quarter_end']: q for q in quarters if q['sales'] is not None and q['net_profit'] is not None}
    both = sorted(set(known) & set(wanted))
    added = []
    for end in sorted(set(wanted) - set(known)):
        near = sorted(both, key=lambda other: abs(pd.Timestamp(other) - pd.Timestamp(end)))[:3]
        if any(abs(wanted[n]['sales'] - known[n]['revenue_cr']) > max(1, tolerance*abs(known[n]['revenue_cr'])) for n in near) or (known and not near):
            continue
        dates = [f['published_at'] for f in filings if f['quarter_end'] == end]
        estimated = pd.Timestamp(end) + pd.Timedelta(days=60)
        if not dates and estimated > pd.Timestamp.now():
            continue
        added.append(dict(isin=isin, symbol=symbol, quarter_end=end, filing_id='', statement_scope='Non-Consolidated',
                          published_at=(min(dates) if dates else estimated).strftime('%Y-%m-%d %H:%M:%S+05:30'),
                          revenue_cr=wanted[end]['sales'], revenue_basis='screener', net_profit_cr=wanted[end]['net_profit'],
                          eps_inr=wanted[end]['eps'], source_url=f'https://www.screener.in/company/{symbol}/',
                          figure_source='screener', date_source='nse' if dates else 'estimated'))
    return added


def read_screener(symbol, cache):
    path = cache/'screener'/f'{symbol}.json'
    return json.loads(path.read_text()) if path.exists() else []


def fetch_screener(symbol, cache, needed=None, pause=2.5):
    """Screener's quarters for one stock, again only when `needed` is not in the saved copy."""
    if any(q['quarter_end'] == needed for q in read_screener(symbol, cache)):
        return
    from scripts.fetch_screener_quarters import fetch_quarterly_data
    rows = fetch_quarterly_data(symbol)
    time.sleep(pause)
    for row in rows:
        row['quarter_end'] = (pd.to_datetime(row['quarter'], format='%b %Y') + pd.offsets.MonthEnd(0)).strftime('%Y-%m-%d')
    if rows:
        _save(cache/'screener'/f'{symbol}.json', json.dumps(rows))


def latest_quarter(today=None):
    """The newest quarter whose results should be out: ended at least 60 days ago."""
    day = (today or pd.Timestamp.now()) - pd.Timedelta(days=60)
    return (day + pd.offsets.Day() - pd.offsets.QuarterEnd(startingMonth=12)).strftime('%Y-%m-%d')


def has_recent_gap(ends, newest, quarters=12):
    """A missing quarter between the stock's first one and `newest`, within Screener's window."""
    expected = pd.date_range(end=newest, periods=quarters, freq='QE-DEC').strftime('%Y-%m-%d')
    return any(end not in set(ends) for end in expected if end > min(ends))


def build(symbols, cache):
    """All usable filings plus a list of the ones left out and why."""
    rows, skipped = [], []

    def load(url):
        path = facts_path(url, cache) if url else None
        return json.loads(path.read_text()) if path and path.exists() else None

    for symbol, isin in symbols.items():
        path = cache/'listings'/f'{symbol}.json'
        if not path.exists():
            skipped.append(dict(symbol=symbol, quarter_end='', filing_id='', reason='listing missing'))
            continue
        filings, own, problems = listed_filings(json.loads(path.read_text()), symbol, isin), [], []
        for filing in filings:
            if not filing['standalone']:
                continue
            row, reason = result_from_facts(filing, load(filing['url']))
            if row:
                own.append(row)
            else:
                problems.append(dict(symbol=symbol, quarter_end=filing['quarter_end'], filing_id=filing['filing_id'], reason=reason))
        powers = fix_units(own)
        own += year_sum_rows(own, filings, load, powers)
        own += screener_rows(symbol, isin, own, filings, read_screener(symbol, cache))
        rows += own
        filled = {row['quarter_end'] for row in own}
        skipped += [dict(p, quarter_filled=p['quarter_end'] in filled) for p in problems]
    rows += [dict(row, symbol=OLD_SYMBOLS[row['symbol']]) for row in rows if row['symbol'] in OLD_SYMBOLS]
    frame = pd.DataFrame(rows, columns=COLUMNS).sort_values(['symbol', 'quarter_end', 'published_at', 'filing_id'], key=lambda c: c.astype(str))
    return frame.reset_index(drop=True), skipped


def write_csv(frame, path):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_name(path.name + '.part')
    frame.to_csv(temporary, index=False)
    os.replace(temporary, path)


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument('--universe', type=Path, default=ROOT/'config/paper-universe.csv', help='CSV with symbol and isin')
    parser.add_argument('--cache', type=Path, default=ROOT/'data/fundamentals/nse-filings')
    parser.add_argument('--out', type=Path, default=ROOT/'data/fundamentals/quarterly_results.csv')
    parser.add_argument('--update', action='store_true', help='Fetch only filings published since the last run')
    parser.add_argument('--offline', action='store_true', help='Rebuild the CSV from files already downloaded')
    args = parser.parse_args()
    symbols = {row['symbol']: row['isin'] for row in csv.DictReader(args.universe.open())}
    marker = args.cache/'last-update.txt'
    if not args.offline:
        started = datetime.now()
        with ThreadPoolExecutor(3) as pool:
            list(pool.map(lambda symbol: fetch_listing(symbol, args.cache), symbols))
        if args.update:
            if not marker.exists():
                parser.error('Run once without --update first')
            # Overlap by a few days: NSE can list a filing late.
            print('New filings:', update_listings(args.cache, datetime.fromisoformat(marker.read_text().strip()) - timedelta(days=5), symbols))
        urls = {filing['url'] for symbol, isin in symbols.items() for filing in
                listed_filings(json.loads((args.cache/'listings'/f'{symbol}.json').read_text()), symbol, isin)
                if filing['url'] and filing['standalone']}
        with ThreadPoolExecutor(8) as pool:
            list(pool.map(lambda url: fetch_facts(url, args.cache), sorted(urls)))
        frame, _ = build(symbols, args.cache)
        needed = latest_quarter()
        current = set(frame.loc[frame.quarter_end.ge(needed), 'symbol'])
        for symbol in sorted(symbols):
            if symbol not in current:                       # insurers, and stocks NSE has no file for
                fetch_screener(symbol, args.cache, needed)
            elif has_recent_gap(frame.loc[frame.symbol.eq(symbol), 'quarter_end'], needed) and not read_screener(symbol, args.cache):
                fetch_screener(symbol, args.cache)
        _save(marker, started.isoformat(timespec='seconds'))
    frame, skipped = build(symbols, args.cache)
    if frame.empty:
        raise SystemExit('No usable filings; nothing written')
    write_csv(frame, args.out)
    write_csv(pd.DataFrame(skipped, columns=['symbol', 'quarter_end', 'filing_id', 'reason', 'quarter_filled']),
              args.out.with_name(args.out.stem + '_skipped.csv'))
    print(f'{len(frame)} filings, {frame.symbol.nunique()} stocks, latest published {frame.published_at.max()}; {len(skipped)} left out')


if __name__ == '__main__':
    main()
