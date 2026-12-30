"""Costs and account simulation for the Nifty 50 sweep test."""
import sys
from pathlib import Path

import pytest

pytest.importorskip("numba")
import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT), str(ROOT / "scripts")]
from nifty50_sweeps import fees, portfolio
from nifty_strategy.rupeezy_costs import RupeezyCosts


@pytest.mark.parametrize("mtf", [False, True])
@pytest.mark.parametrize("nights", [0, 5])
def test_charges_match_the_project_cost_code(mtf, nights):
    book = RupeezyCosts({"TCS"} if mtf else set(), {"TCS": 0.25}, plan="trader")
    buy_at, sell_at = pd.Timestamp("2025-01-06 10:00"), pd.Timestamp("2025-01-06 14:00") + pd.Timedelta(days=nights)
    entry = {"entry_time": buy_at, "entry_price": 1000.0}
    want = book.fee("TCS", "swing", "buy", 80, 1000.0, buy_at, record=True)
    want += book.fee("TCS", "swing", "sell", 80, 1050.0, sell_at, entry=entry)
    got = fees(np.float64(80_000), np.float64(84_000), np.bool_(nights == 0), mtf)
    assert float(got) == pytest.approx(want, abs=0.01)


def account(trades, days=30, price=100.0, **kw):
    idx = pd.bdate_range("2025-01-01", periods=days)
    close = pd.DataFrame({s: price for s in "ABCDEFG"}, index=idx)
    t = pd.DataFrame(trades, columns=["sym", "time", "end", "entry", "exit", "why"])
    t["time"], t["end"] = pd.to_datetime(t.time), pd.to_datetime(t.end)
    return portfolio(t, close, seed=1, **kw)


def test_five_slots_and_borrowing():
    six = [(s, "2025-01-02 10:00", "2025-01-10 10:00", 100.0, 110.0, 1) for s in "ABCDEF"]
    cash, borrowed = account(six, mtf=False), account(six, mtf=True)
    assert cash.iloc[-1] == pytest.approx(100_000 + 5 * 199 * 10 - 750, abs=100)  # the sixth had no slot
    assert borrowed.iloc[-1] - 100_000 == pytest.approx(4 * (cash.iloc[-1] - 100_000), rel=0.06)


def test_a_loss_through_the_stop_is_taken_in_full():
    v = account([("A", "2025-01-02 10:00", "2025-01-03 09:15", 100.0, 80.0, 0)], mtf=True)
    assert v.iloc[-1] < 100_000 - 4 * 199 * 20
