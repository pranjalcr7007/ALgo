"""Shared-cash, long-only event simulator; batches keep the universe off RAM."""
from dataclasses import asdict
import heapq
import json
from pathlib import Path
import numpy as np
import pandas as pd
import pyarrow.parquet as pq
from .data import read_symbol
from .strategy import signals, resample_closed, TZ


COLUMNS = ["timestamp", "open", "high", "low", "close", "volume", "buy", "exit", "atr", "prior_volume", "last"]


def execution_frame(minutes, decisions):
    out = minutes.copy()
    out["buy"], out["exit"], out["atr"] = False, False, np.nan
    out["prior_volume"] = out.volume.shift().fillna(0)
    # A close-time decision is filled at the next observed minute's open.
    positions = out.index.searchsorted(decisions.index)
    valid = positions < len(out)
    mapped = decisions.loc[valid, ["buy", "exit", "atr"]].copy()
    mapped.index = out.index[positions[valid]]
    mapped = mapped[~mapped.index.duplicated(keep="last")]
    out.loc[mapped.index, ["buy", "exit", "atr"]] = mapped
    out["last"] = False
    if len(out):
        out.iloc[-1, out.columns.get_loc("last")] = True
    return out.reset_index()[COLUMNS]


def rows(path):
    for batch in pq.ParquetFile(path).iter_batches(batch_size=1024, columns=COLUMNS):
        yield from batch.to_pandas().itertuples(index=False, name=None)


