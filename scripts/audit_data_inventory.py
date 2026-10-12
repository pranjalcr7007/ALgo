"""Read-only market-data inventory and row-level checks; never reads credentials."""
from collections import Counter
from datetime import datetime
import json
from pathlib import Path
import sys

import numpy as np
import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from scripts.inventory_cached_data import ROOT, SOURCES, inspect

EXTRA = [
    ('FYERS recent repair', 'data/fyers/stretch-repair-2026-10-05', 'parquet'),
    ('Yahoo stretch evidence', 'data/external/stretch-yahoo-evidence-2026-10-05', 'csv'),
    ('GitHub original local sample', 'data/canonical/archives/indianmarkets-original-samples', 'parquet'),
    ('Current prepared swing cache (derived)', 'reports/qa-stretch-2atr-4x-rate14-2023-2026-v1/execution', 'parquet'),
]


def check_file(path):
    frame = pd.read_parquet(path) if path.suffix == '.parquet' else pd.read_csv(path)
    names = {str(c).lower(): c for c in frame.columns}
    aliases = {'open': ['open', 'fh_opening_price'], 'high': ['high', 'fh_trade_high_price'],
               'low': ['low', 'fh_trade_low_price'], 'close': ['close', 'fh_closing_price'],
               'volume': ['volume', 'fh_tot_traded_qty']}
    cols = {k: next((names[a] for a in v if a in names), None) for k, v in aliases.items()}
    key = next((names[a] for a in ['timestamp', 'date', 'fh_timestamp', 'mtimestamp', '__index_level_0__'] if a in names), None)
    dates = (pd.to_datetime(frame[key], errors='coerce', format='mixed', utc=True) if key
             else pd.to_datetime(frame.index, errors='coerce', utc=True) if isinstance(frame.index, pd.DatetimeIndex)
             else pd.DatetimeIndex([]))
    dates = pd.DatetimeIndex(dates).tz_convert('Asia/Kolkata')
    valid_dates = dates.dropna().sort_values().unique()
    result = dict(rows=len(frame), invalid_timestamps=int(dates.isna().sum()),
                  duplicate_timestamps=int(dates.duplicated().sum()),
                  volume_present=cols['volume'] is not None, oi_present='fh_open_int' in names,
                  lot_size_present='fh_market_lot' in names, invalid_ohlc=0,
                  bad_volume=0, zero_volume=0, short_regular_sessions=0,
                  missing_regular_minute_slots_observed_days=0, suspect_price_jumps=0)
    if all(cols[k] for k in ['open', 'high', 'low', 'close']):
        prices = frame[[cols[k] for k in ['open', 'high', 'low', 'close']]].apply(pd.to_numeric, errors='coerce')
        result['invalid_ohlc'] = int((~np.isfinite(prices).all(axis=1) | prices.le(0).any(axis=1)
            | prices.iloc[:, 1].lt(prices.max(axis=1)) | prices.iloc[:, 2].gt(prices.min(axis=1))).sum())
        if len(dates) == len(frame):
            daily = pd.DataFrame({'date': dates, 'close': prices.iloc[:, 3].to_numpy()}).dropna().sort_values('date')
            closes = daily.groupby(daily.date.dt.date).close.last()
            result['suspect_price_jumps'] = int(closes.pct_change().abs().gt(.25).sum())
    if cols['volume']:
        volume = pd.to_numeric(frame[cols['volume']], errors='coerce')
        result['bad_volume'] = int((~np.isfinite(volume) | volume.lt(0)).sum())
        result['zero_volume'] = int(volume.eq(0).sum())
    deltas = np.diff(valid_dates.as_unit('ns').asi8) / 60_000_000_000 if len(valid_dates) > 1 else []
    result['resolution_minutes_observed'] = float(np.median(deltas)) if len(deltas) else None
    if result['resolution_minutes_observed'] == 1:
        minute = valid_dates.hour * 60 + valid_dates.minute
        regular = valid_dates[(valid_dates.dayofweek < 5) & (minute >= 555) & (minute < 930)]
        counts = pd.Series(1, index=regular).groupby(regular.normalize()).sum()
        result['short_regular_sessions'] = int(counts.lt(375).sum())
        result['missing_regular_minute_slots_observed_days'] = int((375 - counts.clip(upper=375)).sum())
    return result


