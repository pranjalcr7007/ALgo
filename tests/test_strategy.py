from dataclasses import replace
import numpy as np
import pandas as pd
import pytest
from nifty_strategy.config import Config
from nifty_strategy.indicators import rma, ema
from nifty_strategy.strategy import validate_minutes, resample_closed, signals, fundamental_scores
from nifty_strategy.backtest import execution_frame, simulate
from nifty_strategy.alerts import AlertInbox


def minutes(days=5):
    idx = pd.DatetimeIndex([t for d in pd.bdate_range("2025-01-01", periods=days) for t in pd.date_range(f"{d.date()} 09:15", periods=375, freq="min", tz="Asia/Kolkata")])
    c = 100 + np.arange(len(idx))*.001 + np.sin(np.arange(len(idx))*.04)
    return pd.DataFrame({"open":c,"high":c+.2,"low":c-.2,"close":c,"volume":10000.}, index=idx.rename("timestamp"))


def test_session_anchor_closed_only_and_missing_bars():
    data = minutes(1)
    bars = resample_closed(data,60)
    assert bars.index[0] == pd.Timestamp("2025-01-01 10:15",tz="Asia/Kolkata")
    assert bars.index[-1].strftime("%H:%M") == "15:30"
    assert len(bars) == 7
    assert bars.volume.iloc[-1] == 150000
    assert len(resample_closed(data.iloc[:59],60)) == 0
    assert len(resample_closed(data.drop(data.index[30]),60)) == 6
    assert len(resample_closed(data,60, pd.Timestamp("2025-01-01 10:14",tz="Asia/Kolkata"))) == 0


def test_no_future_information_in_multitimeframe():
    data = minutes()
    cfg = Config(fundamentals_enabled=False, ema_period=3, supertrend_period=3, di_period=3)
    cutoff = data.index[1400]
    baseline = signals(data, cfg)
    changed = data.copy()
    changed.loc[changed.index >= cutoff, ["open","high","low","close"]] *= 2
    other = signals(changed,cfg)
    pd.testing.assert_frame_equal(baseline.loc[baseline.index <= cutoff], other.loc[other.index <= cutoff])
    partial = signals(data.loc[data.index < cutoff], cfg)
    pd.testing.assert_frame_equal(partial, baseline.loc[partial.index])
    early = baseline.loc[baseline.index < pd.Timestamp("2025-01-01 10:15",tz="Asia/Kolkata")]
    assert early.supertrend.isna().all()


def test_wilder_and_ema_seed_known_values():
    s = pd.Series([1.,2.,3.,4.,5.])
    assert rma(s,3).iloc[2] == 2
    assert rma(s,3).iloc[3] == pytest.approx(8/3)
    assert ema(s,3).iloc[2] == 2
    assert ema(s,3).iloc[3] == 3


def fundamental_row():
    return {"net_profit":10,"operating_cash_flow":20,"roa":2,"previous_roa":1,
            "unsecured_loans":1,"previous_unsecured_loans":2,"current_ratio":2,"previous_current_ratio":1,
            "gross_margin":2,"previous_gross_margin":1,"asset_turnover":2,"previous_asset_turnover":1,
            "shares":110,"previous_shares":100}


def test_fundamental_literal_and_no_dilution_rules():
    f = pd.DataFrame([fundamental_row()])
    assert fundamental_scores(f,Config()).iloc[0] == 9
    assert fundamental_scores(f,Config(shares_rule="no_dilution")).iloc[0] == 8
    f.loc[0,"roa"] = np.nan
    assert pd.isna(fundamental_scores(f,Config()).iloc[0])


def test_fundamentals_are_available_only_after_publication():
    data = minutes(2)
    pub = pd.Timestamp("2025-01-02 11:00",tz="Asia/Kolkata")
    f = pd.DataFrame([{**fundamental_row(), "published_at":pub}])
    out = signals(data,Config(),f)
    assert out.loc[out.index < pub,"score"].isna().all()
    assert out.loc[out.index >= pub,"score"].eq(9).all()
    with pytest.raises(ValueError, match="required"):
        signals(data,Config())


