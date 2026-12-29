"""Hand-built candles for the gold sweep backtest."""
import sys
from dataclasses import replace
from pathlib import Path

import pytest

pytest.importorskip("numba")
import numpy as np
import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
from gold_sweep_improve import outer_swings, profile, trend_side, value_area
from gold_liquidity_sweep import BASE, features, net_r, run, trim_bad_wicks


def two_days(changes):
    """Day 1 trades 990-1010. Day 2 sits at 1000 except at the given 5-minute bars."""
    idx = pd.date_range("2026-01-05", periods=2880, freq="1min")
    x = pd.DataFrame(1000.0, index=idx, columns=list("ohlc"))
    x.iloc[100, [1]] = 1010
    x.iloc[200, [2]] = 990
    for bar, (o, h, l, c) in changes.items():
        at = 1440 + bar * 5
        x.iloc[at:at + 5] = [o, max(o, c), min(o, c), c]
        x.iloc[at, 0], x.iloc[at, 1], x.iloc[at, 2] = o, h, l
    return x.assign(v=1.0)


def test_buy_after_low_is_swept_and_reclaimed_hits_two_r():
    t = run(features(two_days({10: (1000, 1000, 985, 995), 30: (1000, 1100, 1000, 1000)})), BASE)
    assert len(t) == 1
    r = t.iloc[0]
    assert r.d == 1 and r.entry == 1000  # next candle's open
    assert r.risk == pytest.approx(1000 - 985 * 0.9995)
    assert r.exit == pytest.approx(1000 + 2 * r.risk) and r.why == 1
    assert net_r(t, "none").iloc[0] == pytest.approx(2)
    assert net_r(t, "mudrex").iloc[0] < 2


def test_close_beyond_level_waits_for_the_candle_that_closes_back_inside():
    t = run(features(two_days({
        10: (1000, 1000, 984, 985), 11: (985, 992, 986, 991), 40: (1000, 1000, 900, 1000)})), BASE)
    r = t.iloc[0]
    assert r.time == pd.Timestamp("2026-01-06 01:00")
    assert r.risk == pytest.approx(1000 - 984 * 0.9995)  # the whole sweep's low
    assert net_r(t, "none").iloc[0] == pytest.approx(-1)


def test_stop_counts_first_when_one_minute_touches_both():
    t = run(features(two_days({10: (1000, 1015, 1000, 1005), 30: (1000, 1100, 900, 1000)})), BASE)
    assert t.iloc[0].d == -1 and t.iloc[0].why == 0


def test_no_sweep_no_trade_and_filters_need_history():
    assert run(features(two_days({})), BASE).empty
    swept = features(two_days({10: (1000, 1000, 985, 995)}))
    assert run(swept, replace(BASE, atr_min=0.7)).empty  # no 14-day ATR yet


def test_later_prices_never_change_earlier_trades():
    rng = np.random.default_rng(3)
    idx = pd.date_range("2026-01-01", periods=1440 * 60, freq="1min")
    c = 4000 * np.exp(np.cumsum(rng.normal(0, 0.0003, len(idx))))
    o = np.r_[4000, c[:-1]]
    x = pd.DataFrame({"o": o, "h": np.maximum(o, c) * 1.0001, "l": np.minimum(o, c) * 0.9999, "c": c, "v": 1.0}, index=idx)
    for r in (BASE, replace(BASE, atr_min=0.7, trend="daily", round_stop=True), replace(BASE, level="today"),
              replace(BASE, trend="hourly", pullback=0.5)):
        full, cut = run(features(x), r), run(features(x.iloc[:1440 * 45 + 7]), r)
        assert len(cut)
        pd.testing.assert_frame_equal(full.iloc[:len(cut)], cut)


def test_bad_wick_is_trimmed():
    x = pd.DataFrame({"o": [100.0], "h": [107.0], "l": [99.0], "c": [101.0]})
    assert trim_bad_wicks(x).h.iloc[0] == 101


def walk(days=60, seed=3):
    rng = np.random.default_rng(seed)
    idx = pd.date_range("2026-01-01", periods=1440 * days, freq="1min")
    c = 4000 * np.exp(np.cumsum(rng.normal(0, 0.0003, len(idx))))
    o = np.r_[4000, c[:-1]]
    return pd.DataFrame({"o": o, "h": np.maximum(o, c) * 1.0001, "l": np.minimum(o, c) * 0.9999, "c": c,
                         "v": rng.random(len(idx))}, index=idx)


def test_new_setups_never_look_ahead():
    x = walk()
    for make in (lambda m: trend_side(features(m, tf="15min"), 2, 0.6),
                 lambda m: outer_swings(features(m, tf="15min"), 50),
                 lambda m: value_area(features(m, tf="5min"), m, "previous", False),
                 lambda m: value_area(features(m, tf="5min"), m, "two_to_4pm", True)):
        full, cut = run(make(x), BASE), run(make(x.iloc[:1440 * 45 + 7]), BASE)
        assert len(cut) > 3
        pd.testing.assert_frame_equal(full.iloc[:len(cut)], cut)


def test_value_area_holds_seventy_percent_around_the_busiest_price():
    price = np.array([100.0] * 5 + [101] * 50 + [102] * 30 + [103] * 15)
    lo, hi = profile(price, np.ones(100), 1.0)
    assert (lo, hi) == (100.5, 102.5)


def test_trend_side_levels_only_point_with_the_move():
    f = trend_side(features(walk(), tf="15min"), 2, 0.6)
    assert not (~np.isnan(f["pdh"]) & ~np.isnan(f["pdl"])).any()


def test_value_area_uses_two_sessions_up_to_4pm_and_trades_only_after():
    x = walk(days=20).assign(v=1.0)
    f = value_area(features(x), x, "two_to_4pm", False)
    level = pd.Series(f["pdl"], index=f["bindex"])
    day = pd.Timestamp("2026-01-14")  # a Wednesday; winter sessions start 22:00 UTC
    after = level[(level.index >= day + pd.Timedelta("10h30min")) & (level.index < day + pd.Timedelta("22h"))]
    before = level[(level.index >= day - pd.Timedelta("2h")) & (level.index < day + pd.Timedelta("10h30min"))]
    assert after.notna().all() and after.nunique() == 1 and before.isna().all()
    used = x[day - pd.Timedelta("26h"):day + pd.Timedelta("10h29min")]
    price = ((used.h + used.l + used.c) / 3).values
    assert after.iloc[0] == pytest.approx(profile(price, used.v.values, price[0] * 0.0002)[0])
