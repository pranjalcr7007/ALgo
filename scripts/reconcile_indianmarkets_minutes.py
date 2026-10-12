"""Read-only minute reconciliation with an evidence-labelled NSE session calendar."""
import argparse
from collections import Counter
import csv
import json
from pathlib import Path

import numpy as np
import pandas as pd
import pyarrow.parquet as pq

DEFAULT_ROOT = '/Volumes/Stuff/Movies/sockdata/external/IndianMarkets_DataBackfill'
HOLIDAYS = {
    '2021': ('01-26 03-11 03-29 04-02 04-14 04-21 05-13 07-21 08-19 09-10 10-15 11-05 11-19',
             'https://archives.nseindia.com/content/circulars/CMTR46623.pdf'),
    '2022': ('01-26 03-01 03-18 04-14 04-15 05-03 08-09 08-15 08-31 10-05 10-26 11-08',
             'https://archives.nseindia.com/content/circulars/CMTR50560.pdf'),
    # June Bakri Id changed after the original circular; retain it as unresolved.
    '2023': ('01-26 03-07 03-30 04-04 04-07 04-14 05-01 08-15 09-19 10-02 10-24 11-14 11-27 12-25',
             'https://archives.nseindia.com/content/circulars/CMTR54757.pdf'),
    '2024': ('01-26 03-08 03-25 03-29 04-11 04-17 05-01 06-17 07-17 08-15 10-02 11-15 12-25',
             'https://archives.nseindia.com/content/circulars/CMTR59722.pdf'),
    '2025': ('02-26 03-14 03-31 04-10 04-14 04-18 05-01 08-15 08-27 10-02 10-22 11-05 12-25',
             'https://nsearchives.nseindia.com/content/circulars/CMTR65587.pdf'),
}


def timestamps(path, start, end):
    """Read only the timestamp column; naive archive timestamps are India-local."""
    p = pq.ParquetFile(path)
    key = next((k for k in ['Date', 'timestamp', '__index_level_0__'] if k in p.schema.names), None)
    if key is None:
        raise ValueError('No timestamp column')
    parts = []
    for batch in p.iter_batches(columns=[key], batch_size=65536):
        dates = pd.DatetimeIndex(pd.to_datetime(batch.column(0).to_pandas(), errors='coerce'))
        if dates.tz is not None:
            dates = dates.tz_convert('Asia/Kolkata').tz_localize(None)
        parts.append(dates[(dates >= start) & (dates < end)].as_unit('ns').asi8)
    return np.concatenate(parts) if parts else np.array([], dtype=np.int64)


def build_calendar(files, start, end, overrides=None):
    days = pd.date_range(start, end - pd.Timedelta(days=1), freq='D')
    votes = np.zeros((len(days), 1440), dtype=np.uint16)
    active = np.zeros(len(days), dtype=np.uint16)
    errors = []
    for i, path in enumerate(files, 1):
        try:
            t = timestamps(path, start, end)
            if len(t):
                # Only aligned bars participate in calendar evidence.
                t = np.unique(t[t % 60_000_000_000 == 0])
                index = (t - start.value) // 60_000_000_000
                day = index // 1440
                minute = index % 1440
                votes[day, minute] += 1
                active[day.min():day.max() + 1] += 1
        except Exception as exc:
            errors.append({'file': str(path), 'error': str(exc)})
        if i % 25 == 0:
            print(f'Calendar: {i}/{len(files)} stock files', flush=True)
    holidays = {f'{year}-{date}': url for year, (dates, url) in HOLIDAYS.items() for date in dates.split()}
    rows = []
    for i, date in enumerate(days):
        present = int(votes[i].max())
        strong = present >= max(5, int(active[i] * .5))
        normal = int((votes[i, 555:930] >= max(5, int(active[i] * .5))).sum())
        if date.strftime('%Y-%m-%d') in holidays:
            kind, expected, source = 'official_holiday', [], holidays[date.strftime('%Y-%m-%d')]
            if present:
                kind = 'holiday_data_conflict'
        elif strong and normal >= 370 and date.dayofweek < 5:
            kind, expected, source = 'observed_regular', list(range(555, 930)), 'archive_consensus_not_independent'
        elif strong:
            kind = 'observed_special_timing_unverified'
            expected = np.flatnonzero(votes[i] >= max(5, int(present * .5))).tolist()
            source = 'archive_consensus_special_timing_needs_circular'
        else:
            kind, expected = ('unresolved_weekday' if date.dayofweek < 5 else 'weekend_no_confirmed_session'), []
            source = 'not_verified_closed'
        rows.append(dict(date=str(date.date()), kind=kind, expected_minutes=len(expected),
                         minute_offsets=json.dumps(expected), evidence_symbols=present,
                         active_archive_symbols=int(active[i]), source=source))
    calendar = pd.DataFrame(rows)
    if overrides:
        extra = pd.read_csv(overrides)
        required = {'date', 'kind', 'minute_offsets', 'source'}
        if not required.issubset(extra) or extra.date.duplicated().any():
            raise ValueError('Override CSV needs unique date, kind, minute_offsets JSON array and source')
        for row in extra.to_dict('records'):
            offsets = json.loads(row['minute_offsets'])
            if not isinstance(offsets, list) or any(type(m) is not int or not 0 <= m < 1440 for m in offsets):
                raise ValueError('Invalid calendar minute offsets')
            mask = calendar.date.eq(row['date'])
            calendar.loc[mask, ['kind', 'minute_offsets', 'source']] = [row['kind'], json.dumps(sorted(set(offsets))), row['source']]
            calendar.loc[mask, 'expected_minutes'] = len(set(offsets))
    return calendar, errors


