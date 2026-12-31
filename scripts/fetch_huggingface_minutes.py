"""Save one stock at a time from the public Hugging Face copy of Upstox 1-minute candles.

Reads only the needed parts of the 13.8 GB dataset, pinned to one revision. Files are kept
exactly as published (prices already adjusted for splits and bonuses, not for dividends).
Rerun to resume: finished stocks are skipped. Needs duckdb, which the app itself does not use.
"""
import argparse
import hashlib
import json
from pathlib import Path
import shutil
import time

DATASET = 'bsakash137/indian-stock-market-minute-data'
REVISION = '488771abad13125c56b6e59e6f998cc273f3c3d6'
SHARDS = 10
RESERVE = 4 * 1024**3


def shard_urls(dataset=DATASET, revision=REVISION, shards=SHARDS):
    return [f'https://huggingface.co/datasets/{dataset}/resolve/{revision}/minute/train-{i:05d}.parquet'
        for i in range(shards)]


def files_holding(ranges, symbol):
    """ranges: (file, first symbol, last symbol) for every row group."""
    return sorted({name for name, first, last in ranges if first <= symbol <= last})


def save_symbol(con, files, symbol, target):
    temp = target.with_suffix('.partial')
    names = ', '.join("'" + f.replace("'", "''") + "'" for f in files)
    con.execute(f"""copy (select timestamp, open, high, low, close, volume from read_parquet([{names}])
        where symbol = $symbol order by timestamp) to '{temp}' (format parquet, compression zstd)""",
        dict(symbol=symbol))
    rows, first, last = con.execute(
        f"select count(*), min(timestamp)::varchar, max(timestamp)::varchar from read_parquet('{temp}')").fetchone()
    temp.replace(target)
    return dict(rows=rows, first=first, last=last, sha256=hashlib.sha256(target.read_bytes()).hexdigest())


def main():
    import duckdb
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--universe', type=Path, default=Path('config/nifty500.csv'))
    parser.add_argument('--symbols', default='', help='Comma-separated; overrides --universe')
    parser.add_argument('--also', default='ICICIPRULI,ICICILIFE', help='Comma-separated extra symbols, such as old names')
    parser.add_argument('--out', type=Path, default=Path('data/external/huggingface-upstox-488771a'))
    args = parser.parse_args()
    listed = args.symbols.split(',') if args.symbols else [
        line.split(',')[0].strip() for line in args.universe.read_text().splitlines()[1:]]
    symbols = sorted({s for s in listed + args.also.split(',') if s} - {'DUMMYHEG'})
    stocks = args.out / 'stocks'
    stocks.mkdir(parents=True, exist_ok=True)
    con = duckdb.connect()
    con.execute("set TimeZone='Asia/Kolkata'; set enable_progress_bar=false; "
        "set enable_http_metadata_cache=true; set parquet_metadata_cache=true; set http_retries=8; set http_timeout=120")
    names = ', '.join(f"'{u}'" for u in shard_urls())
    ranges = con.execute(f"""select file_name, stats_min_value, stats_max_value
        from parquet_metadata([{names}]) where path_in_schema = 'symbol'""").fetchall()
    manifest_path = args.out / 'manifest.json'
    done = json.loads(manifest_path.read_text())['files'] if manifest_path.exists() else {}
    started = time.time()
    for i, symbol in enumerate(symbols, 1):
        if symbol in done and (stocks / f'{symbol}.parquet').exists():
            continue
        if shutil.disk_usage(args.out).free < RESERVE:
            raise SystemExit('Less than 4 GiB free; stopped. Rerun to resume.')
        files = files_holding(ranges, symbol)
        if not files:
            done[symbol] = dict(rows=0)
            continue
        done[symbol] = save_symbol(con, files, symbol, stocks / f'{symbol}.parquet')
        manifest = dict(dataset=DATASET, revision=REVISION, license='MIT; prices originate from NSE via Upstox', files=done)
        temp = manifest_path.with_suffix('.tmp')
        temp.write_text(json.dumps(manifest, indent=1))
        temp.replace(manifest_path)
        if i % 10 == 0 or i == len(symbols):
            print(f'{i}/{len(symbols)} {symbol} {time.time() - started:.0f}s', flush=True)
    print(f"Done: {sum(f['rows'] for f in done.values()):,} rows; no data for {[s for s in symbols if not done[s]['rows']]}")


if __name__ == '__main__':
    main()
