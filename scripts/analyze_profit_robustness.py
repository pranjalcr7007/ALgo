"""Diagnostic attribution and winner stress tests; never replace backtest returns."""
import argparse
import json
from pathlib import Path

import numpy as np
import pandas as pd


def analyze(trades, summary):
    trades = trades.copy()
    if not np.isfinite(trades.pnl).all():
        raise ValueError('Non-finite trade P&L')
    positive = trades.loc[trades.pnl > 0, 'pnl'].sort_values(ascending=False)
    denominator = float(positive.sum())
    concentration = []
    for k in (1, 3, 5, 10):
        amount = float(positive.head(k).sum())
        concentration.append(dict(top_winning_trades=k, profit=amount,
            share_of_all_positive_trade_profit=amount/denominator if denominator else None))
    symbols = trades.groupby(['symbol', 'strategy']).agg(
        trades=('pnl', 'size'), pnl_before_financing=('pnl', 'sum'),
        positive_profit=('pnl', lambda x: x.clip(lower=0).sum()))
    symbols['share_of_positive_profit'] = symbols.positive_profit/denominator if denominator else np.nan
    symbols = symbols.sort_values('pnl_before_financing', ascending=False).reset_index()
    swing = trades.loc[trades.strategy.eq('swing')].copy()
    risk = pd.to_numeric(swing.initial_risk, errors='coerce')
    swing = swing.loc[np.isfinite(risk) & risk.gt(0)].copy()
    swing['r_before_financing'] = swing.pnl/swing.initial_risk
    caps = []
    for cap in (None, 2, 3, 5):
        values = swing.r_before_financing if cap is None else swing.r_before_financing.clip(upper=cap)
        caps.append(dict(winner_cap_r='uncapped' if cap is None else cap,
            eligible_swing_trades=len(values), mean_r_before_financing=float(values.mean()) if len(values) else None,
            total_swing_pnl_before_financing=float((values*swing.initial_risk).sum())))
    stress = []
    final = summary['final_equity']
    initial = summary['initial_cash']
    for k in (1, 3, 5):
        # Arithmetic sensitivity only: preserve all other trades, fees and financing.
        removed = float(positive.head(k).sum())
        adjusted = final-removed
        stress.append(dict(top_winning_profits_zeroed=k, unchanged_ledger_final_equity=adjusted,
            unchanged_ledger_total_return=adjusted/initial-1))
    result = dict(concentration=concentration, swing_winner_caps=caps, arithmetic_stress=stress,
        traded_symbols=int(trades.symbol.nunique()), profitable_symbol_strategy_groups=int(symbols.pnl_before_financing.gt(0).sum()),
        symbol_strategy_groups=len(symbols), gross_positive_trade_profit=denominator,
        total_closed_trade_pnl_before_financing=float(trades.pnl.sum()),
        financing_total=summary.get('interest_paid'),
        limitations=['Trade P&L includes transaction fees, excludes financing; no reliable per-trade interest attribution.',
            'R diagnostics cover swing trades with valid entry-time planned risk only; ETFs excluded.',
            'Profit-zeroing is arithmetic sensitivity, not a counterfactual portfolio rerun.',
            'No out-of-sample validation, statistical confidence claim or winner selection.'])
    return result, symbols, swing


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--run', type=Path, required=True)
    args = parser.parse_args()
    summary = json.loads((args.run/'summary.json').read_text())
    result, symbols, swing = analyze(pd.read_csv(args.run/'trades.csv'), summary)
    out = args.run/'robustness'
    out.mkdir(exist_ok=True)
    (out/'diagnostics.json').write_text(json.dumps(result, indent=2, allow_nan=False)+'\n')
    symbols.to_csv(out/'symbol-contributions.csv', index=False)
    swing.to_csv(out/'swing-risk-multiples.csv', index=False)
    pd.DataFrame(result['swing_winner_caps']).to_csv(out/'winner-caps.csv', index=False)
    lines = ['# Profit Robustness Diagnostics', '', f'Source: `{args.run.resolve()}`', '',
        'Transaction costs are included in trade P&L; financing is not attributed to trades.', '',
        '## Profit Concentration', '', '| Largest winning trades | Share of all positive trade profit |', '|---|---:|']
    lines += [f"| {r['top_winning_trades']} | {r['share_of_all_positive_trade_profit']:.2%} |" for r in result['concentration'] if r['share_of_all_positive_trade_profit'] is not None]
    lines += ['', '## Swing Winner Caps', '', '| Maximum positive R | Mean R before financing |', '|---|---:|']
    lines += [f"| {r['winner_cap_r']} | {r['mean_r_before_financing']:.4f} |" for r in result['swing_winner_caps'] if r['mean_r_before_financing'] is not None]
    lines += ['', '## Largest Symbol Contributions', '', '| Symbol | Strategy | P&L before financing |', '|---|---|---:|']
    lines += [f'| {r.symbol} | {r.strategy} | {r.pnl_before_financing:,.2f} |' for r in symbols.head(10).itertuples()]
    lines += ['', '## Fixed-Ledger Sensitivity', '', 'Set selected winning net trade profits to zero; retain all other outcomes and original financing. This is NOT a portfolio rerun.', '', '| Winning profits zeroed | Arithmetic final equity |', '|---|---:|']
    lines += [f"| {r['top_winning_profits_zeroed']} | {r['unchanged_ledger_final_equity']:,.2f} |" for r in result['arithmetic_stress']]
    lines += ['', '## Limitations', '']+[f'- {s}' for s in result['limitations']]
    (out/'report.md').write_text('\n'.join(lines)+'\n')
    print(json.dumps(result, indent=2))


if __name__ == '__main__':
    main()