def missing_ranges(expected, observed):
    missing = np.setdiff1d(expected, observed)
    if not len(missing):
        return []
    groups = np.split(missing, np.flatnonzero(np.diff(missing) != 1) + 1)
    return [(int(g[0]), int(g[-1]), len(g)) for g in groups]


def refresh_holidays(calendar):
    for year, (dates, source) in HOLIDAYS.items():
        for date in dates.split():
            mask = calendar.date.eq(f'{year}-{date}')
            conflict = mask & calendar.evidence_symbols.gt(0)
            calendar.loc[mask, ['kind', 'minute_offsets', 'source', 'expected_minutes']] = ['official_holiday', '[]', source, 0]
            calendar.loc[conflict, 'kind'] = 'holiday_data_conflict'
    return calendar


def reconcile(path, calendar, start, end, gap_writer):
    t = timestamps(path, start, end)
    unique = np.unique(t)
    aligned = unique[unique % 60_000_000_000 == 0]
    minutes = (aligned - start.value) // 60_000_000_000
    total_expected = total_missing = missing_days = unexpected = 0
    for row in calendar.to_dict('records'):
        day = (pd.Timestamp(row['date']) - start).days
        left, right = np.searchsorted(minutes, [day * 1440, (day + 1) * 1440])
        observed = minutes[left:right] % 1440
        expected = np.array(json.loads(row['minute_offsets']), dtype=np.int64)
        if len(expected):
            total_expected += len(expected)
            groups = missing_ranges(expected, observed)
            missing = sum(g[2] for g in groups)
            total_missing += missing
            missing_days += missing == len(expected)
            for first, last, count in groups:
                gap_writer.writerow([path.stem, row['date'], f'{first // 60:02}:{first % 60:02}',
                                     f'{last // 60:02}:{last % 60:02}', count, row['kind'],
                                     'outside_observed_symbol_span' if not len(t) or
                                     pd.Timestamp(row['date']) < pd.Timestamp(t.min()).normalize() or
                                     pd.Timestamp(row['date']) > pd.Timestamp(t.max()).normalize()
                                     else 'inside_observed_symbol_span'])
            unexpected += len(np.setdiff1d(observed, expected))
    counts = Counter()
    p = pq.ParquetFile(path)
    names = {c.lower(): c for c in p.schema.names}
    keys = [names[k] for k in ['open', 'high', 'low', 'close', 'volume']]
    date_key = next(k for k in ['Date', 'timestamp', '__index_level_0__'] if k in p.schema.names)
    for batch in p.iter_batches(columns=[date_key, *keys], batch_size=65536):
        frame = batch.to_pandas()
        dates = pd.DatetimeIndex(pd.to_datetime(frame[date_key], errors='coerce'))
        counts['invalid_timestamp_rows_full_file'] += int(dates.isna().sum())
        if dates.tz is not None:
            dates = dates.tz_convert('Asia/Kolkata').tz_localize(None)
        frame = frame.loc[(dates >= start) & (dates < end)]
        values = frame[keys].apply(pd.to_numeric, errors='coerce').to_numpy()
        prices, volume = values[:, :4], values[:, 4]
        counts['invalid_ohlc'] += int((~np.isfinite(prices).all(axis=1) | (prices <= 0).any(axis=1)
                         | (prices[:, 1] < prices.max(axis=1)) | (prices[:, 2] > prices.min(axis=1))).sum())
        counts['bad_volume'] += int((~np.isfinite(volume) | (volume < 0)).sum())
        counts['zero_volume'] += int((volume == 0).sum())
    return dict(symbol=path.stem, rows=len(t), first=str(pd.Timestamp(t.min())) if len(t) else '',
                last=str(pd.Timestamp(t.max())) if len(t) else '', duplicates=len(t) - len(unique),
                unaligned_timestamps=len(unique) - len(aligned), expected_minutes=total_expected,
                missing_minutes=total_missing, entirely_missing_sessions=missing_days,
                unexpected_minutes_on_known_sessions=unexpected,
                coverage=1 - total_missing / total_expected if total_expected else None, **counts)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--data', type=Path, default=Path(DEFAULT_ROOT))
    parser.add_argument('--start', default='2021-01-01')
    parser.add_argument('--end', default='2025-12-31', help='Inclusive')
    parser.add_argument('--out', type=Path, default=Path('reports/indianmarkets-minute-reconciliation'))
    parser.add_argument('--calendar', type=Path, help='Reuse a previously generated market-calendar.csv')
    parser.add_argument('--calendar-overrides', type=Path)
    parser.add_argument('--calendar-only', action='store_true')
    parser.add_argument('--symbols', nargs='+', help='Limit reconciliation, NOT calendar discovery')
    args = parser.parse_args()
    start, end = pd.Timestamp(args.start).normalize(), pd.Timestamp(args.end).normalize() + pd.Timedelta(days=1)
    if start >= end:
        parser.error('Start must be before inclusive end')
    files = sorted(p for p in args.data.rglob('*.parquet') if 'excluded' not in p.name.lower())
    if not files:
        parser.error('No Parquet files found')
    args.out.mkdir(parents=True, exist_ok=True)
    if args.calendar:
        calendar, errors = pd.read_csv(args.calendar), []
        expected_dates = pd.date_range(start, end - pd.Timedelta(days=1)).strftime('%Y-%m-%d')
        if calendar.date.duplicated().any() or not set(expected_dates).issubset(set(calendar.date)):
            raise ValueError('Calendar must cover every requested date exactly once')
        calendar = calendar[calendar.date.isin(expected_dates)].copy()
    else:
        calendar, errors = build_calendar(files, start, end, args.calendar_overrides)
    if not args.calendar_overrides:
        calendar = refresh_holidays(calendar)
    calendar.to_csv(args.out / 'market-calendar.csv', index=False)
    summaries = []
    if not args.calendar_only:
        selected = [p for p in files if not args.symbols or p.stem in args.symbols]
        with (args.out / 'missing-minute-ranges.csv').open('w', newline='') as f:
            writer = csv.writer(f)
            writer.writerow(['symbol', 'date', 'from_minute', 'to_minute', 'missing_count', 'calendar_kind', 'scope'])
            for i, path in enumerate(selected, 1):
                try:
                    summaries.append(reconcile(path, calendar, start, end, writer))
                except Exception as exc:
                    errors.append({'file': str(path), 'error': str(exc)})
                if i % 10 == 0:
                    print(f'Reconciliation: {i}/{len(selected)} stocks', flush=True)
        pd.DataFrame(summaries).to_csv(args.out / 'symbol-quality.csv', index=False)
    (args.out / 'errors.json').write_text(json.dumps(errors, indent=2))
    (args.out / 'README.md').write_text('# Minute reconciliation\n\n'
        f'Requested inclusive range: {args.start} to {args.end}. Source: `{args.data}`.\n\n'
        f'Calendar classes: {calendar.kind.value_counts().to_dict()}. Errors: {len(errors)}.\n\n'
        'Naive archive times are interpreted in Asia/Kolkata. No source changes or synthetic candles.\n'
        'Calendar observations are NOT independent proof of exchange openness. Entire-provider outages can evade consensus.\n'
        '2021-2025 annual holidays are preloaded; Muhurat timing, ad-hoc closures and amended holidays still need independent circular/bhavcopy validation.\n'
        'Unresolved weekdays are not counted as closed or as expected trading sessions. This can overstate coverage.\n'
        'Missing ranges outside a symbol observed span are flagged separately; observed start is NOT verified listing date.\n'
        'No cross-provider price agreement, corporate-action adjustment validation or volume execution guarantee is claimed.\n'
        'Duplicate timestamps are counted but conflicting duplicate OHLCV still need a follow-up comparison.\n\n'
        'Sources: https://www.nseindia.com/static/market-data/market-timings ; '
        'https://archives.nseindia.com/content/circulars/CMTR59722.pdf ; '
        'https://nsearchives.nseindia.com/content/circulars/CMTR65587.pdf\n')
    print(f'Saved {args.out}; errors={len(errors)}', flush=True)


if __name__ == '__main__':
    main()