def test_quarterly_veto_is_opt_in_and_missing_symbol_passes():
    data = minutes(5)
    base = Config(fundamentals_enabled=False, ema_period=3, supertrend_period=3,
                  di_period=3, entry_rule_set="rsi_supertrend_turnover", min_turnover=0)
    technical = signals(data, base)
    gated = replace(base, fundamental_screen="profit_growth")
    with pytest.raises(ValueError, match="Quarterly records required"):
        signals(data, gated)
    missing = signals(data, gated, quarterly=pd.DataFrame())
    pd.testing.assert_series_equal(missing.buy, technical.buy)
    assert missing.entry_fundamental_status.eq("skipped_missing").all()
    with pytest.raises(ValueError, match="Unknown fundamental_screen"):
        Config(fundamental_screen="unknown")


def test_validation_rejects_duplicates_naive_and_invalid_ohlc():
    data = minutes(1)
    with pytest.raises(ValueError,match="Duplicate"):
        validate_minutes(pd.concat([data,data.iloc[:1]]))
    bad = data.copy()
    bad.index = bad.index.tz_localize(None)
    with pytest.raises(ValueError,match="timezone"):
        validate_minutes(bad)
    bad = data.copy()
    bad.iloc[0,bad.columns.get_loc("low")] = 1000
    with pytest.raises(ValueError,match="bounds"):
        validate_minutes(bad)


def test_decision_at_close_fills_next_open():
    data = minutes(1)
    ts = data.index[15]
    decisions = pd.DataFrame({"buy":[True],"exit":[False],"atr":[1.]}, index=[ts])
    execution = execution_frame(data, decisions)
    assert not execution.iloc[14].buy
    assert execution.iloc[15].buy
    assert execution.iloc[15].timestamp == ts


def bar(t, o=100, h=101, l=99, c=100, buy=False, exit=False, atr=2, prior_volume=100000, last=False):
    return (pd.Timestamp(t,tz="Asia/Kolkata"),o,h,l,c,100000,buy,exit,atr,prior_volume,last)


def sim_config(**kwargs):
    return Config(fundamentals_enabled=False, slippage_bps=0, fee_bps_per_side=0,
                  max_position_fraction=1, risk_per_trade=.01, **kwargs)


def test_stop_first_when_both_barriers_hit():
    rows = [bar("2025-01-01 10:15",h=110,l=90,buy=True,last=True)]
    summary,trades,_ = simulate({"A":rows},sim_config())
    assert trades.iloc[0].exit_reason == "stop"
    assert trades.iloc[0].exit_price == pytest.approx(102.3)
    assert summary["final_equity"] > 1000000


def test_gap_stop_fills_at_open_not_stop():
    rows = [bar("2025-01-01 10:15",buy=True),bar("2025-01-02 09:15",o=90,h=92,l=89,c=91,last=True)]
    _,trades,_ = simulate({"A":rows},sim_config())
    assert trades.iloc[0].exit_price == 90
    assert trades.iloc[0].exit_reason == "gap_stop"


def test_shared_capital_and_max_positions():
    a = [bar("2025-01-01 10:15",buy=True),bar("2025-01-01 10:16",last=True)]
    _,trades,curve = simulate({"A":a,"B":a},sim_config(max_positions=1))
    assert len(trades) == 1
    assert trades.iloc[0].symbol == "A"
    assert curve.cash.min() >= 0


def test_entry_sizes_do_not_use_future_volume_or_close():
    a = [bar("2025-01-01 10:15",buy=True,prior_volume=1000),bar("2025-01-01 10:16",last=True)]
    _,trades,_ = simulate({"A":a},sim_config())
    assert trades.iloc[0].quantity == 10


def test_max_holding_exits_at_close_of_later_observed_session():
    rows = [bar("2025-01-01 10:15", buy=True), bar("2025-01-02 10:15"),
            bar("2025-01-03 10:15"), bar("2025-01-04 10:15", last=True)]
    _, trades, _ = simulate({"A": rows}, sim_config(max_holding_sessions=2))
    assert trades.iloc[0].exit_reason == "max_holding"
    assert trades.iloc[0].exit_time == pd.Timestamp("2025-01-03 10:16", tz="Asia/Kolkata")


