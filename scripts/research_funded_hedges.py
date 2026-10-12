"""Cash-segregated 2024 Nifty put experiment; no reuse of pledged trading cash."""
import json
import math
from pathlib import Path

import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / 'reports/risk-balance-research-v1/funded-hedges'
RAW = ROOT / 'data/external/nse-hedge-2024'
TRADING = ROOT / 'reports/risk-balance-research-v1/etf-reserve10-trading4x/etf'
PRICES = ROOT / 'data/canonical/etfs/daily'
EXCLUDED = {'MON100', 'MONQ50', 'MAFANG', 'GOLDBEES', 'SILVERBEES',
            'LTGILTBEES', 'EBBETF0430', 'GILT5YBEES', 'HNGSNGBEES'}
RESERVE = 25000.


def affordable_lots(cash, desired, premium, collateral, fee_per_lot):
    cost = premium + collateral + fee_per_lot
    if not all(math.isfinite(v) for v in (cash, cost)) or cost <= 0:
        raise ValueError('Invalid funding requirement')
    return max(0, min(desired, math.floor(cash / cost)))


def read_option(path, dates, expiry=None, strike=None):
    frame = pd.read_csv(path)
    frame.index = pd.to_datetime(frame.FH_TIMESTAMP, format='%d-%b-%Y')
    if frame.index.has_duplicates or not dates.isin(frame.index).all():
        raise ValueError('Missing or duplicate option sessions')
    frame = frame.loc[dates].copy()
    if expiry is not None and not (pd.to_datetime(frame.FH_EXPIRY_DT, format='%d-%b-%Y') == expiry).all():
        raise ValueError('Wrong contract expiry')
    if strike is not None and not (pd.to_numeric(frame.FH_STRIKE_PRICE) == strike).all():
        raise ValueError('Wrong contract strike')
    if not ((frame.FH_SYMBOL == 'NIFTY') & (frame.FH_OPTION_TYPE == 'PE')).all():
        raise ValueError('Wrong underlying or option type')
    cols = ['FH_OPENING_PRICE', 'FH_TRADE_HIGH_PRICE', 'FH_TRADE_LOW_PRICE',
            'FH_CLOSING_PRICE', 'FH_TOT_TRADED_QTY', 'FH_MARKET_LOT']
    frame[cols] = frame[cols].apply(pd.to_numeric, errors='raise')
    if frame[cols].isna().any().any():
        raise ValueError('Missing option OHLCV or lot size')
    o, h, l, c = [frame[k] for k in cols[:4]]
    if ((l <= 0) | (h < pd.concat([o, l, c], axis=1).max(axis=1)) |
            (l > pd.concat([o, c], axis=1).min(axis=1)) |
            (frame.FH_TOT_TRADED_QTY <= 0) | (frame.FH_MARKET_LOT <= 0)).any():
        raise ValueError('Invalid or untraded option bars')
    if frame.FH_MARKET_LOT.nunique() != 1:
        raise ValueError('Lot size changed during contract holding window')
    return frame


def metrics(series, initial):
    return dict(final_equity=float(series.iloc[-1]), net_return=float(series.iloc[-1]/initial-1),
                drawdown=float((series/series.cummax().clip(lower=initial)-1).min()))


