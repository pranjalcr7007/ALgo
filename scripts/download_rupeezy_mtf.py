"""Snapshot Rupeezy's public MTF table with exact symbols and reported leverage."""
import json
import argparse
from datetime import datetime
from pathlib import Path
import time
from zoneinfo import ZoneInfo

import pandas as pd
import requests


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--out', type=Path, default=Path('data/external') /
                        ('rupeezy-' + datetime.now(ZoneInfo('Asia/Kolkata')).strftime('%Y-%m-%d')))
    args = parser.parse_args()
    out = args.out
    out.mkdir(parents=True, exist_ok=True)
    session, rows, page = requests.Session(), [], 1
    while True:
        response = session.get('https://rupeezy.in/api/mtf-stocks',
            params={'page': page, 'pageSize': 100, 'search': ''}, timeout=30)
        response.raise_for_status()
        payload = response.json()
        (out/f'page-{page}.json').write_text(json.dumps(payload, indent=2))
        batch = payload['data']
        if not batch:
            raise ValueError('Incomplete MTF pagination')
        rows.extend(batch)
        print(page, len(rows), '/', payload['total'], flush=True)
        if len(rows) >= payload['total']:
            break
        page += 1
        time.sleep(.25)
    data = pd.DataFrame(rows)
    data = data.loc[data.exchange.eq('NSE_EQ') & data.series.eq('EQ')].copy()
    if data.symbol.duplicated().any():
        raise ValueError('Duplicate NSE EQ symbols in snapshot')
    multiplier = pd.to_numeric(data.margin_multiplier, errors='raise')
    if multiplier.isna().any() or not multiplier.between(0, 5, inclusive='right').all():
        raise ValueError('Invalid reported leverage')
    data['tradingsymbol'] = data.symbol
    data['leverage'] = multiplier.clip(lower=1)
    data['margin'] = 100/data.leverage
    data.to_csv(out/'approved.csv', index=False)
    print('Snapshot:',len(data),'unique symbols', flush=True)


if __name__ == '__main__':
    main()
