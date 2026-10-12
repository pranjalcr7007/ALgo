"""Inventory observed cache dates without reading credentials or changing market data."""
from pathlib import Path
import json

import pandas as pd
import pyarrow.parquet as pq


ROOT = Path(__file__).resolve().parents[1]
SOURCES = [
    ('Canonical stock minutes', 'data/canonical/stocks/minute', 'parquet'),
    ('Canonical ETF daily references', 'data/canonical/etfs/daily', 'daily'),
    ('Canonical ETF minutes', 'data/canonical/etfs/minute', 'parquet'),
    ('GitHub stock source', '/Volumes/Stuff/Movies/sockdata/external/IndianMarkets_DataBackfill', 'parquet'),
    ('FYERS stock source', 'data/fyers/candles', 'parquet'),
    ('FYERS historical gap-fill', 'data/fyers/history-gapfill-2021-2026', 'parquet'),
    ('Archived GitHub bull-period candles', 'data/canonical/archives/indianmarkets/candles', 'parquet'),
    ('Archived GitHub converted samples', 'data/canonical/archives/indianmarkets/sample-candles', 'parquet'),
    ('Original ETF daily source', 'data/fyers/etf_momentum_daily', 'daily'),
    ('ETF repair snapshot', 'data/fyers/etf_momentum_snapshots/2026-10-03-repair', 'daily'),
    ('ETF repaired network snapshot', 'data/fyers/etf_momentum_snapshots/2026-10-03-repair-network', 'daily'),
    ('FYERS index minutes', 'data/fyers/ema5-indices', 'parquet'),
    ('FYERS expired futures', 'data/fyers/ema5-expired-futures', 'parquet'),
    ('Tactical option contracts', 'data/external/tactical-hedge-2024/contracts', 'contracts'),
    ('Tactical benchmarks', 'data/external/tactical-hedge-2024/benchmarks', 'csv'),
    ('Monthly hedge downloads', 'data/external/nse-hedge-2024', 'csv'),
    ('Hedge pilot downloads', 'data/external/nse-hedge-pilot-nov2024', 'csv'),
    ('NSE ETF cross-checks', 'data/external/nse-etf-reconciliation-2026-10-03', 'csv'),
    ('Yahoo ETF cross-checks', 'data/external/yahoo-etf-reconciliation-2026-10-03', 'csv'),
    ('Derivatives availability probe', 'data/external/nse-derivatives-probe-2026-10-03', 'csv'),
    ('Original full swing prepared cache', 'reports/full/execution', 'parquet'),
    ('Latest prepared swing cache', 'reports/latest/execution', 'parquet'),
    ('June2024 swing prepared cache', 'reports/nifty500-support-only-jun2024-sep2026-v1/execution', 'parquet'),
    ('Nifty50 prepared cache', 'reports/nifty50-sr-exits-jun2024-sep2026-v1/execution', 'parquet'),
    ('Completed 74-stock prepared cache', 'reports/zerodha-2atr-90pct-2021-aug2026-v1/execution', 'parquet'),
    ('Interrupted 496-stock local attempt', 'reports/zerodha-2atr-496-2021-aug2026-v1/execution', 'parquet'),
    ('Interrupted 496-stock external attempt', '/Volumes/Stuff/Movies/sockdata/reports/zerodha-2atr-496-2021-aug2026-v1/execution', 'parquet'),
]


def stamp(value):
    t = pd.Timestamp(value)
    return t.tz_localize('Asia/Kolkata') if t.tz is None else t.tz_convert('Asia/Kolkata')


def inspect(label, location, kind):
    root = Path(location) if location.startswith('/') else ROOT/location
    files = sorted(root.rglob('*.parquet' if kind == 'parquet' else 'daily.csv' if kind == 'daily' else '*.csv'))
    files = [p for p in files if 'excluded' not in p.name.lower() and 'invalid' not in p.name.lower()]
    details, errors, ignored = [], [], []
    for path in files:
        try:
            if kind == 'parquet':
                f = pq.ParquetFile(path)
                names = f.schema.names
                key = next((c for c in ('timestamp', 'Date', '__index_level_0__') if c in names), None)
                if key is None:
                    ignored.append(str(path))
                    continue
                column = names.index(key)
                stats = [f.metadata.row_group(i).column(column).statistics for i in range(f.metadata.num_row_groups)]
                if stats and all(s is not None and s.has_min_max for s in stats):
                    first, last = min(stamp(s.min) for s in stats), max(stamp(s.max) for s in stats)
                else:
                    dates = pd.to_datetime(f.read(columns=[key]).to_pandas()[key])
                    first, last = stamp(dates.min()), stamp(dates.max())
                rows = f.metadata.num_rows
                symbol = path.parent.name if path.stem[:4].isdigit() else path.stem
            else:
                header = pd.read_csv(path, nrows=0).columns
                key = next((c for c in ('date', 'Date', 'FH_TIMESTAMP', 'TIMESTAMP', 'Timestamp', 'timestamp', 'mTIMESTAMP') if c in header), None)
                if key is None:
                    ignored.append(str(path))
                    continue
                dates = pd.to_datetime(pd.read_csv(path, usecols=[key])[key], errors='coerce', format='mixed').dropna()
                if dates.empty:
                    ignored.append(str(path))
                    continue
                first, last, rows = stamp(dates.min()), stamp(dates.max()), len(dates)
                symbol = path.parent.name if path.name == 'daily.csv' else path.stem
            details.append(dict(file=str(path), symbol=symbol, rows=rows, first=str(first), last=str(last), bytes=path.stat().st_size))
        except Exception as exc:
            errors.append(dict(file=str(path), error=str(exc)))
    return dict(label=label, path=str(root), exists=root.exists(), observed_files=len(details),
                symbols_or_contract_files=len({d['symbol'] for d in details}),
                first=min((d['first'] for d in details), default=None),
                last=max((d['last'] for d in details), default=None),
                rows=sum(d['rows'] for d in details),
                size_gib=sum(d['bytes'] for d in details)/1024**3,
                errors=errors, ignored_files=ignored, files=details)


def main():
    results = []
    for label, path, kind in SOURCES:
        result = inspect(label, path, kind)
        results.append(result)
        print(json.dumps({k:v for k,v in result.items() if k not in ('files', 'ignored_files', 'errors')})+
              f' errors={len(result["errors"])}', flush=True)
    target = ROOT/'docs/cached-data-inventory-2026-10-05.json'
    target.write_text(json.dumps(results, indent=2)+'\n')
    print(f'Saved {target}', flush=True)


if __name__ == '__main__':
    main()