def main():
    OUT.mkdir(parents=True, exist_ok=True)
    trading = pd.read_csv(TRADING/'equity.csv', index_col='date')
    trading.index = pd.to_datetime(trading.index)
    fills = pd.read_csv(TRADING/'fills.csv')
    fills['date'] = pd.to_datetime(fills.timestamp).dt.normalize()
    prices = {}
    for symbol in fills.symbol.unique():
        frame = pd.read_csv(PRICES/symbol/'daily.csv', index_col='date')
        frame.index = pd.to_datetime(frame.index)
        prices[symbol] = frame
    discovery = json.loads((RAW/'audit.json').read_text())
    rows, dq = [], []
    control = trading.equity + RESERVE
    year_days = trading.index[trading.index.year == 2024]
    start_nav = float(control.loc[trading.index[trading.index < year_days[0]][-1]])
    rows.append(dict(policy='cash_reserve_control', **metrics(control.loc[year_days], start_nav),
                     hedge_pnl=0., premiums_paid=0., hedge_trades=0))
    for name, short_name in [('atm_put', None), ('otm3_put', None), ('otm5_put', None), ('atm_otm5_spread', 'otm5')]:
        cash, path, ledger = RESERVE, {}, []
        long_name = {'otm3_put': 'otm3', 'otm5_put': 'otm5'}.get(name, 'atm')
        for record in discovery:
            audit = dict(policy=name, month=record['month'])
            if record['status'] != 'downloaded':
                dq.append({**audit, 'status': 'missing_download'})
                continue
            signal, expiry = pd.Timestamp(record['signal']), pd.Timestamp(record['expiry'])
            dates = trading.index[(trading.index > signal) & (trading.index < expiry)]
            try:
                legs = [(1, read_option(ROOT/record['contracts'][long_name]['file'], dates, expiry, record['strikes'][long_name]))]
                if short_name:
                    legs.append((-1, read_option(ROOT/record['contracts'][short_name]['file'], dates, expiry, record['strikes'][short_name])))
                if len(dates) < 2 or len({int(f.FH_MARKET_LOT.iloc[0]) for _, f in legs}) != 1:
                    raise ValueError('Insufficient window or inconsistent market lots')
                lot = int(legs[0][1].FH_MARKET_LOT.iloc[0])
                # Only holdings and prices observed at the signal close determine hedge size.
                eligible = 0.
                for symbol, group in fills[fills.date <= signal].groupby('symbol'):
                    if symbol in EXCLUDED:
                        continue
                    units = sum(r.quantity*(1 if r.side == 'buy' else -1) for r in group.itertuples())
                    if units:
                        eligible += units*float(prices[symbol].loc[signal, 'close'])
                desired = math.floor(eligible/(record['spot']*lot))
                premium = sum(d*float(f.FH_OPENING_PRICE.iloc[0])*(1+.02*d)*lot for d, f in legs)
                entry_fees = 20*len(legs) + sum(float(f.FH_OPENING_PRICE.iloc[0])*lot*.0012 for _, f in legs)
                width = record['strikes']['atm']-record['strikes']['otm5'] if short_name else 0.
                if short_name and (width <= 0 or premium <= 0):
                    raise ValueError('Invalid debit spread')
                if short_name:
                    spread_marks = legs[0][1].FH_CLOSING_PRICE-legs[1][1].FH_CLOSING_PRICE
                    if ((spread_marks < 0) | (spread_marks > width)).any():
                        raise ValueError('Daily spread marks violate nonnegative bounded payoff')
                # Reserve the FULL spread width, not unverified broker margin relief.
                collateral = width*lot
                lots = affordable_lots(cash, desired, premium, collateral, entry_fees)
                liquidity_lots = min(int(f.FH_TOT_TRADED_QTY.iloc[0]*.01//lot) for _, f in legs)
                lots = min(lots, liquidity_lots)
                exit_capacity = min(int(f.FH_TOT_TRADED_QTY.iloc[-1]*.01//lot) for _, f in legs)
                if lots > exit_capacity:
                    raise ValueError('Insufficient exit-day liquidity proxy')
                if not lots:
                    dq.append({**audit, 'status': 'no_affordable_whole_lot', 'desired_lots': desired,
                               'eligible_notional': eligible, 'reserve_cash': cash})
                    continue
                quantity = lots*lot
                debit = lots*(premium+entry_fees)
                cash -= debit
                if cash < lots*collateral-1e-8:
                    raise AssertionError('Collateral cash was spent')
                for day in dates:
                    mark = sum(d*float(f.loc[day, 'FH_CLOSING_PRICE'])*quantity for d, f in legs)
                    path[day] = cash+mark
                exit_value = sum(d*float(f.FH_CLOSING_PRICE.iloc[-1])*(1-.02*d)*quantity for d, f in legs)
                exit_fees = 20*lots*len(legs)+sum(float(f.FH_CLOSING_PRICE.iloc[-1])*quantity*.0012 for _, f in legs)
                cash += exit_value-exit_fees
                if cash < -1e-8:
                    raise AssertionError('Negative hedge cash')
                path[dates[-1]] = cash
                pnl = exit_value-exit_fees-debit
                ledger.append(dict(month=record['month'], entry=str(dates[0].date()), exit=str(dates[-1].date()),
                                   lots=lots, quantity=quantity, premium_debit=debit, fees=entry_fees*lots+exit_fees,
                                   pnl=pnl, reserve_cash=cash, eligible_notional=eligible,
                                   coverage_notional=record['spot']*quantity))
                dq.append({**audit, 'status': 'traded', 'expected_sessions': len(dates)})
            except (ValueError, KeyError, IndexError) as exc:
                dq.append({**audit, 'status': 'blocked_data_quality', 'reason': str(exc)})
        # Carry actual account cash only between contracts; never forward-fill a missing option quote.
        reserve = pd.Series(RESERVE, index=trading.index, dtype=float)
        last_cash = RESERVE
        exits = {pd.Timestamp(t['exit']): t['reserve_cash'] for t in ledger}
        for day in reserve.index:
            reserve.loc[day] = path.get(day, last_cash)
            if day in exits:
                last_cash = exits[day]
        if abs(cash-RESERVE-sum(t['pnl'] for t in ledger)) > .01:
            raise AssertionError('Hedge cash reconciliation failed')
        result = pd.DataFrame(dict(trading_equity=trading.equity, hedge_account=reserve,
                                   equity=trading.equity+reserve, cash_control=control))
        result.rename_axis('date').to_csv(OUT/f'{name}-equity.csv')
        pd.DataFrame(ledger).to_csv(OUT/f'{name}-trades.csv', index=False)
        rows.append(dict(policy=name, **metrics(result.equity.loc[year_days], start_nav),
                         hedge_pnl=cash-RESERVE, premiums_paid=sum(t['premium_debit'] for t in ledger),
                         hedge_trades=len(ledger)))
    pd.DataFrame(rows).to_csv(OUT/'comparison-2024.csv', index=False)
    pd.DataFrame(dq).to_csv(OUT/'dq.csv', index=False)
    (OUT/'audit.json').write_text(json.dumps(dict(
        initial_trading_cash=225000, initial_hedge_cash=RESERVE, year=2024,
        caveats=[
            '2024 ETF sleeve only, not a complete 2023-2026 combined-portfolio hedge.',
            'Missing/untraded option windows blocked after retrospective coverage audit: coverage-selection bias remains.',
            'Whole-lot beta-one notional sizing; not delta matched. Commodity, bond and overseas ETFs excluded.',
            'Hedge reserve never collateralizes ETF MTF; no transfers, new deposits or option borrowing.',
            'Trade until last observed regular session before expiry; special-session/calendar omissions remain.',
            '2% adverse option slippage; INR20 per lot per leg each side plus 12bps fee approximation.',
            'Daily OHLC proxies, no verified bid/ask, depth, intraday margin or execution.',
            'Spread reserves full strike width in cash; actual broker requirements may differ.',
            'Cash released at exit close; next monthly purchase occurs after that date. No interest on reserve.',
            'ETF entries replayed on reduced INR225000 account, rather than overlaying unfunded premium.',
        ]), indent=2))
    print(pd.DataFrame(rows).to_string(index=False), flush=True)
    print(pd.DataFrame(dq).groupby(['policy', 'status']).size().to_string(), flush=True)


if __name__ == '__main__':
    main()
