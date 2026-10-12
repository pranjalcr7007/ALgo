import json

import pandas as pd
import pytest

from scripts.backtest_zerodha_2021_2026 import resume_symbols


def prepared(tmp_path):
    signature = {'config': {}, 'settings': {}}
    (tmp_path/'preparation-manifest.json').write_text(json.dumps(signature))
    universe = pd.DataFrame({'symbol': ['ABC', 'DEF']})
    universe.to_csv(tmp_path/'universe.csv', index=False)
    pd.DataFrame([{'symbol': 'ABC', 'candidate_signals': 2}]).to_csv(tmp_path/'preparation.csv', index=False)
    (tmp_path/'execution').mkdir()
    for name in ('execution/ABC.parquet', 'levels-ABC.csv', 'stretch-ABC.csv', 'invalid-ABC.parquet'):
        (tmp_path/name).touch()
    return universe, signature


def test_resume_only_committed_symbols(tmp_path):
    universe, signature = prepared(tmp_path)
    assert resume_symbols(tmp_path, universe, signature) == [{'symbol': 'ABC', 'candidate_signals': 2}]


def test_resume_rejects_changed_signature(tmp_path):
    universe, signature = prepared(tmp_path)
    with pytest.raises(ValueError, match='manifest changed'):
        resume_symbols(tmp_path, universe, {**signature, 'maximum_stretch': 3.})


def test_resume_rejects_missing_artifact(tmp_path):
    universe, signature = prepared(tmp_path)
    (tmp_path/'stretch-ABC.csv').unlink()
    with pytest.raises(ValueError, match='Incomplete committed'):
        resume_symbols(tmp_path, universe, signature)


def test_resume_rejects_changed_universe(tmp_path):
    universe, signature = prepared(tmp_path)
    with pytest.raises(ValueError, match='universe does not match'):
        resume_symbols(tmp_path, universe.iloc[::-1], signature)
