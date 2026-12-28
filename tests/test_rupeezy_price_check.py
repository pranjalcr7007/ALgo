from pathlib import Path
import sys

import numpy as np
import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parents[1]/'scripts'))
from rupeezy_price_check import steps


def test_steps_separate_adjusted_splits_from_wrong_scale_changes():
    days = pd.bdate_range('2026-01-01', periods=20)
    nse = pd.Series(np.where(np.arange(20) < 10, 1000., 500.), days)  # 1:2 split on the 11th day.
    adjusted = pd.Series(500., days)
    early = pd.Series(np.where(np.arange(20) < 5, 1000., 500.), days)
    kinds = lambda ours: [(r['date'], r['kind']) for r in steps(ours, nse)]
    split, wrong = str(days[10].date()), str(days[5].date())
    assert kinds(adjusted) == [(split, 'adjusted_split')]
    assert kinds(nse) == [(split, 'split_not_adjusted_or_real_move')]
    assert kinds(early) == [(wrong, 'wrong_scale_change'), (split, 'adjusted_split')]
    assert kinds(adjusted.drop(days[3:6])) == [(split, 'adjusted_split')]
