"""Liquidity sweep buys on Nifty 50 stocks, as delivery and with MTF.

Stocks are the Nifty 50 members of January 2021, so nothing is picked with hindsight.
Settings are chosen on 2021-2023 entries and checked on 2024-2025 and 2026.
See docs/nifty50-sweeps.md. Research only.
"""
from __future__ import annotations

import argparse
import itertools
from concurrent.futures import ProcessPoolExecutor
from dataclasses import replace
from pathlib import Path

import numpy as np
import pandas as pd

from gold_liquidity_sweep import Rules, _fixed, features, run
from gold_sweep_improve import outer_swings, profile, trend_side

MEMBERS_JAN_2021 = """ADANIPORTS ASIANPAINT AXISBANK BAJAJ-AUTO BAJFINANCE BAJAJFINSV BPCL BHARTIARTL
BRITANNIA CIPLA COALINDIA DIVISLAB DRREDDY EICHERMOT GAIL GRASIM HCLTECH HDFCBANK HDFCLIFE HEROMOTOCO
HINDALCO HINDUNILVR ICICIBANK ITC IOC INDUSINDBK INFY JSWSTEEL KOTAKBANK LT M&M MARUTI NTPC NESTLEIND
ONGC POWERGRID RELIANCE SBILIFE SHREECEM SBIN SUNPHARMA TCS TATAMOTORS TATASTEEL TECHM TITAN UPL
ULTRACEMCO WIPRO""".split()  # HDFC, the 50th, merged into HDFC Bank in 2023 and has no data
CAPITAL, SLOTS, LEVERAGE = 100_000.0, 5, 4.0
SLIP = 0.0005  # per market order; targets are limit orders
KEY = ["family", "setup", "rr", "min_stop"]
PERIODS = {"choose 2021-23": ("2021", "2024"), "check 2024-25": ("2024", "2026")}


def fees(buy: np.ndarray, sell: np.ndarray, same_day: np.ndarray, mtf: bool):
    """Rupeezy trader-plan charges in rupees for buying `buy` and selling `sell` worth of stock.
    Mirrors nifty_strategy/rupeezy_costs.py (checked in the tests)."""
    if mtf:
        brokerage, pledge = 40.0, 50.0
    else:
        side = lambda v: np.where(same_day, np.minimum(20, v * 0.001), v * 0.001)
        brokerage, pledge = buy * 0.001 + side(sell), 0.0
    exchange, sebi = (buy + sell) * 306.99 / 1e7, (buy + sell) * 1e-6
    ipft = (buy + sell) * 1e-9
    dp = np.where(same_day, 0.0, 29.0)
    stt = np.where(same_day, sell * 0.00025, (buy + sell) * 0.001)
    stamp = np.where(same_day, buy * 0.00003, buy * 0.00015)
    return brokerage + pledge + exchange + sebi + ipft + dp + stt + stamp + 0.18 * (
        brokerage + pledge + exchange + sebi + ipft + dp)


def net_return(t: pd.DataFrame, mtf: bool, money=CAPITAL / SLOTS) -> pd.Series:
    """Profit after every charge as a share of the trader's own money in the trade."""
    lev = LEVERAGE if mtf else 1.0
    buy = money * lev * (1 + SLIP)
    sell = money * lev * t.exit / t.entry * np.where(t.why == 1, 1, 1 - SLIP)
    nights = (t.end.dt.normalize() - t.time.dt.normalize()).dt.days
    interest = money * (lev - 1) * 0.1499 * 1.18 * nights / 365
    return (sell - buy - fees(buy, sell, (nights == 0).values, mtf) - interest) / money


def value_area(f: dict, m: pd.DataFrame, days: int, edge: bool) -> dict:
    """Band holding 70% of the previous one or two sessions' volume."""
    day = m.index.floor("D")
    price, vol = ((m.h + m.l + m.c) / 3).values, m.v.values
    cut = np.flatnonzero(np.r_[True, day[1:] != day[:-1], True])
    va = {}
    for k in range(days, len(cut) - 1):
        a, b = cut[k - days], cut[k]
        if vol[a:b].sum() > 0:
            va[day[cut[k]]] = profile(price[a:b], vol[a:b], price[a] * 0.0005)
    x = pd.DataFrame.from_dict(va, orient="index", columns=["lo", "hi"]).reindex(f["bindex"].floor("D"))
    out = {**f, "pdh": x.hi.values, "pdl": x.lo.values}
    return {**out, "tl": x.hi.values} if edge else out


