"""Discover puts listed on each signal date; download only relevant dated contracts."""
import argparse
import hashlib
import io
import json
import sys
import time
import zipfile
from pathlib import Path

import pandas as pd
import requests

ROOT = Path(__file__).resolve().parents[1]
RAW = ROOT/'data/external/tactical-hedge-2024'
OUT = ROOT/'reports/tactical-hedge-research-v1'


def get(session, url, **kwargs):
    for attempt in range(3):
        response = session.get(url, timeout=30, **kwargs)
        if response.status_code in (429, 500, 502, 503, 504) and attempt < 2:
            time.sleep(max(1., float(response.headers.get('Retry-After', 1)))+attempt)
            continue
        response.raise_for_status()
        return response
    raise RuntimeError('Request retries exhausted')


def listed_contract(archive, day, spot, fraction, min_dte=14):
    legacy = 'EXPIRY_DT' in archive
    exp, typ, strike = ('EXPIRY_DT', 'OPTION_TYP', 'STRIKE_PR') if legacy else ('XpryDt', 'OptnTp', 'StrkPric')
    puts = archive[archive[typ] == 'PE'].copy()
    puts['expiry'] = pd.to_datetime(puts[exp], format='mixed')
    monthly = puts.groupby(puts.expiry.dt.to_period('M')).expiry.max()
    eligible = monthly[(monthly >= day+pd.Timedelta(days=min_dte)) & (monthly <= day+pd.Timedelta(days=90))]
    if eligible.empty:
        raise ValueError('No listed monthly expiry with 14-90 calendar DTE')
    expiry = eligible.min()
    strikes = pd.to_numeric(puts.loc[puts.expiry == expiry, strike]).dropna().unique()
    chosen = min(strikes, key=lambda v: (abs(v-spot*(1-fraction)), v))
    return expiry, float(chosen)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--dates', type=Path, default=OUT/'candidate-signals.json')
    parser.add_argument('--extended', action='store_true')
    parser.add_argument('--audit-file', type=Path)
    args = parser.parse_args()
    (RAW/'discovery').mkdir(parents=True, exist_ok=True)
    (RAW/'contracts').mkdir(exist_ok=True)
    session = requests.Session()
    session.headers.update({'User-Agent':'Mozilla/5.0', 'Referer':'https://www.nseindia.com/report-detail/eq_security'})
    try:
        get(session, 'https://www.nseindia.com/report-detail/eq_security')
    except requests.RequestException:
        print('Report landing unavailable; testing public archive/history endpoints directly', flush=True)
    nifty = pd.read_csv(RAW/'benchmarks/NIFTY50.csv', index_col='date')
    dates = json.loads(args.dates.read_text())
    specs = ([(f'{name}-dte{dte}', fraction, dte) for name, fraction in
              [('atm', 0.), ('otm3', .03), ('otm5', .05)] for dte in (14, 30, 60)]
             if args.extended else [('atm', 0., 14), ('otm3', .03, 14)])
    audit_file = RAW/('extended-contract-audit.json' if args.extended else 'contract-audit.json')
    if args.audit_file:
        audit_file = args.audit_file
    audit, failures = [], 0
    for i, value in enumerate(dates, 1):
        day = pd.Timestamp(value)
        record = dict(signal=value, spot=float(nifty.loc[value, 'close']), contracts={})
        try:
            file = RAW/'discovery'/f'{value}.csv'
            if not file.exists():
                url = (f"https://nsearchives.nseindia.com/content/historical/DERIVATIVES/{day.year}/{day.strftime('%b').upper()}/fo{day.strftime('%d%b%Y').upper()}bhav.csv.zip"
                       if day < pd.Timestamp('2024-07-01') else
                       f'https://nsearchives.nseindia.com/content/fo/BhavCopy_NSE_FO_0_0_0_{day:%Y%m%d}_F_0000.csv.zip')
                response = get(session, url)
                with zipfile.ZipFile(io.BytesIO(response.content)) as archive:
                    frame = pd.read_csv(archive.open(next(n for n in archive.namelist() if n.lower().endswith('.csv'))))
                column = 'SYMBOL' if 'SYMBOL' in frame else 'TckrSymb'
                frame[frame[column] == 'NIFTY'].to_csv(file, index=False)
                file.with_suffix('.source.json').write_text(json.dumps(dict(url=url, sha256=hashlib.sha256(response.content).hexdigest())))
            archive = pd.read_csv(file)
            for name, fraction, dte in specs:
                try:
                    expiry, strike = listed_contract(archive, day, record['spot'], fraction, dte)
                except ValueError as exc:
                    if not args.extended:
                        raise
                    record.setdefault('unavailable_specs', {})[name] = str(exc)
                    continue
                target = RAW/'contracts'/f'NIFTY-{expiry.date()}-{strike:g}-PE.csv'
                if not target.exists():
                    left = max(pd.Timestamp('2023-05-02'), expiry-pd.Timedelta(days=90))
                    right = min(pd.Timestamp('2026-08-31'), expiry-pd.Timedelta(days=1))
                    params = dict(symbol='NIFTY', expiryDate=expiry.strftime('%d-%b-%Y').upper(),
                        instrumentType='OPTIDX', year=left.year, strikePrice=f'{strike:.2f}', optionType='PE',
                        **{'from':left.strftime('%d-%m-%Y'), 'to':right.strftime('%d-%m-%Y')})
                    response = get(session, 'https://www.nseindia.com/api/historicalOR/foCPV', params=params)
                    data = pd.DataFrame(response.json().get('data', []))
                    if data.empty:
                        raise ValueError('Empty option history')
                    data.to_csv(target, index=False)
                    target.with_suffix('.source.json').write_text(json.dumps(dict(url=response.url, params=params,
                        sha256=hashlib.sha256(response.content).hexdigest()), indent=2))
                data = pd.read_csv(target)
                if not (pd.to_datetime(data.FH_EXPIRY_DT, format='%d-%b-%Y') == expiry).all():
                    raise ValueError('Wrong historical expiry')
                record['contracts'][name] = dict(expiry=str(expiry.date()), strike=strike,
                    file=str(target.relative_to(ROOT)), rows=len(data), sha256=hashlib.sha256(target.read_bytes()).hexdigest())
            record['status'] = 'downloaded'
            failures = 0
        except (requests.RequestException, ValueError, KeyError, StopIteration, zipfile.BadZipFile) as exc:
            record.update(status='failed', error=str(exc))
            failures += 1
        audit.append(record)
        audit_file.write_text(json.dumps(audit, indent=2))
        print(f'[{i}/{len(dates)}] {value}: {record["status"]}', record.get('error', ''), flush=True)
        if failures >= 3:
            print('Three consecutive source failures; stopping rather than inventing missing contracts', flush=True)
            break
        time.sleep(.15)


if __name__ == '__main__':
    main()
