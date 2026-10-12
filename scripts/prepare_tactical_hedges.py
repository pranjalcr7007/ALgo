"""Reconstruct observed portfolio stop exposure without changing equity trades."""
import json
import sys
from pathlib import Path

import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from nifty_strategy.tactical_hedge import POLICIES, market_signals, stop_risks
from scripts.research_funded_hedges import EXCLUDED, PRICES

OUT = ROOT/'reports/tactical-hedge-research-v1'
BENCH = ROOT/'data/external/tactical-hedge-2024/benchmarks'
PROFILES = {
    'original4x': (
        ROOT/'reports/combined-50-50-5l-virtual50l-4x-rate14/swing/quality_reversion/support_only',
        ROOT/'reports/risk-balance-research-v1/etf-reserve10-trading4x/etf'),
    'balanced1x': (
        ROOT/'reports/risk-balance-research-v1/swing-risk5-leverage2/quality_reversion/support_only',
        OUT/'balanced-reserve-control/etf'),
}


def daily(path):
    frame = pd.read_csv(path, index_col='date')
    frame.index = pd.to_datetime(frame.index)
    if frame.index.has_duplicates:
        raise ValueError('Duplicate daily marks')
    return frame.sort_index()


def main():
    OUT.mkdir(parents=True, exist_ok=True)
    nifty, vix = daily(BENCH/'NIFTY50.csv'), daily(BENCH/'INDIAVIX.csv')
    study_dates = nifty.index[(nifty.index >= pd.Timestamp('2023-05-02')) & (nifty.index <= pd.Timestamp('2026-08-31'))]
    if not study_dates.isin(vix.index).all():
        raise ValueError('Nifty/VIX session mismatch; no fill of missing signals')
    signals = market_signals(nifty, vix)
    signals.to_csv(OUT/'market-signals.csv', index_label='date')
    requests = set()
    stock_prices = {}
    for profile, (swing_path, etf_path) in PROFILES.items():
        swing_curve, etf_curve = daily(swing_path/'equity.csv'), daily(etf_path/'equity.csv')
        dates = swing_curve.index.intersection(etf_curve.index).intersection(nifty.index)
        dates = dates[(dates >= pd.Timestamp('2023-05-02')) & (dates <= pd.Timestamp('2026-08-31'))]
        ledger = pd.read_csv(swing_path/'trades.csv')
        ledger['entry_time'] = pd.to_datetime(ledger.entry_time).dt.tz_convert('Asia/Kolkata')
        ledger['exit_time'] = pd.to_datetime(ledger.exit_time).dt.tz_convert('Asia/Kolkata')
        held_year = ledger
        for symbol in held_year.symbol.unique():
            if symbol in stock_prices:
                continue
            frame = pd.read_parquet(ROOT/f'reports/full/execution/quality_reversion/{symbol}.parquet', columns=['timestamp', 'close'])
            frame['date'] = frame.timestamp.dt.tz_convert('Asia/Kolkata').dt.tz_localize(None).dt.normalize()
            stock_prices[symbol] = frame.groupby('date').close.last()
        fills = pd.read_csv(etf_path/'fills.csv')
        fills['date'] = pd.to_datetime(fills.timestamp).dt.normalize()
        etf_prices = {s: daily(PRICES/s/'daily.csv') for s in fills.symbol.unique()}
        calendar = daily(PRICES/'NIFTY500/daily.csv').index
        month_first = set(calendar.to_series().groupby(calendar.to_period('M')).first())
        positions, snapshots = {}, []
        for day in etf_curve.index[etf_curve.index <= pd.Timestamp('2026-08-31')]:
            for fill in fills[fills.date == day].itertuples():
                if fill.side == 'buy':
                    positions[fill.symbol] = dict(quantity=fill.quantity, entry=fill.price,
                        cost=fill.price*fill.quantity+fill.fees, peak=fill.price)
                else:
                    if fill.quantity != positions[fill.symbol]['quantity']:
                        raise ValueError('Unexpected ETF partial fill')
                    del positions[fill.symbol]
            if day in month_first:
                for symbol, p in positions.items():
                    p['peak'] = max(p['peak'], float(etf_prices[symbol].loc[day, 'close']))
            if day not in dates:
                continue
            stamp = day.tz_localize('Asia/Kolkata')+pd.Timedelta(hours=15, minutes=30)
            open_swing = ledger[(ledger.entry_time <= stamp) & (ledger.exit_time > stamp)]
            entry_risk, mark_risk, domestic, breached, count = 0., 0., 0., 0, 0
            for trade in open_swing.itertuples():
                mark = float(stock_prices[trade.symbol].loc[day])
                a, b = stop_risks(trade.cost, trade.quantity, mark, trade.entry_price*.94, .0005, .0012)
                entry_risk += a
                mark_risk += b
                domestic += trade.quantity*mark
                breached += int(mark < trade.entry_price*.94)
                count += 1
            for symbol, p in positions.items():
                mark = float(etf_prices[symbol].loc[day, 'close'])
                stop = max(p['entry']*.85, p['peak']*.80)
                a, b = stop_risks(p['cost'], p['quantity'], mark, stop, .001, .0012)
                entry_risk += a
                mark_risk += b
                if symbol not in EXCLUDED:
                    domestic += p['quantity']*mark
                breached += int(mark < stop)
                count += 1
            snapshots.append(dict(date=str(day.date()), swing_equity=float(swing_curve.loc[day, 'equity']),
                etf_equity=float(etf_curve.loc[day, 'equity']), cash_control=float(swing_curve.loc[day, 'equity']+etf_curve.loc[day, 'equity']+25000),
                entry_stop_risk=entry_risk, mark_stop_risk=mark_risk, domestic_notional=domestic,
                held_positions=count, already_below_stop=breached))
        snapshot = pd.DataFrame(snapshots).set_index('date')
        snapshot.to_csv(OUT/f'{profile}-exposure.csv')
        for policy in POLICIES:
            condition = signals[policy] if policy != 'monthly_control' else pd.Series(signals.index.isin(month_first), index=signals.index)
            fresh = condition & ~condition.shift(fill_value=False)
            for day in dates[fresh.reindex(dates).fillna(False)]:
                row = snapshot.loc[str(day.date())]
                if (row.entry_stop_risk > 0 or row.mark_stop_risk > 0 or policy == 'monthly_control') and row.domestic_notional > 0:
                    requests.add(str(day.date()))
        (OUT/f'{profile}-control-metadata.json').write_text(json.dumps(dict(
            swing=str(swing_path.relative_to(ROOT)), etf=str(etf_path.relative_to(ROOT)), reserve_cash=25000,
            equity_rules_unchanged=True, annual_mtf_rate=.14,
            stop_risk='Frozen entry-cost to net nominal stop proceeds, never current unrealized P&L',
            caveats=['ETF percentage/trailing boundaries are reviewed MONTHLY, not hard continuously executable stops.',
                     'Stop risk is a planned scenario, not maximum gap/circuit/liquidity loss.',
                     'All-position risk target includes holdings that Nifty cannot directly hedge.',
                     'Observed equity fills are reconstructed chronologically; no future exit prices/P&L used.',
                     'INR25000 separate reserve; no equity-to-hedge transfers.']), indent=2))
    (OUT/'candidate-signals.json').write_text(json.dumps(sorted(requests), indent=2))
    print('Prepared', len(requests), 'distinct candidate hedge dates; equity fills unchanged', flush=True)


if __name__ == '__main__':
    main()