def catalogue(m: pd.DataFrame, min_bars=60):
    feat = lambda tf, weekly=False: features(m, tf=tf, weekly=weekly, bar_offset="15min", min_bars=min_bars)
    base = {tf: feat(tf) for tf in ("15min", "1h", "1D")}
    stops, buy = (0.0, 0.02, 0.04), Rules(side=1, close_at_end=True)
    levels = [("15min", "yesterday", base["15min"]), ("1h", "yesterday", base["1h"]),
              ("1h", "last week", feat("1h", True)), ("1D", "last week", feat("1D", True))]
    for (tf, lev, f), t, a, rr, s in itertools.product(levels, ("", "daily"), (0.0, 0.7), (2.0, 3.0, 5.0), stops):
        yield "yesterday/last week low", f"{tf} {lev}{' trend' if t else ''}{' atr70' if a else ''}", f, \
            replace(buy, trend=t, atr_min=a, rr=rr, min_stop=s)
    for tf, days, line in itertools.product(("15min", "1h"), (2, 10), (0.5, 0.6)):
        f = trend_side(base[tf], days, line)
        for rr, s in itertools.product((2.5, 4.0), stops):
            yield "trend-side sweep", f"{tf} {days}d move, holds {line:.0%}", f, replace(buy, rr=rr, min_stop=s)
    for tf, n in (("15min", 100), ("1h", 50), ("1D", 20), ("1D", 50)):
        f = outer_swings(base[tf], n)
        for t, rr, s in itertools.product(("", "daily"), (2.0, 3.0, 5.0), stops):
            yield "outer swing low", f"{tf} {n} candles{' trend' if t else ''}", f, \
                replace(buy, trend=t, rr=rr, min_stop=s)
    for tf, days, edge in itertools.product(("15min", "1h"), (1, 2), (False, True)):
        f = value_area(base[tf], m, days, edge)
        for rr, s in itertools.product((0.0,) if edge else (2.0, 3.0), stops):
            yield "value area low", f"{tf} {days} day{'s' if days > 1 else ''}{' to upper edge' if edge else ''}", f, \
                replace(buy, rr=rr, min_stop=s)


def load(folder: Path, sym: str) -> pd.DataFrame:
    m = pd.concat([pd.read_parquet(p, columns=["open", "high", "low", "close", "volume"])
                   for p in sorted((folder / "canon/stocks/minute" / sym).glob("*.parquet"))])
    m.index = pd.DatetimeIndex(m.index).tz_localize(None).as_unit("ns")
    m = m.set_axis(list("ohlcv"), axis=1).sort_index().astype(float)
    return m[:"2025-10-10"] if sym == "TATAMOTORS" else m  # demerged the next session


def load_2026(folder: Path, sym: str) -> pd.DataFrame:
    """Yahoo's hourly candles, with six months of history to warm up the averages."""
    m = pd.read_parquet(folder / "yh" / f"{'TMPV' if sym == 'TATAMOTORS' else sym}.h.parquet").loc["2025-07-01":"2026-12-28"]
    m.index = pd.DatetimeIndex(m.index).as_unit("ns")
    m = m[m.index.minute == 15]
    return m[~m.index.duplicated()].astype(float)


def one_stock(args):
    folder, sym, late = args
    m = load_2026(folder, sym) if late else load(folder, sym)
    out, rnd = [], np.random.default_rng(sum(map(ord, sym)))
    for fam, label, f, r in catalogue(m, 5 if late else 60):
        if late and label.startswith("15min"):
            continue
        t = run(f, r)
        if late:
            t = t[t.time >= "2026-01-01"]
        if t.empty:
            continue
        per_day = 7 if late else 375
        # same stock and stop, entered at a random time up to 20 sessions away
        gross = [_fixed(f["mo"], f["mh"], f["ml"], np.clip(t.e.values + rnd.integers(-20 * per_day, 20 * per_day, len(t)),
                 0, len(m) - 1), t.d.values, (t.risk / t.entry).values, r.rr) for _ in range(3)] if r.rr else [np.nan]
        t = t.drop(columns=["e", "x", "d"]).assign(sym=sym, family=fam, setup=label, rr=r.rr, min_stop=r.min_stop,
                                                 random_R=np.mean(gross))
        for c in ("sym", "family", "setup"):
            t[c] = t[c].astype("category")
        out.append(t)
    close = m.c.groupby(m.index.floor("D")).last().rename(sym)
    return pd.concat(out), close


