"""Can wider stops, slower candles or the setups from two more videos rescue the gold sweep rule?

Every combination is ranked on spot gold 2005-2014 only, then the winner is checked on
2015-Jan 2026 and on the 2026 perpetual contracts. See docs/gold-liquidity-sweep.md.
"""
from __future__ import annotations

import argparse
import itertools
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

import numba as nb
import numpy as np
import pandas as pd

from gold_liquidity_sweep import Rules, features, load_binance, load_funding, load_kaggle, net_r, run

YEARLY_FUNDING = 0.05  # assumed cost of holding a buy where no funding history exists


def result(t: pd.DataFrame, cost: str, funding=None) -> pd.Series:
    r = net_r(t, cost, funding)
    if funding is None:  # buys pay, sells receive nothing: deliberately cautious
        days = (t.end - t.time) / pd.Timedelta("1D")
        r = r - (t.d > 0) * YEARLY_FUNDING * days / 365 * t.entry / t.risk
    return r


def tstat(x):
    return x.mean() / (x.std() / len(x) ** 0.5) if len(x) > 2 else np.nan


def equity(r: np.ndarray, stop: np.ndarray, risk: float, cap: float):
    """Compounded account when each trade risks `risk`, with position size capped at cap x."""
    used = np.minimum(risk, cap * stop)
    eq = np.cumprod(np.maximum(1 + used * r, 0), axis=-1)
    dd = (eq / np.maximum(np.maximum.accumulate(eq, axis=-1), 1) - 1).min(axis=-1)
    return eq[..., -1] - 1, dd


@nb.njit(cache=True)
def _trend_side(h, l, c, day, atr, days, line, min_move, wing):
    """Swing levels inside a pullback that has held the `line` share of a big move."""
    n = len(h)
    hi, lo = np.full(n, np.nan), np.full(n, np.nan)
    idh, idl = np.zeros(n, np.int64), np.zeros(n, np.int64)
    start = np.zeros(day.max() + 2, np.int64)
    for i in range(n):
        if i == 0 or day[i] != day[i - 1]:
            start[day[i]] = i
    for i in range(n):
        s = start[max(day[i] - days + 1, 0)]
        if np.isnan(atr[i]) or i - s < 2 * wing + 2:
            continue
        a, b = s, s  # bars of the window's high and low, before the current bar
        for k in range(s, i):
            if h[k] >= h[a]:
                a = k
            if l[k] <= l[b]:
                b = k
        move = h[a] - l[b]
        if move < min_move * atr[i] or a == b:
            continue
        up = a > b
        top = a if up else b
        limit = h[a] - line * move if up else l[b] + line * move
        held = True
        for k in range(top, i + 1):
            if (c[k] < limit) if up else (c[k] > limit):
                held = False
                break
        if not held:
            continue
        # newest swing low (high) since the move ended, confirmed by `wing` bars on both sides
        for p in range(i - 1 - wing, top + wing - 1, -1):
            ok = True
            for q in range(1, wing + 1):
                if up and (l[p] > l[p - q] or l[p] >= l[p + q]):
                    ok = False
                if not up and (h[p] < h[p - q] or h[p] <= h[p + q]):
                    ok = False
            if ok:
                if up:
                    lo[i], idl[i] = l[p], p
                else:
                    hi[i], idh[i] = h[p], p
                break
    return hi, lo, idh, idl


def trend_side(f: dict, days: int, line: float) -> dict:
    hi, lo, idh, idl = _trend_side(f["h"], f["l"], f["c"], f["day"], f["atr"], days, line, 1.0, 3)
    return {**f, "pdh": hi, "pdl": lo, "perh": idh, "perl": idl}


def outer_swings(f: dict, bars: int) -> dict:
    """Highest high and lowest low of the last `bars` candles, ignoring the newest five."""
    h, l = pd.Series(f["h"]), pd.Series(f["l"])
    hi = h.rolling(bars - 5).max().shift(6).values
    lo = l.rolling(bars - 5).min().shift(6).values
    return {**f, "pdh": hi, "pdl": lo, "perh": _ids(hi), "perl": _ids(lo)}


def _ids(x: np.ndarray) -> np.ndarray:
    return np.cumsum(np.r_[True, (x[1:] != x[:-1]) & ~(np.isnan(x[1:]) & np.isnan(x[:-1]))]).astype(np.int64)


def profile(price: np.ndarray, vol: np.ndarray, step: float) -> tuple[float, float]:
    """Low and high of the price band holding 70% of volume, grown out from the busiest price."""
    k = np.round(price / step).astype(np.int64)
    base = k.min()
    v = np.bincount(k - base, weights=vol)
    a = b = int(v.argmax())
    got, want = v[a], 0.7 * v.sum()
    while got < want and (a > 0 or b < len(v) - 1):
        below = v[a - 1] if a > 0 else -1.0
        above = v[b + 1] if b < len(v) - 1 else -1.0
        if above >= below:
            b += 1
            got += above
        else:
            a -= 1
            got += below
    return (base + a - 0.5) * step, (base + b + 0.5) * step


