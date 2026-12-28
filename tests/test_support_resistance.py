from dataclasses import replace

import numpy as np
import pandas as pd
import pytest

from nifty_strategy.backtest import simulate
from nifty_strategy.config import Config
from nifty_strategy.sr_backtest import POLICIES, simulate_sr, validate_baseline
from nifty_strategy.support_resistance import (
    LevelBook, SRSettings, Zone, add_hourly_features, bounded_clusters,
    build_level_book, confirmed_pivots, reaction_episodes,
)


def ts(value):
    return pd.Timestamp(value, tz="Asia/Kolkata")


def bar(t, o=100., h=101., l=99., c=100., buy=False, last=False, hour=np.nan, pivot=np.nan):
    return (ts(t), o, h, l, c, 100000., buy, False, 2., 100000., last, hour, pivot)


def config(**kwargs):
    return Config(fundamentals_enabled=False, stop_loss_pct=.06, target_pct=.06,
                  trailing_stop_enabled=False, trend_exit=False, max_holding_sessions=10,
                  **kwargs)


def zone(side, lower, upper, invalid=None):
    return Zone(side, side, lower, upper, 2., ts("2024-12-31 15:30"), invalid, 2,
                ts("2024-12-30 15:30"), (), ())


def book(support=None, resistance=None):
    return LevelBook({ts("2024-12-31 15:30"): [z for z in (support, resistance) if z]})


def run(rows, name="hybrid_a", levels=None, cfg=None, settings=None):
    return simulate_sr({"A": rows}, {"A": levels or book()}, cfg or config(slippage_bps=0, fee_bps_per_side=0),
                       settings or SRSettings(), next(p for p in POLICIES if p.name == name))


def test_baseline_matches_existing_shared_cash_simulator():
    streams = {
        "A": [bar("2025-01-01 10:15", buy=True), bar("2025-01-02 09:15", o=90, h=92, l=89, c=91, last=True)],
        "B": [bar("2025-01-01 10:15", buy=True), bar("2025-01-02 09:15", h=109, last=True)],
    }
    cfg = config()
    expected, old_trades, old_curve = simulate({s: [r[:11] for r in rows] for s, rows in streams.items()}, cfg)
    actual, trades, curve, _, _ = simulate_sr(streams, {"A": book(), "B": book()}, cfg, SRSettings(), POLICIES[0])
    for field in expected:
        if isinstance(expected[field], (float, int)):
            assert actual[field] == pytest.approx(expected[field])
        else:
            assert actual[field] == expected[field]
    pd.testing.assert_frame_equal(curve, old_curve)
    assert trades.pnl.tolist() == old_trades.pnl.tolist()


def test_mtf_aggregate_stop_risk_limits_virtual_sizing():
    cfg = config(initial_cash=2000, risk_per_trade=.024, max_position_fraction=.4,
                 slippage_bps=0, fee_bps_per_side=0)
    mtf = dict(virtual_capital=20000, leverage=4, annual_rate=.10, risk_fraction=.10)
    rows = [bar('2025-01-03 10:15', buy=True), bar('2025-01-03 10:16', last=True)]
    summary, trades, _, fills, _ = simulate_sr({'A': rows}, {'A': book()}, cfg, SRSettings(), POLICIES[1], mtf=mtf)
    assert fills.iloc[0].quantity == 33
    assert trades.initial_risk.sum() <= 200
    assert summary['final_equity'] == 2000


def test_mtf_charges_calendar_weekend_debt_and_liquidates_margin_breach():
    cfg = config(initial_cash=2000, risk_per_trade=.024, max_position_fraction=.4,
                 slippage_bps=0, fee_bps_per_side=0)
    mtf = dict(virtual_capital=20000, leverage=4, annual_rate=.10, risk_fraction=1)
    rows = [bar('2025-01-03 10:15', buy=True), bar('2025-01-06 09:15', last=True)]
    summary, _, _, fills, audit = simulate_sr({'A': rows}, {'A': book()}, cfg, SRSettings(), POLICIES[1], mtf=mtf)
    expected = 6000*((1+.10/365)**3-1)
    assert summary['interest_paid'] == pytest.approx(expected)
    assert fills.iloc[0].quantity == 80
    assert fills.iloc[-1].reason == 'mtf_margin_liquidation'
    assert summary['margin_liquidations'] == 1
    assert summary['final_equity'] == pytest.approx(2000-expected)
    kept, _, _, fills, _ = simulate_sr({'A': rows}, {'A': book()}, cfg, SRSettings(), POLICIES[1], mtf=dict(mtf, forced_sale_level=0.))
    assert kept['margin_liquidations'] == 0 and fills.iloc[-1].reason == 'end_of_data'


