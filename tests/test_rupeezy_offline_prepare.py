from types import SimpleNamespace
import pandas as pd
from scripts.rupeezy_offline_prepare import missing_runs
from scripts.rupeezy_instrument_review import cross_check


def test_missing_minutes_have_explicit_denominators():
    expected=pd.date_range('2026-10-09 09:15',periods=375,freq='min',tz='Asia/Kolkata')
    result=missing_runs(expected[:-15],expected)
    assert result['expected']==375 and result['observed']==360 and result['coverage_pct']==96
    assert result['missing_by_day']=={'2026-10-09':15}


def test_independent_tick_match_does_not_verify_price_bands_or_execution():
    row=SimpleNamespace(symbol='TEST',token='123',isin_code='ISIN',lot_size='1',tick='5')
    kite=pd.DataFrame([dict(exchange='NSE',instrument_type='EQ',tradingsymbol='TEST',
        exchange_token='123',lot_size='1',tick_size='0.05')])
    result=cross_check(row,kite)
    assert result['identity_cross_checked'] and result['tick_cross_checked']
    assert result['tick_inr']==0.05 and result['price_band_scale'] is None and not result['verified']
    kite.loc[0,'tick_size']='0.1'
    assert not cross_check(row,kite)['tick_cross_checked']
    assert not cross_check(row,pd.concat([kite,kite]))['identity_cross_checked']
