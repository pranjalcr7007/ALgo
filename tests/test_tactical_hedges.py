import unittest

import pandas as pd

from nifty_strategy.tactical_hedge import market_signals, stop_risks, target_price, option_proceeds, lots_to_buy, pre_expiry_exit_day
from scripts.download_tactical_puts import listed_contract
from scripts.research_tactical_hedges import simulate


class TacticalHedgeTests(unittest.TestCase):
    def test_indicators_do_not_use_future_observations(self):
        index = pd.bdate_range('2023-01-02', periods=260)
        prices = pd.DataFrame({'close': range(100, 360), 'low': range(99, 359)}, index=index)
        vix = pd.DataFrame({'close': 20.}, index=index)
        prefix = market_signals(prices.iloc[:240], vix.iloc[:240])
        complete = market_signals(prices, vix).iloc[:240]
        pd.testing.assert_frame_equal(prefix, complete)
        self.assertFalse(complete.vix_confirmed.any())
        self.assertEqual(complete.prior20low.iloc[-1], prices.low.iloc[219:239].min())

    def test_target_is_net_profit_not_sale_proceeds(self):
        raw = target_price(10000., 20000., 100, 2)
        self.assertAlmostEqual(option_proceeds(raw, 100, 2)-10000, 10000.)

    def test_weekend_does_not_delay_exit_into_expiry(self):
        dates = pd.bdate_range('2026-03-20', '2026-04-02')
        self.assertEqual(pre_expiry_exit_day(pd.Timestamp('2026-03-30'), dates), pd.Timestamp('2026-03-26'))
        self.assertIsNone(pre_expiry_exit_day(pd.Timestamp('2026-04-28'), dates))

    def test_initial_loss_and_drawdown_to_stop_differ(self):
        initial, marked = stop_risks(10000., 100, 110., 94., 0., 0.)
        self.assertEqual(initial, 600.)
        self.assertEqual(marked, 1600.)

    def test_lots_respect_cash_exposure_and_known_volume(self):
        self.assertEqual(lots_to_buy(100., 100000., 100., 50, 10., 10000), 0)
        self.assertEqual(lots_to_buy(25000., 4000., 100., 50, 10., 10000), 0)
        self.assertEqual(lots_to_buy(25000., 100000., 100., 50, 10., 100), 0)
        self.assertEqual(lots_to_buy(25000., 10000., 100., 50, 10., 10000), 2)

    def test_expiry_and_strike_are_selected_from_signal_listings(self):
        archive = pd.DataFrame(dict(EXPIRY_DT=['11-Jan-2024', '25-Jan-2024', '25-Jan-2024', '28-Jan-2027'],
                                    OPTION_TYP=['PE']*4, STRIKE_PR=[22000, 21950, 22000, 22000]))
        expiry, strike = listed_contract(archive, pd.Timestamp('2024-01-10'), 21990., 0.)
        self.assertEqual(expiry, pd.Timestamp('2024-01-25'))
        self.assertEqual(strike, 22000.)

    def fixture(self):
        days = pd.bdate_range('2024-01-01', periods=5)
        exposure = pd.DataFrame(dict(cash_control=500000., domestic_notional=5000.,
                                     entry_stop_risk=200., mark_stop_risk=1000.), index=days)
        signals = pd.DataFrame(dict(support_break=[True, True, False, True, True],
                                   bull20=False, bull50=False), index=days)
        contract = dict(expiry='2024-01-25', strike=100., file='synthetic.csv')
        discovery = {str(d.date()):dict(spot=100., contracts={'atm':contract}) for d in days}
        frame = pd.DataFrame(dict(FH_EXPIRY_DT='25-Jan-2024', FH_STRIKE_PRICE=100.,
            FH_SYMBOL='NIFTY', FH_OPTION_TYPE='PE', FH_MARKET_LOT=50,
            FH_TOT_TRADED_QTY=100000., FH_OPENING_PRICE=10., FH_TRADE_HIGH_PRICE=12.,
            FH_TRADE_LOW_PRICE=9., FH_CLOSING_PRICE=10.), index=days)
        return exposure, signals, discovery, {'synthetic.csv':frame}

    def test_monetize_half_risk_without_changing_equities_or_immediate_rebuy(self):
        exposure, signals, discovery, frames = self.fixture()
        frames['synthetic.csv'].iloc[1, frames['synthetic.csv'].columns.get_loc('FH_TRADE_HIGH_PRICE')] = 20.
        curve, trades, decisions, invalid, open_pnl = simulate(exposure, signals, discovery, frames,
            'support_break', 'atm', 'standing_limit_proxy', 'entry_stop_risk')
        self.assertIsNone(invalid)
        self.assertEqual(len(trades), 1)
        self.assertAlmostEqual(trades[0]['pnl'], 100.)
        self.assertTrue(curve.cash_control.eq(500000).all())
        self.assertEqual(curve.equity.iloc[-1], 500100.)
        self.assertGreater(curve.unsettled_proceeds.iloc[1], 0.)
        self.assertEqual(curve.unsettled_proceeds.iloc[2], 0.)

    def test_bullish_recovery_closes_put_at_loss_next_open(self):
        exposure, signals, discovery, frames = self.fixture()
        signals.loc[signals.index[1], 'bull20'] = True
        frame = frames['synthetic.csv']
        frame.loc[frame.index[2], ['FH_OPENING_PRICE', 'FH_TRADE_LOW_PRICE']] = [5., 4.]
        curve, trades, _, invalid, _ = simulate(exposure, signals, discovery, frames,
            'support_break', 'atm', 'close_then_open', 'entry_stop_risk')
        self.assertIsNone(invalid)
        self.assertEqual(trades[0]['reason'], 'bullish_recovery')
        self.assertLess(trades[0]['pnl'], 0.)
        self.assertEqual(trades[0]['exit'], '2024-01-03')

    def test_missing_held_quote_invalidates_instead_of_inventing_price(self):
        exposure, signals, discovery, frames = self.fixture()
        frames['synthetic.csv'] = frames['synthetic.csv'].drop(exposure.index[2])
        _, _, _, invalid, _ = simulate(exposure, signals, discovery, frames,
            'support_break', 'atm', 'close_then_open', 'entry_stop_risk')
        self.assertIn('Missing', invalid['error'])


if __name__ == '__main__':
    unittest.main()
