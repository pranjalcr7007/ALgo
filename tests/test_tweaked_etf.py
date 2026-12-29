import numpy as np
import pandas as pd
import pytest

from nifty_strategy.shared_etf import SharedETF
from nifty_strategy.tweaked_etf import TWEAKS, TweakedETF, review_features
from scripts.backtest_full_system import intraday_reviews

IST = 'Asia/Kolkata'
DAYS = pd.bdate_range('2022-12-01', '2024-01-12')
MONDAY = pd.Timestamp('2024-01-08')
STAMP = pd.Timestamp('2024-01-08 14:00', tz=IST)


def book(kind=TweakedETF, falling_index=False, **options):
    wave = np.sin(np.arange(len(DAYS)))
    # E8 is the strongest; E7 moves exactly like it, the others alternate. E6 swings most.
    close = {f'E{k}': pd.Series(100*np.exp(.0003*(k+1)*np.arange(len(DAYS))+(.03 if k == 6 else .002)*(wave if k >= 7 else np.roll(wave, k+1))), index=DAYS)
             for k in range(9)}
    frames = {s: pd.DataFrame(dict(open=c, high=c, low=c, close=c, volume=1_000_000.)) for s, c in close.items()}
    past = {}
    reviews = intraday_reviews(frames, DAYS, MONDAY, 'weekly', 285, {s: pd.DataFrame(dict(known=c, fill=c)) for s, c in close.items()}, past=past)
    index = pd.Series(np.linspace(200, 100, len(DAYS)) if falling_index else np.linspace(100, 200, len(DAYS)), index=DAYS)
    extra = {} if kind is SharedETF else dict(features={d: review_features(p, index, d) for d, p in past.items()})
    result = kind(frames, None, DAYS, leverage=1., review_frequency='weekly', stop_check='daily', intraday=reviews, **extra, **options)
    result.observe_nav(STAMP, 100_000.)
    return result


def buy(b, cash=100_000.):
    cash += b.intraday_review(STAMP)
    return cash+b.entries(STAMP, cash+b.gross(), b.gross())


def test_without_tweaks_it_trades_like_the_production_rotation():
    plain, tweaked = book(SharedETF), book()
    assert buy(plain) == buy(tweaked) and plain.positions == tweaked.positions and len(plain.positions) == 6
    with pytest.raises(ValueError):
        book(tweaks=dict(typo=1))
    assert set(TWEAKS) >= {'slots', 'keep', 'trim'}


def test_places_holding_band_and_related_etfs():
    b = book(tweaks=dict(slots=4))
    buy(b)
    assert set(b.positions) == {'E8', 'E7', 'E6', 'E5'}
    b = book(tweaks=dict(slots=2, max_corr=.95))
    buy(b)
    assert 'E8' in b.positions and 'E7' not in b.positions    # moves like the better-ranked E8
    for keep, stays in ((None, False), (7, True)):
        b = book(tweaks=dict(keep=keep))
        b.positions['E2'] = dict(quantity=1, entry_time=STAMP-pd.Timedelta(days=7), entry_price=100., peak=100., cost=100., buy_fee=0.)
        b.marks['E2'] = 100.
        b.intraday_review(STAMP)
        assert ('E2' in b.positions) == stays    # rank 7


def test_size_falls_with_volatility_a_weak_market_and_an_account_fall():
    usual, calm = book(), book(tweaks=dict(target_vol=.1))
    buy(usual), buy(calm)
    value = lambda b, s: b.positions[s]['quantity']*b.marks[s]
    assert value(calm, 'E6') < .5*value(usual, 'E6') and value(calm, 'E3') == value(usual, 'E3')
    weak, strong = book(tweaks=dict(regime=(200, .5)), falling_index=True), book(tweaks=dict(regime=(200, .5)))
    buy(weak), buy(strong)
    assert abs(value(weak, 'E8')/value(strong, 'E8')-.5) < .02
    fallen = book(tweaks=dict(brake=(.2, .5)))
    fallen.observe_nav(STAMP, 130_000.), fallen.observe_nav(STAMP, 100_000.)
    buy(fallen)
    assert abs(value(fallen, 'E8')/value(usual, 'E8')-.5) < .02


def test_trimming_sells_only_the_excess_and_keeps_the_books():
    b = book(tweaks=dict(trim=.25))
    b.positions['E8'] = dict(quantity=400, entry_time=STAMP-pd.Timedelta(days=7), entry_price=100., peak=100., cost=40_000., buy_fee=8.)
    b.marks['E8'] = 100.
    b.intraday_review(STAMP)
    p, sold = b.positions['E8'], b.trades[0]
    assert sold['exit_reason'] == 'Trim' and sold['quantity']+p['quantity'] == 400
    assert abs(b.value('E8')-100_000/6) < b.marks['E8'] and abs(p['cost']/p['quantity']-100) < 1e-9


def test_grown_winners_leave_less_room_for_new_buys_under_the_gross_cap():
    held = dict(quantity=900, entry_time=STAMP-pd.Timedelta(days=7), entry_price=100., peak=100., cost=90_000., buy_fee=0.)
    b = book(tweaks=dict(gross_cap=True))
    b.positions['E8'], b.marks['E8'] = dict(held), 100.
    b.observe_nav(STAMP, 100_000.)
    b.intraday_review(STAMP)
    b.entries(STAMP, 100_000., b.gross())
    assert set(b.positions) == {'E8'}
