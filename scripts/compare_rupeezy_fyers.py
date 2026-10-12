"""Compare isolated Rupeezy history with existing FYERS inputs; never repair/merge files."""
import argparse
import json
from pathlib import Path
import sys

import numpy as np
import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from nifty_strategy.rupeezy_marketdata import IST

FIELDS = ['open', 'high', 'low', 'close', 'volume']


def valid_frame(frame):
    frame = frame.copy()
    if 'timestamp' in frame:
        frame.index = pd.to_datetime(frame.pop('timestamp'), utc=True).dt.tz_convert(IST)
    elif isinstance(frame.index, pd.DatetimeIndex):
        frame.index = frame.index.tz_localize(IST) if frame.index.tz is None else frame.index.tz_convert(IST)
    else:
        raise ValueError('Expected timestamp column or datetime index')
    values = frame[FIELDS].to_numpy(dtype=float)
    okay = np.isfinite(values).all(axis=1) & (values[:, :4] > 0).all(axis=1) & (values[:, 4] >= 0)
    okay &= frame.high.ge(frame[['open', 'low', 'close']].max(axis=1)).to_numpy()
    okay &= frame.low.le(frame[['open', 'high', 'close']].min(axis=1)).to_numpy()
    okay &= (frame.index.second == 0)
    duplicate = int(frame.index.duplicated(keep=False).sum())
    return frame.loc[okay & ~frame.index.duplicated(keep=False), FIELDS].sort_index(), int((~okay).sum()), duplicate


def compare_frames(baseline, rupeezy, price_tolerance=.011):
    common = baseline.index.intersection(rupeezy.index)
    result = dict(fyers_valid_rows=len(baseline), rupeezy_valid_rows=len(rupeezy), matched_rows=len(common),
        rupeezy_only_minutes=len(rupeezy.index.difference(baseline.index)),
        fyers_only_minutes=len(baseline.index.difference(rupeezy.index)))
    if not len(common):
        return result
    left, right = baseline.loc[common], rupeezy.loc[common]
    diff = (left[FIELDS[:4]] - right[FIELDS[:4]]).abs()
    relative = diff.div(left[FIELDS[:4]])
    result.update(ohlc_exact_rows=int(diff.le(1e-8).all(axis=1).sum()),
        ohlc_within_0011_rows=int(diff.le(price_tolerance).all(axis=1).sum()),
        ohlc_over_10bps_rows=int(relative.gt(.001).any(axis=1).sum()),
        median_close_relative_diff=float(relative.close.median()),
        p95_close_relative_diff=float(relative.close.quantile(.95)),
        max_close_relative_diff=float(relative.close.max()),
        median_rupeezy_fyers_close_ratio=float((right.close / left.close).median()),
        volume_equal_rows=int(np.isclose(left.volume, right.volume, atol=.0001, rtol=0).sum()),
        rupeezy_zero_volume_rows=int(right.volume.eq(0).sum()),
        fyers_zero_volume_rows=int(left.volume.eq(0).sum()))
    return result


def fyers_month(symbol, month, roots):
    frames, paths = [], []
    for root in roots:
        p = root / symbol / f'{month}.parquet'
        if p.exists():
            d = pd.read_parquet(p)
            if 'timestamp' in d:
                d = d.set_index('timestamp')
            frames.append(d)
            paths.append(str(p))
    if not frames:
        return pd.DataFrame(), paths
    # Existing strategy precedence: refreshed bars supersede originals.
    data = pd.concat(frames)
    return data.loc[~data.index.duplicated(keep='last')].sort_index(), paths


