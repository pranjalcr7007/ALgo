import numpy as np
import pandas as pd

from nifty_strategy.mean_reversion import decisions, full_bars, potential_trade_rows


def prices():
    days = pd.bdate_range('2023-01-02', periods=80, tz='Asia/Kolkata')
    idx = pd.DatetimeIndex([d+pd.Timedelta(minutes=555+i) for d in days for i in range(375)])
    close = 100+np.sin(np.arange(len(idx))/100)*2+np.arange(len(idx))*.001
    return pd.DataFrame(dict(open=close, high=close+.2, low=close-.2, close=close, volume=1000.), index=idx)


def test_short_session_remainder_is_not_four_hours():
    bars = full_bars(prices(), 240)
    assert len(bars) == 80
    assert set(bars.index.strftime('%H:%M')) == {'13:15'}


def test_features_invariant_to_future_prices():
    frame = prices()
    cutoff = frame.index[375*60]
    full = decisions(frame).loc[lambda x: x.index <= cutoff]
    prefix = decisions(frame.loc[frame.index < cutoff])
    pd.testing.assert_frame_equal(full, prefix)
    assert ((full.stop_reference-full.close+4.5*full.atr).dropna().abs()<1e-9).all()


def test_potential_windows_keep_later_entries_and_end_marker():
    frame = pd.DataFrame(dict(buy=[False, True, False, True, False, False, False, True, False, False],
                              exit=[False, False, False, False, True, False, False, False, True, False]))
    assert potential_trade_rows(frame).tolist() == [1, 2, 3, 4, 7, 8, 9]


def test_atr_stop_and_opposite_band_exit_next_open():
    from nifty_strategy.config import Config
    from nifty_strategy.sr_backtest import ExitPolicy, simulate_sr
    from nifty_strategy.support_resistance import LevelBook, SRSettings
    idx = pd.date_range('2024-01-02 10:15', periods=3, freq='min', tz='Asia/Kolkata')
    rows = [(idx[0],100.,102.,99.,101.,100000.,True,False,2.,100000.,False,np.nan,np.nan,91.),
            (idx[1],103.,105.,102.,104.,100000.,False,True,2.,100000.,False,np.nan,np.nan,np.nan),
            (idx[2],104.,104.,104.,104.,100000.,False,False,2.,100000.,True,np.nan,np.nan,np.nan)]
    cfg = Config(fundamentals_enabled=False, fee_bps_per_side=0, slippage_bps=0,
                 trailing_stop_enabled=False, trend_exit=False, max_holding_sessions=1000000)
    _, trades, _, _, _ = simulate_sr({'A': rows}, {'A': LevelBook()}, cfg, SRSettings(), ExitPolicy('mr'), mean_reversion=True)
    assert trades.iloc[0].stop == 91.
    assert trades.iloc[0].exit_reason == 'opposite_bollinger_close'
    assert trades.iloc[0].exit_price == 103.