def sessions(idx: pd.DatetimeIndex, broker_time: bool):
    """COMEX-style session date (new session 5 PM New York) and whether 4 PM IST has passed in it.
    Weekend minutes, which only the crypto contracts have, belong to no session (NaT)."""
    ny = (idx - pd.Timedelta("7h")).tz_localize("America/New_York", ambiguous="NaT", nonexistent="NaT") \
        if broker_time else idx.tz_localize("UTC").tz_convert("America/New_York")
    day = (ny.tz_localize(None) + pd.Timedelta("7h")).floor("D")
    day = day.where(day.dayofweek < 5)
    ist = ny.tz_convert("Asia/Kolkata").tz_localize(None)
    return day, np.asarray(ist >= day + pd.Timedelta("16h"))


def value_area(f: dict, minute: pd.DataFrame, kind: str, edge_target: bool, broker_time: bool = False) -> dict:
    """Value area edges as levels.

    "previous": yesterday's whole session, traded all of today.
    "today_to_4pm": today's session up to 4 PM IST, traded for the rest of it.
    "two_to_4pm": yesterday's session plus today's up to 4 PM IST, traded after that; this is
    what the video's chart shows."""
    day, late = sessions(minute.index, broker_time)
    ok = ~day.isna()
    price, vol = ((minute.h + minute.l + minute.c) / 3).values[ok], minute.v.values[ok]
    d, late = day[ok], late[ok]
    cut = np.flatnonzero(np.r_[True, d[1:] != d[:-1], True])
    va, full = {}, []
    for a, b in zip(cut[:-1], cut[1:]):
        noon = a + int((~late[a:b]).sum())  # first minute at or after 4 PM IST
        if kind == "today_to_4pm":
            x, y = a, noon
        elif not full:
            x = y = a
        else:
            x, y = full[0], (full[1] if kind == "previous" else noon)
        if y > x and vol[x:y].sum() > 0:
            va[d[a]] = profile(price[x:y], vol[x:y], price[x] * 0.0002)
        full = [a, b]
    va = pd.DataFrame.from_dict(va, orient="index", columns=["lo", "hi"])
    bday, blate = sessions(f["bindex"], broker_time)
    x = va.reindex(bday)
    lo, hi = x.lo.values.copy(), x.hi.values.copy()
    if kind != "previous":
        lo[~blate] = hi[~blate] = np.nan
    sid = pd.factorize(bday)[0].astype(np.int64)
    out = {**f, "pdh": hi, "pdl": lo, "perh": sid, "perl": sid}
    if edge_target:
        out.update(th=lo, tl=hi)
    return out


def catalogue(m: pd.DataFrame, broker_time: bool):
    """Yield (family, description, features, rules) for every combination tested."""
    base = {tf: features(m, tf=tf) for tf in ("5min", "15min", "1h")}
    levels = [(tf, "day", base[tf]) for tf in base]
    levels += [(tf, "week", features(m, tf=tf, weekly=True)) for tf in ("15min", "1h", "4h")]
    for (tf, lev, f), t, a, rr, s in itertools.product(
            levels, ("", "daily"), (0.0, 0.7), (1.0, 2.0, 3.0), (0.0, 0.005, 0.01)):
        yield "yesterday/last week", f"{tf} {lev}{' trend' if t else ''}{' atr70' if a else ''}", f, \
            Rules(trend=t, atr_min=a, rr=rr, min_stop=s)
    for tf, days, line in itertools.product(base, (1, 2), (0.5, 0.6)):
        f = trend_side(base[tf], days, line)
        for rr, s in itertools.product((2.5, 4.0), (0.0, 0.0025, 0.005, 0.01)):
            yield "trend-side sweep", f"{tf} {days}d move, holds {line:.0%}", f, Rules(rr=rr, min_stop=s)
    for tf, bars in itertools.product(base, (50, 100)):
        f = outer_swings(base[tf], bars)
        for t, rr, s in itertools.product(("", "daily"), (2.0, 3.0), (0.0, 0.0025, 0.005, 0.01)):
            yield "outer swing sweep", f"{tf} {bars} candles{' trend' if t else ''}", f, \
                Rules(trend=t, rr=rr, min_stop=s)
    for tf, kind, edge in itertools.product(("5min", "15min"), ("previous", "today_to_4pm", "two_to_4pm"), (False, True)):
        f = value_area(base[tf], m, kind, edge, broker_time)
        for rr, s in itertools.product((0.0,) if edge else (2.0, 3.0), (0.0, 0.0025, 0.005)):
            yield "value area sweep", f"{tf} {kind}{' to other edge' if edge else ''}", f, Rules(rr=rr, min_stop=s)


KEY = ["family", "setup", "rr", "min_stop"]


