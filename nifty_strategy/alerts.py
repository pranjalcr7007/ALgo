"""Local durable alert inbox; optional Telegram delivery, disabled unless configured."""
import json
import os
from pathlib import Path
import sqlite3
import requests
import pandas as pd
from .data import read_symbol
from .strategy import signals, TZ


class AlertInbox:
    def __init__(self, path):
        Path(path).parent.mkdir(parents=True, exist_ok=True)
        self.db = sqlite3.connect(path)
        self.db.execute("CREATE TABLE IF NOT EXISTS alerts (id TEXT PRIMARY KEY, payload TEXT NOT NULL, delivered INTEGER NOT NULL DEFAULT 0)")
        self.db.commit()

    def add(self, symbol, timestamp, config_id, payload):
        key = f"{symbol}|{timestamp.isoformat()}|{config_id}"
        cur = self.db.execute("INSERT OR IGNORE INTO alerts(id,payload) VALUES (?,?)", (key, json.dumps(payload)))
        self.db.commit()
        return bool(cur.rowcount)

    def deliver(self):
        token, chat = os.getenv("TELEGRAM_BOT_TOKEN"), os.getenv("TELEGRAM_CHAT_ID")
        if not token or not chat:
            return
        for key, payload in self.db.execute("SELECT id,payload FROM alerts WHERE delivered=0").fetchall():
            response = requests.post(f"https://api.telegram.org/bot{token}/sendMessage",
                                     json={"chat_id":chat,"text":payload}, timeout=15)
            if response.status_code != 200 or not response.json().get("ok"):
                raise RuntimeError("Telegram delivery failed; alert remains pending")
            self.db.execute("UPDATE alerts SET delivered=1 WHERE id=?", (key,))
            self.db.commit()

    def close(self):
        self.db.close()


def scan(root, universe, cfg, fundamentals, inbox_path, asof=None, quarterly=None):
    now = pd.Timestamp(asof) if asof else pd.Timestamp.now(tz=TZ)
    if now.tzinfo is None:
        raise ValueError("asof must include a timezone")
    now = now.tz_convert(TZ)
    inbox = AlertInbox(inbox_path)
    alerts, errors = [], []
    try:
        for symbol in sorted(universe.symbol.unique()):
            try:
                # Approximately 100 regular sessions, enough for default hourly EMA warmup.
                # For longer custom lookbacks, read all cached history to avoid silently shortening warmup.
                minutes = read_symbol(root, symbol)
                minutes = minutes.loc[minutes.index + pd.Timedelta(minutes=1) <= now]
                f = fundamentals.loc[fundamentals.symbol.eq(symbol)] if fundamentals is not None else None
                q = quarterly.loc[quarterly.symbol.eq(symbol)] if quarterly is not None else None
                result = signals(minutes, cfg, f, asof=now, quarterly=q)
                # Catch delayed polls, but never issue yesterday's signal as a current buy.
                fresh = result.loc[(result.index > now-pd.Timedelta(minutes=cfg.signal_minutes+5)) &
                                   (result.index.normalize() == now.normalize()) & result.buy]
                if cfg.intraday and now.strftime("%H:%M") >= cfg.square_off:
                    fresh = fresh.iloc[:0]
                for timestamp, row in fresh.iterrows():
                    payload = {"type":"BUY_SIGNAL", "symbol":symbol, "signal_time":timestamp.isoformat(),
                               "reference_close":row.close, "atr":row.atr, "supertrend":row.supertrend,
                               "score":float(row.score) if pd.notna(row.score) else None,
                               "config_id":cfg.fingerprint,
                               "note":"Signal only; no order placed. Stop/target derive from actual entry."}
                    if inbox.add(symbol, timestamp, cfg.fingerprint, payload):
                        print(json.dumps(payload), flush=True)
                        alerts.append(payload)
            except (ValueError, FileNotFoundError) as exc:
                errors.append({"symbol":symbol, "error":str(exc)})
        inbox.deliver()
    finally:
        inbox.close()
    if errors:
        raise ValueError(f"Scan incomplete: {errors[:10]} ({len(errors)} symbols failed)")
    return alerts
