import numpy as np
import pytest

from scripts.research_exit_conditions import condition_event, stop_event, target_event


def test_same_minute_barrier_ambiguity_is_stop_first():
    opens = np.array([100.0, 100.0])
    highs = np.array([111.0, 101.0])
    lows = np.array([94.0, 99.0])
    stop = stop_event(opens, highs, lows, 100.0, .05, 0)
    target = target_event(opens, highs, 100.0, .10)
    assert (stop.position, stop.phase, stop.price) == (0, 3, 95.0)
    assert (target.position, target.phase) == (0, 4)
    assert target.price == pytest.approx(110.0)
    assert min((stop, target), key=lambda event: (event.position, event.phase)) == stop


def test_open_barriers_precede_condition_and_intrabar_events():
    opens = np.array([100.0, 111.0])
    highs = np.array([101.0, 112.0])
    lows = np.array([99.0, 90.0])
    target = target_event(opens, highs, 100.0, .10)
    condition = condition_event(np.array([False, True]), opens, "rsi_below_50")
    assert (target.position, target.phase) == (1, 1)
    assert (condition.position, condition.phase) == (1, 2)
    assert min((target, condition), key=lambda event: (event.position, event.phase)) == target


def test_trailing_stop_uses_high_water_mark():
    opens = np.array([100.0, 105.0])
    highs = np.array([102.0, 110.0])
    lows = np.array([99.0, 104.0])
    event = stop_event(opens, highs, lows, 100.0, .10, .05)
    assert event.position == 1
    assert event.phase == 3
    assert event.reason == "trailing_stop"
    assert event.price == 104.5