def simulate(streams, cfg):
    heap, positions, marks, trades, daily = [], {}, {}, [], {}
    session_numbers, session_dates = {}, {}
    cash = cfg.initial_cash
    peak, worst_drawdown, rejected = cash, 0., 0
    fees, slip = cfg.fee_bps_per_side/10000, cfg.slippage_bps/10000
    first_t = last_t = None
    for symbol, stream in sorted(streams.items()):
        iterator = iter(stream)
        row = next(iterator, None)
        if row is not None:
            heapq.heappush(heap, (row[0], symbol, row, iterator))

    def equity():
        return cash + sum(p["quantity"]*marks[s] for s, p in positions.items())

    def sell(symbol, price, timestamp, reason):
        nonlocal cash
        p = positions.pop(symbol)
        fill = price*(1-slip)
        proceeds = p["quantity"]*fill*(1-fees)
        cash += proceeds
        trades.append({"symbol":symbol, **p, "exit_time":timestamp, "exit_price":fill,
                       "exit_reason":reason, "pnl":proceeds-p["cost"],
                       "fees":p["quantity"]*(p["entry_price"]+fill)*fees})

    while heap:
        stamp = heap[0][0]
        first_t = first_t or stamp
        last_t = stamp
        batch = []
        while heap and heap[0][0] == stamp:
            _, symbol, row, iterator = heapq.heappop(heap)
            following = next(iterator, None)
            session_last = following is None or following[0].date() != row[0].date()
            batch.append((symbol, row, session_last))
            if following is not None:
                heapq.heappush(heap, (following[0], symbol, following, iterator))
        for symbol, _, _ in batch:
            if session_dates.get(symbol) != stamp.date():
                session_numbers[symbol] = session_numbers.get(symbol, -1) + 1
                session_dates[symbol] = stamp.date()
        # Mark at the opening prices before position sizing (never this minute's close).
        for symbol, row, _ in batch:
            marks[symbol] = row[1]
        # Open-time exits release cash before open-time entries.
        for symbol, r, _ in batch:
            if symbol not in positions:
                continue
            p = positions[symbol]
            square_off = cfg.intraday and (stamp.strftime("%H:%M") >= cfg.square_off or stamp.date() > p["entry_time"].date())
            if cfg.stop_loss_enabled and r[1] <= p["stop"]:
                sell(symbol, r[1], stamp, "gap_stop")
            elif cfg.target_enabled and r[1] >= p["target"]:
                sell(symbol, p["target"], stamp, "target")
            elif r[7] or square_off:
                sell(symbol, r[1], stamp, "session_exit" if square_off else "trend_exit")
        for symbol, r, _ in batch:
            if not r[6] or symbol in positions:
                continue
            if cfg.intraday and stamp.strftime("%H:%M") >= cfg.square_off:
                continue
            if len(positions) >= cfg.max_positions or not np.isfinite(r[8]) or r[8] <= 0:
                rejected += 1
                continue
            price = r[1]*(1+slip)
            distance = price*cfg.stop_loss_pct
            nav = equity()
            quantity = int(min(nav*cfg.risk_per_trade/(distance+price*2*(fees+slip)),
                               nav*cfg.max_position_fraction/price,
                               cash/(price*(1+fees)), r[9]*cfg.max_volume_participation))
            if quantity < 1:
                rejected += 1
                continue
            cost = quantity*price*(1+fees)
            positions[symbol] = {"entry_time":stamp, "entry_price":price, "quantity":quantity,
                                 "stop":price-distance, "target":price*(1+cfg.target_pct),
                                 "high_water":price, "cost":cost, "entry_session":session_numbers[symbol]}
            cash -= cost
        # Stop-first when both barriers occur in a minute; conservative OHLC ambiguity policy.
        for symbol, r, session_last in batch:
            if symbol in positions:
                p = positions[symbol]
                p["high_water"] = max(p["high_water"], r[2])
                if cfg.trailing_stop_enabled:
                    p["stop"] = max(p["stop"], p["high_water"] * (1-cfg.trailing_stop_pct))
                if cfg.stop_loss_enabled and r[3] <= p["stop"]:
                    sell(symbol, p["stop"], stamp+pd.Timedelta(minutes=1), "stop")
                elif cfg.target_enabled and r[2] >= p["target"]:
                    sell(symbol, p["target"], stamp+pd.Timedelta(minutes=1), "target")
                elif (cfg.max_holding_sessions and session_last and
                      session_numbers[symbol]-p["entry_session"] >= cfg.max_holding_sessions):
                    sell(symbol, r[4], stamp+pd.Timedelta(minutes=1), "max_holding")
                elif r[10]:
                    sell(symbol, r[4], stamp+pd.Timedelta(minutes=1), "end_of_data")
            marks[symbol] = r[4]
        nav = equity()
        peak = max(peak, nav)
        worst_drawdown = min(worst_drawdown, nav/peak-1)
        daily[stamp.date().isoformat()] = {"date":stamp.date().isoformat(), "equity":nav, "cash":cash, "positions":len(positions)}
    curve = pd.DataFrame(daily.values())
    trade_frame = pd.DataFrame(trades)
    if curve.empty:
        raise ValueError("No execution bars in the requested date range")
    returns = pd.concat([pd.Series([cfg.initial_cash]), curve.equity], ignore_index=True).pct_change().dropna()
    pnls = trade_frame.pnl if len(trade_frame) else pd.Series(dtype=float)
    losses, wins = -pnls[pnls < 0].sum(), pnls[pnls > 0].sum()
    days = max(1, (last_t-first_t).days)
    annual_return = (cash/cfg.initial_cash)**(365.25/days)-1 if days >= 365 else None
    summary = {"initial_cash":cfg.initial_cash, "final_equity":cash, "total_return":cash/cfg.initial_cash-1,
               "cagr":annual_return, "max_drawdown_minute_marks":worst_drawdown,
               "daily_sharpe_zero_risk_free":float(returns.mean()/returns.std()*np.sqrt(252)) if len(returns)>1 and returns.std()>0 else None,
               "trades":len(trades), "win_rate":float((pnls>0).mean()) if len(pnls) else None,
               "profit_factor":float(wins/losses) if losses else None,
               "rejected_entries":rejected, "start":str(first_t), "end":str(last_t)}
    return summary, trade_frame, curve