def run_all(args):
    """All combinations on one data set (runs in its own process)."""
    folder, name = args
    funding = start = None
    if name in SPOT:
        lo, hi, start = SPOT[name]
        m = load_kaggle(folder / "xauusd_1m.download")[lo:hi]
    else:
        sub, symbol, lo, start = PERP[name]
        m, funding = load_binance(folder / sub)[lo:], load_funding(folder / "fund", symbol)
    rows, trades = [], {}
    for fam, label, f, r in catalogue(m, name in SPOT):
        t = run(f, r)
        t = t[t.time >= start] if start else t
        if len(t) < 3:
            continue
        n, g = result(t, "mudrex", funding), net_r(t, "none")
        key = (fam, label, r.rr, r.min_stop)
        rows.append((name, *key, len(t), 100 * (g > 0).mean(), 100 * (t.risk / t.entry).median(),
                     100 * ((t.exit - t.entry) * t.d / t.entry).mean(), g.mean(), tstat(g), n.mean(), tstat(n),
                     result(t, "alpha6", funding).mean(), (t.d > 0).mean()))
        trades[key] = pd.DataFrame({"time": t.time, "d": t.d, "stop": t.risk / t.entry, "net": n, "gross": g})
    return rows, trades


SPOT = {"choose 2005-14": ("2004-10", "2014", None), "check 2015-26": ("2014-10", None, "2015")}
PERP = {"XAU perp Feb-Dec 2026": ("perp_xau", "XAUUSDT", "2025-12-20", "2026-02"),
        "XAUT perp 2026": ("perp_xaut", "XAUTUSDT", None, None)}
SETS = [*SPOT, *PERP]


def main() -> None:
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("data", type=Path)
    p.add_argument("--out", type=Path, required=True)
    a = p.parse_args()
    a.out.mkdir(parents=True, exist_ok=True)
    with ProcessPoolExecutor(4) as pool:
        done = list(pool.map(run_all, [(a.data, n) for n in SETS]))
    keep = {n: d[1] for n, d in zip(SETS, done)}
    res = pd.DataFrame([r for d in done for r in d[0]], columns=[
        "data", *KEY, "trades", "win%", "stop%", "edge%", "grossR", "gross_t", "netR", "net_t", "alpha6R", "buys"])
    res.to_csv(a.out / "improve.csv", index=False, float_format="%.4f")
    pd.set_option("display.width", 250, "display.max_columns", 40, "display.max_rows", 300, "display.max_colwidth", 60)
    wide = res.pivot(index=KEY, columns="data", values=["trades", "netR", "net_t", "grossR"])
    print("combinations:", len(wide))
    many = res[res.trades >= 30]  # a handful of trades says nothing
    g = many.assign(profitable=many.netR > 0, clear=many.net_t > 2).groupby(["family", "data"])
    print(g.agg(n=("netR", "size"), profitable=("profitable", "sum"), clear=("clear", "sum"), median_gross=("grossR", "median"),
                median_net=("netR", "median"), median_edge=("edge%", "median")).round(3))
    enough = (wide["trades"][SETS[0]] >= 30) & (wide["trades"][SETS[1]] >= 30)
    both = enough & (wide["netR"][SETS[0]] > 0) & (wide["netR"][SETS[1]] > 0)
    print("profitable in both spot periods:", both.sum())
    print(wide[both].round(3).to_string())
    print("rank agreement:", round(wide["net_t"][SETS[0]].rank().corr(wide["net_t"][SETS[1]].rank()), 2))
    ok = wide[wide["trades"][SETS[0]] >= 100]["net_t"][SETS[0]].dropna()
    full = res.set_index(KEY)
    picks = [ok.idxmax(), *(ok.xs(fam, level="family", drop_level=False).idxmax() for fam in ok.index.unique("family"))]
    for k in dict.fromkeys(picks):
        print("\nchosen on 2005-14:", k)
        print(full.loc[[k]].reset_index(drop=True).round(3).to_string(index=False))
    rng, out = np.random.default_rng(7), []
    for k in dict.fromkeys(picks):
        for name in SETS:
            t = keep[name].get(k)
            if t is None:
                continue
            n, st = t.net.values, t.stop.values
            yrs = max((t.time.max() - t.time.min()).days / 365, 0.1)
            pick = rng.integers(0, len(n), (1000, len(n)))
            for risk, cap in itertools.product((0.0025, 0.005, 0.01, 0.02, 0.05), (1, 3, 10)):
                tot, dd = equity(n, st, risk, cap)
                bt, bd = equity(n[pick], st[pick], risk, cap)
                out.append((*k, name, 100 * risk, cap, 100 * tot, 100 * (max(1 + tot, 0) ** (1 / yrs) - 1), 100 * dd,
                            100 * (bt < 0).mean(), 100 * (bd < -0.5).mean()))
    z = pd.DataFrame(out, columns=[*KEY, "data", "risk%", "max leverage", "total%", "per year%", "worst drop%",
                                   "chance of loss%", "chance of 50% drop%"])
    z.to_csv(a.out / "sizing.csv", index=False, float_format="%.2f")
    print("\nposition sizing, 1% risk and 3x cap for each family's pick")
    first = z[(z["risk%"] == 1) & (z["max leverage"] == 3)]
    print(first.round(1).to_string(index=False))


if __name__ == "__main__":
    main()
