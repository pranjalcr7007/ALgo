import hashlib
import sys

import pandas as pd
import pytest

from nifty_strategy.data import read_symbol
from scripts import extend_minutes_with_rupeezy as extend
from scripts.build_canonical_data import dump, sha


def bars(first, last, price, volume=100):
    days = pd.bdate_range(first, last)
    index = pd.DatetimeIndex([d + pd.Timedelta(minutes=555 + m) for d in days for m in range(3)],
        name='timestamp').tz_localize(extend.IST)
    return pd.DataFrame(dict(open=price, high=price, low=price, close=price, volume=volume), index=index)


@pytest.fixture
def built(tmp_path, monkeypatch):
    base, cache = tmp_path / 'base', tmp_path / 'cache'
    cache.mkdir()
    files = {}
    for symbol in ('SAME', 'SPLIT', 'ODD'):
        for month, part in extend.months(bars('2025-11-03', '2025-12-31', 200.).assign(_source_id=5)):
            path = base / 'stocks/minute' / symbol / f'{month}.parquet'
            path.parent.mkdir(parents=True, exist_ok=True)
            part.to_parquet(path)
            files[str(path.relative_to(base))] = dict(sha256=sha(path), rows=len(part))
    dump(base / 'manifest.json', dict(status='complete', scope='test', policy={}, files=files))
    for symbol, price in dict(SAME=200., SPLIT=100., ODD=170., NEW=50.).items():
        bars('2025-12-01', '2026-01-09', price).to_parquet(cache / f'{symbol}.parquet')
    older = tmp_path / 'history/history-1m/NSE_NEW'
    older.mkdir(parents=True)
    bars('2025-10-01', '2025-11-28', 50.).reset_index().to_parquet(older / '20251001-1.parquet')
    universe = tmp_path / 'universe.csv'
    universe.write_text('symbol\nSAME\nSPLIT\nODD\nNEW\nDUMMYHEG\n')
    before = {p: hashlib.sha256(p.read_bytes()).hexdigest() for p in base.rglob('*.parquet')}
    monkeypatch.setattr(sys, 'argv', ['x', '--base', str(base), '--cache', str(cache), '--history', str(tmp_path / 'history'),
        '--universe', str(universe), '--until', '2026-01-08', '--out', str(tmp_path / 'out')])
    extend.main()
    assert before == {p: hashlib.sha256(p.read_bytes()).hexdigest() for p in base.rglob('*.parquet')}
    return tmp_path / 'out'


def test_extension_joins_rescales_and_refuses_unexplained_prices(built):
    quality = pd.read_csv(built / 'extension-quality.csv').set_index('symbol')
    assert quality.status.to_dict() == dict(SAME='same_basis', SPLIT='later_split_applied',
        ODD='unexplained_price_basis', NEW='rupeezy_only')
    root = built / 'stocks/minute'
    same, split, odd, new = (read_symbol(root, s) for s in ('SAME', 'SPLIT', 'ODD', 'NEW'))
    assert str(same.index.max().date()) == '2026-01-08' and same.close.eq(200).all()
    assert split.close.eq(100).all() and split.volume.loc[:'2025-12-31'].eq(200).all()
    assert odd.index.max().year == 2025
    assert str(new.index.min().date()) == '2025-10-01'
    assert not same.index.duplicated().any()


def test_minute_after_a_negative_volume_is_dropped(tmp_path):
    folder = tmp_path / 'history-1m/NSE_X'
    folder.mkdir(parents=True)
    frame = bars('2025-10-01', '2025-10-01', 50.)
    frame.iloc[[0, 2]].reset_index().to_parquet(folder / 'a.parquet')
    dip = frame.iloc[[1]].assign(volume=-9.0, dq_reason='invalid_volume;')
    dip.insert(0, 'timestamp', [int(dip.index[0].timestamp())])
    dip.to_parquet(folder / 'a.quarantine.parquet', index=False)
    joined, _, rejected = extend.load_rupeezy(tmp_path, tmp_path, 'X', 'X')
    assert list(joined.index) == [frame.index[0]] and rejected == 1


def test_mixed_overlap_uses_its_last_sessions_and_still_refuses_odd_ratios():
    days = pd.bdate_range('2025-10-07', '2025-12-31')
    old = pd.Series(500., days)
    new = old.copy()
    new[days >= '2025-12-22'] = 100.
    assert extend.price_basis(old, new) == (5., 'later_split_applied_after_basis_change')
    new[days >= '2025-12-22'] = 70.
    assert extend.price_basis(old, new)[0] is None
    new[days >= '2025-12-30'] = 100.
    assert extend.price_basis(old, new) == (None, 'overlap_prices_inconsistent')


def test_renamed_stock_uses_candles_from_both_names(tmp_path):
    for name, first, last in (('OLD', '2026-01-01', '2026-01-02'), ('NEW', '2026-01-05', '2026-01-06')):
        folder = tmp_path / f'history-1m/NSE_{name}'
        folder.mkdir(parents=True)
        bars(first, last, 50.).reset_index().to_parquet(folder / 'a.parquet')
    joined, paths, _ = extend.load_rupeezy(tmp_path, tmp_path, 'OLD', 'NEW')
    assert len(paths) == 2 and joined.index.normalize().nunique() == 4
