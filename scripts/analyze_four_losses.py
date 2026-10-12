"""Reproduce four recorded losses and run isolated, fixed-quantity experiments."""
import argparse
from dataclasses import replace
import json
from pathlib import Path
import sys

import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from nifty_strategy.backtest import COLUMNS, simulate
from nifty_strategy.config import Config
from nifty_strategy.data import read_symbol
from nifty_strategy.strategy import signals


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--report', type=Path, default=Path('reports/fyers-nifty500-technical-two-years-no-dummyheg'))
    parser.add_argument('--data', type=Path, default=Path('data/canonical/stocks/minute'))
    parser.add_argument('--out', type=Path, default=Path('reports/four-loss-diagnostic'))
    args = parser.parse_args()
    cfg = Config(**json.loads((args.report / 'summary.json').read_text())['config'])
    trades = pd.read_csv(args.report / 'trades.csv')
    losses = trades.loc[trades.pnl < 0].sort_values(['pnl', 'symbol', 'entry_time'])
    trend = losses.loc[losses.exit_reason == 'trend_exit']
    selected = [
        ('median_trend_loss', trend.iloc[len(trend) // 2]),
        ('worst_trend_loss', trend.iloc[0]),
        ('worst_stop_loss', losses.loc[losses.exit_reason == 'stop'].iloc[0]),
        ('worst_gap_loss', losses.loc[losses.exit_reason == 'gap_stop'].iloc[0]),
    ]
    results, diagnostics = [], []
    for selection, trade in selected:
        entry, old_exit = pd.Timestamp(trade.entry_time), pd.Timestamp(trade.exit_time)
        frame = pd.read_parquet(args.report / 'execution' / f'{trade.symbol}.parquet')
        frame.timestamp = pd.to_datetime(frame.timestamp)
        # All alternatives share a horizon: through the tenth observed session after the recorded exit.
        later_days = frame.loc[frame.timestamp.dt.date > old_exit.date(), 'timestamp'].dt.date.unique()
        horizon = later_days[min(9, len(later_days) - 1)] if len(later_days) else old_exit.date()
        window = frame.loc[(frame.timestamp >= entry) & (frame.timestamp.dt.date <= horizon)].copy()
        assert window.iloc[0].timestamp == entry
        assert bool(window.iloc[0]['buy'])
        window['buy'] = False
        window.loc[window.index[0], 'buy'] = True
        window['last'] = False
        window.loc[window.index[-1], 'last'] = True
        # A large synthetic cash balance makes liquidity the sole quantity constraint.
        # This isolates exit behavior; it does not model portfolio allocation or re-entry.
        window.loc[window.index[0], 'prior_volume'] = (int(trade.quantity) + .25) / cfg.max_volume_participation
        replay_cfg = replace(cfg, initial_cash=1_000_000_000)
        minutes = read_symbol(args.data, trade.symbol, end=str(entry.date()))
        decisions = signals(minutes, cfg)
        decision = decisions.loc[decisions.index <= entry].iloc[-1]
        breakout = signals(minutes, replace(cfg, previous_day_high=True)).loc[lambda x: x.index <= entry].iloc[-1]
        atr = float(window.iloc[0].atr)
        scenarios = [
            ('baseline', replay_cfg, False, False),
            ('no_trend_exit', replay_cfg, True, False),
            ('2ATR_stop_2R_target', replace(replay_cfg, stop_loss_pct=2*atr/trade.entry_price,
                                         target_pct=4*atr/trade.entry_price), False, False),
            ('previous_day_high_entry', replay_cfg, False, not bool(breakout['buy'])),
            ('require_hourly_close_above_ST', replay_cfg, False,
             not bool(decision.trend_close > decision.supertrend)),
        ]
        for name, variant, disable_exit, skip in scenarios:
            bars = window.copy()
            if disable_exit:
                bars['exit'] = False
            if skip:
                result = {'pnl': 0., 'exit_reason': 'entry_filtered', 'exit_time': None, 'quantity': 0}
            else:
                _, replay, _ = simulate({trade.symbol: bars[COLUMNS].itertuples(index=False, name=None)}, variant)
                assert len(replay) == 1
                result = replay.iloc[0].to_dict()
                assert result['quantity'] == trade.quantity
            if name == 'baseline':
                assert abs(result['pnl'] - trade.pnl) < .01, (trade.symbol, result['pnl'], trade.pnl)
                assert result['exit_time'] == old_exit
                assert result['exit_reason'] == trade.exit_reason
            results.append({'selection': selection, 'symbol': trade.symbol, 'entry_time': entry,
                            'scenario': name, 'pnl': result['pnl'], 'change_vs_original': result['pnl']-trade.pnl,
                            'exit_reason': result['exit_reason'], 'exit_time': result['exit_time'],
                            'horizon': str(window.iloc[-1].timestamp), 'quantity': result['quantity']})
        # Open-time exits do not expose the position to the exit minute's high/low.
        held = window.loc[window.timestamp < old_exit]
        if held.empty:
            mfe = mae = None
        else:
            mfe = max(0., held.high.max()/trade.entry_price-1)*100
            mae = min(0., held.low.min()/trade.entry_price-1)*100
        diagnostics.append({'selection': selection, 'symbol': trade.symbol, 'entry_time': entry,
                            'exit_time': old_exit, 'original_pnl': trade.pnl, 'quantity': trade.quantity,
                            'held_minutes': len(held), 'mfe_pct_bar_extremes': mfe, 'mae_pct_bar_extremes': mae,
                            'hourly_close': decision.trend_close, 'supertrend': decision.supertrend,
                            'hourly_direction': decision.direction, 'entry_atr': atr,
                            'buy_and_exit_at_entry': bool(window.iloc[0]['exit']),
                            'previous_day_high_pass': bool(breakout['buy'])})
        print(f'Verified and compared {selection}: {trade.symbol}', flush=True)
    args.out.mkdir(parents=True, exist_ok=True)
    pd.DataFrame(results).to_csv(args.out / 'comparisons.csv', index=False)
    pd.DataFrame(diagnostics).to_csv(args.out / 'diagnostics.csv', index=False)
    notes = (
        '# Four-loss diagnostic\n\n'
        'Selection: median and worst trend-exit loss, worst stop loss, worst gap-stop loss. '
        'This deliberately loss-only sample cannot estimate strategy performance.\n\n'
        'Baseline P&L (within one paisa), exit time, exit reason and quantity reproduce all four recorded trades. '
        'Scenarios reuse the production simulator, original quantity, fees and slippage, with no re-entry. '
        'ATR is the last available hourly ATR at entry. The ATR variant changes the initial stop and target together; '
        'the original 7% trail and trend exit remain active. Filters skip an entry rather than delay it. '
        'The hourly-close filter requires the latest closed hourly close to exceed its Supertrend.\n\n'
        'All scenarios end at the tenth observed session after the original exit (or available data end). '
        'An end_of_data exit is an imposed horizon, not a strategy exit. Fixed quantities mean ATR variants '
        'have different initial risk; these are trade path comparisons, not equal-risk portfolio backtests.\n\n'
        'MFE/MAE use held minute high/low extremes; for intrabar exits they may include prices after the fill '
        'within that minute. Overnight exit gaps are excluded from those extremes. '
        'The existing simulator updates the trailing stop from the minute high before testing its low; '
        'unknown intraminute ordering remains a modeling limitation. '
        'Corporate-action adjustments have not been independently verified.\n'
    )
    (args.out / 'README.md').write_text(notes)
    print(pd.DataFrame(results).pivot(index='symbol', columns='scenario', values='pnl').round(2).to_string())
    print(pd.DataFrame(diagnostics).to_string(index=False))


if __name__ == '__main__':
    main()
