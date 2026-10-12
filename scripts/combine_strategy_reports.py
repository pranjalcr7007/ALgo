"""Combine independent, fixed-capital sleeves without pooling collateral."""
import argparse
import json
from pathlib import Path

import numpy as np
import pandas as pd


def combine(paths, out, common_marks=False):
    summaries, equities, trades = {}, {}, []
    for name, path in paths.items():
        summaries[name] = json.loads((path / 'summary.json').read_text())
        frame = pd.read_csv(path / 'equity.csv').set_index('date')
        frame.index = pd.to_datetime(frame.index).normalize()
        if frame.index.has_duplicates:
            raise ValueError(f'{name}: duplicate daily marks')
        equities[name] = frame
        ledger = pd.read_csv(path / 'trades.csv')
        ledger['strategy'] = name
        trades.append(ledger)
    first = next(iter(equities.values())).index
    omitted_dates = {}
    if any(not frame.index.equals(first) for frame in equities.values()):
        if not common_marks or any(frame.index[0] != first[0] or frame.index[-1] != first[-1] for frame in equities.values()):
            raise ValueError('Sleeve dates differ; reconcile calendars before combining')
        for frame in equities.values():
            first = first.intersection(frame.index)
        omitted_dates = {name: [str(d.date()) for d in frame.index.difference(first)] for name, frame in equities.items()}
        equities = {name: frame.loc[first] for name, frame in equities.items()}
    equity = pd.DataFrame(index=first)
    for column in ('equity', 'cash', 'positions'):
        equity[column] = sum(frame[column] for frame in equities.values())
    for name, frame in equities.items():
        equity[f'{name}_equity'] = frame.equity
    ledger = pd.concat(trades, ignore_index=True)
    initial = sum(s['initial_cash'] for s in summaries.values())
    final = float(equity.equity.iloc[-1])
    interest = sum(s.get('interest_paid', 0) for s in summaries.values())
    open_pnl = sum(s.get('open_position_pnl', 0) for s in summaries.values())
    pnl = ledger.pnl
    discrepancy = float(pnl.sum()) + open_pnl - interest - (final - initial)
    if abs(discrepancy) > .02:
        raise ValueError(f'Ledger reconciliation failed: {discrepancy}')
    years = (first[-1] - first[0]).days / 365.25
    returns = equity.equity.pct_change().dropna()
    summary = dict(
        policy='independent_50_50_swing_etf', initial_cash=initial,
        final_equity=final, total_return=final / initial - 1,
        cagr=(final / initial) ** (1 / years) - 1 if final > 0 else None,
        max_drawdown_daily_marks=float((equity.equity / equity.equity.cummax().clip(lower=initial) - 1).min()),
        trades=len(ledger), win_rate=float((pnl > 0).mean()),
        profit_factor=float(pnl[pnl > 0].sum() / -pnl[pnl < 0].sum()) if (pnl < 0).any() else None,
        daily_sharpe_zero_risk_free=float(returns.mean() / returns.std() * np.sqrt(252)) if returns.std() > 0 else None,
        interest_paid=interest, trading_pnl_before_interest=float(pnl.sum()),
        open_position_pnl=open_pnl, margin_liquidations=sum(s.get('margin_liquidations', 0) for s in summaries.values()),
        start=str(first[0].date()), end=str(first[-1].date()),
        execution_model='mixed_minute_swing_daily_etf_proxy', live_ready=False,
        sleeves=summaries, omitted_daily_marks=omitted_dates,
        research_caveats=[
            'Fixed independent sleeves: no transfers, shared collateral or duplicate starting capital.',
            'Combined drawdown uses daily marks, not intraday marks.',
            'Calendar alignment uses common observed marks only; no fabricated or forward-filled NAV. Omitted special-session marks can hide intermediate drawdowns.',
            'Uniform 4x eligibility and idealized margin liquidation fills are assumptions.',
            'ETF monthly stops do not provide a hard aggregate loss cap; daily margin checks miss intraday breaches.',
            'Historical data, corporate-action, fundamental availability and selection limitations remain those of each sleeve.',
        ],
    )
    out.mkdir(parents=True, exist_ok=True)
    equity.rename_axis('date').to_csv(out / 'equity.csv')
    ledger.to_csv(out / 'trades.csv', index=False)
    (out / 'summary.json').write_text(json.dumps(summary, indent=2, allow_nan=False))
    pd.DataFrame([dict(strategy=name, initial_cash=s['initial_cash'], final_equity=s['final_equity'], interest_paid=s.get('interest_paid', 0), total_return=s['total_return']) for name, s in summaries.items()]).to_csv(out / 'comparison.csv', index=False)
    return summary


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--swing', type=Path, required=True)
    parser.add_argument('--etf', type=Path, required=True)
    parser.add_argument('--out', type=Path, required=True)
    parser.add_argument('--common-marks', action='store_true', help='Explicitly use intersection of session dates with identical start/end')
    args = parser.parse_args()
    print(json.dumps(combine({'swing': args.swing, 'etf': args.etf}, args.out, args.common_marks), indent=2))
