import json

import pandas as pd
import pytest

from scripts.combine_strategy_reports import combine


def sleeve(tmp_path, name, values, dates=('2025-01-01', '2025-01-02')):
    path = tmp_path / name
    path.mkdir()
    pd.DataFrame(dict(date=dates, equity=values, cash=values, positions=[0, 0])).to_csv(path / 'equity.csv', index=False)
    pnl = values[-1] - 100
    pd.DataFrame([dict(symbol='TEST', pnl=pnl)]).to_csv(path / 'trades.csv', index=False)
    (path / 'summary.json').write_text(json.dumps(dict(initial_cash=100, final_equity=values[-1], total_return=pnl / 100)))
    return path


def test_combines_accounts_not_percentage_returns(tmp_path):
    a = sleeve(tmp_path, 'a', [100, 120])
    b = sleeve(tmp_path, 'b', [100, 90])
    result = combine(dict(a=a, b=b), tmp_path / 'out')
    assert result['final_equity'] == 210
    assert result['total_return'] == pytest.approx(.05)
    assert result['max_drawdown_daily_marks'] == 0


def test_calendar_mismatch_rejected(tmp_path):
    a = sleeve(tmp_path, 'a', [100, 120])
    b = sleeve(tmp_path, 'b', [100, 90], ('2025-01-01', '2025-01-03'))
    with pytest.raises(ValueError, match='dates differ'):
        combine(dict(a=a, b=b), tmp_path / 'out')


def test_missing_interest_in_ledger_rejected(tmp_path):
    a = sleeve(tmp_path, 'a', [100, 120])
    summary = json.loads((a / 'summary.json').read_text())
    summary['interest_paid'] = 5
    (a / 'summary.json').write_text(json.dumps(summary))
    with pytest.raises(ValueError, match='reconciliation'):
        combine(dict(a=a), tmp_path / 'out')
