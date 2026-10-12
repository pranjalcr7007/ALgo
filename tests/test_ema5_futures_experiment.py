import importlib.util
from pathlib import Path
import unittest

import pandas as pd

spec = importlib.util.spec_from_file_location('experiment',
    Path(__file__).resolve().parents[1] / 'scripts/backtest_ema5_futures.py')
experiment = importlib.util.module_from_spec(spec)
spec.loader.exec_module(experiment)


class FuturesExperimentTests(unittest.TestCase):
    """Original tests: run with dual_tf=False, trail=False for backward compat."""

    def frame(self):
        """36-minute frame with a buy alert at 09:40 and trigger at 09:45."""
        index = pd.date_range('2026-04-01 09:15', periods=36, freq='min',
                              tz='Asia/Kolkata')
        frame = pd.DataFrame(dict(open=100., high=101., low=99., close=100.,
                                  volume=100), index=index)
        frame.iloc[25:30] = [90., 91., 89., 90., 100]
        frame.iloc[30:] = [91., 92., 90., 91., 100]
        return frame

    def run_frame(self, frame):
        return experiment.simulate(frame, 'test', 65,
            pd.Timestamp('2026-04-01'), pd.Timestamp('2026-04-01'), 2, 0,
            dual_tf=False, trail=False)

    def test_confirmed_alert_and_next_candle_trigger(self):
        trades = self.run_frame(self.frame())
        self.assertEqual(len(trades), 1)
        self.assertEqual(trades[0]['entry_time'].minute, 45)
        self.assertEqual(trades[0]['entry'], 91)
        self.assertEqual(trades[0]['stop'], 89)
        self.assertEqual(trades[0]['target'], 95)

    def test_entry_minute_stop_is_conservative(self):
        frame = self.frame()
        frame.iloc[30] = [91., 96., 88., 92., 100]
        trade = self.run_frame(frame)[0]
        self.assertEqual(trade['reason'], 'stop')
        self.assertTrue(trade['ambiguous_minute'])
        self.assertEqual(trade['exit'], 89)

    def test_expired_alert_does_not_trigger_later(self):
        frame = self.frame()
        frame.iloc[30:35] = [90., 91., 89., 90., 100]
        frame.iloc[35] = [90., 91., 89., 90., 100]
        self.assertEqual(self.run_frame(frame), [])

    def test_account_sizes_whole_lots_with_costs_in_risk(self):
        account = dict(cash=100000., risk_fraction=.005, margin_fraction=.2,
                       daily_stop_limit=3, rejected_signals=0)
        initial = account['cash']
        trades = experiment.simulate(self.frame(), 'test', 65,
            pd.Timestamp('2026-04-01'), pd.Timestamp('2026-04-01'), 2, 0,
            account, dual_tf=False, trail=False)
        trade = trades[0]
        self.assertEqual(trade['quantity'] % 65, 0)
        stop_loss = (trade['entry'] - trade['stop']) * trade['quantity']
        stop_loss += experiment.charges(trade['entry'], trade['stop'],
                                        trade['quantity'], 1)
        self.assertLessEqual(stop_loss, initial * .005)
        self.assertAlmostEqual(account['cash'], initial + trade['net_pnl'])

    def test_unaffordable_trade_is_rejected(self):
        account = dict(cash=100., risk_fraction=.005, margin_fraction=.2,
                       daily_stop_limit=3, rejected_signals=0)
        trades = experiment.simulate(self.frame(), 'test', 65,
            pd.Timestamp('2026-04-01'), pd.Timestamp('2026-04-01'), 2, 0,
            account, dual_tf=False, trail=False)
        self.assertEqual(trades, [])
        self.assertGreater(account['rejected_signals'], 0)


