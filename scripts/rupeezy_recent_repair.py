"""Bounded, resumable recent history intake; identity checks do not enable orders."""
import argparse
import hashlib
import json
from pathlib import Path
import sys

import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from nifty_strategy.live_market_data import LiveMarketCache, LIVE_CACHE_RESERVE_BYTES, atomic_json
from nifty_strategy.live_signals import SessionCalendar
from nifty_strategy.rupeezy_readonly import RupeezyReadOnly, load_settings, BrokerCheckError
from nifty_strategy.rupeezy_marketdata import ensure_space
from nifty_strategy.strategy import validate_minutes
from nifty_strategy.etf_rotation import validate_daily
from scripts.rupeezy_market_cache import history_frame
from scripts.rupeezy_live import private_object
from scripts.rupeezy_offline_prepare import missing_runs


def expected_index(days, category):
    if category == 'etfs':
        return days
    return pd.DatetimeIndex([t for d in days for t in pd.date_range(
        d.tz_localize('Asia/Kolkata')+pd.Timedelta(hours=9, minutes=15), periods=375, freq='min')])


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('--instrument-review', type=Path, required=True)
    p.add_argument('--max-symbols', type=int, default=550)
    args = p.parse_args()
    if not 1 <= args.max_symbols <= 550:
        p.error('Symbol budget must be 1..550')
    review = private_object(args.instrument_review)
    for path, digest in review['references'].items():
        if hashlib.sha256(Path(path).read_bytes()).hexdigest() != digest:
            raise ValueError('Instrument reference changed')
    specs = {r['symbol']: r for r in review['records'] if r['identity_cross_checked']}
    cfg = private_object(ROOT/'runtime/rupeezy/live/review.local.json')
    cal = private_object(cfg['calendar_file'])
    if cal.get('verified') is not True:
        raise ValueError('Verified calendar required')
    calendar = SessionCalendar(cal['sessions'], source=cal['source'])
    root = ROOT/'runtime/rupeezy/market-cache'
    catalog = private_object(root/'catalog.local.json')
    # Recover the frozen universe from the same production references as cache preparation.
    from nifty_strategy.canonical import UNIVERSE
    from nifty_strategy.etf_rotation import UNIVERSE as ETFS
    production = json.loads((ROOT/'config/rupeezy-production.json').read_text())
    stocks = pd.read_csv(UNIVERSE).symbol.tolist()
    etfs = [s for s in ETFS if s not in production['etf_excluded_symbols']]
    cache = LiveMarketCache(root, calendar, stocks, etfs, calendar_verified=True)
    now = pd.Timestamp.now(tz='Asia/Kolkata')
    days = calendar.sessions[calendar.sessions.tz_localize('Asia/Kolkata')+
        pd.Timedelta(hours=15, minutes=30) <= now]
    through = days[-1]
    out = ROOT/'runtime/rupeezy/recent-repair'/str(through.date())
    ensure_space(out, LIVE_CACHE_RESERVE_BYTES)
    report_path = out/'summary.json'
    report = dict(through=str(through.date()), records=[], broker_mutations_sent=0,
                  order_eligibility_changed=False)
    app, secret, _ = load_settings(ROOT/'runtime/rupeezy/login.local.json')
    client = RupeezyReadOnly(secret)
    try:
        client.restore_session(ROOT/'runtime/rupeezy/session.local.json', app)
        selected = [('etfs', s) for s in etfs]+[('stocks', s) for s in stocks]
        for n, (category, symbol) in enumerate(selected[:args.max_symbols]):
            row = dict(category=category, symbol=symbol, status='blocked')
            try:
                ensure_space(out, LIVE_CACHE_RESERVE_BYTES)
                if symbol not in specs:
                    raise ValueError('No independently matched current EQ identity')
                item = catalog[category].get(symbol)
                if not item:
                    raise ValueError('Missing warmup seed')
                last = pd.Timestamp(item['last']).tz_localize(None).normalize()
                # RELIANCE/NIFTYBEES have a late-only cache: bridge back to the canonical tail.
                floor = pd.Timestamp('2026-08-30' if category == 'etfs' else '2026-09-24')
                start = min(last-pd.Timedelta(days=1), floor)
                requested = days[(days >= start)&(days <= through)]
                begin = int(start.tz_localize('Asia/Kolkata').timestamp())
                end = int((through+pd.Timedelta(days=1)).tz_localize('Asia/Kolkata').timestamp())
                path = out/f'{category}-{symbol}.parquet'
                metadata = path.with_suffix('.json')
                if path.exists() and metadata.exists():
                    saved = private_object(metadata)
                    if (saved.get('begin') != begin or saved.get('end') != end or
                            saved.get('sha256') != hashlib.sha256(path.read_bytes()).hexdigest()):
                        raise ValueError('Saved repair identity/range changed')
                    frame = pd.read_parquet(path)
                else:
                    body = client.request('GET', '/data/history', params=dict(ticker='NSE:'+symbol,
                        resolution='1' if category == 'stocks' else '1D', **{'from':begin, 'to':end}))
                    frame = history_frame(body, begin, end, category)
                    frame = validate_minutes(frame) if category == 'stocks' else validate_daily(frame.reset_index())
                    payload = frame.to_parquet(compression='zstd')
                    ensure_space(out, LIVE_CACHE_RESERVE_BYTES+len(payload)+1024**2)
                    with path.open('xb') as f:
                        path.chmod(0o600)
                        f.write(payload)
                    atomic_json(metadata, dict(begin=begin, end=end, source='rupeezy_history',
                        observed_at=pd.Timestamp.now(tz='Asia/Kolkata').isoformat(),
                        sha256=hashlib.sha256(payload).hexdigest()))
                expected = expected_index(requested, category)
                row.update(missing_runs(frame.index, expected))
                ordinary = (frame.index.tz_localize(None).normalize() if category == 'stocks' else frame.index).isin(days)
                row['excluded_nonordinary_rows'] = int((~ordinary).sum())
                observed = pd.Timestamp.now(tz='Asia/Kolkata')
                cache.ingest(category, symbol, frame.loc[ordinary], available_at=observed,
                    source='rupeezy_history', now=observed)
                row['status'] = 'merged_complete_requested_range' if not row['missing'] else 'merged_with_gaps'
            except BrokerCheckError as exc:
                row['reason'] = str(exc)
                report['records'].append(row)
                atomic_json(report_path, report)
                if str(exc) in {'disk_reserve_reached', 'broker_http_401', 'auth_code_invalid_or_expired'}:
                    break
                continue
            except (ValueError, OSError, KeyError, TypeError) as exc:
                row['reason'] = str(exc) if isinstance(exc, ValueError) else type(exc).__name__
            report['records'].append(row)
            atomic_json(report_path, report)
            if (n+1) % 25 == 0:
                print(f'Checked {n+1}/{min(len(selected),args.max_symbols)} recent sources', flush=True)
    finally:
        client.close()
    print(json.dumps(dict(report=str(report_path), checked=len(report['records']),
        merged=sum(r['status'].startswith('merged') for r in report['records']), broker_mutations_sent=0)))


if __name__ == '__main__':
    main()
