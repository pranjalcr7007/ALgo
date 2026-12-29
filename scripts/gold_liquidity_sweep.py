"""Backtest of the YouTube "gold liquidity sweep" rule on 5-minute candles.

Signals use 5-minute candles; entries, stops and targets are followed on 1-minute candles.

Rules, assumptions and results: docs/gold-liquidity-sweep.md. Research only; not
connected to the production strategy or to paper trading.
"""
from __future__ import annotations

import argparse
import glob
import zipfile
from dataclasses import dataclass, replace
from pathlib import Path

import numba as nb
import numpy as np
import pandas as pd

GST = 1.18
# (market-order fee, limit-order fee, slippage per market order), share of price
COSTS = {
    "none": (0.0, 0.0, 0.0),
    "mudrex": (0.0005 * GST, 0.0002 * GST, 0.0001),
    "alpha6": (0.0003 * GST, 0.00012 * GST, 0.0001),
}


@dataclass(frozen=True)
class Rules:
    level: str = "prev_day"  # or "today": the running high/low, at least an hour old
    rr: float = 2.0
    buffer: float = 0.0005  # stop this far past the sweep (about $2 at $4,300)
    day_stop: bool = False  # stop past the day's extreme instead of this sweep's
    atr_min: float = 0.0  # day range so far / 14-day ATR
    trend: str = ""  # "daily": prior close vs EMA20; "hourly": vs 50-hour EMA
    round_stop: bool = False  # move a stop near a $10 level $3 past it
    stop_scale: float = 1.0  # 12/21 reproduces the video's tightened stop
    pullback: float = 0.0  # limit order this share of the way back to the stop
    every_sweep: bool = False  # otherwise first sweep per side per day
    day_exit: bool = False
    min_stop: float = 0.0  # widen any stop closer than this share of price
    weekdays: bool = False
    side: int = 0
    close_at_end: bool = False  # value a trade still open at the end of the data instead of leaving it out


def resample(m: pd.DataFrame, tf: str = "5min", offset: str = "0min") -> pd.DataFrame:
    return m.resample(tf, **({} if tf.endswith("D") else {"offset": offset})).agg({"o": "first", "h": "max", "l": "min", "c": "last", "v": "sum"}).dropna()


def features(minute: pd.DataFrame, day_offset: str = "0h", tf: str = "5min", weekly: bool = False,
             bar_offset: str = "0min", min_bars: int = 60) -> dict:
    """Everything a rule may use at the close of each signal bar, from past data only.

    `bar_offset` lines candles up with a market that opens at, say, 9:15.
    `weekly` uses last week's high and low as the levels instead of yesterday's.
    """
    bars = resample(minute)
    day = (bars.index + pd.Timedelta(day_offset)).floor("D")
    g = bars.groupby(day)
    daily = g.agg(o=("o", "first"), h=("h", "max"), l=("l", "min"), c=("c", "last"), n=("c", "size"))
    daily = daily[daily.n >= min_bars]  # a few stray candles are not a trading day
    pc = daily.c.shift()
    tr = np.maximum(daily.h, pc) - np.minimum(daily.l, pc)
    atr = tr.ewm(alpha=1 / 14, min_periods=14, adjust=False).mean()
    ema = daily.c.ewm(span=20, min_periods=20, adjust=False).mean()
    prior = pd.DataFrame(
        {"pdh": daily.h, "pdl": daily.l, "atr": atr, "up": np.sign(daily.c - ema)}
    ).shift()
    if weekly:
        monday = daily.index - pd.to_timedelta(daily.index.dayofweek, unit="D")
        week = daily.groupby(monday).agg(pdh=("h", "max"), pdl=("l", "min")).shift()
        prior[["pdh", "pdl"]] = week.reindex(monday).values
    if tf != "5min":
        bars = resample(minute, tf, bar_offset)
        day = (bars.index + pd.Timedelta(day_offset)).floor("D")
    period = day - pd.to_timedelta(day.dayofweek, unit="D") if weekly else day
    prior = prior.reindex(day)
    span = int(pd.Timedelta("50h") / pd.Timedelta(tf))
    hourly = np.sign(bars.c - bars.c.ewm(span=span, min_periods=span, adjust=False).mean())
    end = bars.index + pd.Timedelta(tf)
    mday = (minute.index + pd.Timedelta(day_offset)).floor("D")
    return {
        # first minute after each signal bar, and the signal bar holding each minute
        "after": minute.index.searchsorted(end), "bar": bars.index.searchsorted(minute.index, "right") - 1,
        "mo": minute.o.values, "mh": minute.h.values, "ml": minute.l.values, "mc": minute.c.values,
        "mday": pd.factorize(mday)[0].astype(np.int64), "mindex": minute.index,
        "h": bars.h.values, "l": bars.l.values, "c": bars.c.values,
        "day": pd.factorize(day)[0].astype(np.int64),
        # a level's id per side: a new id is a new level, with its own first sweep
        "perh": pd.factorize(period)[0].astype(np.int64), "perl": pd.factorize(period)[0].astype(np.int64),
        # optional fixed target prices for sells and buys
        "th": np.full(len(bars), np.nan), "tl": np.full(len(bars), np.nan), "bindex": bars.index,
        "wd": np.asarray(day.dayofweek, dtype=np.int64),
        "pdh": prior.pdh.values, "pdl": prior.pdl.values, "atr": prior.atr.values,
        "daily": prior.up.fillna(0).values, "hourly": hourly.fillna(0).values,
    }