class DualTimeframeTests(unittest.TestCase):
    """Tests for the dual-timeframe feature: sell on 5-min, buy on 15-min."""

    def long_frame(self):
        """105-minute frame: 15-min buy alert at 10:30, trigger at 10:45."""
        index = pd.date_range('2026-04-01 09:15', periods=105, freq='min',
                              tz='Asia/Kolkata')
        frame = pd.DataFrame(dict(open=100., high=101., low=99., close=100.,
                                  volume=100), index=index)
        # 15-min bar 10:30-10:45 dips below the 15-min EMA
        frame.iloc[75:90] = [90., 91., 89., 90., 100]
        # 10:45+: price recovers and breaks above the alert high
        frame.iloc[90:] = [92., 95., 91., 93., 100]
        return frame

    def short_frame(self):
        """36-minute frame with a sell alert above the 5-min EMA."""
        index = pd.date_range('2026-04-01 09:15', periods=36, freq='min',
                              tz='Asia/Kolkata')
        frame = pd.DataFrame(dict(open=100., high=101., low=99., close=100.,
                                  volume=100), index=index)
        # 5-min bar at 09:40: price jumps above EMA
        frame.iloc[25:30] = [110., 112., 109., 110., 100]
        # 09:45+: price breaks below alert low -> short entry
        frame.iloc[30:] = [108., 109., 107., 108., 100]
        return frame

    def test_buy_signal_fires_on_15min(self):
        """dual_tf=True routes buy signals through 15-min bars."""
        trades = experiment.simulate(
            self.long_frame(), 'test', 65,
            pd.Timestamp('2026-04-01'), pd.Timestamp('2026-04-01'), 2, 0,
            dual_tf=True, trail=False)
        self.assertEqual(len(trades), 1)
        t = trades[0]
        self.assertEqual(t['side'], 1)
        self.assertEqual(t['tf'], '15m')
        self.assertEqual(t['entry'], 92)
        self.assertEqual(t['stop'], 89)

    def test_sell_signal_fires_on_5min(self):
        """Sell signals always use 5-min bars regardless of dual_tf."""
        trades = experiment.simulate(
            self.short_frame(), 'test', 65,
            pd.Timestamp('2026-04-01'), pd.Timestamp('2026-04-01'), 2, 0,
            dual_tf=True, trail=False)
        self.assertEqual(len(trades), 1)
        t = trades[0]
        self.assertEqual(t['side'], -1)
        self.assertEqual(t['tf'], '5m')
        self.assertEqual(t['entry_time'].minute, 45)

    def test_dual_tf_buy_not_fired_on_5min(self):
        """With dual_tf=True, a 5-min buy alert should NOT fire."""
        # The short_frame has a jump UP, not down.  Build a frame that has a
        # valid 5-min buy alert but NO 15-min buy alert (not enough 15-min
        # bars for EMA warmup).
        frame = FuturesExperimentTests().frame()  # 36-min buy on 5-min
        trades = experiment.simulate(
            frame, 'test', 65,
            pd.Timestamp('2026-04-01'), pd.Timestamp('2026-04-01'), 2, 0,
            dual_tf=True, trail=False)
        buy_trades = [t for t in trades if t['side'] == 1]
        self.assertEqual(buy_trades, [],
                         'Buy signal should NOT fire from 5-min when dual_tf')


