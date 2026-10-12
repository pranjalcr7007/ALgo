import pandas as pd
import pytest

from nifty_strategy.rupeezy_instruments import build_specs


def sample():
    master=pd.DataFrame([dict(symbol='TEST',exchange='NSE_EQ',instrument_name='EQUITIES',
        series='EQ',isin_code='INE123A01012',token='1',tick='5',lot_size='1',ticker='NSE:TEST')])
    stocks=pd.DataFrame([dict(symbol='TEST',isin='INE123A01012'),dict(symbol='MISSING',isin='INE999A01012')])
    reference=pd.DataFrame([dict(exchange='NSE',instrument_type='EQ',tradingsymbol='TEST',
        exchange_token='1',lot_size='1',tick_size='.05')])
    return master,stocks,reference


def test_spec_builder_uses_exact_EQ_identity_and_converts_checked_tick_units():
    master,stocks,reference=sample()
    # Same symbol in the index segment must not make the cash row ambiguous.
    master=pd.concat([master,master.assign(instrument_name='INDEX',token='26000')])
    specs,omissions=build_specs(master,stocks,[],reference,as_of='test',master_sha256='a'*64)
    assert specs['TEST']['token']==1 and specs['TEST']['tick_inr']==.05
    assert specs['TEST']['price_band_scale']==.01 and specs['TEST']['lot_size']==1
    assert specs['TEST']['source']=='rupeezy_master' and specs['TEST']['verified']
    assert omissions==[dict(symbol='MISSING',reason='missing_or_ambiguous_EQ_identity')]


@pytest.mark.parametrize('kind',['BE','wrong_isin','wrong_tick','duplicate','wrong_lot'])
def test_bad_spec_cannot_become_an_order_identity(kind):
    master,stocks,reference=sample()
    if kind=='BE':master['series']='BE'
    if kind=='wrong_isin':master['isin_code']='INE888A01012'
    if kind=='wrong_tick':master['tick']='50'
    if kind=='duplicate':master=pd.concat([master,master])
    if kind=='wrong_lot':master['lot_size']='2'
    specs,omissions=build_specs(master,stocks,[],reference,as_of='test',master_sha256='a'*64)
    assert specs=={} and any(r['symbol']=='TEST' for r in omissions)
