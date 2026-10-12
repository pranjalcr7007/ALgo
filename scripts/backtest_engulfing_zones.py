"""Run first-retest demand/supply-zone experiments on existing Nifty500 candles."""
import argparse
from concurrent.futures import ProcessPoolExecutor
import hashlib
import inspect
import json
from pathlib import Path
import sys
import time

import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from nifty_strategy.engulfing_zones import candidates, allocate
from nifty_strategy.fyers import clean_regular_candles
from nifty_strategy.canonical import validate_canonical_files


def prepare(job):
    symbol, sources, start, end, cache, impulse = job
    paths = sorted((Path(sources)/symbol).glob('*.parquet'))
    paths = [p for p in paths if start[:7] <= p.stem <= end[:7]]
    if not paths:
        return symbol, None, dict(symbol=symbol, status='missing')
    validate_canonical_files(Path(sources), symbol, paths)
    engine = (Path(__file__).resolve().parents[1]/'nifty_strategy/engulfing_zones.py').read_bytes()
    code_hash = hashlib.sha256(inspect.getsource(prepare).encode()+engine).hexdigest()
    manifest = [(str(p.resolve()), p.stat().st_size, p.stat().st_mtime_ns) for p in paths]
    key = hashlib.sha256(json.dumps([start, end, impulse, code_hash, manifest]).encode()).hexdigest()
    folder = Path(cache)
    folder.mkdir(parents=True, exist_ok=True)
    meta_path, dest = folder/(symbol+'.json'), folder/(symbol+'.parquet')
    if meta_path.exists() and dest.exists():
        meta = json.loads(meta_path.read_text())
        # Migrate the initial same-engine cache without rereading its minute data.
        legacy_key = hashlib.sha256(json.dumps([start, end, impulse,
            '9c7f50077ce0bc925d3cd2748f0c9cb96261044349891f9c72be4aeb98c7dccf', manifest]).encode()).hexdigest()
        legacy_engine = hashlib.sha256(engine).hexdigest() == '1cf33a2ae6ebe493779da648dbd96485d9a71e3c5a0b019a39984bc45b899866'
        if meta.get('key') == key or (legacy_engine and meta.get('key') == legacy_key):
            if meta.get('key') != key:
                meta['key'] = key
                meta_path.write_text(json.dumps(meta, indent=2))
            return symbol, str(dest), {**meta, 'cached': True}
    chunks = [pd.read_parquet(p) for p in paths]
    frame = pd.concat(chunks).sort_index()
    frame = frame.loc[(frame.index >= pd.Timestamp(start, tz='Asia/Kolkata')) &
                      (frame.index < pd.Timestamp(end, tz='Asia/Kolkata')+pd.Timedelta(days=1))]
    if frame.empty:
        return symbol, None, dict(symbol=symbol, status='empty')
    if frame.index.duplicated().any():
        return symbol, None, dict(symbol=symbol, status='duplicate_timestamps')
    first, last = str(frame.index.min()), str(frame.index.max())
    reset = frame.reset_index().rename(columns={frame.index.name or 'index': 'timestamp'})
    clean, bad = clean_regular_candles(reset)
    bad_dates = set(bad.timestamp.dt.date)
    clocks = clean.timestamp.dt.hour*60+clean.timestamp.dt.minute
    clean = clean.loc[clocks.between(555, 929) & clean.timestamp.dt.second.eq(0)]
    counts = clean.groupby(clean.timestamp.dt.date).size()
    excluded = {str(d): int(n) for d, n in counts.items() if n != 375}
    good = set(counts[counts.eq(375)].index)-bad_dates
    minutes = clean.loc[clean.timestamp.dt.date.isin(good)].set_index('timestamp')
    records = []
    for interval in (5, 15):
        for reward in (2, 3):
            records.extend(candidates(minutes, symbol, interval, reward, impulse))
    result = pd.DataFrame(records)
    result.to_parquet(dest, index=False)
    meta = dict(key=key, symbol=symbol, status='prepared', cached=False, first=first, last=last,
        valid_sessions=len(good), invalid_sessions=sorted(str(d) for d in bad_dates),
        short_sessions=excluded, candidates=len(records))
    meta_path.write_text(json.dumps(meta, indent=2))
    return symbol, str(dest), meta


