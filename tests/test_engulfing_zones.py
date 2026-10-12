import unittest

import numpy as np
import pandas as pd

from nifty_strategy.engulfing_zones import candles, zones, path_outcome, allocate, candidates
from scripts.backtest_engulfing_zones import proven_fresh


class ZoneTests(unittest.TestCase):
    def test_two_hour_bars_anchor_at_exchange_open(self):
        idx = pd.date_range('2024-01-02 09:15', periods=375, freq='min', tz='Asia/Kolkata')
        f = pd.DataFrame(dict(open=100., high=101., low=99., close=100., volume=10), index=idx)
        bars = candles(f, 120)
        self.assertEqual(list(bars.index.strftime('%H:%M')), ['11:15', '13:15', '15:15'])

    def test_zone_not_available_before_impulse_close(self):
        idx = pd.date_range('2024-01-02 09:15', periods=240, freq='min', tz='Asia/Kolkata')
        f = pd.DataFrame(dict(open=100., high=101., low=97., close=98., volume=10), index=idx)
        f.iloc[120:] = [98., 106., 97., 105., 10]
        result = zones(f)
        self.assertEqual(len(result), 1)
        self.assertEqual(result[0]['available'], idx[0]+pd.Timedelta(minutes=240))
        self.assertEqual(zones(f.iloc[:-1]), [])

    def test_partial_target_then_remainder_target(self):
        times = list(pd.date_range('2024-01-02 10:00', periods=3, freq='min', tz='Asia/Kolkata'))
        values = np.array([[100, 100.5, 99.5, 100, 10], [101, 102.5, 100.5, 102, 10], [102, 104, 101, 103, 10]])
        partial, final, ambiguous = path_outcome(values, times, 0, 100, 98, 1, 2, 0)
        self.assertEqual(partial[1], 102)
        self.assertEqual(final[1:], (104, 'target'))
        self.assertFalse(ambiguous)

    def test_stop_target_collision_is_stop_first(self):
        times = [pd.Timestamp('2024-01-02 10:00', tz='Asia/Kolkata')]
        partial, final, ambiguous = path_outcome(np.array([[100, 105, 97, 100, 10]]), times, 0, 100, 98, 1, 2, 0)
        self.assertIsNone(partial)
        self.assertEqual(final[2], 'stop')
        self.assertTrue(ambiguous)

    def test_first_touch_only_even_when_second_visit_forms_pattern(self):
        idx = pd.date_range('2024-01-02 09:15', periods=375, freq='min', tz='Asia/Kolkata')
        f = pd.DataFrame(dict(open=100., high=101., low=97., close=98., volume=100), index=idx)
        f.iloc[120:240] = [98., 106., 97., 105., 100]
        f.iloc[240:] = [104., 105., 103.5, 104., 100]
        for offset in (240, 285):
            f.iloc[offset:offset+5] = [101., 101., 98., 99., 100]
            f.iloc[offset+5:offset+10] = [99., 103., 99., 102.5, 100]
            f.iloc[offset+10:offset+15] = [103., 104., 102., 103., 100]
        result = candidates(f, 'TEST', 5, 2, slippage=0)
        self.assertEqual(len(result), 1)
        self.assertEqual(result[0]['entry_time'], idx[250])
        self.assertLessEqual(result[0]['zone_created'], result[0]['entry_time'])

    def test_shared_account_reconciles_and_blocks_same_stock_overlap(self):
        ts = pd.Timestamp('2024-01-02 10:00', tz='Asia/Kolkata')
        signal = dict(symbol='TEST', entry_time=ts, entry=100., stop=98., side=1,
            zone_created=ts-pd.Timedelta(hours=2), partial_time=ts+pd.Timedelta(minutes=1),
            partial_price=102., exit_time=ts+pd.Timedelta(minutes=2), exit=104.)
        frame = pd.DataFrame([signal, {**signal, 'entry_time': ts+pd.Timedelta(seconds=30)}])
        trades, final, rejected = allocate(frame)
        self.assertEqual(len(trades), 1)
        self.assertEqual(rejected, 1)
        self.assertAlmostEqual(final, 1000000+trades.net_pnl.sum())

    def test_zone_cannot_survive_unknown_freshness_during_discarded_session(self):
        f = pd.DataFrame(dict(zone_created=pd.to_datetime(['2024-01-02 13:15', '2024-01-04 13:15']).tz_localize('Asia/Kolkata'),
            entry_time=pd.to_datetime(['2024-01-04 14:00', '2024-01-04 14:00']).tz_localize('Asia/Kolkata')))
        meta = dict(short_sessions={'2024-01-03': 374})
        result = proven_fresh(f, meta)
        self.assertEqual(list(result.index), [1])
        self.assertEqual(meta['freshness_rejected_candidates'], 1)


if __name__ == '__main__':
    unittest.main()
