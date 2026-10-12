import json

import pytest

from scripts.cleanup_consolidated_data import execute, plan, relocate_archives, sha


def snapshot(tmp_path):
    source = tmp_path/'data/fyers/candles/TEST/2023-05.parquet'
    source.parent.mkdir(parents=True)
    source.write_bytes(b'original price input')
    canonical = tmp_path/'data/canonical'
    target = canonical/'stocks/minute/TEST/2023-05.parquet'
    target.parent.mkdir(parents=True)
    target.write_bytes(b'validated consolidated prices')
    manifest = dict(status='complete', files={str(target.relative_to(canonical)):
        dict(sha256=sha(target), inputs={str(source): sha(source)})})
    (canonical/'manifest.json').write_text(json.dumps(manifest))
    (canonical/'validation.json').write_text(json.dumps(dict(errors=[])))
    return source, target, canonical


def test_removes_only_consolidated_allowlisted_prices(tmp_path):
    source, target, _ = snapshot(tmp_path)
    unique = source.parent/'2023-06.parquet'
    unique.write_bytes(b'unincorporated source')
    credentials = source.parent.parent/'auth.json'
    credentials.write_text('{}')
    records, _ = plan(tmp_path)
    assert [r['path'] for r in records] == [str(source)]
    execute(records, tmp_path)
    assert not source.exists()
    assert target.exists() and unique.exists() and credentials.exists()


def test_changed_canonical_blocks_cleanup(tmp_path):
    source, target, _ = snapshot(tmp_path)
    target.write_bytes(b'mutated')
    with pytest.raises(ValueError, match='Canonical hash mismatch'):
        plan(tmp_path)
    assert source.exists()


def test_changed_source_blocks_cleanup(tmp_path):
    source, _, _ = snapshot(tmp_path)
    source.write_bytes(b'new source')
    with pytest.raises(ValueError, match='Source changed'):
        plan(tmp_path)
    assert source.exists()


def test_changes_after_planning_block_cleanup(tmp_path):
    source, _, _ = snapshot(tmp_path)
    records, _ = plan(tmp_path)
    source.write_bytes(b'new price input while cleanup was pending')
    with pytest.raises(ValueError, match='Source changed during cleanup'):
        execute(records, tmp_path)


def test_unallowlisted_and_symlink_inputs_are_not_deleted(tmp_path):
    source, target, canonical = snapshot(tmp_path)
    link = source.parent/'link.parquet'
    link.symlink_to(source)
    records, _ = plan(tmp_path)
    assert len(records) == 1
    records[0]['path'] = str(target)
    with pytest.raises(ValueError, match='Unsafe deletion target'):
        execute(records, tmp_path)
    assert source.exists() and target.exists()


def test_rejected_donor_is_kept_even_if_quarantined(tmp_path):
    source, _, canonical = snapshot(tmp_path)
    path = canonical/'manifest.json'
    manifest = json.loads(path.read_text())
    retained = canonical/'quarantine/donor.parquet'
    retained.parent.mkdir()
    retained.write_bytes(b'quarantined source subset')
    manifest['files'][str(retained.relative_to(canonical))] = dict(sha256=sha(retained),
        inputs={str(source): sha(source)}, decisions=[dict(decision='rejected_price_scale')])
    path.write_text(json.dumps(manifest))
    records, _ = plan(tmp_path)
    assert records == []
    assert source.exists()


def test_retained_archives_move_without_changing_price_catalog(tmp_path):
    _, _, canonical = snapshot(tmp_path)
    before = sha(canonical/'manifest.json')
    old = tmp_path/'data/indianmarkets'
    old.mkdir()
    (old/'original.parquet').write_bytes(b'legacy GitHub data')
    result = relocate_archives(tmp_path)
    destination = canonical/'archives/indianmarkets/original.parquet'
    assert result['status'] == 'complete'
    assert not old.exists()
    assert destination.read_bytes() == b'legacy GitHub data'
    assert result['files']['indianmarkets/original.parquet']['sha256'] == sha(destination)
    assert sha(canonical/'manifest.json') == before