def run(args):
    args.out.mkdir(parents=True, exist_ok=True)
    mappings = pd.read_csv(args.rupeezy / 'selected-instruments.csv')
    by_ticker = mappings.set_index('ticker').to_dict('index')
    minute_rows, daily_rows, errors = [], [], []
    for i, meta_path in enumerate(sorted((args.rupeezy / 'history-1m').glob('*/*.json')), 1):
        meta = json.loads(meta_path.read_text())
        ticker = meta['ticker']
        entry = by_ticker.get(ticker)
        if not entry:
            continue
        month = pd.Timestamp(meta['requested_from'], unit='s', tz='UTC').tz_convert(IST).strftime('%Y-%m')
        row = dict(symbol=entry['symbol'], ticker=ticker, month=month, rupeezy_chunk_status=meta['status'])
        try:
            p = meta_path.with_suffix('.parquet')
            raw = pd.read_parquet(p) if p.exists() else pd.DataFrame()
            r, invalid_r, duplicate_r = valid_frame(raw) if len(raw) else (pd.DataFrame(), 0, 0)
            if entry['kind'] == 'stock':
                f_raw, sources = fyers_month(entry['symbol'], month, args.fyers_roots)
                if len(f_raw):
                    begin = pd.Timestamp(meta['requested_from'], unit='s', tz='UTC').tz_convert(IST)
                    finish = pd.Timestamp(meta['requested_to'], unit='s', tz='UTC').tz_convert(IST)
                    f_raw = f_raw.loc[(f_raw.index >= begin) & (f_raw.index <= finish)]
                f, invalid_f, duplicate_f = valid_frame(f_raw) if len(f_raw) else (pd.DataFrame(), 0, 0)
                row.update(compare_frames(f, r), fyers_invalid_rows=invalid_f, rupeezy_invalid_rows=invalid_r,
                    fyers_duplicate_rows=duplicate_f, rupeezy_duplicate_rows=duplicate_r,
                    fyers_sources='|'.join(sources), rupeezy_quarantined_rows=meta.get('invalid_rows', 0))
                minute_rows.append(row)
            elif len(r):
                reference_path = args.etf_root / entry['symbol'] / 'daily.csv'
                if not reference_path.exists():
                    continue
                f = pd.read_csv(reference_path)
                row['reference_path'] = str(reference_path)
                f.index = pd.to_datetime(f.pop('date')).dt.normalize()
                f = f.loc[~f.index.duplicated(keep='last')]
                g = r.groupby(r.index.tz_localize(None).normalize())
                daily = g.agg(open=('open', 'first'), high=('high', 'max'), low=('low', 'min'),
                    close=('close', 'last'), volume=('volume', 'sum'))
                f = f.loc[f.index.isin(daily.index), FIELDS]
                daily = daily.loc[daily.index.isin(f.index)]
                common = f.index.intersection(daily.index)
                if not len(common):
                    continue
                diff = (daily - f).abs()
                relative = diff.div(f.where(f.ne(0)))
                row.update(matched_sessions=len(common), open_high_low_within_0011_sessions=int(
                    diff[['open', 'high', 'low']].le(.011).all(axis=1).sum()),
                    close_within_0011_sessions=int(diff.close.le(.011).sum()),
                    p95_close_relative_diff=float(relative.close.quantile(.95)),
                    median_close_relative_diff=float(relative.close.median()),
                    volume_equal_sessions=int(diff.volume.le(.0001).sum()),
                    p95_volume_relative_diff=float(relative.volume.quantile(.95)) if relative.volume.notna().any() else None,
                    minute_source_sessions_min_bars=int(g.size().min()))
                daily_rows.append(row)
        except (ValueError, KeyError, TypeError) as e:
            errors.append(dict(**row, error_type=type(e).__name__))
        if i % 100 == 0:
            print(f'Compared {i} downloaded monthly chunks', flush=True)
    stocks, etfs = pd.DataFrame(minute_rows), pd.DataFrame(daily_rows)
    stocks.to_csv(args.out / 'stocks-monthly.csv', index=False)
    etfs.to_csv(args.out / 'etfs-daily-comparison.csv', index=False)
    def total(name):
        return int(stocks.get(name, pd.Series(dtype=float)).fillna(0).sum())
    summary = dict(stock_symbol_months=len(stocks), stock_symbols=int(stocks.symbol.nunique()),
        matched_minutes=total('matched_rows'), rupeezy_only_minutes=total('rupeezy_only_minutes'),
        fyers_only_minutes=total('fyers_only_minutes'), ohlc_exact_minutes=total('ohlc_exact_rows'),
        ohlc_within_0011_minutes=total('ohlc_within_0011_rows'),
        ohlc_over_10bps_minutes=total('ohlc_over_10bps_rows'), volume_equal_minutes=total('volume_equal_rows'),
        fyers_invalid_bars=total('fyers_invalid_rows'), rupeezy_quarantined_bars=total('rupeezy_quarantined_rows'),
        errors=errors, baseline_roots=[str(p) for p in args.fyers_roots],
        etf_daily_reference=str(args.etf_root),
        etf_symbol_months=len(etfs), etf_symbols=int(etfs.symbol.nunique()) if len(etfs) else 0,
        etf_matched_sessions=int(etfs.matched_sessions.sum()) if len(etfs) else 0,
        caveats=['Only already downloaded Rupeezy periods tested; not the full universe history.',
                 'FYERS repair overrides original overlap; no IndianMarkets data used.',
                 'Matching providers are not independent proof of exchange accuracy.',
                 'Minute-aggregated ETF last-trade close need not equal official daily settlement close.',
                 'A provider-only minute is not automatically a correct candle; no files changed.'])
    (args.out / 'summary.json').write_text(json.dumps(summary, indent=2, allow_nan=False))
    print(json.dumps(summary, indent=2))


if __name__ == '__main__':
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('--rupeezy', type=Path, default=Path('/Volumes/Stuff/Movies/sockdata/external/Rupeezy_DataBackfill'))
    p.add_argument('--fyers-roots', type=Path, nargs='+', default=[Path('data/fyers/candles'), Path('data/fyers/stretch-repair-2026-10-05')])
    p.add_argument('--etf-root', type=Path, default=Path('data/fyers/etf_momentum_snapshots/2026-10-03-repair-network'))
    p.add_argument('--out', type=Path, default=Path('reports/rupeezy-vs-fyers-2026-10-07'))
    run(p.parse_args())
