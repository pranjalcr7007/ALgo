import json

import pandas as pd

from nifty_strategy.sr_backtest import SR_COLUMNS
from scripts.backtest_full_system import CONFIG, DEFAULTS, MINUTE_RUNS, OCTOBER, PAPER, RUNS, counted_days, opens_from_minutes, prepare_symbol, signal_config, swing_streams, without_freak_opens
from scripts.backtest_qa_stretch import production_parameters

IST = 'Asia/Kolkata'


def config():
    production = production_parameters(CONFIG)
    return production, signal_config(production, production['initial_real_capital'])


def test_swing_rules_come_from_the_production_config():
    production, cfg = config()
    raw = json.loads(CONFIG.read_text())
    assert cfg.initial_cash == raw['initial_real_capital']
    assert cfg.risk_per_trade == raw['swing_risk_fraction_virtual']
    assert cfg.max_position_fraction == raw['swing_position_fraction_virtual']
    assert cfg.fundamental_screen == 'none'


def test_stock_with_too_many_missing_sessions_is_left_out(tmp_path):
    sessions = pd.bdate_range('2023-01-02', '2023-03-31')
    start = pd.Timestamp('2023-02-01', tz=IST)
    for name, missing in (('GOOD', 3), ('GAPS', 4)):
        folder = tmp_path/'stocks/minute'/name
        folder.mkdir(parents=True)
        days = sessions.delete(range(30, 30+missing))
        index = pd.DatetimeIndex([t for d in days for t in pd.date_range(f'{d.date()} 09:15', periods=375, freq='min', tz=IST)])
        frame = pd.DataFrame(dict(open=100., high=100.5, low=99.5, close=100., volume=10.), index=index)
        for month, part in frame.groupby(index.strftime('%Y-%m')):
            part.to_parquet(folder/f'{month}.parquet')
    job = lambda name: (tmp_path, name, tmp_path, start, '2023-03-31', sessions, config()[1], False, None, False)
    # Three gaps in 42 sessions also breach the 98% minute rule, so judge the session count on its own.
    assert prepare_symbol(job('GOOD'))['missing_sessions'] == 3
    bad = prepare_symbol(job('GAPS'))
    assert bad['missing_sessions'] == 4 and bad['status'] == 'excluded'
    assert prepare_symbol(job('ABSENT'))['status'] == 'excluded'


def test_stretched_entries_are_blocked_and_renamed_streams_keep_their_books(tmp_path):
    start = pd.Timestamp('2023-05-02 09:15', tz=IST)
    times = pd.date_range(start, periods=3, freq='min')
    for name, stretch in (('AAA', 1.5), ('BBB', 2.5)):
        frame = pd.DataFrame({c: 0. for c in SR_COLUMNS}, index=range(3))
        frame['timestamp'] = times
        for column in ('buy', 'sell', 'last'):
            frame[column] = False
        frame.loc[1, 'buy'] = True
        frame[SR_COLUMNS].to_parquet(tmp_path/f'{name}.parquet', index=False)
        pd.DataFrame(dict(timestamp=[times[1]], stretch=[stretch])).to_csv(tmp_path/f'stretch-{name}.csv', index=False)
        (tmp_path/f'levels-{name}.csv').write_text('')
    streams, books = swing_streams(tmp_path, ['AAA', 'BBB'], start.normalize(), start.normalize()+pd.Timedelta(days=1),
                                   config()[1], 2., {'AAA': '1:AAA', 'BBB': '0:BBB'})
    assert set(streams) == set(books) == {'1:AAA', '0:BBB'}
    buy = SR_COLUMNS.index('buy')
    assert [bool(r[buy]) for r in streams['1:AAA']] == [False, True, False]
    assert not any(r[buy] for r in streams['0:BBB'])


def test_short_day_levels_count_days_without_the_closing_minutes_and_restore_the_rule():
    from nifty_strategy import support_resistance
    from nifty_strategy.support_resistance import SRSettings, build_level_book
    from scripts.backtest_full_system import short_day_levels
    before = support_resistance.resample_closed
    days = pd.bdate_range('2026-01-05', periods=90)
    wave = [100+10*abs((i % 10)-5)/5 for i in range(90)]
    index = pd.DatetimeIndex([t for d in days for t in pd.date_range(f'{d.date()} 09:15', periods=360, freq='min', tz=IST)])
    price = pd.Series([p for p in wave for _ in range(360)], index=index)
    frame = pd.DataFrame(dict(open=price, high=price+.5, low=price-.5, close=price, volume=10.))
    assert not build_level_book(frame, SRSettings()).records()
    assert short_day_levels(frame, SRSettings()).records()
    assert support_resistance.resample_closed is before


def test_october_runs_repeat_the_saved_settings():
    assert OCTOBER['october_weekly'] == RUNS['october_settings']
    assert OCTOBER['october_monthly'] == {**RUNS['october_settings'], 'review': 'monthly'}
    assert not set(OCTOBER) & set(RUNS)


def test_only_days_with_300_minutes_count_towards_the_one_year_high():
    index = pd.DatetimeIndex([t for day, n in (('2026-08-03', 360), ('2026-08-04', 299), ('2026-08-05', 375))
                              for t in pd.date_range(f'{day} 09:15', periods=n, freq='min', tz=IST)])
    days = counted_days(pd.DataFrame(dict(open=1., high=2., low=.5, close=1., volume=1.), index=index))
    assert [str(d.date()) for d in days.index] == ['2026-08-03', '2026-08-05']


def test_paper_runs_use_only_known_options():
    assert all(set(v) <= {*DEFAULTS, 'cash_only_threshold'} for v in [*PAPER.values(), *MINUTE_RUNS.values()])


def test_freak_opens_are_held_near_the_closes_around_them():
    frame = pd.DataFrame(dict(open=[100., 86., 112., 100.5, 104.], close=[100., 99., 101., 102., 110.]))
    assert without_freak_opens(frame, .01).open.round(4).tolist() == [100., 98.01, 102.01, 100.5, 104.]
    crash = pd.DataFrame(dict(open=[100., 100.], high=[101., 130.], low=[99., 70.], close=[100., 98.]))
    assert without_freak_opens(crash, .01)[['low', 'high']].round(4).values.tolist() == [[99., 101.], [95.06, 103.]]


def test_minute_prices_replace_odd_opens_on_the_daily_scale():
    days = pd.to_datetime(['2024-01-01', '2024-01-02'])
    daily = pd.DataFrame(dict(open=[86., 50.], high=[101., 51.], low=[86., 49.], close=[100., 50.]), index=days)
    start = pd.Timestamp('2024-01-01 09:15', tz=IST).tz_convert('UTC')
    # Twice the daily scale, one odd first print of a single share, and a later trade outside the opening window.
    minutes = pd.DataFrame(dict(timestamp=[start, start+pd.Timedelta(minutes=5), start+pd.Timedelta(minutes=10), start+pd.Timedelta(minutes=300)],
        open=1., high=[172., 198., 202., 200.], low=[172., 198., 202., 200.], close=[172., 198., 202., 200.], volume=[0, 100, 300, 900]))
    out = opens_from_minutes(daily, minutes)
    assert out.iloc[0].round(4).to_dict() == dict(open=100.5, high=101., low=99., close=100.)
    assert out.iloc[1].to_dict() == daily.iloc[1].to_dict()
