import pandas as pd

from nifty_strategy.live_service import SupervisedStrategyService
from tests.test_live_coordinator import coordinator
from tests.test_live_execution import TIME,broker_books


class ReadOnlyClient:
    def __init__(self):self.calls=[]
    def request(self,method,path):
        assert method=='GET'
        self.calls.append(path)
        orders,trades=broker_books(filled=0,status='OPEN')
        return {'/trading/orders':orders,'/trading/trades':trades,
            '/trading/orders/gtt':dict(data=[])}[path]


def test_continuous_service_reconciles_and_scans_without_mutation_capability(tmp_path):
    c=coordinator(tmp_path)
    market=lambda now:(dict(as_of=TIME,qa_status='passed',issues=[]),dict(stocks={'TEST':None},etfs={}),{},TIME)
    service=SupervisedStrategyService(c,market,lambda now:{})
    client=ReadOnlyClient()
    first=service.cycle(client,now=TIME)
    second=service.cycle(client,now=TIME)
    assert len(first['signals'])==2 and len(c.signals())==2
    assert second['broker_mutations_sent']==0 and not second['entry_permission']
    assert c.journal.rows('live_actions')==[] and c.journal.rows('live_fills')==[]
    assert client.calls==['/trading/orders','/trading/trades','/trading/orders/gtt']*2
    c.journal.close()


def test_bad_market_manifest_does_not_disable_quote_processing(tmp_path):
    c=coordinator(tmp_path)
    seen=[]
    c.on_quotes=lambda quotes,asof:seen.append(asof)
    def broken(now):raise ValueError('incomplete source')
    report=SupervisedStrategyService(c,broken,lambda now:{}).cycle(ReadOnlyClient(),now=TIME)
    assert len(seen)==1 and report['quote_status']=='observed'
    assert report['data_status']=='fresh_qualified_whole_universe_inputs_required'
    assert not report['entry_permission'] and c.signals()==[]
    c.journal.close()


def test_scan_that_outlasts_entry_window_is_reported_blocked(tmp_path):
    c=coordinator(tmp_path)
    times=iter([TIME,TIME,TIME,TIME,pd.Timestamp(TIME)+pd.Timedelta(seconds=31),
        pd.Timestamp(TIME)+pd.Timedelta(seconds=31)])
    market=lambda now:(dict(as_of=TIME,qa_status='passed',issues=[]),dict(stocks={'TEST':None},etfs={}),{},TIME)
    service=SupervisedStrategyService(c,market,lambda now:{},clock=lambda:next(times))
    report=service.cycle(ReadOnlyClient(),now=TIME)
    assert report['data_status']=='fresh_qualified_whole_universe_inputs_required'
    assert not report['entry_permission']
    assert c.next_signal(now=pd.Timestamp(TIME)+pd.Timedelta(seconds=31)) is None
    c.journal.close()
