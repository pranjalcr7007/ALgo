"""Download and audit index signal candles; these are not derivative prices."""
import argparse
import json
from pathlib import Path
import sys

import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from nifty_strategy.fyers import history, clean_regular_candles
from nifty_strategy.data import store_symbol


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--start', default='2026-03-01')
    parser.add_argument('--end', default='2026-06-30')
    parser.add_argument('--out', default='data/fyers/ema5-indices')
    args = parser.parse_args()
    start, end = pd.Timestamp(args.start), pd.Timestamp(args.end)
    if start > end:
        parser.error('Start must precede end')
    root = Path(args.out)
    root.mkdir(parents=True, exist_ok=True)
    audit = {}
    for symbol, provider in [('NIFTY50', 'NSE:NIFTY50-INDEX'),
                             ('BANKNIFTY', 'NSE:NIFTYBANK-INDEX')]:
        parts = []
        cursor = start
        while cursor <= end:
            stop = min(cursor + pd.Timedelta(days=89), end)
            print(f'{symbol}: {cursor.date()} through {stop.date()}', flush=True)
            raw = history(dict(symbol=provider, resolution='1', date_format='1',
                               range_from=str(cursor.date()), range_to=str(stop.date()),
                               cont_flag='1'))
            if not raw:
                raise RuntimeError(f'Empty history for {symbol}; coverage not established')
            frame = pd.DataFrame(raw, columns=['timestamp', 'open', 'high', 'low', 'close', 'volume'])
            frame['timestamp'] = pd.to_datetime(frame.timestamp, unit='s', utc=True).dt.tz_convert('Asia/Kolkata')
            parts.append(frame)
            cursor = stop + pd.Timedelta(days=1)
        frame = pd.concat(parts, ignore_index=True).sort_values('timestamp')
        duplicates = int(frame.timestamp.duplicated().sum())
        frame = frame.drop_duplicates('timestamp', keep='last')
        frame = frame.loc[(frame.timestamp >= start.tz_localize('Asia/Kolkata')) &
                          (frame.timestamp < (end + pd.Timedelta(days=1)).tz_localize('Asia/Kolkata'))]
        clean, invalid = clean_regular_candles(frame)
        if not invalid.empty:
            invalid.to_parquet(root / f'{symbol}-invalid.parquet', index=False)
            raise RuntimeError(f'{symbol}: {len(invalid)} invalid bars; retained for inspection')
        if not clean.timestamp.dt.second.eq(0).all():
            raise RuntimeError(f'{symbol}: non-minute timestamps')
        store_symbol(root, symbol, clean)
        minutes = clean.timestamp.dt.hour * 60 + clean.timestamp.dt.minute
        regular = clean.loc[minutes.between(555, 929)]
        counts = regular.groupby(regular.timestamp.dt.strftime('%Y-%m-%d')).size()
        audit[symbol] = dict(provider_symbol=provider, rows=len(clean),
                             first=str(clean.timestamp.min()), last=str(clean.timestamp.max()),
                             duplicate_timestamps=duplicates, invalid_bars=len(invalid),
                             observed_regular_sessions=len(counts),
                             non_375_sessions={str(k): int(v) for k, v in counts.items() if v != 375},
                             outside_regular_hours=len(clean)-len(regular))
        print(f'{symbol}: saved {len(clean)} bars; {len(counts)} observed sessions', flush=True)
    (root / 'download_audit.json').write_text(json.dumps(audit, indent=2))
    (root / 'provider.json').write_text(json.dumps(dict(provider='fyers', interval='1 minute',
        timestamp='start', instrument_type='spot index', start=args.start, end=args.end,
        caveat='Observed session counts do not establish exchange-calendar completeness.')))
    print(f'Audit: {root / "download_audit.json"}')


if __name__ == '__main__':
    main()
