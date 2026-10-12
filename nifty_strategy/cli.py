import argparse
import json
import time
from pathlib import Path
import pandas as pd
from .config import load_config
from .data import fetch_universe, download, store_symbol
from .kite import fetch_kite_universe, download_kite
from .fyers import fetch_fyers_universe, download_fyers
from .backtest import run_backtest
from .alerts import scan
from .fundamental_screen import load_quarters
from .demo import demo
from .canonical import STOCK_MINUTES, UNIVERSE


def main():
    parser = argparse.ArgumentParser(description="Nifty 500 configurable strategy, research and alerts")
    parser.add_argument("--config", default="config/strategy.json")
    sub = parser.add_subparsers(dest="command", required=True)
    p = sub.add_parser("universe", help="Download current official Nifty 500 and map provider instruments")
    p.add_argument("--provider", choices=["fyers", "upstox", "kite"], default="fyers")
    p.add_argument("--out", default="data/universe.csv")
    p.add_argument("--constituents", help="Official downloaded CSV if the NSE download endpoint is unavailable")
    p = sub.add_parser("import", help="Import one symbol's minute CSV/Parquet, timestamp is timezone-aware candle start")
    p.add_argument("file")
    p.add_argument("--symbol", required=True)
    p.add_argument("--data", default="data/candles")
    p = sub.add_parser("download")
    p.add_argument("--provider", choices=["fyers", "upstox", "kite"], default="fyers")
    p.add_argument("--universe", default="data/universe.csv")
    p.add_argument("--data", default="data/candles")
    p.add_argument("--start", required=True)
    p.add_argument("--end", required=True)
    p = sub.add_parser("backtest")
    p.add_argument("--universe", default=str(UNIVERSE))
    p.add_argument("--data", default=str(STOCK_MINUTES))
    p.add_argument("--fundamentals")
    p.add_argument("--quarterly-fundamentals", help="Historical quarterly CSV for the configured entry gate")
    p.add_argument("--membership", help="CSV: symbol,effective_from,effective_to (exclusive)")
    p.add_argument("--start", required=True)
    p.add_argument("--end", required=True)
    p.add_argument("--out", required=True)
    for command in ("scan", "watch"):
        p = sub.add_parser(command)
        p.add_argument("--universe", default="data/universe.csv")
        p.add_argument("--data", default="data/candles")
        p.add_argument("--fundamentals")
        p.add_argument("--quarterly-fundamentals", help="Historical quarterly CSV for the configured entry gate")
        p.add_argument("--inbox", default="data/alerts.sqlite")
        if command == "scan":
            p.add_argument("--asof")
        else:
            p.add_argument("--provider", choices=["fyers", "upstox", "kite"], default="fyers")
            p.add_argument("--poll-seconds", type=int, default=60)
    p = sub.add_parser("demo")
    p.add_argument("--out", default="reports/demo")
    args = parser.parse_args()
    if args.command == "demo":
        print(json.dumps(demo(args.out), indent=2))
        return
    if args.command == "universe":
        fetcher = {"fyers":fetch_fyers_universe, "kite":fetch_kite_universe, "upstox":fetch_universe}[args.provider]
        result = fetcher(args.out, args.constituents)
        print(f"Saved {len(result)} constituents to {args.out}")
        return
    if args.command == "import":
        frame = pd.read_parquet(args.file) if Path(args.file).suffix == ".parquet" else pd.read_csv(args.file)
        store_symbol(args.data, args.symbol, frame)
        print(f"Imported {args.symbol}")
        return
    cfg = load_config(args.config)
    universe = pd.read_csv(args.universe)
    if universe.empty or universe.symbol.duplicated().any():
        raise ValueError("Universe must contain unique symbols")
    if args.command == "download":
        fn = {"fyers":download_fyers, "kite":download_kite, "upstox":download}[args.provider]
        fn(args.data, universe, args.start, args.end)
        return
    fundamentals = pd.read_csv(args.fundamentals) if args.fundamentals else None
    if cfg.fundamentals_enabled and fundamentals is None:
        raise ValueError("Provide --fundamentals or explicitly set fundamentals_enabled=false for technical-only mode")
    if cfg.fundamental_screen != "none" and not args.quarterly_fundamentals:
        raise ValueError("Provide --quarterly-fundamentals for the configured entry gate")
    quarterly = load_quarters(args.quarterly_fundamentals) if args.quarterly_fundamentals else None
    if args.command == "backtest":
        membership = pd.read_csv(args.membership) if args.membership else None
        print(json.dumps(run_backtest(args.data, universe, cfg, args.start, args.end, args.out,
                                      fundamentals, membership, quarterly), indent=2))
    elif args.command == "scan":
        result = scan(args.data, universe, cfg, fundamentals, args.inbox, args.asof, quarterly)
        print(f"Scan complete: {len(result)} new alerts")
    elif args.command == "watch":
        if args.poll_seconds < 30:
            raise ValueError("Poll interval must be at least 30 seconds")
        print("Polling enabled. Keep this process running; Ctrl-C to stop. Preload history for indicator warmup.", flush=True)
        while True:
            now = pd.Timestamp.now(tz="Asia/Kolkata")
            if now.weekday() < 5 and "09:15" <= now.strftime("%H:%M") <= "15:35":
                today = now.date().isoformat()
                if args.provider == "fyers":
                    download_fyers(args.data, universe, today, today)
                elif args.provider == "kite":
                    download_kite(args.data, universe, today, today)
                else:
                    download(args.data, universe, today, today, intraday=True)
                scan(args.data, universe, cfg, fundamentals, args.inbox, quarterly=quarterly)
            time.sleep(args.poll_seconds)


def entrypoint():
    try:
        main()
    except KeyboardInterrupt:
        print("Stopped")
    except Exception as exc:
        # HTTP exception strings may embed Telegram credentials in URLs; do not print them.
        import requests
        if isinstance(exc, requests.RequestException):
            raise SystemExit("Network request failed; check connectivity and provider status") from None
        raise SystemExit(str(exc)) from None


if __name__ == "__main__":
    entrypoint()