def test_mtf_entry_leverage_accounts_for_slippage_loss():
    cfg = config(initial_cash=1000, risk_per_trade=.5, max_position_fraction=.4,
                 slippage_bps=50, fee_bps_per_side=0, max_volume_participation=1)
    mtf = dict(virtual_capital=20000, leverage=4, annual_rate=0, risk_fraction=1)
    rows = [bar('2025-01-03 10:15', o=1, h=1, l=1, c=1, buy=True),
            bar('2025-01-03 10:16', o=1, h=1, l=1, c=1, last=True)]
    summary, _, _, fills, _ = simulate_sr({'A': rows}, {'A': book()}, cfg, SRSettings(), POLICIES[1], mtf=mtf)
    assert fills.iloc[0].quantity == 3921
    assert summary['peak_gross_exposure'] <= 4


def test_mtf_two_percent_stop_exits_on_intrabar_touch():
    cfg = replace(config(initial_cash=2000, slippage_bps=0, fee_bps_per_side=0,
                         risk_per_trade=.024, max_position_fraction=.4), stop_loss_pct=.02)
    mtf = dict(virtual_capital=20000, leverage=4, annual_rate=.10, risk_fraction=.10)
    rows = [bar('2025-01-03 10:15', buy=True),
            bar('2025-01-03 10:16', o=100, h=100, l=97, c=99, last=True)]
    summary, trades, _, _, _ = simulate_sr({'A': rows}, {'A': book()}, cfg, SRSettings(), POLICIES[1], mtf=mtf)
    assert trades.iloc[0].exit_reason == 'stop'
    assert trades.iloc[0].exit_price == 98
    assert trades.iloc[0].target == 106
    assert summary['interest_paid'] == 0


def test_stop_first_even_when_resistance_and_target_touched():
    rows = [bar("2025-01-01 10:15", h=108, l=90, buy=True, last=True)]
    for policy in ("hybrid_a", "runner_b"):
        _, trades, _, fills, _ = run(rows, policy, book(resistance=zone("resistance", 104.5, 105.5)))
        assert trades.iloc[0].exit_price == 94
        assert len(fills) == 2


def test_support_break_fills_next_open_but_cannot_override_gap_stop():
    levels = book(support=zone("support", 97, 98))
    rows = [bar("2025-01-01 10:15", buy=True),
            bar("2025-01-01 11:15", o=96, h=97, l=95, c=96, hour=96.5, last=True)]
    _, trades, _, _, _ = run(rows, levels=levels)
    assert trades.iloc[0].exit_reason == "support_break"
    assert trades.iloc[0].exit_price == 96
    rows[-1] = bar("2025-01-02 09:15", o=90, h=92, l=89, c=91, hour=96.5, last=True)
    assert run(rows, levels=levels)[1].iloc[0].exit_reason == "gap_stop"


def test_resistance_front_exit_and_no_zone_fallback():
    rows = [bar("2025-01-01 10:15", buy=True), bar("2025-01-01 10:16", h=105, last=True)]
    assert run(rows, levels=book(resistance=zone("resistance", 104.5, 105.5)))[1].iloc[0].exit_price == 104.3
    assert run(rows)[1].iloc[0].exit_reason == "end_of_data"


def test_runner_cannot_cancel_target_using_later_confirmation():
    rows = [bar("2025-01-01 10:15", buy=True),
            bar("2025-01-01 10:16", h=107),
            bar("2025-01-01 11:15", o=107, h=108, l=106, c=107, hour=107, last=True)]
    _, trades, _, fills, _ = run(rows, "runner_b", book(resistance=zone("resistance", 104.5, 105.5)))
    assert fills.reason.tolist() == ["entry", "resistance_partial", "target"]
    assert trades.iloc[0].exit_time == ts("2025-01-01 10:17")


def test_partial_stop_raise_is_not_applied_to_same_bar_low():
    rows = [bar("2025-01-01 10:15", buy=True),
            bar("2025-01-01 10:16", h=105, l=99, c=104),
            bar("2025-01-01 10:17", o=99, h=100, l=98, c=99, last=True)]
    _, _, _, fills, _ = run(rows, "runner_b", book(resistance=zone("resistance", 104.5, 105.5)))
    assert fills.iloc[-1].reason == "gap_stop"
    assert fills.iloc[-1].price == 99
    assert fills.iloc[-1].timestamp == ts("2025-01-01 10:17")