def test_disabled_barriers_leave_trade_for_fixed_horizon_exit():
    rows = [bar("2025-01-01 10:15", h=120, l=80, buy=True),
            bar("2025-01-02 10:15", h=120, l=80, last=True)]
    cfg = sim_config(max_holding_sessions=1, stop_loss_enabled=False,
                     target_enabled=False, trailing_stop_enabled=False)
    _, trades, _ = simulate({"A": rows}, cfg)
    assert trades.iloc[0].exit_reason == "max_holding"
    assert trades.iloc[0].exit_price == 100


def test_rsi_supertrend_turnover_entry_honors_configured_supertrend_gate():
    data = minutes(8)
    cfg = Config(entry_rule_set="rsi_supertrend_turnover", fundamentals_enabled=False,
                 supertrend_period=3, rsi_period=3, min_turnover=0)
    out = signals(data, cfg)
    expected = (out.cross & out.rsi.between(55, 70, inclusive="both") &
                out.turnover.gt(0) & out.supertrend.gt(0) & out.entry_calendar_ok)
    pd.testing.assert_series_equal(out.buy, expected, check_names=False)

    bullish = signals(data, replace(cfg, supertrend_filter="bullish"))
    expected_bullish = (bullish.cross & bullish.rsi.between(55, 70, inclusive="both") &
                        bullish.turnover.gt(0) & bullish.direction.eq(1) & bullish.entry_calendar_ok)
    pd.testing.assert_series_equal(bullish.buy, expected_bullish, check_names=False)


def test_weekday_entry_gate_blocks_special_weekend_sessions():
    data = minutes(8)
    last_session = data.loc[data.index.date == data.index[-1].date()].copy()
    last_session.index += pd.Timedelta(days=1)
    data = pd.concat([data, last_session]).sort_index()
    cfg = Config(entry_rule_set="rsi_supertrend_turnover", fundamentals_enabled=False,
                 supertrend_period=3, rsi_period=3, min_turnover=0,
                 weekday_entries_only=True)
    gated = signals(data, cfg)
    weekend = gated.index.dayofweek >= 5
    assert weekend.any()
    assert not gated.loc[weekend, "entry_calendar_ok"].any()
    assert not gated.loc[weekend, "buy"].any()
    assert signals(data, replace(cfg, weekday_entries_only=False)).entry_calendar_ok.all()


def test_dedup_is_persistent_and_config_specific(tmp_path):
    path = tmp_path/"alerts.sqlite"
    timestamp = pd.Timestamp("2025-01-01",tz="UTC")
    inbox = AlertInbox(path)
    assert inbox.add("A",timestamp,"v1",{})
    inbox.close()
    inbox = AlertInbox(path)
    assert not inbox.add("A",timestamp,"v1",{})
    assert inbox.add("A",timestamp,"v2",{})
    inbox.close()


def test_config_rejects_invalid_arguments():
    with pytest.raises(ValueError):
        Config(supertrend_period=0)
    with pytest.raises(ValueError):
        Config(risk_per_trade=2)
    with pytest.raises(ValueError, match="trend_exit_condition"):
        Config(trend_exit_condition="future_news")


@pytest.mark.parametrize('kwargs', [dict(min_adx=-1), dict(min_adx=float('nan')),
                                  dict(min_di_gap=101), dict(min_signal_close_location=1.1),
                                  dict(require_rising_ema='true'), dict(weekday_entries_only='true')])
def test_entry_config_bounds(kwargs):
    with pytest.raises(ValueError):
        Config(**kwargs)


def test_entry_quality_filters_and_closed_bar_causality():
    data = minutes(8)
    cfg = Config(fundamentals_enabled=False, ema_period=3, supertrend_period=3, di_period=3,
                 min_adx=20, min_di_gap=5, require_rising_ema=True, min_signal_close_location=.7)
    out = signals(data, cfg)
    baseline = signals(data, replace(cfg, min_adx=0, min_di_gap=0,
                                     require_rising_ema=False, min_signal_close_location=0))
    assert baseline.entry_quality_ok.all()
    assert out.entry_quality_ok.any()
    assert (~out.entry_quality_ok).any()
    assert not (out.buy & ~baseline.buy).any()
    pd.testing.assert_series_equal(out['exit'], baseline['exit'])
    for flag in ['entry_adx_ok', 'entry_di_gap_ok', 'entry_ema_slope_ok', 'entry_close_location_ok']:
        assert not out.loc[~out[flag], 'buy'].any()
    cutoff = data.index[2100]
    partial = signals(data.loc[data.index < cutoff], cfg)
    pd.testing.assert_frame_equal(partial, out.loc[partial.index])


