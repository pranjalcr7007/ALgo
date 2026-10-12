"""Build independent local backtest prices with provenance; never modify input archives."""
import argparse
from collections import Counter
import hashlib
import json
import os
from pathlib import Path
import shutil
import sys
import time

import numpy as np
import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from nifty_strategy.canonical import DATA, ROOT
from nifty_strategy.rupeezy_marketdata import IST

COLS = ['open', 'high', 'low', 'close', 'volume']
SOURCES = {1: 'FYERS original', 2: 'FYERS historical gapfill', 3: 'FYERS reviewed repair', 4: 'Rupeezy'}
POLICY = dict(version=1, source_ids=SOURCES, minimum_overlap=100, max_p95_ohlc_relative_diff=.005,
    invalid_rows='quarantine, never fill', duplicates='identical collapse; conflicting quarantine',
    donor_policy='missing timestamps only after scale check; source-only months provisional',
    etf_daily='reviewed whole-series official-daily hybrid; never last-minute-close replacement',
    corporate_action_certified=False, exchange_calendar_certified=False)


def sha(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def dump(path, data):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    temp = path.with_suffix(path.suffix + '.partial')
    temp.write_text(json.dumps(data, indent=2, default=str, allow_nan=False))
    os.replace(temp, path)


def disk_guard(path, reserve=2*1024**3):
    if shutil.disk_usage(path).free < reserve:
        raise RuntimeError('Local disk safety reserve reached; incomplete build retained for resume, no defaults published')


def clean_minutes(frame, regular=True):
    frame = frame.copy()
    if 'timestamp' in frame:
        stamps = frame.pop('timestamp')
        if pd.api.types.is_numeric_dtype(stamps):
            if not stamps.between(1000000000, 4000000000).all():
                raise ValueError('Unknown numeric timestamp unit')
            stamps = pd.to_datetime(stamps, unit='s', utc=True)
        else:
            stamps = pd.to_datetime(stamps, utc=True)
        frame.index = pd.DatetimeIndex(stamps).tz_convert(IST)
    elif isinstance(frame.index, pd.DatetimeIndex):
        if frame.index.tz is None:
            raise ValueError('Naive minute timestamp rejected')
        frame.index = frame.index.tz_convert(IST)
    else:
        raise ValueError('Missing timezone-aware minute index')
    frame.index.name = 'timestamp'
    frame[COLS] = frame[COLS].apply(pd.to_numeric, errors='coerce')
    good = np.isfinite(frame[COLS]).all(axis=1) & frame[COLS[:4]].gt(0).all(axis=1) & frame.volume.ge(0)
    good &= frame.high.ge(frame[COLS[:4]].max(axis=1)) & frame.low.le(frame[COLS[:4]].min(axis=1))
    good &= (frame.index.second == 0) & (frame.index.microsecond == 0)
    if regular:
        clock = frame.index.hour * 60 + frame.index.minute
        good &= (clock >= 555) & (clock < 930)
    bad = frame.loc[~good].copy()
    bad['_reason'] = 'invalid_or_outside_regular_window' if regular else 'invalid'
    valid = frame.loc[good].copy()
    duplicates = valid.loc[valid.index.duplicated(keep=False)]
    conflicts = []
    for stamp, group in duplicates.groupby(level=0):
        if group[COLS].drop_duplicates().shape[0] > 1:
            conflicts.append(stamp)
    if conflicts:
        conflicting = valid.loc[valid.index.isin(conflicts)].copy()
        conflicting['_reason'] = 'conflicting_duplicate'
        bad = pd.concat([bad, conflicting])
        valid = valid.loc[~valid.index.isin(conflicts)]
    return valid.loc[~valid.index.duplicated(keep='last')].sort_index(), bad


def missing_only(base, donor):
    if donor.empty:
        return base, {'decision': 'empty', 'added': 0}
    common = base.index.intersection(donor.index)
    if len(common) >= POLICY['minimum_overlap']:
        diff = np.abs(donor.loc[common, COLS[:4]].to_numpy() / base.loc[common, COLS[:4]].to_numpy() - 1)
        p95 = float(np.quantile(diff, .95))
        if p95 > POLICY['max_p95_ohlc_relative_diff']:
            return base, dict(decision='rejected_price_scale', overlap=len(common), p95_relative_diff=p95, added=0)
        decision = 'compatible_overlap'
    elif len(common):
        return base, dict(decision='rejected_insufficient_overlap', overlap=len(common), added=0)
    else:
        p95, decision = None, 'provider_only_period_provisional'
    additions = donor.loc[~donor.index.isin(base.index)]
    return pd.concat([base, additions]).sort_index(), dict(decision=decision, overlap=len(common),
        p95_relative_diff=p95 if len(common) else None, added=len(additions))


class Builder:
    def __init__(self, out, rupeezy):
        self.out, self.rupeezy = Path(out), Path(rupeezy)
        if not self.out.resolve().is_relative_to(ROOT) or self.out.is_symlink():
            raise ValueError('Canonical build must be a physical local workspace directory')
        self.out.mkdir(parents=True, exist_ok=True)
        disk_guard(self.out)
        self.catalog, self.qa, self.counts = {}, [], Counter()
        self.minute_sources = [ROOT/'data/fyers/candles', ROOT/'data/fyers/history-gapfill-2021-2026',
                               ROOT/'data/fyers/stretch-repair-2026-10-05']
        self.flagged = set()
        p = ROOT/'reports/qa-original-2atr-2023-2026-v1/stocks.csv'
        if p.exists():
            f = pd.read_csv(p)
            self.flagged = set(f.loc[f.raw_large_gap_flags.gt(0) | f.raw_invalid.gt(0)
                | f.raw_duplicates.gt(0), 'symbol'])
        if (self.out/'manifest.json').exists():
            prior = json.loads((self.out/'manifest.json').read_text())
            if prior.get('status') == 'complete':
                raise ValueError('Canonical dataset already complete; preserve it and choose a new output directory')
        dump(self.out/'manifest.json', dict(status='building', policy=POLICY, files={}))

    def write_frame(self, relative, frame, inputs, extra=None):
        disk_guard(self.out)
        path = self.out / relative
        meta = path.with_suffix(path.suffix+'.json')
        input_hashes = {str(p): sha(p) for p in inputs}
        selection = hashlib.sha256(json.dumps(dict(policy=POLICY, extra=extra), sort_keys=True).encode()).hexdigest()
        if path.exists() and meta.exists():
            record = json.loads(meta.read_text())
            if (record.get('inputs') == input_hashes and record.get('selection_fingerprint') == selection
                    and record.get('sha256') == sha(path)):
                self.catalog[str(relative)] = record
                self.counts['resumed_files'] += 1
                return
        path.parent.mkdir(parents=True, exist_ok=True)
        temp = path.with_suffix('.partial.parquet')
        frame.to_parquet(temp, compression='zstd', index=True)
        os.replace(temp, path)
        record = dict(sha256=sha(path), rows=len(frame), inputs=input_hashes,
            selection_fingerprint=selection,
            first=str(frame.index.min()) if len(frame) else None, last=str(frame.index.max()) if len(frame) else None,
            fields=list(frame.columns), **(extra or {}))
        dump(meta, record)
        self.catalog[str(relative)] = record
        self.counts['written_files'] += 1

    def archive_copy(self, source, relative, grain):
        disk_guard(self.out)
        dest = self.out / relative
        dest.parent.mkdir(parents=True, exist_ok=True)
        if not dest.exists() or sha(dest) != sha(source):
            shutil.copyfile(source, dest)
        self.catalog[str(relative)] = dict(sha256=sha(dest), inputs={str(source): sha(source)},
            grain=grain, quality='reference_or_legacy_artifact_unverified_not_auto_selected')

    def stocks(self):
        universe = pd.read_csv(ROOT/'data/fyers/universe.csv')
        symbols = list(universe.loc[universe.symbol.ne('DUMMYHEG'), 'symbol'])
        for i, symbol in enumerate(symbols, 1):
            sources = {}
            for source_id, root in zip((1, 2, 3), self.minute_sources):
                for p in sorted((root/symbol).glob('????-??.parquet')):
                    sources.setdefault(p.stem, []).append((source_id, p))
            rfolder = self.rupeezy/'history-1m'/f'NSE_{symbol}'
            for p in sorted(rfolder.glob('*.json')):
                record = json.loads(p.read_text())
                if record.get('status') == 'ok' and p.with_suffix('.parquet').exists():
                    month = pd.Timestamp(record['requested_from'], unit='s', tz='UTC').tz_convert(IST).strftime('%Y-%m')
                    sources.setdefault(month, []).append((4, p.with_suffix('.parquet')))
            # Preserve reviewed whole-refetch policy for known suspect originals.
            fresh_exists = any(any(s == 3 for s, _ in values) for values in sources.values())
            full_refetch = symbol in self.flagged and fresh_exists
            # A changed adjustment basis requires a whole-source replacement,
            # not a few refreshed rows interleaved with an older price scale.
            if fresh_exists and not full_refetch:
                for candidates in sources.values():
                    original = next((p for s,p in candidates if s == 1), None)
                    repair = next((p for s,p in candidates if s == 3), None)
                    if original is None or repair is None:
                        continue
                    old, _ = clean_minutes(pd.read_parquet(original))
                    fresh, _ = clean_minutes(pd.read_parquet(repair))
                    common = old.index.intersection(fresh.index)
                    if len(common) >= POLICY['minimum_overlap']:
                        diff = np.abs(fresh.loc[common,COLS[:4]].to_numpy()/old.loc[common,COLS[:4]].to_numpy()-1)
                        if np.quantile(diff,.95) > POLICY['max_p95_ohlc_relative_diff']:
                            full_refetch = True
                            break
            for month, candidates in sorted(sources.items()):
                if full_refetch:
                    candidates = [(s, p) for s, p in candidates if s in (3, 4)]
                if not candidates:
                    continue
                data = pd.DataFrame(columns=COLS+['_source_id'], index=pd.DatetimeIndex([], tz=IST, name='timestamp'))
                inputs, decisions, bad_count = [], [], 0
                for source_id, path in candidates:
                    inputs.append(path)
                    frame, bad = clean_minutes(pd.read_parquet(path))
                    frame = frame[COLS].copy()
                    frame['_source_id'] = source_id
                    if len(bad):
                        bad_count += len(bad)
                        self.write_frame(Path('quarantine/stocks')/symbol/f'{month}-source{source_id}.parquet', bad, [path], dict(grain='invalid_or_special_minutes'))
                    if source_id == 3:
                        # Reviewed refetch is an explicit primary, not arbitrary donor blending.
                        data = pd.concat([data.loc[~data.index.isin(frame.index)], frame]).sort_index()
                        decision = dict(decision='reviewed_repair_primary', added=len(frame))
                    else:
                        data, decision = missing_only(data, frame)
                    decisions.append(dict(source_id=source_id, **decision))
                if data.empty:
                    continue
                data['_source_id'] = data['_source_id'].astype('uint8')
                self.write_frame(Path('stocks/minute')/symbol/f'{month}.parquet', data, inputs,
                    dict(grain='1m', kind='stock', decisions=decisions, full_refetch=full_refetch,
                         quality='structural_valid_price_basis_and_calendar_uncertified'))
                self.qa.append(dict(symbol=symbol, month=month, rows=len(data), quarantined=bad_count,
                    first=str(data.index.min()), last=str(data.index.max()), full_refetch=full_refetch,
                    source_counts=json.dumps(data['_source_id'].value_counts().to_dict()),
                    decisions=json.dumps(decisions)))
                self.counts['stock_rows'] += len(data)
            if i % 10 == 0:
                pd.DataFrame(self.qa).to_csv(self.out/'stock-quality.csv', index=False)
                print(f'Stocks {i}/{len(symbols)}: {symbol}; rows {self.counts["stock_rows"]:,}; free {shutil.disk_usage(self.out).free/1024**3:.2f} GiB', flush=True)
        self.counts['stock_symbols'] = len({r['symbol'] for r in self.qa})

    def etfs(self):
        source = ROOT/'data/etf/hybrid-yahoo-fyers-2026-10-05'
        manifest = json.loads((source/'manifest.json').read_text())
        daily_manifest = dict(canonical=True, hashes={}, providers={}, qa=manifest.get('qa', {}),
            price_basis='reviewed official-daily series; not minute last-trade close')
        for symbol, expected in manifest['hashes'].items():
            p = source/symbol/'daily.csv'
            if sha(p) != expected:
                raise ValueError(f'ETF reviewed snapshot changed: {symbol}')
            provider = manifest.get('providers', {}).get(symbol, 'FYERS')
            evidence = sorted((ROOT/'data/fyers/stretch-repair-2026-10-05/etf-evidence'/symbol).glob('*.csv')) if provider == 'FYERS' else []
            inputs = evidence or [p]
            frame = pd.concat([pd.read_csv(f) for f in inputs])
            frame['date'] = pd.to_datetime(frame['date']).dt.normalize()
            frame = frame.drop_duplicates('date', keep='last').sort_values('date')
            prices = frame[COLS[:4]]
            okay = np.isfinite(frame[COLS]).all(axis=1) & prices.gt(0).all(axis=1) & frame.volume.ge(0)
            okay &= frame.high.ge(prices.max(axis=1)) & frame.low.le(prices.min(axis=1))
            if (~okay).any():
                self.write_frame(Path('quarantine/etfs')/f'{symbol}-daily.parquet', frame.loc[~okay].set_index('date'), inputs)
                daily_manifest.setdefault('qa', {}).setdefault(symbol, {}).update(status='blocked', errors=['Invalid daily source rows quarantined; reviewed replacement required'])
            valid = frame.loc[okay].copy()
            path = self.out/'etfs/daily'/symbol/'daily.csv'
            path.parent.mkdir(parents=True, exist_ok=True)
            valid.to_csv(path, index=False, date_format='%Y-%m-%d')
            relative = str(path.relative_to(self.out))
            self.catalog[relative] = dict(sha256=sha(path), rows=len(valid), kind='index' if symbol=='NIFTY500' else 'etf',
                grain='1D_official_close', inputs={str(f):sha(f) for f in inputs},
                quality=daily_manifest['qa'].get(symbol, {'status':'structural_valid_calendar_uncertified'}))
            daily_manifest['hashes'][symbol] = sha(path)
            daily_manifest['providers'][symbol] = provider + ('; frozen reviewed repair' if evidence else '')
            self.counts['etf_daily_rows'] += len(valid)
        dump(self.out/'etfs/daily/manifest.json', daily_manifest)
        self.catalog['etfs/daily/manifest.json'] = dict(sha256=sha(self.out/'etfs/daily/manifest.json'), grain='catalog')
        self.counts['etf_daily_symbols'] = len(daily_manifest['hashes']) - 1
        mapping = pd.read_csv(self.rupeezy/'selected-instruments.csv')
        for entry in mapping.loc[mapping.kind.eq('etf')].itertuples():
            for meta in sorted((self.rupeezy/'history-1m'/entry.ticker.replace(':','_')).glob('*.json')):
                record = json.loads(meta.read_text())
                p = meta.with_suffix('.parquet')
                if record.get('status') != 'ok' or not p.exists():
                    continue
                frame, bad = clean_minutes(pd.read_parquet(p))
                month = frame.index[0].strftime('%Y-%m') if len(frame) else None
                if month:
                    frame['_source_id'] = np.uint8(4)
                    self.write_frame(Path('etfs/minute')/entry.symbol/f'{month}.parquet', frame, [p],
                        dict(grain='1m', daily_close_equivalent=False, quality='partial_minute_archive'))
                    self.counts['etf_minute_rows'] += len(frame)
        print('ETF daily reference and separate minute archive built', flush=True)

    def auxiliary(self):
        self.archive_copy(ROOT/'data/fyers/universe.csv', Path('reference/universe.csv'), 'current_universe_survivorship_biased')
        quarter = ROOT/'data/screener_historical_quarters.csv'
        if quarter.exists():
            self.archive_copy(quarter, Path('fundamentals/screener_historical_quarters.csv'), 'quarterly_availability')
        for p in sorted((ROOT/'data/fundamentals').rglob('*')):
            if p.is_file() and p.suffix in ('.csv', '.json', '.parquet'):
                self.archive_copy(p, Path('fundamentals/filings')/p.relative_to(ROOT/'data/fundamentals'), 'fundamental_reference')
        sources = [
            ('data/fyers/ema5-indices', 'indices/minute/fyers', '1m_index'),
            ('data/fyers/ema5-expired-futures', 'derivatives/minute/fyers-futures', '1m_future'),
            ('data/external/sleep-strangle-fyers-aug2026', 'derivatives/minute/fyers-options', '1m_option'),
            ('data/external/tactical-hedge-2024/contracts', 'derivatives/daily/nse-contracts', '1D_contract'),
            ('data/external/tactical-hedge-2024/benchmarks', 'indices/daily/nse', '1D_index'),
            ('data/external/nse-hedge-2024', 'derivatives/daily/nse-monthly', '1D_contract'),
            ('data/external/nse-hedge-pilot-nov2024', 'derivatives/daily/nse-pilot', '1D_contract'),
        ]
        for name, dest, grain in sources:
            for p in sorted((ROOT/name).rglob('*')):
                if not p.is_file() or p.suffix not in ('.parquet', '.csv'):
                    continue
                if 'invalid' in p.stem or 'quarantine' in p.stem:
                    self.archive_copy(p, Path('quarantine/legacy-derivatives')/p.name, 'invalid_source_rows')
                    continue
                if p.suffix == '.parquet' and grain.startswith('1m'):
                    frame = pd.read_parquet(p)
                    try:
                        good, bad = clean_minutes(frame, regular=False)
                    except ValueError:
                        self.archive_copy(p, Path('quarantine/legacy-derivatives')/p.name, 'unknown_timestamp_schema')
                        continue
                    if len(bad):
                        self.write_frame(Path('quarantine/legacy-derivatives')/p.name, bad, [p])
                    if len(good):
                        self.write_frame(Path(dest)/p.relative_to(ROOT/name), good, [p],
                            dict(grain=grain, quality='structural_valid_sessions_uncertified'))
                else:
                    self.archive_copy(p, Path(dest)/p.relative_to(ROOT/name), grain)
        for p in sorted((self.rupeezy/'derivative-probe/history-1m').glob('*/*.json')):
            record = json.loads(p.read_text())
            if record.get('status') == 'ok' and p.with_suffix('.parquet').exists():
                frame, bad = clean_minutes(pd.read_parquet(p.with_suffix('.parquet')), regular=False)
                self.write_frame(Path('derivatives/minute/rupeezy-futures')/p.parent.name/(p.stem+'.parquet'), frame, [p.with_suffix('.parquet')], dict(grain='1m_future', quality='partial_history'))
        for p in sorted((ROOT/'data/external/sleep-strangle-reference-aug2026').glob('*.parquet')):
            self.archive_copy(p, Path('reference/derivative-contracts')/p.name, 'dated_contract_master_not_candles')
        # Calendar stays explicitly a benchmark-derived reference, not a made-up full NSE calendar.
        benchmark = pd.read_csv(self.out/'etfs/daily/NIFTY500/daily.csv')
        benchmark[['date']].to_csv(self.out/'reference/observed-index-sessions.csv', index=False)

    def finish(self):
        disk_guard(self.out)
        pd.DataFrame(self.qa).to_csv(self.out/'stock-quality.csv', index=False)
        files = self.catalog
        manifest = dict(status='built_pending_validation', built_at=pd.Timestamp.now(tz=IST).isoformat(), policy=POLICY,
            counts=dict(self.counts), files=files,
            limitations=['Current stock universe; historical membership not certified.',
                'Source-only periods are provisional; gaps and corporate actions remain visible.',
                'Official-daily ETF closes and minute last-trade closes remain separate.',
                'Daily derivative artifacts are separately tagged, not certified minute fills.',
                'No missing candles or OI values fabricated. No external-drive symlinks.',
                'Complete means archive build complete, not complete historical market coverage.'])
        dump(self.out/'manifest.json', manifest)
        print(json.dumps(dict(status='built_pending_validation', counts=dict(self.counts), files=len(files),
            output=str(self.out), free_gib=shutil.disk_usage(self.out).free/1024**3), indent=2), flush=True)


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('--out', type=Path, default=DATA)
    p.add_argument('--rupeezy', type=Path, default=Path('/Volumes/Stuff/Movies/sockdata/external/Rupeezy_DataBackfill'))
    args = p.parse_args()
    builder = Builder(args.out, args.rupeezy)
    builder.stocks()
    builder.etfs()
    builder.auxiliary()
    builder.finish()
    from scripts.audit_canonical_data import audit
    audit(builder.out)


if __name__ == '__main__':
    main()