@nb.njit(cache=True)
def _run(after, bar, mo, mh, ml, mc, mday, h, l, c, day, perh, perl, th, tl, wd, pdh, pdl, atr, trend, use_trend, today, rr, buf, day_stop,
         atr_min, round_stop, stop_scale, pullback, every, day_exit, weekdays, side_only,
         min_stop, close_at_end):
    n, nm = len(h), len(mo)
    out = []
    missed = 0
    busy = -1  # last bar on which a trade or pending order is still active
    dh = dl = 0.0
    ext = np.zeros(2)
    active = np.zeros(2, nb.boolean)
    done = np.zeros(2, nb.boolean)
    dstart = 0
    old_h = old_l = np.nan
    for i in range(n - 1):
        if i == 0 or day[i] != day[i - 1]:
            dh, dl, dstart = h[i], l[i], i
            old_h = old_l = np.nan
        if i == 0 or perh[i] != perh[i - 1]:
            active[0] = done[0] = False
        if i == 0 or perl[i] != perl[i - 1]:
            active[1] = done[1] = False
        dh, dl = max(dh, h[i]), min(dl, l[i])
        if today:
            j = i - 12
            if j >= dstart:
                old_h = h[j] if np.isnan(old_h) else max(old_h, h[j])
                old_l = l[j] if np.isnan(old_l) else min(old_l, l[j])
            # the level must have stood unbroken for the hour before this bar
            hi, lo = old_h, old_l
            if j >= dstart:
                for k in range(j + 1, i):
                    if h[k] > hi and not active[0]:
                        hi = np.nan
                        break
                for k in range(j + 1, i):
                    if l[k] < lo and not active[1]:
                        lo = np.nan
                        break
        else:
            hi, lo = pdh[i], pdl[i]
        for s in range(2):  # 0 = high swept, sell; 1 = low swept, buy
            d = -1 if s == 0 else 1
            lev = hi if s == 0 else lo
            px = h[i] if s == 0 else l[i]
            if np.isnan(lev):
                active[s] = False
                continue
            if (px - lev) * -d > 0:
                ext[s] = px if not active[s] else (max(ext[s], px) if s == 0 else min(ext[s], px))
                active[s] = True
            elif not active[s]:
                continue
            if (c[i] - lev) * d <= 0:
                continue  # still beyond the level
            active[s] = False
            if done[s] and not every:
                continue
            if weekdays and wd[i] >= 5:
                continue
            if side_only != 0 and side_only != d:
                continue
            if atr_min > 0 and not (dh - dl >= atr_min * atr[i]):
                continue
            if use_trend and trend[i] != d:
                continue
            if i <= busy:
                continue
            x = (dh if s == 0 else dl) if day_stop else ext[s]
            stop = x * (1 - d * buf)
            if round_stop:
                r = np.floor(stop / 10) * 10 if d == 1 else np.ceil(stop / 10) * 10
                if abs(stop - r) <= 3:
                    stop = r - d * 3
            e = after[i]
            if e >= nm:
                continue
            entry = mo[e]
            if pullback > 0:
                want = c[i] + (stop - c[i]) * pullback
                e = -1
                for k in range(after[i], after[min(n - 1, i + 24)]):  # rests for two hours
                    if (ml[k] < want if d == 1 else mh[k] > want):
                        e = k
                        entry = min(want, mo[k]) if d == 1 else max(want, mo[k])
                        break
                if e < 0:
                    missed += 1
                    done[s] = True
                    busy = min(n - 1, i + 24)
                    continue
            stop = entry + (stop - entry) * stop_scale
            risk = (entry - stop) * d
            if risk <= 0:
                continue
            if risk < min_stop * entry:
                risk = min_stop * entry
                stop = entry - d * risk
            tgt = entry + d * rr * risk
            fixed = th[i] if s == 0 else tl[i]
            if not np.isnan(fixed):
                tgt = fixed
                if (tgt - entry) * d < risk:
                    continue  # not worth less than 1:1
            done[s] = True
            res, xp, why = -1, 0.0, 0
            for k in range(e, nm):
                if k > e and (mo[k] - stop) * d <= 0:
                    res, xp, why = k, mo[k], 0  # gapped through the stop
                    break
                if (ml[k] <= stop if d == 1 else mh[k] >= stop):
                    res, xp, why = k, stop, 0  # stop first if both are touched
                    break
                # on a limit fill the bar's extreme may predate the entry
                if (k > e or pullback == 0) and (mh[k] > tgt if d == 1 else ml[k] < tgt):
                    res, xp, why = k, tgt, 1
                    break
                if (day_exit and (k == nm - 1 or mday[k + 1] != mday[k])) or (close_at_end and k == nm - 1):
                    res, xp, why = k, mc[k], 2
                    break
            if res < 0:
                busy = n  # still open at the end of the data: left out, and nothing follows it
                continue
            busy = bar[res]
            out.append((float(e), float(res), float(d), entry, risk, xp, float(why)))
    return out, missed


