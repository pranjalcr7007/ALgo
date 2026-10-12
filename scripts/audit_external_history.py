"""Inventory parquet date bounds without treating them as full candle DQ."""
import argparse
from pathlib import Path

import pandas as pd
import pyarrow.parquet as pq


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--source', required=True)
    parser.add_argument('--universe', default='data/fyers/universe.csv')
    parser.add_argument('--out', required=True)
    args = parser.parse_args()
    rows = []
    for symbol in pd.read_csv(args.universe).symbol:
        path = Path(args.source)/f'{symbol}.parquet'
        row = dict(symbol=symbol, status='missing', rows=0)
        if path.exists():
            try:
                book = pq.ParquetFile(path)
                column = book.schema.names.index('Date')
                stats = [book.metadata.row_group(i).column(column).statistics
                         for i in range(book.metadata.num_row_groups)]
                if stats and all(s is not None and s.has_min_max for s in stats):
                    first, last = min(s.min for s in stats), max(s.max for s in stats)
                else:
                    dates = book.read(columns=['Date']).to_pandas().Date
                    first, last = dates.min(), dates.max()
                row.update(status='readable', rows=book.metadata.num_rows,
                           first=first, last=last)
            except Exception as exc:
                row.update(status='unreadable', error=str(exc))
        rows.append(row)
    result = pd.DataFrame(rows)
    out = Path(args.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    result.to_csv(out, index=False)
    print(result.status.value_counts().to_dict(), flush=True)
    print('Coverage inventory only: gaps, corporate actions and OHLCV quality remain unvalidated.')
    print(out.resolve())


if __name__ == '__main__':
    main()
