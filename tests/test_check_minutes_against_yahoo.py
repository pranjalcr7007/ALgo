import pandas as pd

from scripts.check_minutes_against_yahoo import findings


def test_constant_ratio_passes_but_steps_and_lone_days_are_found():
    days = pd.bdate_range('2025-01-01', periods=40)
    yahoo = pd.Series(100., days)
    assert findings('X', yahoo * 5, yahoo) == []
    ours = yahoo.copy()
    ours.iloc[:20] *= 2
    ours.iloc[30] *= 2
    found = findings('X', ours, yahoo)
    assert [(r['kind'], str(r['date'])) for r in found] == [
        ('single_day', str(days[30].date())), ('step', str(days[20].date()))]
