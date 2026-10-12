import json
from pathlib import Path

import pandas as pd
import pytest

from scripts.build_canonical_data import clean_minutes, missing_only, Builder, sha
from nifty_strategy.canonical import require_dataset, validate_canonical_files, require_current_cache, dataset_id


def candles(n=150):
    idx = pd.date_range('2023-05-02 09:15', periods=n, freq='min', tz='Asia/Kolkata', name='timestamp')
    return pd.DataFrame(dict(open=100., high=102., low=99., close=101., volume=10., _source_id=1), index=idx)


def test_donor_adds_missing_only_never_overwrites_primary():
    base = candles().iloc[:-1]
    donor = candles()
    donor['_source_id'] = 4
    donor.loc[base.index[0], 'close'] = 101.05
    joined, record = missing_only(base, donor)
    assert record['added'] == 1 and record['decision'] == 'compatible_overlap'
    assert joined.iloc[0].close == 101 and joined.iloc[-1]['_source_id'] == 4


def test_incompatible_price_basis_rejected_without_rescaling():
    base, donor = candles().iloc[:-1], candles()
    donor[['open', 'high', 'low', 'close']] *= 2
    joined, record = missing_only(base, donor)
    assert record['decision'] == 'rejected_price_scale'
    pd.testing.assert_frame_equal(joined, base)
    assert donor.iloc[0].open == 200


def test_source_only_period_explicitly_provisional():
    joined, record = missing_only(candles().iloc[:0], candles())
    assert len(joined) == 150 and record['decision'] == 'provider_only_period_provisional'


def test_invalid_duplicate_special_session_preserved_in_quarantine():
    d = candles(3)
    conflicting = d.iloc[:1].copy()
    conflicting['close'] = 101.5
    special = d.iloc[:1].copy()
    special.index += pd.Timedelta(hours=9)
    bad = d.iloc[2:].copy()
    bad['high'] = 90
    clean, quarantine = clean_minutes(pd.concat([d.iloc[:2], conflicting, special, bad]))
    assert len(clean) == 1 and len(quarantine) == 4
    assert 'conflicting_duplicate' in set(quarantine['_reason'])


def test_epoch_seconds_supported_not_guessed_nanoseconds():
    d = candles(1).reset_index()
    d['timestamp'] = d.timestamp.map(lambda t: int(t.timestamp()))
    assert clean_minutes(d)[0].index[0] == candles(1).index[0]
    d['timestamp'] *= 1000000000
    with pytest.raises(ValueError, match='unit'):
        clean_minutes(d)


def test_incomplete_and_mutated_canonical_archive_fails_closed(tmp_path):
    root = tmp_path/'canonical'
    path = root/'stocks/minute/TEST/2023-05.parquet'
    path.parent.mkdir(parents=True)
    candles(1).to_parquet(path)
    (root/'manifest.json').write_text(json.dumps(dict(status='building')))
    with pytest.raises(ValueError, match='incomplete'):
        require_dataset(root)
    (root/'manifest.json').write_text(json.dumps(dict(status='complete', files={
        'stocks/minute/TEST/2023-05.parquet': dict(sha256=sha(path))})))
    validate_canonical_files(root/'stocks/minute', 'TEST', [path])
    candles(2).to_parquet(path)
    with pytest.raises(ValueError, match='changed'):
        validate_canonical_files(root/'stocks/minute', 'TEST', [path])


def test_builder_preserves_sources_and_repair_priority(tmp_path, monkeypatch):
    import scripts.build_canonical_data as m
    monkeypatch.setattr(m, 'ROOT', tmp_path)
    for root in ('candles', 'stretch-repair-2026-10-05'):
        folder = tmp_path/'data/fyers'/root/'TEST'
        folder.mkdir(parents=True)
        d = candles(2)
        if root.startswith('stretch'):
            d['close'] = 101.1
        d.drop(columns='_source_id').to_parquet(folder/'2023-05.parquet')
    (tmp_path/'data/fyers/universe.csv').write_text('symbol,isin\nTEST,ISIN\nDUMMYHEG,DUMMY\n')
    raw = tmp_path/'data/fyers/candles/TEST/2023-05.parquet'
    before = sha(raw)
    b = Builder(tmp_path/'data/canonical', tmp_path/'rupeezy')
    b.stocks()
    b.finish()
    result = pd.read_parquet(tmp_path/'data/canonical/stocks/minute/TEST/2023-05.parquet')
    assert result.iloc[0].close == 101.1 and result.iloc[0]['_source_id'] == 3
    assert sha(raw) == before
    record = json.loads((tmp_path/'data/canonical/manifest.json').read_text())
    assert record['counts']['stock_symbols'] == 1
    with pytest.raises(ValueError, match='incomplete'):
        require_dataset(tmp_path/'data/canonical')


def test_old_prepared_execution_cache_cannot_claim_new_dataset(tmp_path):
    root, cache = tmp_path/'canonical', tmp_path/'old-report'
    root.mkdir()
    cache.mkdir()
    (root/'manifest.json').write_text(json.dumps(dict(status='complete', files={})))
    with pytest.raises(ValueError, match='Legacy cached'):
        require_current_cache(cache, root)
    (cache/'preparation-config.json').write_text(json.dumps(dict(canonical_dataset_id=dataset_id(root))))
    require_current_cache(cache, root)
    (root/'manifest.json').write_text(json.dumps(dict(status='complete', files={}, revision=2)))
    with pytest.raises(ValueError, match='Legacy cached'):
        require_current_cache(cache, root)
