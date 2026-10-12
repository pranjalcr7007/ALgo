import sys

import pandas as pd
import pytest

from scripts import rupeezy_market_cache as cli
from tests.test_rupeezy_marketdata import candles


def test_observed_daily_history_is_normalized_without_manufacturing_sessions():
    begin=int(pd.Timestamp('2026-10-08T00:00:00+05:30').timestamp())
    frame=cli.history_frame(candles([begin]),begin,begin+86400,'etfs')
    assert frame.index[0]==pd.Timestamp('2026-10-08') and frame.index.name=='date'
    assert frame.volume.iloc[0]==10
    with pytest.raises(ValueError,match='invalid or absent'):
        cli.history_frame(dict(s='no_data'),begin,begin+86400,'etfs')
    body=candles([begin,begin+60])
    with pytest.raises(ValueError,match='Ambiguous'):
        cli.history_frame(body,begin,begin+86400,'etfs')


def test_no_network_access_before_cache_disk_headroom_and_inputs_are_verified(monkeypatch,tmp_path,capsys):
    monkeypatch.setattr(sys,'argv',['rupeezy_market_cache.py','refresh'])
    monkeypatch.setattr(cli,'ROOT',tmp_path)
    monkeypatch.setattr(cli,'private_object',lambda path:(_ for _ in ()).throw(ValueError('unreviewed')))
    monkeypatch.setattr(cli,'RupeezyReadOnly',lambda *a,**k:pytest.fail('No network client allowed'))
    assert cli.main()==2
    assert 'market_cache_blocked' in capsys.readouterr().out
