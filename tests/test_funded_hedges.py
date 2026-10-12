import unittest
import tempfile
from pathlib import Path

import pandas as pd

from scripts.research_funded_hedges import affordable_lots, read_option
from scripts.download_nse_hedge_year import monthly_expiry


class FundedHedgeTests(unittest.TestCase):
    def test_cannot_buy_fractional_or_unaffordable_lot(self):
        self.assertEqual(affordable_lots(5000, 2, 6000, 0, 20), 0)
        self.assertEqual(affordable_lots(12500, 3, 6000, 0, 20), 2)

    def test_spread_collateral_is_not_spendable(self):
        self.assertEqual(affordable_lots(25000, 2, 4000, 22000, 40), 0)
        self.assertEqual(affordable_lots(27000, 2, 4000, 22000, 40), 1)

    def test_no_exposure_no_hedge(self):
        self.assertEqual(affordable_lots(25000, 0, 100, 0, 20), 0)

    def test_future_year_contract_is_not_monthly_expiry(self):
        expiry = monthly_expiry(pd.to_datetime(['2024-06-06', '2024-06-27', '2028-06-29']),
                                pd.Timestamp('2024-06-03'))
        self.assertEqual(expiry, pd.Timestamp('2024-06-27'))

    def test_missing_current_year_contract_fails(self):
        with self.assertRaises(ValueError):
            monthly_expiry(pd.to_datetime(['2028-06-29']), pd.Timestamp('2024-06-03'))

    def test_invalid_funding_rejected(self):
        with self.assertRaises(ValueError):
            affordable_lots(float('nan'), 1, 100, 0, 20)

    def sample(self):
        return pd.DataFrame(dict(
            FH_TIMESTAMP=['02-Jan-2024', '03-Jan-2024'],
            FH_EXPIRY_DT=['25-Jan-2024']*2, FH_STRIKE_PRICE=[21750]*2,
            FH_SYMBOL=['NIFTY']*2, FH_OPTION_TYPE=['PE']*2,
            FH_OPENING_PRICE=[10]*2, FH_TRADE_HIGH_PRICE=[12]*2,
            FH_TRADE_LOW_PRICE=[9]*2, FH_CLOSING_PRICE=[11]*2,
            FH_TOT_TRADED_QTY=[1000]*2, FH_MARKET_LOT=[50]*2))

    def check_sample(self, sample, dates, expiry='2024-01-25'):
        with tempfile.TemporaryDirectory() as folder:
            file = Path(folder)/'option.csv'
            sample.to_csv(file, index=False)
            return read_option(file, pd.to_datetime(dates), pd.Timestamp(expiry), 21750)

    def test_missing_quote_is_not_forward_filled(self):
        with self.assertRaisesRegex(ValueError, 'Missing or duplicate'):
            self.check_sample(self.sample(), ['2024-01-02', '2024-01-04'])

    def test_wrong_expiry_and_changed_lot_are_rejected(self):
        dates = ['2024-01-02', '2024-01-03']
        with self.assertRaisesRegex(ValueError, 'Wrong contract expiry'):
            self.check_sample(self.sample(), dates, '2028-01-25')
        sample = self.sample()
        sample.loc[1, 'FH_MARKET_LOT'] = 25
        with self.assertRaisesRegex(ValueError, 'Lot size changed'):
            self.check_sample(sample, dates)

    def test_valid_history_preserves_observed_marks(self):
        frame = self.check_sample(self.sample(), ['2024-01-02', '2024-01-03'])
        self.assertEqual(frame.FH_CLOSING_PRICE.tolist(), [11, 11])


if __name__ == '__main__':
    unittest.main()