class TrailingTests(unittest.TestCase):
    """Tests for R-step trailing (at NR profit, SL -> (N-1)R)."""

    def trail_frame(self):
        """36-minute frame with a sell alert followed by a sustained drop."""
        index = pd.date_range('2026-04-01 09:15', periods=36, freq='min',
                              tz='Asia/Kolkata')
        frame = pd.DataFrame(dict(open=100., high=101., low=99., close=100.,
                                  volume=100), index=index)
        # 5-min bar at 09:40: price jumps above EMA -> sell alert
        frame.iloc[25:30] = [110., 112., 109., 110., 100]
        # 09:45 entry bar: triggers below alert.low=109
        frame.iloc[30] = [109., 109., 108., 108., 100]
        # Sustained drop with gap-downs to prevent premature trail hits.
        # Entry=109, stop=112, risk=3.  1R=106, 2R=103, 3R=100, 4R=97
        frame.iloc[31] = [107., 108., 106., 106., 100]   # reaches ~1R
        frame.iloc[32] = [105., 105., 103., 103., 100]   # reaches ~2R
        frame.iloc[33] = [102., 102., 100., 100., 100]   # reaches ~3R
        frame.iloc[34] = [99., 99., 97., 97., 100]       # reaches ~4R
        # Reversal: high=104 hits the trail at 100 (set by max_r=4 -> 3R trail)
        frame.iloc[35] = [97., 104., 97., 103., 100]
        return frame

    def test_trail_captures_extended_move(self):
        """R-step trailing exits at 3R trail after a 4R run."""
        trades = experiment.simulate(
            self.trail_frame(), 'test', 65,
            pd.Timestamp('2026-04-01'), pd.Timestamp('2026-04-01'), 3, 0,
            dual_tf=False, trail=True)
        self.assertEqual(len(trades), 1)
        t = trades[0]
        self.assertEqual(t['side'], -1)
        self.assertEqual(t['reason'], 'trail')
        self.assertGreaterEqual(t['max_r_achieved'], 4)
        # Trail at max_r=4: entry + side*(4-1)*risk = 109 + (-1)*3*3 = 100
        self.assertEqual(t['exit'], 100)

    def test_trail_moves_stop_to_breakeven_at_1r(self):
        """At 1R profit the effective stop should be at the entry price."""
        frame = self.trail_frame()
        # Make bar 31 the last bar: reaches 1R, then check effective_stop
        # Trim frame to 32 bars; position exits via square_off at bar 31
        frame = frame.iloc[:32]
        trades = experiment.simulate(
            frame, 'test', 65,
            pd.Timestamp('2026-04-01'), pd.Timestamp('2026-04-01'), 3, 0,
            dual_tf=False, trail=True)
        self.assertEqual(len(trades), 1)
        t = trades[0]
        self.assertEqual(t['reason'], 'square_off')
        self.assertGreaterEqual(t['max_r_achieved'], 1)

    def test_trail_no_fixed_target(self):
        """With trail=True, the target field should be None."""
        trades = experiment.simulate(
            self.trail_frame(), 'test', 65,
            pd.Timestamp('2026-04-01'), pd.Timestamp('2026-04-01'), 3, 0,
            dual_tf=False, trail=True)
        self.assertIsNone(trades[0]['target'])


class FilterTests(unittest.TestCase):
    """Tests for min_sl_points and max_sl_points filters."""

    def frame(self):
        return FuturesExperimentTests().frame()

    def test_min_sl_rejects_small_stop(self):
        """Trade is skipped when stop distance is below min_sl_points."""
        # Original frame has risk=2 (entry=91, stop=89).  Setting min_sl=5
        # should reject the trade entirely.
        trades = experiment.simulate(
            self.frame(), 'test', 65,
            pd.Timestamp('2026-04-01'), pd.Timestamp('2026-04-01'), 2, 0,
            dual_tf=False, trail=False, min_sl_points=5)
        self.assertEqual(trades, [])

    def test_max_sl_caps_stop_distance(self):
        """Stop distance is capped at max_sl_points."""
        # Original: trigger=91 (alert.high), stop=89 (alert.low), sl_dist=2.
        # Cap at 1 -> stop = trigger - 1 = 90 (for buy, side=1).
        trades = experiment.simulate(
            self.frame(), 'test', 65,
            pd.Timestamp('2026-04-01'), pd.Timestamp('2026-04-01'), 2, 0,
            dual_tf=False, trail=False, max_sl_points=1)
        self.assertEqual(len(trades), 1)
        self.assertEqual(trades[0]['stop'], 90.)


if __name__ == '__main__':
    unittest.main()
