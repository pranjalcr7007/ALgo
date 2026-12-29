import pandas as pd
import pytest

from scripts import refresh_quarterly_results as refresh
from scripts import rupeezy_paper_service as service
from nifty_strategy.fundamental_screen import load_quarters
from tests.test_rupeezy_paper_service import world  # noqa: F401


def filings(path, symbols, quarters):
    rows = [dict(symbol=s, quarter_end=q, published_at=f'{pd.Timestamp(q)+pd.Timedelta(days=30):%Y-%m-%d} 18:00:00+05:30',
        statement_scope='Non-Consolidated', revenue_cr=1., net_profit_cr=1.) for s in symbols for q in quarters]
    pd.DataFrame(rows).to_csv(path, index=False)


def test_new_filings_are_used_but_a_damaged_file_never_is(tmp_path):
    new, used = tmp_path/'new.csv', tmp_path/'used.csv'
    filings(used, 'AB', ['2026-06-30', '2026-09-30'])
    filings(new, 'AB', ['2026-06-30', '2026-09-30', '2026-12-31'])
    assert refresh.replace(new, used) == 2 and len(load_quarters(used)) == 6
    kept = used.read_text()
    for symbols, quarters in (('A', ['2026-06-30', '2026-09-30', '2026-12-31']), ('AB', ['2026-06-30', '2026-09-30'])):
        filings(new, symbols, quarters)
        with pytest.raises(ValueError, match='kept the old one'):
            refresh.replace(new, used)
        assert used.read_text() == kept


@pytest.mark.parametrize('outcomes, warned', [([True], False), ([False, True], False), ([False]*3, True)])
def test_the_service_refreshes_once_a_day_and_warns_when_it_keeps_failing(world, monkeypatch, outcomes, warned):
    item, now, messages, _ = world
    calls, waits = [], []
    monkeypatch.setattr(refresh, 'ready', lambda: True)
    monkeypatch.setattr(refresh, 'last_success', lambda: None)
    monkeypatch.setattr(item, 'refresh', lambda: calls.append(1) or outcomes[len(calls)-1])

    def wait(seconds):
        waits.append(seconds)
        if len(waits) > 12:
            item.stop.set()
    monkeypatch.setattr(item.stop, 'wait', wait)
    item.results()
    assert len(calls) == len(outcomes) and bool(messages) == warned