def test_confirmed_breakout_can_run_without_overhead_zone():
    rows = [bar("2025-01-01 10:15", buy=True),
            bar("2025-01-01 10:16", h=105, l=101, c=104),
            bar("2025-01-01 11:15", o=105.8, h=107, l=105, c=106, hour=105.8),
            bar("2025-01-02 09:15", o=109, h=110, l=108, c=110, last=True)]
    _, trades, _, fills, audit = run(rows, "runner_b", book(resistance=zone("resistance", 104.5, 105.5)))
    assert "breakout_confirmed" in audit.event.tolist()
    assert trades.iloc[0].runner_active
    assert fills.iloc[-1].price == 110
    assert fills.iloc[-1].reason == "end_of_data"


def test_unconfirmed_runner_cannot_carry_overnight():
    rows = [bar("2025-01-01 14:15", buy=True),
            bar("2025-01-01 15:29", h=105, l=101, c=104),
            bar("2025-01-02 09:15", last=True)]
    _, trades, _, _, _ = run(rows, "runner_b", book(resistance=zone("resistance", 104.5, 105.5)))
    assert trades.iloc[0].exit_reason == "confirmation_timeout"
    assert trades.iloc[0].exit_time == ts("2025-01-01 15:30")


def test_rejection_after_partial_exits_remainder():
    rows = [bar("2025-01-01 10:15", buy=True),
            bar("2025-01-01 10:16", h=105, l=101, c=104),
            bar("2025-01-01 11:15", o=104, h=105, l=103, c=104, hour=104.2, last=True)]
    assert run(rows, "runner_b", book(resistance=zone("resistance", 104.5, 105.5)))[1].iloc[0].exit_reason == "resistance_rejection"


def test_only_confirmed_pivots_and_strict_plateaus():
    idx = pd.date_range("2025-01-01 15:30", periods=7, tz="Asia/Kolkata")
    bars = pd.DataFrame({"low": [5, 4, 1, 3, 4, 4, 4], "high": [6, 5, 2, 4, 5, 5, 5]}, index=idx)
    assert confirmed_pivots(bars.iloc[:4]) == []
    pivots = confirmed_pivots(bars)
    assert len(pivots) == 1
    assert pivots[0]["available_at"] == idx[4]
    assert pivots[0]["pivot_time"] == idx[2]


def test_clusters_cannot_chain_and_future_zones_are_unavailable():
    pivots = [{"price": p, "position": i} for i, p in enumerate([100, 100.4, 100.8])]
    assert list(map(len, bounded_clusters(pivots, .5))) == [2, 1]
    levels = book(support=zone("support", 97, 98, ts("2025-01-02 11:15")))
    assert levels.at(ts("2024-12-30 10:15")) == []
    assert len(levels.at(ts("2025-01-02 11:14"))) == 1
    assert levels.at(ts("2025-01-02 11:15")) == []


def synthetic_minutes(days=40):
    idx = pd.DatetimeIndex([t for d in pd.bdate_range("2024-10-01", periods=days)
                            for t in pd.date_range(f"{d.date()} 09:15", periods=375, freq="min", tz="Asia/Kolkata")])
    n = np.arange(len(idx))
    price = 100 + 5*np.sin(n/375*2*np.pi/8)
    return pd.DataFrame({"open": price, "high": price+.1, "low": price-.1,
                         "close": price, "volume": 10000.}, index=idx.rename("timestamp"))


def test_level_selection_is_invariant_to_future_prices():
    minutes = synthetic_minutes()
    cutoff = minutes.index[30*375]
    settings = SRSettings(atr_period=3, reaction_atr=.3)
    full = build_level_book(minutes, settings)
    prefix = build_level_book(minutes.loc[minutes.index < cutoff], settings)
    assert full.records(), "Fixture must exercise nonempty level discovery"
    for stamp in prefix.times:
        for side in ("support", "resistance"):
            left = [(z.zone_id, z.lower, z.upper, z.reactions) for z in full.at(stamp, side)]
            right = [(z.zone_id, z.lower, z.upper, z.reactions) for z in prefix.at(stamp, side)]
            assert left == right


def test_hourly_values_available_only_after_close():
    from nifty_strategy.backtest import execution_frame
    data = synthetic_minutes(1)
    decisions = pd.DataFrame({"buy": [], "exit": [], "atr": []}, index=data.index[:0])
    frame = add_hourly_features(execution_frame(data, decisions), data)
    assert frame.hour_close.iloc[:60].isna().all()
    assert frame.hour_close.iloc[60] == data.close.iloc[59]


def test_refuse_incompatible_baseline_and_settings():
    for cfg in (replace(config(), stop_loss_pct=.075), replace(config(), trailing_stop_enabled=True)):
        with pytest.raises(ValueError):
            validate_baseline(cfg)
    with pytest.raises(ValueError):
        SRSettings(zone_width=float("nan"))


