import pandas as pd

from scripts.evaluate_entry_rule_combinations import non_overlapping, transition_events


def test_combination_entry_occurs_only_on_false_to_true_transition():
    frame = pd.DataFrame({"symbol": ["A"]*5+["B"]*2,
                          "rule_a": [False, True, True, False, True, True, True],
                          "rule_b": [True, True, True, True, True, True, True]})
    assert transition_events(frame, ("rule_a", "rule_b")).tolist() == [False, True, False, False, True, True, False]


def test_fixed_horizon_entries_do_not_overlap_within_symbol():
    time = pd.to_datetime(["2025-01-01 10:00+05:30", "2025-01-02 10:00+05:30",
                           "2025-01-04 10:00+05:30", "2025-01-01 10:00+05:30"])
    exits = pd.to_datetime(["2025-01-03 15:30+05:30", "2025-01-04 15:30+05:30",
                            "2025-01-06 15:30+05:30", "2025-01-02 15:30+05:30"])
    frame = pd.DataFrame({"symbol": ["A", "A", "A", "B"], "signal_time": time,
                          "exit_time_1d": exits})
    selected = non_overlapping(frame, pd.Series(True, index=frame.index), "exit_time_1d")
    assert selected.tolist() == [0, 2, 3]