def run_backtest(root, universe, cfg, start, end, output, fundamentals=None, membership=None,
                 quarterly=None):
    output = Path(output)
    if (output/"summary.json").exists():
        raise ValueError("Choose a new output directory to preserve the previous run")
    output.mkdir(parents=True, exist_ok=True)
    prepared = output/"execution"
    prepared.mkdir(exist_ok=True)
    streams, coverage = {}, []
    start_t = pd.Timestamp(start, tz=TZ)
    end_t = pd.Timestamp(end, tz=TZ) + pd.Timedelta(days=1)
    if start_t >= end_t:
        raise ValueError("Invalid backtest range")
    for symbol in sorted(universe.symbol.unique()):
        minutes = read_symbol(root, symbol, end=end)
        if minutes.empty:
            raise ValueError(f"No candles for {symbol}")
        f = fundamentals.loc[fundamentals.symbol.eq(symbol)] if fundamentals is not None else None
        m = membership.loc[membership.symbol.eq(symbol)] if membership is not None else None
        q = quarterly.loc[quarterly.symbol.eq(symbol)] if quarterly is not None else None
        decisions = signals(minutes, cfg, f, m, quarterly=q)
        frame = execution_frame(minutes, decisions)
        frame = frame.loc[(frame.timestamp >= start_t) & (frame.timestamp < end_t)]
        if frame.empty:
            raise ValueError(f"No execution data for {symbol}")
        frame.loc[frame.index[-1], "last"] = True
        path = prepared/f"{symbol}.parquet"
        frame.to_parquet(path, index=False)
        streams[symbol] = rows(path)
        counts = minutes.groupby(minutes.index.date).size()
        coverage.append({"symbol":symbol, "first_bar":str(minutes.index[0]), "last_bar":str(minutes.index[-1]),
                         "minute_bars":len(minutes), "sessions_with_less_than_375_bars":int((counts<375).sum()),
                         "buy_signals_in_range":int(decisions.loc[(decisions.index >= start_t)&(decisions.index < end_t), "buy"].sum()),
                         "warmup_trend_bars":len(resample_closed(minutes.loc[minutes.index < start_t], cfg.trend_minutes))})
        print(f"Prepared {symbol}", flush=True)
    summary, trades, curve = simulate(streams, cfg)
    summary["research_caveats"] = [
        "Current universe snapshot: survivorship bias" if membership is None else "Membership intervals supplied; audit completeness and historical identities",
        "Quarterly entry gate uses supplied availability dates; verify whether these are actual publication timestamps or modeled dates" if cfg.fundamental_screen != "none" else ("Fundamentals use supplied publication timestamps" if cfg.fundamentals_enabled else "TECHNICAL ONLY: screenshot fundamental filter disabled"),
        "Missing, incomplete, or stale quarterly records pass through the fundamental veto" if cfg.fundamental_screen != "none" else "No quarterly entry veto configured",
        "Quality reversion blocks entries lacking enough completed sessions for its prior-high reference when quarterly data is evaluable" if cfg.fundamental_screen == "quality_reversion" else "No quality-reversion price-history gate configured",
        "Corporate actions require externally validated consistent price/volume adjustments; no corporate-action ledger",
        "Fees are configurable approximations; liquidity cap applies to entries, exits assume fills",
        "Coverage counts cannot distinguish exchange holidays from entirely missing sessions",
        "Bar-close signals can differ from Chartink forming-candle alerts",
    ]
    summary["config"] = asdict(cfg)
    summary["config_id"] = cfg.fingerprint
    (output/"summary.json").write_text(json.dumps(summary, indent=2, allow_nan=False))
    trades.to_csv(output/"trades.csv", index=False)
    curve.to_csv(output/"equity.csv", index=False)
    pd.DataFrame(coverage).to_csv(output/"coverage.csv", index=False)
    universe.to_csv(output/"universe.csv", index=False)
    return summary
