import pandas as pd
import pytest

from scripts.backtest_etf_only import adjust_splits, history, run, scores_for


def test_history_follows_renames_and_new_isins_but_not_companies():
    rows = [('2024-01-01', 'OLD', 'INF1', 100.), ('2024-01-02', 'NEW', 'INF1', 101.), ('2024-01-03', 'NEW', 'INF2', 10.2),
            ('2024-01-03', 'OTHER', 'INF3', 5.), ('2023-01-01', 'NEW', 'INE9', 77.)]
    table = pd.DataFrame([dict(date=pd.Timestamp(d), symbol=s, isin=i, open=p, high=p, low=p, close=p, volume=10) for d, s, i, p in rows])
    frame, names = history(table, 'NEW')
    assert names == ['NEW', 'OLD'] and frame.close.tolist() == [100., 101., 10.2]
    fixed, splits, other = adjust_splits(frame)
    assert splits == [('2024-01-03', 10)] and not other
    assert fixed.close.tolist() == pytest.approx([10., 10.1, 10.2])
    assert fixed.volume.tolist() == [100., 100., 10.]


def test_unexplained_jump_is_reported_not_rescaled():
    f = pd.DataFrame(dict(open=[100., 65.], high=[100., 65.], low=[100., 65.], close=[100., 65.], volume=1.),
                     index=pd.to_datetime(['2024-01-01', '2024-01-02']))
    fixed, splits, other = adjust_splits(f)
    assert not splits and other == ['2024-01-02'] and fixed.close.tolist() == [100., 65.]


def test_cash_run_never_borrows_and_margin_run_pays_interest():
    days = pd.bdate_range('2022-01-03', periods=420)
    frames = {}
    for n, s in enumerate(['NIFTYBEES', 'BANKBEES', 'ITBEES', 'PHARMABEES', 'AUTOBEES', 'GOLDBEES', 'SILVERBEES']):
        c = pd.Series([100*(1+.0004*(n+1))**i for i in range(420)], index=days)
        frames[s] = pd.DataFrame(dict(open=c, high=c, low=c, close=c, volume=1e8))
    scores = scores_for(frames, days, '2023-02-01')
    args = frames, days, scores, pd.Timestamp('2023-02-01'), days[-1]
    cash, margin = run(*args, 'cash'), run(*args, 'margin')
    assert cash[0]['interest'] == 0 and cash[2].exposure.max() <= 1
    assert margin[0]['interest'] > 0 and margin[2].exposure.max() > 1.5
    # The weakest of seven ETFs is never in the top six.
    assert 'NIFTYBEES' not in cash[3].index and len(cash[3]) == 6
