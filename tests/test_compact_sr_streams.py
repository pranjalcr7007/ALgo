import numpy as np
import pandas as pd
import pytest

from nifty_strategy.config import Config
from nifty_strategy.shared_etf import SharedETF
from nifty_strategy.sr_backtest import SR_COLUMNS, ExitPolicy, simulate_sr
from nifty_strategy.support_resistance import LevelBook, SRSettings
from nifty_strategy.zerodha_costs import ZerodhaCosts
from scripts.compact_sr_streams import retained_rows, add_timeline, clock_rows
from scripts.research_sr_exits import parquet_rows


@pytest.mark.parametrize('with_etf', [False, True])
def test_compact_replay_matches_full_portfolio(tmp_path, with_etf):
    days = pd.bdate_range('2021-01-01', periods=20)
    start = days[0].tz_localize('Asia/Kolkata')
    end = (days[-1]+pd.Timedelta(days=1)).tz_localize('Asia/Kolkata')
    timeline = np.zeros(int((end-start)/pd.Timedelta(minutes=1)), dtype=bool)
    paths, schedules = {}, {}
    for symbol in ('ABC', 'DEF'):
        included = days.delete(4) if symbol == 'DEF' else days
        timestamps = pd.DatetimeIndex([pd.Timestamp(f'{d.date()} 09:15', tz='Asia/Kolkata')+
                                      pd.Timedelta(minutes=m) for d in included for m in range(20)])
        frame = pd.DataFrame({'timestamp': timestamps, 'open': 100., 'high': 100.1, 'low': 99.9,
                              'close': 100., 'volume': 1000000., 'buy': False, 'exit': False,
                              'atr': 1., 'prior_volume': 1000000., 'last': False,
                              'hour_close': np.nan, 'hour_low_pivot': np.nan})
        for day in (1, 3, 12):
            frame.loc[frame.timestamp.eq(pd.Timestamp(f'{days[day].date()} 09:18', tz='Asia/Kolkata')), 'buy'] = True
        # A gap after the final candidate exercises stop and funded-loan accounting.
        shock = frame.timestamp.dt.date == days[13].date()
        frame.loc[shock, ['open', 'high', 'low', 'close']] *= .85
        frame.loc[len(frame)-1, 'last'] = True
        path = tmp_path/f'{symbol}.parquet'
        frame[SR_COLUMNS].to_parquet(path, index=False, row_group_size=23)
        paths[symbol] = path
        schedules[symbol] = retained_rows(frame[['timestamp', 'buy']], 2)
        assert len(schedules[symbol]) < len(frame)
        add_timeline(timeline, frame.timestamp, start)
    bounds = [pd.Timestamp(f'{d.date()} {t}', tz='Asia/Kolkata') for d in days for t in ('09:15', '15:29')]
    add_timeline(timeline, bounds, start)

    def replay(compact):
        streams = {s: parquet_rows(p, start, end, 8, schedules[s] if compact else None) for s, p in paths.items()}
        streams['__ETF_CLOCK__'] = clock_rows(timeline, start)
        margins = {'ABC': .2, 'DEF': .2, 'ETF': .2}
        broker = ZerodhaCosts(set(margins), margins)
        shared = None
        if with_etf:
            daily = pd.DataFrame({'open': 100., 'close': 100.}, index=days)
            scores = pd.DataFrame([dict(signal_date=str(days[0].date()), target=True, rank=1,
                                        symbol='ETF', entry_gate=True, median_volume=1000000, close=100.)])
            shared = SharedETF({'ETF': daily}, scores, days, leverage=5.,
                               margin_fractions={'ETF': .2}, broker=broker)
            shared.pending = dict(exits=[], targets=[dict(symbol='ETF', entry_gate=True, median_volume=1000000, close=100.)],
                                  signal=days[0]-pd.Timedelta(days=1))
        cfg = Config(initial_cash=500000., risk_per_trade=.024, max_position_fraction=.4,
                     max_holding_sessions=2, stop_loss_pct=.06, target_pct=.06,
                     stop_loss_enabled=True, target_enabled=True, trailing_stop_enabled=False, trend_exit=False)
        result = simulate_sr(streams, {s: LevelBook({}) for s in paths}, cfg, SRSettings(),
                             ExitPolicy('support_only', support_exit=True),
                             mtf=dict(virtual_capital=50000000., leverage=5., annual_rate=None, risk_fraction=.1),
                             shared=shared, broker=broker, swing_margins={'ABC': .2, 'DEF': .2})
        return result, pd.DataFrame(broker.items), pd.DataFrame(shared.trades if shared else [])

    full, full_charges, full_etf = replay(False)
    compact, charges, etf = replay(True)
    assert compact[0] == full[0]
    for reference, actual in zip(full[1:], compact[1:]):
        pd.testing.assert_frame_equal(actual, reference)
    pd.testing.assert_frame_equal(charges, full_charges)
    pd.testing.assert_frame_equal(etf, full_etf)


def test_compaction_requires_fixed_positive_holding_cap():
    with pytest.raises(ValueError, match='positive fixed'):
        retained_rows(pd.DataFrame(), 0)