def day_t(x: pd.Series, when: pd.Series) -> float:
    """t-statistic that treats all trades entered in one week as a single observation."""
    dev = (x - x.mean()).groupby(when.dt.to_period("W")).sum()
    return x.mean() * len(x) / (dev.pow(2).sum() ** 0.5) if len(x) > 2 else np.nan


def table(t: pd.DataFrame) -> pd.DataFrame:
    rows = []
    for k, g in t.groupby(KEY, observed=True):
        rows.append((*k, len(g), 100 * ((g.exit > g.entry).mean()), 100 * (g.risk / g.entry).median(),
                     (g.end - g.time).dt.days.mean(), 100 * (g.exit / g.entry - 1).mean(),
                     ((g.exit - g.entry) / g.risk).mean(), g.random_R.mean(),
                     100 * g.cash.mean(), day_t(g.cash, g.time), 100 * g.mtf.mean(), day_t(g.mtf, g.time)))
    return pd.DataFrame(rows, columns=[*KEY, "trades", "win%", "stop%", "days", "gross%", "grossR", "randomR",
                                       "cash%", "cash_t", "mtf%", "mtf_t"]).set_index(KEY)


def portfolio(t: pd.DataFrame, close: pd.DataFrame, mtf: bool, seed: int, lev=None):
    """Rs 1 lakh in five equal slots, whole shares, charges and interest included.
    Signals in the same minute are taken in random order. Returns the daily account value."""
    lev = (lev or LEVERAGE) if mtf else 1.0
    rng = np.random.default_rng(seed)
    t = t.assign(r=rng.random(len(t))).sort_values(["time", "r"])
    todo, k = list(t.itertuples()), 0
    cash, held, values = CAPITAL, [], []
    px = close.ffill()
    for day, row in px.iterrows():
        close_of_day = day + pd.Timedelta("1D")
        def settle(until):
            nonlocal cash, held
            keep = []
            for p, q, loan in held:
                if p.end <= until:
                    buy = q * p.entry * (1 + SLIP)
                    sell = q * p.exit * (1 if p.why == 1 else 1 - SLIP)
                    nights = (p.end.normalize() - p.time.normalize()).days
                    fee = float(fees(np.float64(buy), np.float64(sell), np.bool_(nights == 0), mtf))
                    cash += sell - loan - fee - loan * 0.1499 * 1.18 * nights / 365
                else:
                    keep.append((p, q, loan))
            held = keep
        while k < len(todo) and todo[k].time < close_of_day:
            p = todo[k]
            k += 1
            settle(p.time)
            if len(held) >= SLOTS or cash <= 0:
                continue
            nav = cash + sum(q * x.entry - loan for x, q, loan in held)
            own = min(nav / SLOTS, cash)
            q = int(own * 0.995 * lev / (p.entry * (1 + SLIP)))  # leaves room for charges
            if q < 1:
                continue
            cost = q * p.entry * (1 + SLIP)
            loan = cost * (1 - 1 / lev)
            cash -= cost - loan
            held.append((p, q, loan))
        settle(close_of_day)
        open_value = sum(q * row[p.sym] - loan * (1 + 0.1499 * 1.18 * (day - p.time.normalize()).days / 365)
                         for p, q, loan in held)
        values.append(cash + open_value)
    return pd.Series(values, index=px.index)


def describe(v: pd.Series) -> tuple[float, float, float]:
    yrs = (v.index[-1] - v.index[0]).days / 365
    v0 = v / v.iloc[0]
    return v.iloc[-1], 100 * (max(v0.iloc[-1], 0) ** (1 / yrs) - 1), 100 * (v / v.cummax() - 1).min()