def main():
    out = ROOT / 'reports/data-quality-inventory-2026-10-05'
    out.mkdir(parents=True, exist_ok=True)
    inventory, checks = [], []
    for label, location, kind in SOURCES + EXTRA:
        print(f'Inspecting {label}', flush=True)
        item = inspect(label, location, kind)
        totals = Counter()
        for i, entry in enumerate(item['files']):
            if location.startswith('/Volumes/'):
                continue  # External archive: metadata only, avoid whole multi-year stock loads.
            try:
                row = {**entry, 'source': label, **check_file(Path(entry['file']))}
                for k in ['invalid_ohlc', 'bad_volume', 'zero_volume', 'duplicate_timestamps',
                          'invalid_timestamps', 'short_regular_sessions',
                          'missing_regular_minute_slots_observed_days', 'suspect_price_jumps']:
                    totals[k] += row[k]
                totals['files_with_volume'] += row['volume_present']
                totals['files_with_oi'] += row['oi_present']
                totals['files_with_lot_size'] += row['lot_size_present']
                checks.append(row)
            except Exception as exc:
                item['errors'].append({'file': entry['file'], 'error': str(exc)})
            if i % 250 == 249:
                print(f'{label}: audited {i + 1}/{len(item["files"])} files', flush=True)
        item['quality_totals'] = dict(totals)
        inventory.append(item)
        print(f'{label}: {item["observed_files"]} files, {len(item["errors"])} errors', flush=True)
    pd.DataFrame(checks).to_csv(out / 'file-quality.csv', index=False)
    (out / 'inventory.json').write_text(json.dumps(inventory, indent=2) + '\n')
    lines = ['# Market data inventory and quality audit', '', f'Audited locally: {datetime.now().isoformat(timespec="seconds")}.',
             '', '## Scope and interpretation', '',
             '- Market-data files were read; credentials and authentication files were not read.',
             '- Source date bounds are the UNION of files, not complete coverage for every symbol.',
             '- Sources and repair snapshots overlap. Do not add row counts to estimate unique coverage.',
             '- External archive paths may be readable despite the drive not appearing in /Volumes listing. External archives have metadata-only checks; row-level QA is deferred.',
             '- Minute gaps count missing slots on observed weekday sessions against 09:15-15:29 (375 minutes). Special sessions can legitimately differ.',
             '- Entirely absent sessions, holidays, listing dates and month-boundary duplicates are not resolved by this file-level audit.',
             '- A price jump above 25% is a review flag, not proof of a bad candle. Corporate actions must be reconciled.',
             '- Zero prices in illiquid option records are flagged; they must not be treated as executable fills.',
             '- Cached execution data is derived, not an independent source. Daily ETFs/options cannot validate minute fills.',
             '- Timestamp repetitions in multi-contract or multi-symbol files are not proven duplicate records; identity keys are required.',
             '- Jump counts in multi-contract files may mix contracts and are exploratory only.',
             '- Quarantine files named excluded/invalid are omitted from usable counts, not declared clean.',
             '', '## Coverage by source', '',
             '| Source | Symbols/contracts | Files | First observed | Last observed | Rows | Read errors |',
             '| --- | ---: | ---: | --- | --- | ---: | ---: |']
    for s in inventory:
        lines.append(f'| {s["label"]} | {s["symbols_or_contract_files"]} | {s["observed_files"]} | {s["first"] or "unavailable"} | {s["last"] or "unavailable"} | {s["rows"]:,} | {len(s["errors"])} |')
    lines += ['', '## Row-level findings', '', '| Source | Invalid OHLC | Bad volume | Zero volume | Duplicate timestamps | Short sessions | Missing minute slots | Jump flags |', '| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |']
    for s in inventory:
        q = s['quality_totals']
        if s['observed_files']:
            values = ['not audited'] * 7 if s['path'].startswith('/Volumes/') else [str(q.get(k, 0)) for k in ['invalid_ohlc', 'bad_volume', 'zero_volume', 'duplicate_timestamps', 'short_regular_sessions', 'missing_regular_minute_slots_observed_days', 'suspect_price_jumps']]
            lines.append('| ' + s['label'] + ' | ' + ' | '.join(values) + ' |')
    lines += ['', '## Paths and derivatives fields', '']
    for s in inventory:
        q = s['quality_totals']
        lines += [f'### {s["label"]}', f'- Path: `{s["path"]}`',
                  ('- Row-level and field-presence checks: not audited (metadata only).' if s['path'].startswith('/Volumes/') else f'- Exists: {s["exists"]}; files with volume: {q.get("files_with_volume", 0)}; open interest: {q.get("files_with_oi", 0)}; lot size: {q.get("files_with_lot_size", 0)}.'),
                  f'- Ignored non-candle files: {len(s["ignored_files"])}; inspect JSON for details.', '']
    lines += ['## Fundamental and reference files', '']
    for p in sorted((ROOT / 'data').glob('*.csv')) + sorted((ROOT / 'data/fundamentals').glob('*.csv')):
        f = pd.read_csv(p)
        datecols = [c for c in f if any(a in c.lower() for a in ['date', 'quarter', 'timestamp'])]
        ranges = '; '.join(f'{c}: {f[c].dropna().astype(str).min()} to {f[c].dropna().astype(str).max()}' for c in datecols if f[c].notna().any())
        lines.append(f'- `{p}`: {len(f):,} rows; columns: {", ".join(f.columns)}; null cells: {int(f.isna().sum().sum())}; date labels: {ranges or "none"}.')
    lines += ['', '## Repair priorities', '',
              '1. External HDD is connected: perform a bounded-memory row-level audit of its archives before claiming full 2021 coverage.',
              '2. Reconcile per-symbol merged minute calendars against exchange holidays and listing dates; quantify wholly absent sessions.',
              '3. Quarantine invalid OHLCV and resolve splits/bonuses using action ledgers and independent price evidence. Never fabricate replacement prices.',
              '4. After Rupeezy activation, probe historical depth for stocks and ETFs, then replace the daily ETF execution proxy with QA-approved minute data.',
              '5. Option data needs contract-by-contract expiry/strike coverage, historical lot sizes, tradable volume/OI, bid/ask and IV checks. Current files do not establish a complete option chain.',
              '6. Verify fundamental filing availability and revisions; null counts alone cannot establish point-in-time correctness.',
              '', f'Detailed per-file checks: `{out / "file-quality.csv"}`.', f'Machine-readable inventory and errors: `{out / "inventory.json"}`.',
              '', 'Reproduce: `.venv/bin/python scripts/audit_data_inventory.py`.', '']
    target = ROOT / 'docs/data-quality-inventory-2026-10-05.md'
    target.write_text('\n'.join(lines))
    print(f'Saved {target}', flush=True)


if __name__ == '__main__':
    main()
