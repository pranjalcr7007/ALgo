import pandas as pd
import pytest

from nifty_strategy.mtf_eligibility import etf_margin_snapshot
from nifty_strategy.shared_etf import SharedETF


def test_snapshot_uses_margin_percentage_caps_strategy_and_missing_is_cash_only(tmp_path):
    path = tmp_path/'approved.csv'
    pd.DataFrame([dict(tradingsymbol='A', isin='ID_A', category='etf', margin=20., leverage=5.),
        dict(tradingsymbol='B', isin='ID_B', category='etf', margin=37.15, leverage=2.69)]).to_csv(path, index=False)
    margins, audit = etf_margin_snapshot(path, ['A', 'B', 'C'])
    assert margins == {'A': .25, 'B': .3715, 'C': 1.}
    assert audit.approved_in_supplied_snapshot.tolist() == [True, True, False]


@pytest.mark.parametrize('rows', [
    [dict(tradingsymbol='A', isin='ID_A', category='etf', margin=0., leverage=4.)],
    [dict(tradingsymbol='A', isin='ID_A', category='etf', margin=50., leverage=4.)],
    [dict(tradingsymbol='A', isin='ID_A', category='fo', margin=25., leverage=4.)],
    [dict(tradingsymbol='A', isin='ID_A', category='etf', margin=25., leverage=4.)]*2,
])
def test_bad_snapshot_fails_closed(tmp_path, rows):
    path = tmp_path/'approved.csv'
    pd.DataFrame(rows).to_csv(path, index=False)
    with pytest.raises(ValueError):
        etf_margin_snapshot(path, ['A'])


@pytest.mark.parametrize('fraction', [1., .5, .3715, .25])
def test_mixed_basket_consumes_real_shared_contributions(fraction):
    dates = pd.bdate_range('2024-01-01', periods=50)
    symbols = list('ABCDEF')
    frames = {s: pd.DataFrame({'open': 100., 'close': 100.}, index=dates) for s in symbols}
    etf = SharedETF(frames, pd.DataFrame(), dates, margin_fractions={s: fraction for s in symbols})
    etf.pending = dict(signal=dates[0], targets=[dict(symbol=s, entry_gate=True, median_volume=10000000., close=100.) for s in symbols])
    stamp = pd.Timestamp('2024-01-02 09:15', tz='Asia/Kolkata')
    swing_gross = 300000.
    cash_change = etf.entries(stamp, 500000., swing_gross)
    nav = 500000.+cash_change+etf.gross()
    required = (swing_gross+etf.gross())/4+etf.extra_margin()
    assert required <= nav
    assert etf.gross() <= (500000.-swing_gross/4)/fraction
    before = etf.extra_margin()
    symbol = next(iter(etf.positions))
    etf.sell(symbol, stamp, 'test')
    assert etf.extra_margin() <= before


def test_all_cash_only_etfs_cannot_create_borrowing():
    dates = pd.bdate_range('2024-01-01', periods=50)
    frames = {s: pd.DataFrame({'open': 100., 'close': 100.}, index=dates) for s in 'ABCDEF'}
    etf = SharedETF(frames, pd.DataFrame(), dates, margin_fractions={s: 1. for s in frames})
    etf.pending = dict(signal=dates[0], targets=[dict(symbol=s, entry_gate=True, median_volume=10000000., close=100.) for s in frames])
    assert 500000.+etf.entries(pd.Timestamp('2024-01-02 09:15', tz='Asia/Kolkata'), 500000., 0.) >= 0
