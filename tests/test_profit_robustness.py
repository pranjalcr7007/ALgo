import importlib.util
from pathlib import Path

import pandas as pd
import pytest

spec = importlib.util.spec_from_file_location('profit_robustness', Path(__file__).parents[1]/'scripts/analyze_profit_robustness.py')
module = importlib.util.module_from_spec(spec)
spec.loader.exec_module(module)


def test_caps_preserve_losses_and_exclude_etfs():
    trades = pd.DataFrame(dict(symbol=['A', 'B', 'C'], strategy=['swing', 'swing', 'etf'],
        pnl=[150., -10., 1000.], initial_risk=[10., 10., None]))
    result, _, _ = module.analyze(trades, dict(initial_cash=100., final_equity=1200.))
    assert result['swing_winner_caps'][0]['mean_r_before_financing'] == 7.
    assert result['swing_winner_caps'][1]['mean_r_before_financing'] == .5
    assert result['concentration'][0]['share_of_all_positive_trade_profit'] == pytest.approx(1000/1150)
    assert result['arithmetic_stress'][0]['unchanged_ledger_final_equity'] == 200.


def test_no_winners_or_valid_risk():
    trades = pd.DataFrame(dict(symbol=['A'], strategy=['swing'], pnl=[-10.], initial_risk=[0.]))
    result, _, _ = module.analyze(trades, dict(initial_cash=100., final_equity=90.))
    assert result['concentration'][0]['share_of_all_positive_trade_profit'] is None
    assert result['swing_winner_caps'][0]['mean_r_before_financing'] is None
