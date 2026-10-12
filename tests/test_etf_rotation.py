import pandas as pd
import pytest

from nifty_strategy import etf_rotation as etf


def history(n=300, increasing=True):
    dates = pd.bdate_range('2023-01-02', periods=n)
    closes = [100+i*.1 if increasing else 100-i*.1 for i in range(n)]
    return etf.validate_daily(pd.DataFrame(dict(date=dates, open=closes, high=closes, low=closes, close=closes, volume=10000)))


def test_exact_lookbacks_and_tie_order(monkeypatch):
    monkeypatch.setattr(etf, 'UNIVERSE', ('B','A'))
    frame = history()
    rows, targets = etf.rank_at(dict(A=frame,B=frame),frame.index[-1],frame.index)
    assert [r['symbol'] for r in targets] == ['B','A']
    assert rows[0]['return_21'] == pytest.approx((129.9/127.8-1)*100)
    assert rows[0]['entry_gate']


def test_gap_blocks_entire_ranking(monkeypatch):
    monkeypatch.setattr(etf, 'UNIVERSE', ('A',))
    frame = history()
    with pytest.raises(ValueError,match='sessions'):
        etf.rank_at({'A':frame.drop(frame.index[-10])},frame.index[-1],frame.index)


def test_no_positive_score_filter_or_future_history(monkeypatch):
    monkeypatch.setattr(etf, 'UNIVERSE', ('A',))
    frame = history(increasing=False)
    rows, targets = etf.rank_at({'A':frame},frame.index[-1],frame.index)
    assert targets[0]['score'] < 0
    assert not targets[0]['entry_gate']
    rows, targets = etf.rank_at({'A':frame},frame.index[260],frame.index)
    assert not targets
    assert rows[0]['status']=='insufficient_history'


def test_stop_priority_and_peak():
    peak, reason, flags = etf.exit_reason(100,120,80,False)
    assert peak==120 and reason=='SL' and all(flags.values())
    assert etf.exit_reason(100,130,100,True)[1]=='Trail'
    assert etf.exit_reason(100,100,150,True)[:2]==(150,None)


def test_quote_caps_and_stale_rejection():
    quote=etf.Quote(99.95,100,1,1000,10000)
    price, units=etf.execution_child('buy',quote,100,100,.05,1,1000,entry_volume_cap=50,band_low=90,band_high=110)
    assert price==100 and units==50
    with pytest.raises(ValueError,match='stale'):
        etf.execution_child('buy',etf.Quote(99.95,100,3,1000,10000),100,100,.05,1,1000)
    with pytest.raises(ValueError,match='bands'):
        etf.execution_child('buy',quote,100,100,.05,1,1000)


def test_duplicate_daily_rows_rejected():
    frame=history().reset_index()
    with pytest.raises(ValueError,match='duplicate'):
        etf.validate_daily(pd.concat([frame,frame.iloc[:1]]))


def test_explicit_exclusions_do_not_require_excluded_cache():
    frame=history()
    _,targets=etf.rank_at({'NIFTYBEES':frame},frame.index[-1],frame.index,universe=('NIFTYBEES',))
    assert [row['symbol'] for row in targets]==['NIFTYBEES']
