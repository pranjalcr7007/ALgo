"""Matched-entry intraday counterfactual, not a new shared-cash backtest."""
import argparse
import json
from pathlib import Path

import pandas as pd


def charges(buy, sell):
    brokerage = min(20., buy * .0003) + min(20., sell * .0003)
    exchange = (buy + sell) * .000030699
    sebi = (buy + sell) * .000001
    ipft = (buy + sell) * .000000001
    gst = .18 * (brokerage + exchange + sebi + ipft)
    return dict(brokerage=brokerage, exchange=exchange, sebi=sebi, ipft=ipft,
                gst=gst, stt=sell * .00025, stamp=buy * .00003)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--report', default='reports/full-utilization-risk18-pos30')
    parser.add_argument('--cache', default='reports/full')
    parser.add_argument('--out', default='reports/entry-day-1510-counterfactual')
    args = parser.parse_args()
    report, cache, out = map(Path, (args.report, args.cache, args.out))
    meta = json.loads((report / 'metadata.json').read_text())
    cfg = meta['config']
    screen = meta['fundamental_screens'][0]
    trades = pd.read_csv(report / screen / 'support_only/trades.csv',
                         parse_dates=['entry_time', 'exit_time'])
    out.mkdir(parents=True, exist_ok=False)
    rows, excluded = [], []
    slip = cfg['slippage_bps'] / 10000
    for symbol, group in trades.groupby('symbol'):
        bars = pd.read_parquet(cache / 'execution' / screen / f'{symbol}.parquet',
                               columns=['timestamp', 'open', 'close'])
        bars = bars.set_index('timestamp').sort_index()
        for trade in group.itertuples(index=False):
            cutoff = trade.entry_time.normalize() + pd.Timedelta(hours=15, minutes=10)
            if trade.entry_time >= cutoff:
                excluded.append(dict(symbol=symbol, entry_time=str(trade.entry_time), reason='entry_at_or_after_cutoff'))
                continue
            day = bars.loc[(bars.index >= trade.entry_time) & (bars.index.normalize() == cutoff.normalize())]
            if cutoff not in day.index:
                excluded.append(dict(symbol=symbol, entry_time=str(trade.entry_time), reason='missing_exact_1510_bar'))
                continue
            for policy in ('time_only', 'existing_exits_then_1510'):
                stamp, fill, reason = cutoff, float(day.loc[cutoff, 'open']) * (1-slip), '1510_open'
                if policy == 'existing_exits_then_1510' and trade.exit_time <= cutoff:
                    stamp, fill, reason = trade.exit_time, trade.exit_price, trade.exit_reason
                buy = trade.quantity * trade.entry_price
                sell = trade.quantity * fill
                fees = charges(buy, sell)
                total = sum(fees.values())
                pnl = sell - buy - total
                raw_buy = buy / (1+slip)
                raw_sell = sell / (1-slip)
                rows.append(dict(policy=policy, symbol=symbol, entry_time=trade.entry_time,
                                 exit_time=stamp, exit_reason=reason, quantity=trade.quantity,
                                 entry_price=trade.entry_price, exit_price=fill,
                                 gross_before_slippage=raw_sell-raw_buy,
                                 slippage_cost=(raw_sell-raw_buy)-(sell-buy),
                                 gross_after_slippage=sell-buy, total_charges=total,
                                 net_pnl=pnl, net_bps=pnl/(buy+sum(charges(buy, 0).values()))*10000,
                                 original_swing_pnl=trade.pnl, **fees))
    result = pd.DataFrame(rows)
    summaries = []
    for policy, part in result.groupby('policy'):
        wins, losses = part.loc[part.net_pnl>0, 'net_pnl'].sum(), -part.loc[part.net_pnl<0, 'net_pnl'].sum()
        summaries.append(dict(policy=policy, trades=len(part), gross_before_slippage=part.gross_before_slippage.sum(),
                              slippage_cost=part.slippage_cost.sum(), charges=part.total_charges.sum(),
                              net_pnl=part.net_pnl.sum(), pnl_as_pct_initial_cash=100*part.net_pnl.sum()/cfg['initial_cash'],
                              win_rate=part.net_pnl.gt(0).mean(), profit_factor=wins/losses if losses else None,
                              mean_pnl=part.net_pnl.mean(), worst_trade=part.net_pnl.min(),
                              same_entries_swing_pnl=part.original_swing_pnl.sum()))
    summary = pd.DataFrame(summaries)
    result.to_csv(out / 'trades.csv', index=False)
    summary.to_csv(out / 'comparison.csv', index=False)
    pd.DataFrame(excluded).to_csv(out / 'excluded.csv', index=False)
    result.assign(year=result.entry_time.dt.year).groupby(['policy', 'year']).agg(
        trades=('net_pnl', 'size'), net_pnl=('net_pnl', 'sum')).to_csv(out / 'yearly.csv')
    metadata = dict(source_report=str(report.resolve()), cache=str(cache.resolve()),
                    source_entries=len(trades), excluded=excluded, slippage_bps=cfg['slippage_bps'],
                    charges_source='https://fyers.in/charges-list',
                    caveats=['Current tariff applied uniformly; historical fee changes and per-contract rounding not reconstructed.',
                             'Same swing-selected entries and quantities; no new signals, cash replay, compounding, leverage or portfolio CAGR.',
                             'Manual/API square-off assumed; no admin square-off, DP, funding or personal income-tax charges.',
                             'Time-only diagnostic ignores stops; second policy preserves recorded earlier swing exits.',
                             'Exact 15:10 open required; entries at or after cutoff excluded.'])
    (out / 'metadata.json').write_text(json.dumps(metadata, indent=2))
    print(summary.to_string(index=False))
    print(f'Excluded {len(excluded)} of {len(trades)} entries. Results: {out.resolve()}')


if __name__ == '__main__':
    main()