COLS = ["e", "x", "d", "entry", "risk", "exit", "why"]


def run(f: dict, r: Rules) -> pd.DataFrame:
    trend = f[r.trend] if r.trend else f["daily"]
    out, missed = _run(
        f["after"], f["bar"], f["mo"], f["mh"], f["ml"], f["mc"], f["mday"],
        f["h"], f["l"], f["c"], f["day"], f["perh"], f["perl"], f["th"], f["tl"], f["wd"], f["pdh"], f["pdl"], f["atr"], trend,
        bool(r.trend), r.level == "today", r.rr, r.buffer, r.day_stop, r.atr_min, r.round_stop,
        r.stop_scale, r.pullback, r.every_sweep, r.day_exit, r.weekdays, r.side, r.min_stop, r.close_at_end)
    t = pd.DataFrame(out, columns=COLS).astype({"e": int, "x": int})
    t["time"], t["end"] = f["mindex"][t.e], f["mindex"][t.x]
    t.attrs["missed"] = missed
    return t


def net_r(t: pd.DataFrame, cost: str, funding: pd.Series | None = None, maker_entry=False) -> pd.Series:
    """Result of each trade in units of the money risked (1R = the stop distance)."""
    mkt, lim, slip = COSTS[cost]
    target = t.why == 1
    fee = t.entry * (lim if maker_entry else mkt + slip) + t.exit * np.where(target, lim, mkt + slip)
    pnl = (t.exit - t.entry) * t.d - fee
    if funding is not None and cost != "none":
        cum = np.r_[0, funding.cumsum().values]
        paid = cum[funding.index.searchsorted(t.end, "right")] - cum[funding.index.searchsorted(t.time, "right")]
        pnl = pnl - t.d * paid * t.entry
    return pnl / t.risk


