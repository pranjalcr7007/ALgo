import json
from pathlib import Path

import pandas as pd
import pytest

from nifty_strategy.shared_etf import SharedETF
from scripts.backtest_qa_stretch import production_parameters, production_execution_frame


ROOT = Path(__file__).resolve().parents[1]


def test_backtest_reads_current_production_capital_without_old_defaults():
    config = production_parameters(ROOT/'config/rupeezy-production.json')
    assert config['initial_real_capital'] == 100000
    assert config['virtual_capital'] == 2000000
    assert config['etf_review_frequency'] == 'weekly'
    assert config['etf_cash_only_nav_threshold'] == 2000000


@pytest.mark.parametrize('key,value', [('etf_slots', 7), ('etf_exit_confirmations', 1),
    ('fundamental_mode', 'block_missing'), ('annual_interest_before_gst', .10),
    ('virtual_capital', -1), ('etf_stop_loss_pct', .10)])
def test_unsupported_policy_cannot_silently_approximate_production(tmp_path, key, value):
    config = json.loads((ROOT/'config/rupeezy-production.json').read_text())
    config[key] = value
    path = tmp_path/'config.json'
    path.write_text(json.dumps(config))
    with pytest.raises(ValueError):
        production_parameters(path)


def test_non_mtf_etf_keeps_rank_but_cannot_substitute_delivery_until_latch():
    days = pd.bdate_range('2024-01-01', periods=50)
    frames = {'A': pd.DataFrame(dict(open=100., close=100.), index=days)}
    etf = SharedETF(frames, pd.DataFrame(), days, leverage=5., margin_fractions={'A': 1.},
        mtf_eligible_only=True, cash_only_nav_threshold=2000000.)
    stamp = pd.Timestamp('2024-01-02 09:15', tz='Asia/Kolkata')
    pending = dict(targets=[dict(symbol='A', entry_gate=True, median_volume=1000000, close=100.)],
        signal=days[0])
    etf.pending = pending
    assert etf.entries(stamp, 100000., 0.) == 0
    assert etf.decisions[-1]['reason'] == 'MTF_unavailable_no_delivery_substitution'
    etf.pending = pending
    assert etf.entries(stamp, 2000000., 0.) < 0
    assert etf.positions['A']['cash_funded'] is True


def test_preparation_uses_only_prior_volume_and_expires_delayed_entry():
    index = pd.date_range('2024-01-02 09:15', periods=31, freq='min', tz='Asia/Kolkata')
    frame = pd.DataFrame(dict(open=100., high=100., low=100., close=100., volume=100.), index=index)
    frame.index.name = 'timestamp'
    frame.loc[index[-1], 'volume'] = 90000.
    frame = frame.drop(index[24])
    decisions = pd.DataFrame(dict(buy=[True, True], exit=False, atr=1.), index=index[[24, 30]])
    out = production_execution_frame(frame, decisions, pd.DatetimeIndex(['2024-01-02']))
    assert not out.loc[out.timestamp.eq(index[25]), 'buy'].iloc[0]
    assert out.loc[out.timestamp.eq(index[-1]), 'buy'].iloc[0]
    assert out.prior_volume.iloc[-1] == 100.


def test_production_holding_limit_exits_at_first_open_not_that_days_close():
    from tests.test_support_resistance import bar, book, config
    from nifty_strategy.sr_backtest import ExitPolicy, simulate_sr
    from nifty_strategy.support_resistance import SRSettings
    rows = [bar(f'{day.date()} 09:15', buy=i == 0, last=i == 10)
        for i, day in enumerate(pd.bdate_range('2025-01-01', periods=11))]
    cfg = config(initial_cash=2000, risk_per_trade=.024, max_position_fraction=.4,
        slippage_bps=0, fee_bps_per_side=0)
    mtf = dict(virtual_capital=20000, leverage=4, annual_rate=0, risk_fraction=.1,
        sizing_model='production_planned_stop', mtf_eligible_only=True)
    _, trades, _, _, _ = simulate_sr({'A': rows}, {'A': book()}, cfg, SRSettings(),
        ExitPolicy('support_only', support_exit=True), mtf=mtf, swing_margins={'A': .25})
    assert trades.exit_time.iloc[0] == rows[-1][0]
    assert trades.exit_reason.iloc[0] == 'max_holding'


def test_swing_unfunded_symbol_cannot_become_cash_trade_in_production():
    from tests.test_support_resistance import bar, book, config
    from nifty_strategy.sr_backtest import ExitPolicy, simulate_sr
    from nifty_strategy.support_resistance import SRSettings
    rows = [bar('2025-01-01 09:15', buy=True, last=True)]
    mtf = dict(virtual_capital=20000, leverage=4, annual_rate=0, risk_fraction=.1,
        sizing_model='production_planned_stop', mtf_eligible_only=True)
    summary, _, _, fills, _ = simulate_sr({'A': rows}, {'A': book()},
        config(initial_cash=2000), SRSettings(), ExitPolicy('support_only', support_exit=True),
        mtf=mtf, swing_margins={'A': 1.})
    assert fills.empty
    assert summary['rejected_entries'] == 1


def test_simultaneous_production_etf_buys_follow_symbol_priority_not_score_rank():
    days = pd.bdate_range('2024-01-01', periods=50)
    frames = {s: pd.DataFrame(dict(open=100., close=100.), index=days) for s in ('B', 'A')}
    etf = SharedETF(frames, pd.DataFrame(), days, leverage=5., margin_fractions={'A': .2, 'B': .2},
        mtf_eligible_only=True)
    etf.pending = dict(targets=[dict(symbol=s, entry_gate=True, median_volume=1000000, close=100.)
        for s in ('B', 'A')], signal=days[0])
    etf.entries(pd.Timestamp('2024-01-02 09:15', tz='Asia/Kolkata'), 100000., 0.)
    assert [row['symbol'] for row in etf.fills] == ['A', 'B']