def main() -> None:
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("data", type=Path)
    p.add_argument("--out", type=Path, required=True)
    p.add_argument("--symbols", type=Path, help="CSV of other stocks to use, with a symbol column")
    a = p.parse_args()
    a.out.mkdir(parents=True, exist_ok=True)
    syms = list(pd.read_csv(a.symbols).symbol) if a.symbols else MEMBERS_JAN_2021
    with ProcessPoolExecutor(4) as pool:
        res = list(pool.map(one_stock, [(a.data, s, late) for late in (False, True) for s in syms]))
    n = len(syms)
    trades = {"early": pd.concat([r[0] for r in res[:n]]), "2026": pd.concat([r[0] for r in res[n:]])}
    closes = {"early": pd.concat([r[1] for r in res[:n]], axis=1, sort=True), "2026": pd.concat([r[1] for r in res[n:]], axis=1, sort=True)["2026":]}
    for t in trades.values():
        t["cash"], t["mtf"] = net_return(t, False), net_return(t, True)
    sets = {k: trades["early"][(trades["early"].time >= lo) & (trades["early"].time < hi)] for k, (lo, hi) in PERIODS.items()}
    sets["check 2026"] = trades["2026"]
    tabs = {k: table(t) for k, t in sets.items()}
    allr = pd.concat(tabs, names=["period"])
    allr.to_csv(a.out / "nifty50.csv", float_format="%.4f")
    pd.set_option("display.width", 250, "display.max_columns", 40, "display.max_rows", 400)
    first, second = tabs["choose 2021-23"], tabs["check 2024-25"]
    print("combinations", len(first))
    for k, x in tabs.items():
        x = x[x.trades >= 30]
        print(k, "| n", len(x), "| delivery profitable", (x["cash%"] > 0).sum(), "clear", (x.cash_t > 2).sum(),
              "| MTF profitable", (x["mtf%"] > 0).sum(), "clear", (x.mtf_t > 2).sum(),
              "| beats random entry", (x.grossR > x.randomR).sum())
    print(allr[allr.trades >= 30].groupby(["family", "period"])[["gross%", "grossR", "randomR", "cash%", "mtf%"]].median().round(3))
    ok = first[first.trades >= 100]
    print("best by delivery:", ok["cash_t"].idxmax(), "| best by MTF:", ok["mtf_t"].idxmax())
    picks = {}
    for fam in ok.index.unique("family"):
        picks[fam] = ok.xs(fam, level="family", drop_level=False)["cash_t"].idxmax()
    out = []
    for why, k in picks.items():
        print("\nbest for", why, k)
        print(allr.xs(k, level=KEY).round(2).to_string())
        for name, t in {**sets, "all 2021-26": pd.concat([*sets.values()])}.items():
            t = t[(t[KEY] == list(k)).all(axis=1)]
            if t.empty:
                continue
            c = pd.concat(closes.values()) if name.startswith("all") else closes["2026"] if "2026" in name else closes["early"][PERIODS[name][0]:PERIODS[name][1]]
            c = c[c.index < PERIODS[name][1]] if name in PERIODS else c
            for how, mtf, lev in (("delivery", False, None), ("MTF 2x", True, 2.0), ("MTF 4x", True, 4.0)):
                runs = [describe(portfolio(t, c, mtf, s, lev)) for s in range(10)]
                e, y, d = np.median(runs, axis=0)
                out.append((why, name, how, e, min(r[0] for r in runs), max(r[0] for r in runs), y, d))
    print("\nRs 1 lakh in five slots, middle of 10 random signal orders")
    z = pd.DataFrame(out, columns=["pick", "period", "how", "ends at", "worst order", "best order", "per year%", "worst drop%"])
    z.to_csv(a.out / "nifty50-portfolio.csv", index=False, float_format="%.1f")
    print(z.round(1).to_string(index=False))
    idx = pd.read_parquet(a.data / "yh/NSEI.d.parquet").c
    idx.index = idx.index.normalize()
    whole = 1.0
    for name in sets:
        lo, hi = PERIODS.get(name, ("2026", "2027"))
        c = closes["2026" if "2026" in name else "early"]
        c = c[(c.index >= lo) & (c.index < hi)].ffill()
        eq = (c / c.bfill().iloc[0]).mean(axis=1) * CAPITAL
        whole *= eq.iloc[-1] / CAPITAL
        i = idx[(idx.index >= lo) & (idx.index < hi)]
        print(name, "hold the same stocks", np.round(describe(eq), 1), "| Nifty 50", np.round(describe(i / i.iloc[0] * CAPITAL), 1))
    print("hold the same stocks, reset to equal weights in 2024 and 2026:", round(whole * CAPITAL))
    i = idx[idx.index >= "2021"]
    print("Nifty 50, all 2021-26", np.round(describe(i / i.iloc[0] * CAPITAL), 1))


if __name__ == "__main__":
    main()
