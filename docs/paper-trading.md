# All-day paper trading

Runs the swing and ETF strategies on live Rupeezy prices with simulated money. It has no code path that sends an order. It uses only price data, history and the read-only margin calculator.

## Setup

Install the dependencies and log in to Rupeezy with `python scripts/rupeezy_connect.py`. The first login asks for the application ID and API secret and keeps them in `runtime/rupeezy/login.local.json`, which only your user can read and git ignores. The secret is stored as plain text. Later logins reuse it; add `--new-key` to replace it. The first history download can take 10 minutes or more:

```bash
python scripts/rupeezy_paper.py prepare
```

Stocks with no existing price history need about 15 requests each, so a completely empty history takes over two hours.

If `data/canonical` is missing, the runner uses the stock list in `config/paper-universe.csv` (the configured Nifty 500 list with ISINs from NSE's equity list on 28 December 2026). ICICIPRULI is listed under its new symbol, ICICILIFE, and the placeholder DUMMYHEG is left out. Without `data/canonical/fundamentals/screener_historical_quarters.csv`, the quarterly results check is skipped for every stock and the daily report says so.

## Every trading day

Start before 9:00 with a valid login, and leave the computer awake and online:

```bash
python scripts/rupeezy_paper.py run
```

It reconnects after a dropped feed, stops at 15:30, writes a report, then saves the official candles for the next day. Other commands are `status` and `report --date YYYY-MM-DD`. The operations dashboard also shows the journal.

Files are under `runtime/rupeezy/paper-live/`: `forward.sqlite3` (the account; keep it to continue the same run), `reports/`, `logs/` and `candles/`. Price history is kept in `runtime/rupeezy/paper-cache/`, separate from the live tools' cache.

## Dashboard and order alerts

```bash
python scripts/paper_dashboard.py --background
```

This opens http://127.0.0.1:8768/ and keeps running after Terminal closes. Running it again only reopens the page; `--stop` ends it. It must be running for alerts to arrive.

It is a separate process that reads the files listed above. It cannot place, change or cancel anything, makes no Rupeezy requests, and never opens the login or session files. The page is reachable only from this computer. Watchlist prices come from the last full minute, and their change is from the first price seen today, not yesterday's close.

An alert is sent when an order is placed and again when it is filled or cancelled. An order that finishes within a second sends only the second one. Orders more than an hour old are listed without being sent.

- **Mac:** on from the start. macOS lists these notifications under Script Editor.
- **iPhone:** off until turned on under Alerts, which gives a private topic to enter in the free [ntfy](https://ntfy.sh) app. The alert text (symbol, quantity, price, profit) passes through ntfy's and Apple's servers. Failed sends are retried for 30 minutes.

Settings and alert history are in `runtime/rupeezy/paper-dashboard/`.

## What is realistic

- Entries need a live quote within 30 seconds of the signal, like the live rules. Late signals are recorded as missed, with the reason.
- Fills use the quoted bid and ask, at most 10% of displayed depth, plus fees and margin interest.
- MTF margin is the percentage returned by Rupeezy's calculator for each stock, reused for up to 30 minutes.

## What is not

- Today's candles are built from sampled quotes. They can differ from official candles, so some signals will differ. Official candles replace them when available.
- Queue position, market impact and broker rejections are not simulated.
- Rupeezy's feed can omit daily price limits. Paper orders then stay inside the current bid and ask.
- A candle minute seen only partly is left out until official history fills it.
- If fewer than all ETFs have yesterday's price by 9:14, the review uses the available ones, provided at least half are present.

## 2027 calendar

`config/nse-ordinary-sessions-2027.provisional.json` was taken from a search summary, not from the NSE circular itself. Check it against NSE CMTR 78111 before relying on it. Only paper trading reads it.