def summary(t: pd.DataFrame, funding=None, maker_entry=False) -> dict:
    if len(t) < 2:
        return {"trades": len(t)}
    g, m, a = (net_r(t, k, funding, maker_entry) for k in ("none", "mudrex", "alpha6"))
    eq = (1 + 0.01 * m).cumprod()
    return {
        "trades": len(t), "win%": 100 * (g > 0).mean(), "stop%": 100 * (t.risk / t.entry).median(),
        # average move captured before costs, as a share of price: costs must be below this
        "edge%": 100 * ((t.exit - t.entry) * t.d / t.entry).mean(),
        "grossR": g.mean(), "gross_t": g.mean() / (g.std() / len(g) ** 0.5),
        "costR": (g - m).mean(), "mudrexR": m.mean(), "net_t": m.mean() / (m.std() / len(m) ** 0.5),
        "alpha6R": a.mean(), "ret1%": 100 * (eq.iloc[-1] - 1),
        "maxDD%": 100 * (eq / np.maximum(eq.cummax(), 1) - 1).min(),
    }


def random_entry(f: dict, t: pd.DataFrame, rr=2.0, runs=20, seed=1) -> np.ndarray:
    """Gross R with the same sides and stop sizes, entered at a random minute up to
    about two weeks away. (A random minute of the *same* day would peek: a day whose
    low gets swept is known to fall first.)"""
    rng = np.random.default_rng(seed)
    n = len(f["mo"])
    return np.array([
        _fixed(f["mo"], f["mh"], f["ml"],
               np.clip(t.e.values + rng.integers(-14400, 14400, len(t)), 0, n - 1),
               t.d.values, (t.risk / t.entry).values, rr) for _ in range(runs)])


@nb.njit(cache=True)
def _fixed(o, h, l, es, ds, risks, rr):
    tot = cnt = 0.0
    for q in range(len(es)):
        e, d = es[q], ds[q]
        risk = o[e] * risks[q]
        stop, tgt = o[e] - d * risk, o[e] + d * rr * risk
        for k in range(e, len(o)):
            if k > e and (o[k] - stop) * d <= 0:
                tot += (o[k] - o[e]) * d / risk
                cnt += 1
                break
            if (l[k] <= stop if d == 1 else h[k] >= stop):
                tot -= 1
                cnt += 1
                break
            if (h[k] > tgt if d == 1 else l[k] < tgt):
                tot += rr
                cnt += 1
                break
    return tot / max(cnt, 1)


def load_binance(folder: Path) -> pd.DataFrame:
    parts = []
    for name in sorted(glob.glob(str(folder / "*.zip"))):
        with zipfile.ZipFile(name) as z, z.open(z.namelist()[0]) as fh:
            x = pd.read_csv(fh, header=None, low_memory=False)
        parts.append(x[pd.to_numeric(x[0], errors="coerce").notna()].iloc[:, :6].astype(float))
    x = pd.concat(parts)
    ms = x[0].where(x[0] < 1e14, x[0] / 1000).astype("int64")  # microseconds since 2025 on spot
    x.index = pd.DatetimeIndex(pd.to_datetime(ms.values, unit="ms"))
    x = x[[1, 2, 3, 4, 5]].set_axis(list("ohlcv"), axis=1)
    return x[~x.index.duplicated()].sort_index()


def load_kaggle(path: Path) -> pd.DataFrame:
    x = pd.read_csv(path, sep=";", compression=None)
    x.index = pd.DatetimeIndex(pd.to_datetime(x.pop("Date"), format="mixed"))
    x = x.iloc[:, :5].set_axis(list("ohlcv"), axis=1).astype(float)
    x = x[~x.index.duplicated()].sort_index()
    return trim_bad_wicks(x)


def trim_bad_wicks(x: pd.DataFrame, limit=0.025) -> pd.DataFrame:
    """Cut a wick over 2.5% past the candle's body; none of these is a real gold move."""
    x = x.copy()
    top, bot = x[["o", "c"]].max(axis=1), x[["o", "c"]].min(axis=1)
    x["h"] = x.h.where(x.h <= top * (1 + limit), top)
    x["l"] = x.l.where(x.l >= bot * (1 - limit), bot)
    return x


