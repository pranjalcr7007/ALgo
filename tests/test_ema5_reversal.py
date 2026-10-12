from dataclasses import replace

import pandas as pd

from nifty_strategy.ema5_reversal import ema5_rows
from nifty_strategy.sr_backtest import ExitPolicy, SR_COLUMNS, simulate_sr
from nifty_strategy.support_resistance import LevelBook, SRSettings
from tests.test_momentum import cfg, minute, stamp


def run(rows):
    return simulate_sr({'A': rows}, {'A': LevelBook()}, replace(cfg(), max_volume_participation=1),
                       SRSettings(), ExitPolicy('ema5'),
                       momentum={'partial_fraction': .5, 'breakeven_gain': .1, 'ema5': True})


def test_entry_trigger_not_minute_open_and_three_r_target():
    rows = [(*minute('2025-08-01 09:30', o=99, h=101, l=98.5, c=100, buy=True), 100, 98),
            (*minute('2025-08-01 09:31', o=101, h=107, l=100, c=106, last=True), 100, 98)]
    _, trades, _, fills, _ = run(rows)
    assert fills.iloc[0].price == 100
    assert trades.iloc[0].exit_price == 106
    assert trades.iloc[0].exit_reason == 'target'
    assert len(fills) == 2


def test_alert_low_stop_first_on_ambiguous_trigger_minute():
    _, trades, _, _, _ = run([(*minute('2025-08-01 09:30', o=99, h=108, l=97, buy=True, last=True), 100, 98)])
    assert trades.iloc[0].exit_price == 98
    assert trades.iloc[0].exit_reason == 'stop'


def test_intraday_squareoff():
    rows = [(*minute('2025-08-01 09:30', buy=True), 100, 98),
            (*minute('2025-08-01 15:20', last=True), 100, 98)]
    _, trades, _, _, _ = run(rows)
    assert trades.iloc[0].exit_reason == 'intraday_square_off'


def test_max_four_filled_entries_each_day():
    rows = []
    for n in range(6):
        t = stamp('2025-08-01 09:30')+pd.Timedelta(minutes=n)
        rows.append((*minute(str(t.tz_localize(None)), o=100, h=101, l=97, buy=True, last=n==5), 100, 98))
    summary, trades, _, _, _ = run(rows)
    assert summary['trades'] == 4
    assert summary['rejected_entries'] == 2


def test_alert_available_only_after_close_and_one_attempt(tmp_path):
    rows = [minute('2025-08-01 09:29', h=102), minute('2025-08-01 09:30', h=102),
            minute('2025-08-01 09:31', h=102, last=True)]
    path = tmp_path/'bars.parquet'
    pd.DataFrame(rows, columns=SR_COLUMNS).to_parquet(path, index=False)
    events = pd.DataFrame(dict(alert=True, trigger=101., stop=99., ema5=103., close=100., volume=1000.),
                          index=[stamp('2025-08-01 09:30')])
    result = list(ema5_rows(path, events, stamp('2025-08-01'), stamp('2025-08-02')))
    assert [r[6] for r in result] == [False, True, False]


def test_alert_does_not_carry_overnight(tmp_path):
    path = tmp_path/'bars.parquet'
    pd.DataFrame([minute('2025-08-04 09:15', h=105, last=True)], columns=SR_COLUMNS).to_parquet(path, index=False)
    events = pd.DataFrame(dict(alert=True, trigger=101., stop=99., ema5=103., close=100., volume=1000.),
                          index=[stamp('2025-08-01 15:30')])
    assert not next(ema5_rows(path, events, stamp('2025-08-04'), stamp('2025-08-05')))[6]