def test_partial_fees_and_quantity_reconcile_to_cash():
    rows = [bar("2025-01-01 10:15", buy=True),
            bar("2025-01-01 10:16", h=105, l=101, c=104),
            bar("2025-01-01 11:15", o=104, h=105, l=103, c=104, hour=104.2, last=True)]
    cfg = config()
    summary, trades, _, fills, _ = run(rows, "runner_b", book(resistance=zone("resistance", 104.5, 105.5)), cfg)
    buys, sells = fills.loc[fills.side.eq("buy")], fills.loc[fills.side.eq("sell")]
    assert buys.quantity.sum() == sells.quantity.sum()
    net = (sells.quantity*sells.price-sells.fees).sum()-(buys.quantity*buys.price+buys.fees).sum()
    assert trades.pnl.sum() == pytest.approx(net)
    assert summary["final_equity"] == pytest.approx(cfg.initial_cash+net)
    assert trades.fees.sum() == pytest.approx(fills.fees.sum())


def test_single_share_partial_closes_without_zero_quantity_runner():
    rows = [bar("2025-01-01 10:15", buy=True), bar("2025-01-01 10:16", h=105, last=True)]
    cfg = config(initial_cash=1500, slippage_bps=0, fee_bps_per_side=0)
    _, trades, _, fills, _ = run(rows, "runner_b", book(resistance=zone("resistance", 104.5, 105.5)), cfg)
    assert trades.iloc[0].quantity == 1
    assert fills.iloc[-1].reason == "resistance_partial"
    assert (fills.quantity > 0).all()


def test_nearer_unsuitable_resistance_is_not_skipped():
    levels = LevelBook({ts("2024-12-31 15:30"): [zone("resistance", 101, 102), zone("resistance", 104.5, 105.5)]})
    rows = [bar("2025-01-01 10:15", buy=True), bar("2025-01-01 10:16", h=107, last=True)]
    assert run(rows, levels=levels)[1].iloc[0].exit_price == 106


def test_actual_breakout_selects_next_zone_and_structural_stop():
    levels = LevelBook({ts("2024-12-31 15:30"): [zone("resistance", 104.5, 105.5), zone("resistance", 109.5, 110.5)]})
    rows = [bar("2025-01-01 10:15", buy=True), bar("2025-01-01 10:16", h=105, l=101, c=104),
            bar("2025-01-01 11:15", o=105.8, h=107, l=105, c=106, hour=105.8),
            bar("2025-01-01 11:16", o=106, h=110, l=105, c=109, last=True)]
    _, _, _, fills, _ = run(rows, "runner_b", levels)
    assert fills.iloc[-1].price == 109.3


def test_confirmation_timeout_at_deadline_and_holding_cap():
    levels = book(resistance=zone("resistance", 104.5, 105.5))
    rows = [bar("2025-01-01 10:15", buy=True), bar("2025-01-01 10:16", h=105, l=101, c=104),
            bar("2025-01-01 12:17", o=104, h=105, l=103, c=104, last=True)]
    assert run(rows, "runner_b", levels)[1].iloc[0].exit_reason == "confirmation_timeout"
    rows = [bar("2025-01-01 10:15", buy=True), bar("2025-01-02 15:29"),
            bar("2025-01-03 09:15", last=True)]
    result = run(rows, cfg=replace(config(), max_holding_sessions=1))[1]
    assert result.iloc[0].exit_reason == "max_holding"
    assert result.iloc[0].exit_time == ts("2025-01-02 15:30")


def test_two_touches_before_one_bounce_are_not_independent_reactions():
    daily = pd.DataFrame({"close": [100, 100, 100, 100, 104, 104]},
                         index=pd.date_range("2025-01-01 15:30", periods=6, tz="Asia/Kolkata"))
    group = [{"position": 0}, {"position": 3}]
    result = reaction_episodes(group, daily, 5, 2, "support", 99, 101, None, SRSettings())
    assert len(result) == 1
    assert result[0][1] == daily.index[4]
    assert reaction_episodes(group, daily, 3, 2, "support", 99, 101, None, SRSettings()) == []


def test_paired_summary_uses_joint_complete_cohort_and_purges_split_crossing():
    from scripts.research_sr_exits import paired_summary
    records = []
    for number, date in enumerate(("2025-01-01", "2025-09-25", "2025-10-01", "2025-11-01")):
        for policy in POLICIES:
            records.append({"symbol": "A", "entry_time": ts(date+" 10:15"), "policy": policy.name,
                            "exit_time": ts(date+" 10:15")+pd.Timedelta(days=2),
                            "return_bps": 10., "holding_sessions": 2,
                            "complete": not (number == 3 and policy.name == "runner_b")})
    result = paired_summary(pd.DataFrame(records), ts("2025-09-26"))
    assert len(result) == 10
    assert result.entries.eq(1).all()
    assert result.mean_delta_vs_baseline_bps.eq(0).all()
