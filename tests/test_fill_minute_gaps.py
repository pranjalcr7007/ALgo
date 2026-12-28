import hashlib
import sys

import pandas as pd
import pytest

from nifty_strategy.data import read_symbol
from scripts import fill_minute_gaps as gaps
from scripts.build_canonical_data import dump, sha
from scripts.fetch_huggingface_minutes import files_holding


def bars(first, last, price, minutes=40):
    index = pd.DatetimeIndex([d + pd.Timedelta(minutes=555 + m) for d in pd.bdate_range(first, last)
        for m in range(minutes)], name='timestamp').tz_localize(gaps.IST)
    return pd.DataFrame(dict(open=price, high=price, low=price, close=price, volume=100), index=index)


def without(frame, first, last):
    return frame.loc[(frame.index < first) | (frame.index >= pd.Timestamp(last, tz=gaps.IST) + pd.Timedelta(days=1))]


@pytest.fixture
def built(tmp_path, monkeypatch):
    base, donor = tmp_path / 'base', tmp_path / 'donor/stocks'
    donor.mkdir(parents=True)
    whole = bars('2026-05-18', '2026-06-19', 200.)
    held = without(whole, '2026-06-01', '2026-06-03')
    wrong = held.copy()
    wrong.loc['2026-06-10', ['open', 'high', 'low', 'close']] = 240.
    stepped = held.copy()
    stepped.loc[:'2026-05-31', ['open', 'high', 'low', 'close']] = 170.
    thin = held.drop(pd.Timestamp('2026-06-08 09:20', tz=gaps.IST))
    ours = dict(FULL=held, SPLIT=held, WRONG=wrong, STEP=stepped, THIN=thin, ALONE=held)
    files = {}
    for symbol, frame in ours.items():
        for month, part in gaps.months(frame.assign(_source_id=5)):
            path = base / 'stocks/minute' / symbol / f'{month}.parquet'
            path.parent.mkdir(parents=True, exist_ok=True)
            part.to_parquet(path)
            files[str(path.relative_to(base))] = dict(sha256=sha(path), rows=len(part))
    dump(base / 'manifest.json', dict(status='complete', scope='test', policy={}, files=files))
    quiet = whole.copy()
    quiet.loc[pd.Timestamp('2026-06-02 09:30', tz=gaps.IST), 'volume'] = 0
    mock = bars('2026-06-01', '2026-06-01', 200.)
    mock.index = mock.index + pd.Timedelta(days=5)  # A Saturday.
    for symbol, frame in dict(FULL=pd.concat([quiet, mock]), SPLIT=whole.assign(open=100., high=100., low=100., close=100.),
            WRONG=whole, STEP=whole, THIN=whole).items():
        frame.astype({c: 'float32' for c in ('open', 'high', 'low', 'close')}).reset_index().to_parquet(donor / f'{symbol}.parquet')
    dump(donor.parent / 'manifest.json', {})
    common = ['x', '--base', str(base), '--donor', str(donor), '--renamed', '', '--rupeezy-tail', '',
        '--drop', 'WRONG=2026-06-10', '--workers', '1']
    before = {p: hashlib.sha256(p.read_bytes()).hexdigest() for p in base.rglob('*.parquet')}
    monkeypatch.setattr(sys, 'argv', common + ['--preview', '--out', str(tmp_path / 'preview')])
    gaps.main()
    assert [p.name for p in (tmp_path / 'preview').iterdir()] == ['gap-fill-report.csv']
    monkeypatch.setattr(sys, 'argv', common + ['--out', str(tmp_path / 'out')])
    gaps.main()
    assert before == {p: hashlib.sha256(p.read_bytes()).hexdigest() for p in base.rglob('*.parquet')}
    return tmp_path / 'out/stocks/minute'


def test_real_candles_fill_the_gap_on_the_existing_price_scale(built):
    full = read_symbol(built, 'FULL')
    assert len(full.loc['2026-06-01']) == 40 and full.close.eq(200).all()
    assert len(full.loc['2026-06-02']) == 39  # The zero-volume candle is not a trade.
    assert full.index.dayofweek.max() == 4
    split = read_symbol(built, 'SPLIT').loc['2026-06-01':'2026-06-03']
    assert len(split) == 120 and split.close.eq(200).all() and split.volume.eq(50).all()


def test_wrong_day_is_replaced_and_missing_minute_added(built):
    wrong = read_symbol(built, 'WRONG')
    assert len(wrong.loc['2026-06-10']) == 40 and wrong.close.eq(200).all()
    assert len(read_symbol(built, 'THIN').loc['2026-06-08']) == 40


def test_gap_stays_empty_when_sources_disagree_or_have_nothing(built):
    assert '2026-06-01' not in read_symbol(built, 'STEP').index.strftime('%Y-%m-%d')
    assert '2026-06-01' not in read_symbol(built, 'ALONE').index.strftime('%Y-%m-%d')
    report = pd.read_csv(built.parents[1] / 'gap-fill-report.csv').set_index('symbol')
    assert report.loc['STEP', 'status'].str.startswith('scale_differs').all()


def test_single_precision_prices_are_restored_to_paise(tmp_path):
    frame = bars('2026-06-01', '2026-06-01', 1234.35).astype({c: 'float32' for c in ('open', 'high', 'low', 'close')})
    frame.reset_index().to_parquet(tmp_path / 'x.parquet')
    assert gaps.second_source(tmp_path / 'x.parquet').close.eq(1234.35).all()


def test_closing_auction_prints_are_left_out_but_continuous_trading_stays():
    frame = bars('2026-08-03', '2026-08-07', 100., minutes=375)
    clock = frame.index.hour * 60 + frame.index.minute
    auction = frame.loc[(clock < 915) | (clock == 928)]
    assert gaps.without_auction(auction).index.strftime('%H:%M').max() == '15:14'
    assert len(gaps.without_auction(frame)) == len(frame)
    later = bars('2026-12-07', '2026-12-08', 100., minutes=375)
    assert gaps.without_auction(pd.concat([auction, later])).loc['2026-12-07':].equals(later)


def test_older_history_stops_at_a_long_break():
    whole = bars('2026-01-01', '2026-03-31', 100., minutes=1)
    sessions = pd.DatetimeIndex(whole.index.normalize().unique())
    broken = without(whole, '2026-01-20', '2026-02-10')
    start = pd.Timestamp('2026-03-02', tz=gaps.IST)
    assert gaps.unbroken_history(broken, start, sessions).index[0].strftime('%Y-%m-%d') == '2026-02-11'
    assert len(gaps.unbroken_history(whole, start, sessions)) == len(whole)


def test_candle_outside_the_official_day_range_is_dropped():
    frame = bars('2021-04-26', '2021-04-27', 17., minutes=2)
    frame.iloc[2, 1] = 27.7
    assert gaps.outside_official_range(frame, 'JWL').tolist() == [False, False, True, False]
    assert not gaps.outside_official_range(frame, 'OTHER').any()


def test_only_shards_that_can_hold_the_stock_are_read():
    ranges = [('a', 'ABB', 'HFCL'), ('b', 'HFCL', 'M&M'), ('c', 'NAVA', 'VEDL')]
    assert files_holding(ranges, 'HFCL') == ['a', 'b'] and files_holding(ranges, 'ZZZ') == []