def test_configurable_condition_exits_use_only_closed_signal_data():
    data = minutes(8)
    base = Config(fundamentals_enabled=False, ema_period=3, supertrend_period=3,
                  di_period=3, rsi_period=3, trend_exit=True)
    hourly = signals(data, base)
    fast = signals(data, replace(base, trend_exit_condition="signal_close_below_supertrend"))
    rsi_exit = signals(data, replace(base, trend_exit_condition="rsi_below_50"))
    pd.testing.assert_series_equal(hourly.exit, hourly.trend_close.lt(hourly.supertrend), check_names=False)
    pd.testing.assert_series_equal(fast.exit, fast.close.lt(fast.supertrend), check_names=False)
    pd.testing.assert_series_equal(rsi_exit.exit, rsi_exit.rsi.lt(50), check_names=False)


def test_adx_known_monotonic_trend():
    from nifty_strategy.indicators import trend_indicators
    bars = pd.DataFrame({'high': np.arange(1., 31.)+1, 'low': np.arange(1., 31.)-1,
                         'close': np.arange(1., 31.), 'volume': 1000.})
    result = trend_indicators(bars, Config(di_period=3, supertrend_period=3, ema_period=3))
    assert result.adx.iloc[:4].isna().all()
    assert result.adx.iloc[4:].eq(100).all()


@pytest.mark.parametrize('period', [-1, 1.5, True])
def test_donchian_period_validation(period):
    with pytest.raises(ValueError, match='donchian'):
        Config(donchian_entry_period=period)


def test_donchian_excludes_current_bar_and_requires_full_history():
    data = minutes(2)
    cfg = Config(fundamentals_enabled=False, donchian_entry_period=3)
    out = signals(data, cfg)
    bars = resample_closed(data, cfg.signal_minutes)
    assert out.donchian_entry_high.iloc[:3].isna().all()
    assert not out.entry_donchian_ok.iloc[:3].any()
    assert out.donchian_entry_high.iloc[3] == bars.high.iloc[:3].max()
    changed = data.copy()
    changed.loc[changed.index[45:60], 'high'] = 1000
    other = signals(changed, cfg)
    assert other.donchian_entry_high.iloc[3] == out.donchian_entry_high.iloc[3]
    assert other.donchian_entry_high.iloc[4] == 1000
    cutoff = data.index[500]
    partial = signals(data.loc[data.index < cutoff], cfg)
    pd.testing.assert_frame_equal(partial, out.loc[partial.index])
    baseline = signals(data, replace(cfg, donchian_entry_period=0))
    assert baseline.entry_donchian_ok.all()
    assert not (out.buy & ~baseline.buy).any()
    pd.testing.assert_series_equal(out['exit'], baseline['exit'])


def test_51_week_high_cross_uses_completed_weeks_only_and_is_causal():
    data = minutes(260)
    cfg = Config(fundamentals_enabled=False, previous_51_week_high=True)
    out = signals(data, cfg)
    baseline = signals(data, replace(cfg, previous_51_week_high=False))
    assert out.previous_51_week_high.isna().any()
    valid = out.previous_51_week_high.notna()
    assert valid.any()
    assert not out.loc[~valid, 'entry_51_week_high_ok'].any()
    assert not (out.buy & ~baseline.buy).any()
    assert not out.loc[out.buy, 'entry_51_week_high_ok'].eq(False).any()
    cutoff = data.index[80_000]
    partial = signals(data.loc[data.index < cutoff], cfg)
    pd.testing.assert_frame_equal(partial, out.loc[partial.index])


def test_51_week_high_requires_a_cross_not_an_already_broken_level():
    data = minutes(260)
    cfg = Config(fundamentals_enabled=False, previous_51_week_high=True)
    out = signals(data, cfg)
    candidate = out.loc[out.previous_51_week_high.notna()].index[0]
    altered = data.copy()
    loc = altered.index.get_loc(candidate)
    # Above the reference on both consecutive signal bars means no fresh cross.
    altered.loc[altered.index[loc-30:loc], ['open', 'high', 'low', 'close']] = 1_000_000
    changed = signals(altered, cfg)
    assert not changed.loc[candidate, 'entry_51_week_high_ok']
