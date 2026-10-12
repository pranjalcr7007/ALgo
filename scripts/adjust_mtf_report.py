"""Estimate financing on unchanged historical fills; does not enforce margin limits."""
import argparse
import json
from pathlib import Path

import pandas as pd


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--report', required=True)
    parser.add_argument('--own-capital', type=float, default=200000)
    parser.add_argument('--annual-rate', type=float, default=.10)
    parser.add_argument('--leverage', type=float, default=4)
    parser.add_argument('--start', help='Inclusive date; reset own equity and value carried positions at prior close')
    parser.add_argument('--end', help='Inclusive date; remaining positions are marked, not liquidated')
    parser.add_argument('--out', required=True)
    args = parser.parse_args()
    if args.own_capital <= 0 or args.annual_rate < 0 or args.leverage < 1:
        parser.error('Invalid capital, interest rate or leverage')
    report = Path(args.report)
    summary = json.loads((report / 'summary.json').read_text())
    fills = pd.read_csv(report / 'fills.csv')
    fills['date'] = pd.to_datetime(fills.timestamp).dt.tz_localize(None).dt.normalize()
    fills = fills.sort_values('timestamp', kind='stable')
    notional = fills.quantity * fills.price
    fills['spend'] = notional.where(fills.side.eq('buy'), -notional) + fills.fees
    daily_spend = fills.groupby('date').spend.sum()
    equity = pd.read_csv(report / 'equity.csv', parse_dates=['date']).set_index('date')
    start = pd.Timestamp(args.start) if args.start else equity.index.min()
    end = pd.Timestamp(args.end) if args.end else equity.index.max()
    if start < equity.index.min() or end > equity.index.max() or start > end:
        parser.error('Date range must fall within source equity coverage')
    prior = equity.loc[equity.index < start]
    baseline = float(prior.equity.iloc[-1]) if len(prior) else summary['initial_cash']
    opening_gross = float(prior.equity.iloc[-1] - prior.cash.iloc[-1]) if len(prior) else 0.
    opening_positions = int(prior.positions.iloc[-1]) if len(prior) else 0
    calendar = pd.date_range(start, end, freq='D')
    marks = equity.reindex(equity.index.union(calendar)).sort_index().ffill().loc[calendar]
    spent, interest, rows = opening_gross, 0., []
    for day in calendar:
        spent += float(daily_spend.get(day, 0))
        # Assume available profits repay funding and financing is paid daily.
        debt = max(0., spent - args.own_capital + interest)
        charge = debt * args.annual_rate / 365
        interest += charge
        real_equity = args.own_capital + marks.loc[day, 'equity'] - baseline - interest
        gross = marks.loc[day, 'equity'] - marks.loc[day, 'cash']
        rows.append({'date': day, 'funded_before_interest': debt, 'interest': charge,
                     'cumulative_interest': interest, 'real_equity': real_equity,
                     'gross_exposure': gross, 'buying_power': max(0., real_equity * args.leverage),
                     'margin_shortfall': max(0., gross - max(0., real_equity * args.leverage))})
    ledger = pd.DataFrame(rows)
    profit = float(marks.equity.iloc[-1] - baseline)
    final = args.own_capital + profit - interest
    days = (calendar[-1] - calendar[0]).days
    peaks = ledger.real_equity.cummax().clip(lower=args.own_capital)
    result = {
        'model': 'Unchanged fills, net cash-sweep funding, calendar-day EOD interest; no enforced margin limit',
        'source_report': str(report.resolve()), 'start': str(calendar[0].date()),
        'end': str(calendar[-1].date()), 'own_capital': args.own_capital,
        'source_equity_at_window_start': baseline,
        'opening_carried_positions': opening_positions,
        'opening_carried_market_value': opening_gross,
        'ending_open_positions': int(marks.positions.iloc[-1]),
        'buy_fills_in_window': int((fills.date.between(start, end) & fills.side.eq('buy')).sum()),
        'annual_interest_rate': args.annual_rate, 'leverage_limit': args.leverage,
        'original_profit_after_existing_costs': profit, 'estimated_interest': interest,
        'net_profit_after_interest': profit-interest, 'final_real_equity': final,
        'return_on_own_capital': final/args.own_capital-1,
        'cagr_on_own_capital': (final/args.own_capital)**(365.25/days)-1 if final > 0 and days else None,
        'daily_drawdown_on_real_equity': float((ledger.real_equity/peaks-1).min()),
        'peak_funding_before_interest': float(ledger.funded_before_interest.max()),
        'mean_funding_calendar_days': float(ledger.funded_before_interest.mean()),
        'margin_breach_calendar_days': int(ledger.margin_shortfall.gt(0).sum()),
        'maximum_margin_shortfall': float(ledger.margin_shortfall.max()),
        'first_margin_breach': str(ledger.loc[ledger.margin_shortfall.gt(0), 'date'].min()),
        'limitations': [
            'Financing charged on end-of-day debt, entry day included; same-day exits may incur extra broker interest.',
            'Interest is debited daily; if unfunded this increases subsequent financing.',
            'Profits repay funding under a cash-sweep assumption; broker per-lot funding may differ.',
            'Margin check uses daily marks only; intraday shortfalls can be larger.',
            'Original virtual NAV sizing and fills preserved even when actual margin is insufficient.',
            'No stock-specific eligibility, haircuts, margin calls, liquidation, pledge charges or extra MTF fees.',
        ],
    }
    out = Path(args.out)
    out.mkdir(parents=True, exist_ok=False)
    ledger.to_csv(out/'daily_financing.csv', index=False)
    (out/'summary.json').write_text(json.dumps(result, indent=2))
    print(json.dumps(result, indent=2))


if __name__ == '__main__':
    main()