def proven_fresh(part, meta):
    if part.empty:
        return part
    blackouts = sorted(set(meta.get('invalid_sessions', [])) | set(meta.get('short_sessions', {})))
    keep = pd.Series(True, index=part.index)
    created, entered = part.zone_created.dt.strftime('%Y-%m-%d'), part.entry_time.dt.strftime('%Y-%m-%d')
    for date in blackouts:
        keep &= ~((created < date) & (entered > date))
    meta['freshness_rejected_candidates'] = int((~keep).sum())
    return part.loc[keep]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--data', default='data/canonical/stocks/minute')
    parser.add_argument('--universe', default='data/canonical/reference/universe.csv')
    parser.add_argument('--start', default='2023-01-01')
    parser.add_argument('--end', default='2025-12-31')
    parser.add_argument('--cache', default='data/engulfing-zone-candidates')
    parser.add_argument('--out', default='reports/engulfing-zones-2023-2025-v1')
    parser.add_argument('--workers', type=int, default=2)
    parser.add_argument('--limit', type=int, default=0)
    parser.add_argument('--impulse', type=float, default=2)
    parser.add_argument('--capital', type=float, default=1000000)
    args = parser.parse_args()
    if args.workers < 1 or args.capital <= 0 or args.impulse <= 0 or args.start > args.end:
        parser.error('Invalid worker, capital, impulse or date settings')
    symbols = pd.read_csv(args.universe).symbol.dropna().astype(str).drop_duplicates().tolist()
    if args.limit:
        symbols = symbols[:args.limit]
    jobs = [(s, args.data, args.start, args.end, args.cache, args.impulse) for s in symbols]
    out = Path(args.out)
    out.mkdir(parents=True, exist_ok=True)
    started, parts, audit = time.monotonic(), [], []
    with ProcessPoolExecutor(max_workers=args.workers) as pool:
        for n, (symbol, path, meta) in enumerate(pool.map(prepare, jobs), 1):
            audit.append(meta)
            if path:
                part = proven_fresh(pd.read_parquet(path), meta)
                if not part.empty:
                    parts.append(part)
            status = 'cached' if meta.get('cached') else meta['status']
            print(f'[{n}/{len(symbols)}] {symbol}: {status}; {meta.get("candidates", 0)} candidates; {(time.monotonic()-started)/60:.1f} min', flush=True)
    (out/'coverage.json').write_text(json.dumps(audit, indent=2))
    if not parts:
        raise RuntimeError('No candidates found; inspect coverage.json')
    signals = pd.concat(parts, ignore_index=True)
    summary = []
    for (interval, reward), group in signals.groupby(['interval', 'reward_r']):
        trades, final, rejected = allocate(group, args.capital)
        if trades.empty:
            continue
        trades.to_csv(out/f'trades-{interval}m-{reward}r.csv', index=False)
        pnl = trades.net_pnl
        equity = pd.concat([pd.Series([args.capital]), trades.equity_at_close], ignore_index=True)
        summary.append(dict(interval_minutes=int(interval), reward_r=int(reward),
            initial_cash=args.capital, final_cash=final, total_return=final/args.capital-1,
            trades=len(trades), rejected_entries=rejected, win_rate=pnl.gt(0).mean(),
            gross_pnl=trades.gross_pnl.sum(), charges=trades.charges.sum(), net_pnl=pnl.sum(),
            profit_factor=pnl[pnl.gt(0)].sum()/abs(pnl[pnl.lt(0)].sum()) if pnl.lt(0).any() else None,
            expectancy=pnl.mean(), closed_event_drawdown=(equity/equity.cummax()-1).min(),
            ambiguous_trades=int(trades.ambiguous.sum())))
    comparison = pd.DataFrame(summary)
    comparison.to_csv(out/'comparison.csv', index=False)
    (out/'assumptions.json').write_text(json.dumps(dict(arguments=vars(args),
        source='User supplied Hindi transcript; no video URL/screenshots supplied',
        risk_fraction=.005, position_fraction=.10, leverage=1,
        slippage_bps=3, buffer_bps=3, zone_timeframe=120,
        impulse_definition='Opposite candle close beyond origin wick; body >= 2x origin body',
        first_visit_window='At most three lower-timeframe candles; zone consumed on first touch',
        partial='Floor(quantity/2) shares at 1R; remaining stop moves to entry',
        caveats=['Mechanical approximation, not discretionary perfect patterns',
            'No linked market-structure lesson supplied; no invented trend filter',
            'Intraday short eligibility, circuits and depth not verified historically',
            'Short positions reserve full notional cash; no borrowed buying power',
            'No corporate-action ledger; unadjusted or inconsistent prices can create spurious zones',
            'Current universe introduces survivorship bias',
            'Data coverage varies by stock; January-April 2023 may be absent',
            'Session exclusion is conservative; exchange-calendar completeness not established',
            'Zones spanning known discarded sessions are rejected because freshness cannot be proven',
            'Drawdown measured at close events, not minute-level mark-to-market',
            'Historical exchange charges approximated by dated schedules; broker fees are estimates',
            '5m and 15m are separate experiments, not combined signal streams']), indent=2))
    print(comparison.to_string(index=False))
    print(f'Results: {(out/"comparison.csv").resolve()}')


if __name__ == '__main__':
    main()
