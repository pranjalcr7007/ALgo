"""Compare selected FYERS Nifty minute candles with dated NSE bhavcopies."""
import argparse
import json
from pathlib import Path
import zipfile

import pandas as pd


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--run', type=Path, required=True)
    parser.add_argument('--data', type=Path, default=Path('data/external/sleep-strangle-fyers-aug2026'))
    parser.add_argument('--references', type=Path, default=Path(__file__).resolve().parents[1]/'data/canonical/archives/derivatives-risk-aug2026')
    args = parser.parse_args()
    trades = pd.read_csv(args.run / 'next_bar-trades.csv')
    trades['date'] = pd.to_datetime(trades.entry_time, utc=True).dt.tz_convert('Asia/Kolkata').dt.strftime('%Y-%m-%d')
    records = []
    for row in trades.drop_duplicates(['symbol', 'date']).itertuples():
        record = dict(symbol=row.symbol, date=row.date)
        if row.index != 'NIFTY':
            records.append(dict(record, status='BSE_independent_reference_unavailable'))
            continue
        day = pd.Timestamp(row.date)
        source = args.references / f'BhavCopy_NSE_FO_0_0_0_{day:%Y%m%d}_F_0000.csv.zip'
        with zipfile.ZipFile(source) as archive:
            bhav = pd.read_csv(archive.open(next(n for n in archive.namelist() if n.endswith('.csv'))))
        match = bhav.loc[bhav.FinInstrmNm.eq(row.symbol.split(':', 1)[1])]
        if len(match) != 1:
            records.append(dict(record, status='no_unique_bhavcopy_match'))
            continue
        official = match.iloc[0]
        path = args.data / (row.symbol.replace(':', '-') + '.parquet')
        candles = pd.read_parquet(path)
        candles = candles.loc[candles.index.strftime('%Y-%m-%d') == row.date]
        # NSE/FAOP/74467: derivatives trade until 15:40 from August 3, 2026.
        candles = candles.between_time('09:15', '15:39')
        if candles.empty:
            records.append(dict(record, status='missing_regular_session'))
            continue
        units = float(candles.volume.sum())
        contracts = float(official.TtlTradgVol)
        lot = int(official.NewBrdLotQty)
        record.update(minutes=len(candles), expected_minutes=385,
                      fyers_volume=units, exchange_contract_volume=contracts, dated_lot=lot,
                      fyers_open=float(candles.open.iloc[0]), exchange_open=float(official.OpnPric),
                      fyers_high=float(candles.high.max()), exchange_high=float(official.HghPric),
                      fyers_low=float(candles.low.min()), exchange_low=float(official.LwPric),
                      fyers_last=float(candles.close.iloc[-1]), exchange_last=float(official.LastPric),
                      exchange_close=float(official.ClsPric))
        record['volume_units_difference'] = units - contracts * lot
        record['volume_units_difference_pct'] = 100 * (units / (contracts * lot) - 1) if contracts else None
        record['volume_contracts_difference'] = units - contracts
        record['volume_interpretation'] = ('units' if abs(units - contracts * lot) <= 1
                                          else 'contracts' if abs(units - contracts) <= 1 else 'unreconciled')
        price_match = all(abs(record[f'fyers_{field}'] - record[f'exchange_{field}']) <= .05 + 1e-9
                          for field in ['open', 'high', 'low'])
        record['status'] = ('reconciled_OHL_and_volume' if price_match and record['volume_interpretation'] == 'units'
                            else 'review_difference')
        records.append(record)
    result = pd.DataFrame(records)
    result.to_csv(args.run / 'independent-candle-reconciliation.csv', index=False)
    summary = dict(status_counts=result.status.value_counts().to_dict(),
                   note='Exchange close is not necessarily last-trade close; no assumption they must match. '
                   'Daily agreement cannot establish intraminute order, bid/ask or executable fills.')
    (args.run / 'independent-candle-reconciliation.json').write_text(json.dumps(summary, indent=2))
    print(json.dumps(summary, indent=2))


if __name__ == '__main__':
    main()
