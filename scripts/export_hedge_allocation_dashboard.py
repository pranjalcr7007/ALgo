"""Expose funded allocation experiments in the existing read-only dashboard."""
import json
from pathlib import Path

import pandas as pd

from backtest_dashboard import clean

ROOT = Path(__file__).resolve().parents[1]
SOURCE = ROOT/'reports/hedge-allocation-research-v1'
BASE = ROOT/'reports/tactical-hedge-research-v1'


def optional_csv(path):
    try:
        return pd.read_csv(path)
    except pd.errors.EmptyDataError:
        return pd.DataFrame()


def main():
    count = 0
    comparison = pd.read_csv(SOURCE/'comparison.csv')
    selected = comparison[(comparison.profile == 'original4x') & comparison.valid &
                          (comparison['name'] == 'timing-monthly-atm')]
    for _, row in selected.iterrows():
        if not row.valid:
            continue
        control = row['name'] == 'cash_control'
        out = SOURCE/'dashboard'/f'{row.profile}-{row["name"]}'
        out.mkdir(parents=True, exist_ok=True)
        metadata = json.loads((BASE/f'{row.profile}-control-metadata.json').read_text())
        sleeves, ledgers = {}, []
        for sleeve in ('swing', 'etf'):
            path = ROOT/metadata[sleeve]
            sleeves[sleeve] = json.loads((path/'summary.json').read_text())
            ledger = pd.read_csv(path/'trades.csv')
            ledger['strategy'] = sleeve
            ledgers.append(ledger)
        if control:
            equity = pd.read_csv(BASE/f'{row.profile}-exposure.csv')
            equity['equity'] = equity.cash_control
            hedge = pd.DataFrame()
            audit = dict(config={'policy': 'cash_reserve_control'}, fees=0., open_pnl=0.)
            reserve_final, decisions = 25000., []
        else:
            path = SOURCE/row.profile/row['name']
            equity = pd.read_csv(path/'equity.csv')
            audit = json.loads((path/'audit.json').read_text())
            hedge = optional_csv(path/'hedge-trades.csv')
            decisions = optional_csv(path/'decisions.csv').to_dict('records')
            reserve_final = float(equity.hedge_account.iloc[-1])
        if not hedge.empty:
            hedge['entry_time'], hedge['exit_time'] = hedge.entry, hedge.exit
            hedge['symbol'] = 'NIFTY-PE-'+hedge.expiry.astype(str)+'-'+hedge.strike.astype(str)
            hedge['strategy'], hedge['exit_reason'] = 'put_hedge', hedge.reason
            hedge['entry_price'] = (hedge.entry_debit-20*hedge.lots)/1.0012/hedge.quantity
            hedge['exit_price'] = (hedge.exit_proceeds+20*hedge.lots)/.9988/hedge.quantity
            hedge['fees'] = .0012*hedge.quantity*(hedge.entry_price+hedge.exit_price)+40*hedge.lots
            hedge['holding_calendar_days'] = (pd.to_datetime(hedge.exit)-pd.to_datetime(hedge.entry)).dt.days
            hedge['return_bps'] = hedge.pnl/hedge.entry_debit*10000
            ledgers.append(hedge)
        sleeves['put_hedge'] = dict(initial_cash=25000., final_equity=reserve_final,
            interest_paid=0., trades=len(hedge), open_position_pnl=audit['open_pnl'],
            total_transaction_fees=audit['fees'])
        trades = pd.concat(ledgers, ignore_index=True)
        summary = dict(initial_cash=500000., final_equity=float(row.final_equity),
            total_return=float(row.total_return), cagr=float(row.cagr),
            max_drawdown_daily_marks=float(row.drawdown), daily_sharpe_zero_risk_free=None,
            trades=len(trades), win_rate=float((trades.pnl>0).mean()),
            interest_paid=sum(float(s.get('interest_paid', 0) or 0) for s in sleeves.values()),
            open_position_pnl=sum(float(s.get('open_position_pnl', 0) or 0) for s in sleeves.values()),
            sleeves=sleeves, start=str(equity.date.iloc[0]), end=str(equity.date.iloc[-1]),
            research_caveats=metadata['caveats']+[
                'Research only; not fresh out-of-sample validation. Equity rules unchanged.',
                'Put trades count closed sale legs; partial exits are not independent trades.',
                'Model-estimated delta assumes 6% rate, zero dividends and portfolio beta one.',
                'Daily-close targets execute next open; option bid/ask fills are not verified.',
                'Slippage is embedded in fills, not added to transaction fee totals.',
                'Percentage bases differ: real NAV, frozen stop risk, premium debit or portfolio decline.'])
        metadata.update(config=audit['config'], hedge_results=clean(row.to_dict()),
            skipped_hedge_decisions=clean(decisions),
            research_report=str(ROOT/'docs/hedge-allocation-research-2026-10-04.md'),
            source_comparison=str(SOURCE/'comparison.csv'))
        (out/'summary.json').write_text(json.dumps(clean(summary), indent=2))
        (out/'metadata.json').write_text(json.dumps(clean(metadata), indent=2))
        trades.to_csv(out/'trades.csv', index=False)
        equity[['date', 'equity']].to_csv(out/'equity.csv', index=False)
        count += 1
    print(f'Exported {count} dashboard reports: {SOURCE / "dashboard"}')


if __name__ == '__main__':
    main()
