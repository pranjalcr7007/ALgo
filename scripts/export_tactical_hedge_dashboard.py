"""Adapt tactical hedge research to the existing read-only dashboard format."""
import json
from pathlib import Path

import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
SOURCE = ROOT / 'reports/tactical-hedge-research-v1'


def main():
    for _, row in pd.read_csv(SOURCE / 'comparison.csv').iterrows():
        if not row.valid:
            continue
        control = row.policy == 'cash_reserve_control'
        name = (f'{row.profile}-cash-reserve-control' if control else
                f'{row.profile}-{row.policy}-{row.strike}-{row.target_fill}-{row.risk_basis}')
        out = SOURCE / 'dashboard' / name
        out.mkdir(parents=True, exist_ok=True)
        metadata = json.loads((SOURCE / f'{row.profile}-control-metadata.json').read_text())
        sleeves, ledgers = {}, []
        for sleeve in ('swing', 'etf'):
            path = ROOT / metadata[sleeve]
            sleeves[sleeve] = json.loads((path / 'summary.json').read_text())
            ledger = pd.read_csv(path / 'trades.csv')
            ledger['strategy'] = sleeve
            ledgers.append(ledger)
        hedge = pd.DataFrame()
        if control:
            equity = pd.read_csv(SOURCE / f'{row.profile}-exposure.csv')
            equity['equity'] = equity.cash_control
            open_pnl, fees = 0., 0.
        else:
            path = SOURCE / 'policies' / name
            equity = pd.read_csv(path / 'equity.csv')
            try:
                hedge = pd.read_csv(path / 'hedge-trades.csv')
            except pd.errors.EmptyDataError:
                pass
            open_pnl = float(row.open_option_pnl)
            fees = None
            if not hedge.empty:
                hedge['entry_time'] = hedge.entry
                hedge['exit_time'] = hedge.exit
                hedge['symbol'] = 'NIFTY-PE-' + hedge.expiry.astype(str) + '-' + hedge.strike.astype(str)
                hedge['strategy'] = 'put_hedge'
                hedge['exit_reason'] = hedge.reason
                hedge['entry_price'] = (hedge.entry_debit - 20 * hedge.lots) / 1.0012 / hedge.quantity
                hedge['exit_price'] = (hedge.exit_proceeds + 20 * hedge.lots) / .9988 / hedge.quantity
                hedge['fees'] = (.0012 * hedge.quantity * (hedge.entry_price + hedge.exit_price)
                                 + 40 * hedge.lots)
                hedge['holding_calendar_days'] = (pd.to_datetime(hedge.exit) - pd.to_datetime(hedge.entry)).dt.days
                hedge['return_bps'] = hedge.pnl / hedge.entry_debit * 10000
                # Open-position transaction charges are not reconstructed from closed trades.
                if not equity.option_value.iloc[-1]:
                    fees = float(hedge.fees.sum())
                ledgers.append(hedge)
            elif not equity.option_value.iloc[-1]:
                fees = 0.
        hedge_summary = dict(initial_cash=25000., final_equity=float(row.reserve_final),
                             interest_paid=0., trades=int(row.hedge_trades), open_position_pnl=open_pnl)
        if fees is not None:
            hedge_summary['total_transaction_fees'] = fees
        sleeves['put_hedge'] = hedge_summary
        trades = pd.concat(ledgers, ignore_index=True)
        interest = sum(float(s.get('interest_paid', 0) or 0) for s in sleeves.values())
        summary = dict(initial_cash=500000., final_equity=float(row.final_equity),
                       total_return=float(row.total_return), cagr=float(row.cagr),
                       max_drawdown_daily_marks=float(row.drawdown),
                       daily_sharpe_zero_risk_free=None, trades=len(trades),
                       win_rate=float((trades.pnl > 0).mean()), interest_paid=interest,
                       open_position_pnl=sum(float(s.get('open_position_pnl', 0) or 0) for s in sleeves.values()),
                       sleeves=sleeves, start=str(equity.date.iloc[0]), end=str(equity.date.iloc[-1]),
                       research_caveats=metadata['caveats'] + [
                           'Daily-close drawdown; intraday option executions are not verified.',
                           'Same funded equity ledgers and INR25000 reserve in every comparison.',
                           'Research only: seven trades in the strongest conditional candidate; not out-of-sample validated.',
                           'Option costs are approximations; slippage is embedded in fills, not included in fee totals.'])
        metadata['config'] = dict(policy=row.policy, strike=None if control else row.strike,
                                  target_fill=None if control else row.target_fill,
                                  risk_basis=None if control else row.risk_basis,
                                  target_net_profit_fraction=.5, hedge_borrowing=False)
        metadata['hedge_results'] = dict(net_pnl=float(row.hedge_pnl), closed_trades=int(row.hedge_trades),
                                        target_hits=int(row.target_hits))
        (out / 'summary.json').write_text(json.dumps(summary, indent=2))
        (out / 'metadata.json').write_text(json.dumps(metadata, indent=2))
        trades.to_csv(out / 'trades.csv', index=False)
        equity[['date', 'equity']].to_csv(out / 'equity.csv', index=False)
    print('Dashboard reports:', SOURCE / 'dashboard')


if __name__ == '__main__':
    main()
