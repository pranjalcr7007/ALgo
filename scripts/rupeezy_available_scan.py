"""Diagnostic scan: existing warmup plus Rupeezy-only recent observations, no orders."""
import argparse
import hashlib
import json
from pathlib import Path
import sys

import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from nifty_strategy.canonical import QUARTERS, UNIVERSE, ETF_DAILY, STOCK_MINUTES, validate_canonical_files, require_dataset, DATA
from nifty_strategy.fundamental_screen import load_quarters
from nifty_strategy.live_signals import LiveSignalEngine, SessionCalendar
from nifty_strategy.live_market_data import atomic_json
from nifty_strategy.strategy import validate_minutes
from nifty_strategy.etf_rotation import UNIVERSE as ETFS, validate_daily, rank_at
from scripts.rupeezy_live import private_object


def observed_overlay(warmup, recent, category):
    """Rupeezy owns its entire recent date range, including its missing minutes."""
    if recent.empty:
        raise ValueError('No observed recent source')
    start = recent.index.min().normalize()
    overlap = warmup.index.intersection(recent.index)
    conflicts = int((warmup.loc[overlap] != recent.loc[overlap]).any(axis=1).sum())
    # Do not patch provider holes with an older source, per the chosen policy.
    combined = pd.concat([warmup.loc[warmup.index < start], recent]).sort_index()
    combined = validate_minutes(combined) if category == 'stocks' else validate_daily(combined.reset_index())
    return combined, conflicts


def warmup_frame(category, symbol, catalog, canonical, start):
    item = catalog[category].get(symbol)
    if item and item['rows'] >= (75000 if category == 'stocks' else 200):
        path = Path(item['path'])
        if path.is_symlink() or hashlib.sha256(path.read_bytes()).hexdigest() != item['sha256']:
            raise ValueError('Warmup hash mismatch')
        return pd.read_parquet(path) if category == 'stocks' else validate_daily(pd.read_csv(path))
    if category == 'stocks':
        files = sorted(p for p in (STOCK_MINUTES/symbol).glob('*.parquet') if p.stem >= str(start.date())[:7])
        if not files:
            raise ValueError('No canonical warmup')
        validate_canonical_files(STOCK_MINUTES, symbol, files)
        frame = validate_minutes(pd.concat([pd.read_parquet(p) for p in files]))
        return frame.loc[frame.index >= start.tz_localize('Asia/Kolkata')]
    path = ETF_DAILY/symbol/'daily.csv'
    if path.is_symlink() or hashlib.sha256(path.read_bytes()).hexdigest() != canonical['files'][str(path.relative_to(DATA))]['sha256']:
        raise ValueError('Canonical warmup hash mismatch')
    return validate_daily(pd.read_csv(path)).loc[start:]


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('--repairs', required=True, type=Path)
    args = p.parse_args()
    repair = private_object(args.repairs/'summary.json')
    inputs = private_object(ROOT/'runtime/rupeezy/live/review.local.json')
    cal = private_object(inputs['calendar_file'])
    calendar = SessionCalendar(cal['sessions'], source=cal['source'])
    config = json.loads((ROOT/'config/rupeezy-production.json').read_text())
    catalog = private_object(ROOT/'runtime/rupeezy/market-cache/catalog.local.json')
    stocks = pd.read_csv(UNIVERSE).symbol.tolist()
    etfs = [s for s in ETFS if s not in config['etf_excluded_symbols']]
    day = pd.Timestamp(repair['through'])
    days = calendar.sessions[calendar.sessions <= day]
    engine = LiveSignalEngine(config, ROOT/config['signal_config'], calendar, load_quarters(QUARTERS))
    canonical = require_dataset()
    report = dict(through=repair['through'], mode='available_data_diagnostic_not_live_authorization',
        source_policy='existing_warmup_then_rupeezy_only_recent_range_no_hole_filling',
        records=[], etf_rankings=[], broker_mutations_sent=0, signals_queued=0)
    daily = {}
    dq = {(r['category'], r['symbol']):r for r in repair['records']}
    for category, names in [('stocks', stocks), ('etfs', etfs)]:
        for symbol in names:
            row = dict(category=category, symbol=symbol, status='insufficient_data')
            try:
                path = args.repairs/f'{category}-{symbol}.parquet'
                meta = private_object(path.with_suffix('.json'))
                if path.is_symlink() or hashlib.sha256(path.read_bytes()).hexdigest() != meta['sha256']:
                    raise ValueError('Recent-source hash mismatch')
                recent = pd.read_parquet(path)
                warm = warmup_frame(category, symbol, catalog, canonical, days[-300])
                frame, conflicts = observed_overlay(warm, recent, category)
                dates = frame.index.tz_localize(None).normalize() if category == 'stocks' else frame.index
                frame = frame.loc[dates.isin(days)]
                row.update(recent_source_conflicting_overlap_rows=conflicts,
                    missing_recent_observations=dq.get((category,symbol),{}).get('missing'),
                    source_last=str(frame.index[-1]), rows=len(frame))
                if category == 'stocks':
                    asof = frame.index[-1]+pd.Timedelta(minutes=1)
                    candidate = engine.swing(symbol,frame,asof)
                    row.update(engine.last_checks.get(symbol,{}))
                    row.update(status='calculated_at_last_observation',
                        historical_candidate=candidate is not None, evaluated_at=asof.isoformat())
                else:
                    if day not in frame.index:
                        raise ValueError('Missing latest completed ETF session')
                    daily[symbol] = frame
                    row['status'] = 'daily_source_available'
            except (ValueError, OSError, KeyError, TypeError, IndexError) as exc:
                row['reason'] = str(exc) if isinstance(exc, ValueError) else type(exc).__name__
            report['records'].append(row)
    if set(daily) == set(etfs):
        scored, targets = rank_at(daily,day,days,universe=etfs)
        report['etf_rankings'] = scored
        report['etf_targets'] = targets
        report['etf_rankings_note'] = 'Diagnostic ranks as of last available day, not a new weekly execution signal.'
    else:
        report['etf_rankings_note'] = 'Incomplete competitor universe: ranking withheld, no substitute selections.'
    report['summary'] = dict(stocks_calculated=sum(r['category']=='stocks' and r['status']=='calculated_at_last_observation'
        for r in report['records']), etfs_available=len(daily), stocks_requested=len(stocks), etfs_requested=len(etfs))
    # Pandas normalizes non-finite numeric diagnostics to JSON null.
    report = json.loads(pd.Series(report).to_json())
    out = ROOT/'runtime/rupeezy/available-scan'/pd.Timestamp.now(tz='Asia/Kolkata').strftime('%Y%m%d-%H%M%S')/'summary.json'
    atomic_json(out,report)
    print(json.dumps(dict(report=str(out),summary=report['summary'],broker_mutations_sent=0)))


if __name__ == '__main__':
    main()