def load_funding(folder: Path, symbol: str) -> pd.Series:
    x = pd.concat([pd.read_csv(p) for p in sorted(glob.glob(str(folder / f"{symbol}-*.zip")))])
    idx = pd.DatetimeIndex(pd.to_datetime(x.iloc[:, 0].astype("int64").values, unit="ms")).round("min")
    return pd.Series(x.iloc[:, 2].astype(float).values, index=idx).sort_index()


BASE = Rules()
ALL = replace(BASE, atr_min=0.7, trend="daily", round_stop=True)
VARIANTS = {
    "Base: screenshot rule, 1:2": BASE,
    "+ ATR 70%": replace(BASE, atr_min=0.7),
    "+ ATR 80%": replace(BASE, atr_min=0.8),
    "+ trend, daily EMA20": replace(BASE, trend="daily"),
    "+ trend, 50-hour EMA": replace(BASE, trend="hourly"),
    "+ stop past round number": replace(BASE, round_stop=True),
    "+ ATR 70%, trend, round stop": ALL,
    "tight stop (12/21)": replace(BASE, stop_scale=12 / 21),
    "pullback entry (halfway)": replace(BASE, pullback=0.5),
    "today's high/low": replace(BASE, level="today"),
    "today's high/low + ATR 70%": replace(BASE, level="today", atr_min=0.7),
    "today's high/low + ATR 70% + trend": replace(BASE, level="today", atr_min=0.7, trend="daily"),
    "stop past day's extreme": replace(BASE, day_stop=True),
    "every sweep, not just first": replace(BASE, every_sweep=True),
    "close at day end": replace(BASE, day_exit=True),
    "weekdays only": replace(BASE, weekdays=True),
    "target 1:1": replace(BASE, rr=1.0),
    "target 1:3": replace(BASE, rr=3.0),
    "buys only": replace(BASE, side=1),
    "sells only": replace(BASE, side=-1),
}


def main() -> None:
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("data", type=Path, help="folder made by download_gold_1m.sh")
    p.add_argument("--out", type=Path, required=True)
    a = p.parse_args()
    a.out.mkdir(parents=True, exist_ok=True)
    xaut, xau = load_binance(a.data / "perp_xaut"), load_binance(a.data / "perp_xau")
    spot = load_kaggle(a.data / "xauusd_1m.download")
    fx, fa = load_funding(a.data / "fund", "XAUTUSDT"), load_funding(a.data / "fund", "XAUUSDT")
    sets = {
        "XAUT perp 2026": (features(xaut), fx),
        "XAUT perp 2026, IST day": (features(xaut, "5h30min"), fx),
        "XAU perp 2026": (features(xau["2025-12-20":]), fa),  # first days after listing are broken
        "Spot gold 2005-2014": (features(spot["2004-10":"2014"]), None),
        "Spot gold 2015-Jan 2026": (features(spot["2014-10":]), None),
    }
    rows, trades = [], []
    for name, (f, fund) in sets.items():
        for label, r in VARIANTS.items():
            t = run(f, r)
            s = summary(t, fund, r.pullback > 0)
            if r.pullback:
                s["filled%"] = 100 * len(t) / max(len(t) + t.attrs["missed"], 1)
            rows.append({"data": name, "variant": label, **s})
            if label in ("Base: screenshot rule, 1:2", "+ ATR 70%, trend, round stop"):
                trades.append(t.assign(data=name, variant=label, gross_R=net_r(t, "none"),
                                       net_R=net_r(t, "mudrex", fund)))
        rnd = random_entry(f, run(f, BASE))
        rows.append({"data": name, "variant": "random time within 2 weeks", "grossR": rnd.mean()})
    res = pd.DataFrame(rows)
    res.to_csv(a.out / "summary.csv", index=False, float_format="%.4f")
    pd.concat(trades).drop(columns=["e", "x"]).to_csv(a.out / "trades.csv", index=False, float_format="%.5f")
    pd.set_option("display.width", 220, "display.max_rows", 500, "display.max_columns", 30)
    for name in sets:
        print("\n##", name)
        print(res[res.data == name].drop(columns="data").round(3).to_string(index=False))


if __name__ == "__main__":
    main()
