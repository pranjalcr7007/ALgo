from copy import deepcopy
import json

import pandas as pd
import pytest

from nifty_strategy.quote_policy import BOUNDED_LIMIT_POLICY,book_values,check_regular_limit
from nifty_strategy.rupeezy_events import quote_from_tick
from nifty_strategy.live_pretrade import check_request,reconciled_finances
from scripts.rupeezy_live import load_live_quotes
from scripts.rupeezy_quote_bridge import publish
from test_live_execution import setup,context,calendar,TIME,SPEC,ACCOUNT


def fallback_quote():
    return dict(bid=99.95,ask=100,band_low=None,band_high=None,as_of=TIME,
        bid_quantity=10000,ask_quantity=10000,cumulative_volume=100000,
        token=1,exchange='NSE_EQ',tick_inr=.05,price_band_scale=.01,
        quote_source='rupeezy_full_websocket',price_band_policy=BOUNDED_LIMIT_POLICY,
        price_band_status='not_provided_by_broker')


def tick():
    when=pd.Timestamp(TIME)
    return dict(depth_json=json.dumps(dict(buy=[dict(price=99.95,quantity=10000)],
        sell=[dict(price=100.,quantity=10000)])),dpr_low=0,dpr_high=0,
        volume=100000,last_update_time=int(when.timestamp()),received_unix_ns=when.value)


def test_missing_bands_need_explicit_tick_decoder_opt_in():
    with pytest.raises(ValueError):quote_from_tick(tick(),'TEST',price_band_scale=.01)
    book=quote_from_tick(tick(),'TEST',price_band_scale=.01,allow_missing_price_bands=True)
    assert book.band_low is None and book.band_high is None
    with pytest.raises(ValueError):book.validate()
    assert book.validate(allow_missing_price_bands=True)==0


@pytest.mark.parametrize('change',[dict(dpr_low=8000,dpr_high=0),dict(dpr_low=0,dpr_high=12000),
    dict(dpr_low=float('nan'),dpr_high=12000),dict(dpr_low=False,dpr_high=False),
    dict(dpr_low=11000,dpr_high=12000)])
def test_bad_or_partial_bands_never_become_missing_band_fallback(change):
    row=tick();row.update(change)
    with pytest.raises(ValueError):
        quote_from_tick(row,'TEST',price_band_scale=.01,allow_missing_price_bands=True)


@pytest.mark.parametrize('change',[dict(price_band_policy='unknown'),dict(quote_source='rest'),
    dict(price_band_status='verified'),dict(bid_quantity=0),dict(ask_quantity=-1),
    dict(ask=100.01),dict(bid=float('nan')),dict(band_high=120)])
def test_fallback_never_relaxes_invalid_book_units_or_provenance(change):
    quote=fallback_quote();quote.update(change)
    with pytest.raises((ValueError,ArithmeticError)):book_values(quote)


@pytest.mark.parametrize('side,price',[('BUY',100.05),('SELL',99.9)])
def test_ordinary_limits_cannot_cross_fresh_fallback_book_envelope(side,price):
    request=dict(price=price,variety='RL',transaction_type=side,trigger_price=0)
    with pytest.raises(ValueError,match='bid/ask envelope'):
        check_regular_limit(request,fallback_quote(),SPEC)


@pytest.mark.parametrize('change',[dict(variety='MARKET'),dict(trigger_price=99.95),dict(price=0)])
def test_market_or_triggered_regular_requests_do_not_use_fallback(change):
    request=dict(price=100,variety='RL',transaction_type='BUY',trigger_price=0)
    request.update(change)
    with pytest.raises(ValueError):check_regular_limit(request,fallback_quote(),SPEC)


def test_pretrade_accepts_authorized_missing_bands_and_records_broker_enforcement(tmp_path):
    book,action=setup(tmp_path)
    ctx=deepcopy(context());ctx['quotes']['TEST']=fallback_quote()
    result=check_request(action,book,ctx,calendar=calendar(),now=TIME)
    assert result['safe_to_dispatch']
    assert result['circuit_limits_verified'] is False
    assert result['price_band_policy']==BOUNDED_LIMIT_POLICY
    assert book.rows('live_fills')==[]
    book.close()


def test_known_bands_keep_their_original_range_check():
    quote=fallback_quote();quote.update(band_low=80,band_high=99.9)
    with pytest.raises(ValueError,match='price bands'):book_values(quote)


def test_nav_marks_can_use_real_books_without_fictitious_bands(tmp_path):
    book,_=setup(tmp_path);ctx=deepcopy(context())
    positions=[dict(symbol='MANUAL',product='DELIVERY',quantity=1)]
    ctx['finance']['positions']=ctx['account_positions']=positions
    ctx['quotes']['MANUAL']=fallback_quote()
    value=reconciled_finances(book,ctx,now=TIME)
    assert float(value['nav'])==pytest.approx(100099.975)
    book.close()


def test_private_fallback_snapshot_still_rejects_stale_quotes(tmp_path):
    spec=dict(SPEC,price_band_scale=.01)
    path=tmp_path/'quotes.local.json'
    publish(path,ACCOUNT,dict(TEST=fallback_quote()),now=TIME)
    assert load_live_quotes(path,ACCOUNT,dict(TEST=spec),now=TIME)['TEST']['band_low'] is None
    with pytest.raises(ValueError):
        load_live_quotes(path,ACCOUNT,dict(TEST=spec),now=pd.Timestamp(TIME)+pd.Timedelta(seconds=3))


def test_fallback_still_installs_exact_filled_quantity_as_limit_gtt(tmp_path):
    from tests.test_live_execution import filled_position,FakeTransport
    from tests.test_live_executor import loop,Engine
    from nifty_strategy.live_coordinator import LiveStrategyCoordinator
    book,_=filled_position(tmp_path)
    coordinator=LiveStrategyCoordinator(book,Engine(),['TEST'])
    transport=FakeTransport(dict(status='success',data=dict(order_id='OWNED_GTT')))
    runner=loop(coordinator,transport)
    ctx=deepcopy(context());ctx['quotes']['TEST']=fallback_quote()
    runner.request_context=lambda action,now:(coordinator.engine.calendar,ctx)
    result=runner.advance(gttbook={'data':[]},now=TIME,safety_only=True)
    assert result['kind']=='protect' and len(transport.calls)==1
    payload=transport.calls[0][2]
    assert payload['stoploss']['quantity']==payload['profit']['quantity']==10
    assert payload['stoploss']['variety']==payload['profit']['variety']=='RL'
    book.close()
