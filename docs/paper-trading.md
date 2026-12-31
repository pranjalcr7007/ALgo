# All-day paper trading

Runs the swing and ETF strategies on live Rupeezy prices with simulated money. It has no code path that sends an order. It uses only price data, history and the read-only margin calculator.

## Setup

Install the dependencies and log in to Rupeezy with `python scripts/rupeezy_connect.py`. The first login asks for the application ID and API secret and keeps them in `runtime/rupeezy/login.local.json`, which only your user can read and git ignores. The secret is stored as plain text. Later logins reuse it; add `--new-key` to replace it. Then download the price history:

```bash
python scripts/rupeezy_paper.py prepare
```

Stocks with no existing price history need 2 requests each (up to a year per request, with single months as a fallback after a server error). Rupeezy allows one history request a second, so a completely empty history takes about half an hour.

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

## Running 24/7 on a Mac

```bash
python scripts/rupeezy_paper_service.py install
```

This adds a login item that waits for each trading day, runs the command above, saves the closing prices, and keeps the dashboard and its alerts on. It starts again after a crash, and when you log in after a restart. `status` shows what it is doing and `uninstall` removes it. Its log is `runtime/rupeezy/paper-service/service.log`.

- **You still log in to Rupeezy once each trading day.** Rupeezy sessions end at about 8:00. From 8:05 the service opens the login page and sends an alert, repeated until you log in. Log in before 9:00 so nothing is missed. It stores no password unless you turn on automatic login.
- **Automatic login is optional.** `python scripts/rupeezy_autologin.py setup` puts your Rupeezy password and authenticator setup key in the Mac's Keychain; macOS asks for them itself. Anyone with access to your unlocked Mac could then log in to your broker account. `test` tries one login after market hours, and `off` deletes both.
- One automatic login is tried a day. If it is refused, automatic login turns itself off; either way the login page opens as usual. It uses Rupeezy's `/user/login`, which their own Python package (2.1.9) marks as "Depricating Soon", so it may stop working.
- `rupeezy_connect.py` and `rupeezy_paper.py run` still work. If the service is already waiting or running, they say so and do not start a second copy.
- The Mac must be on, logged in and online, with the lid open. On mains power the service stops it from going to sleep when idle. On battery it does so only on trading days, from 8:05 until the closing prices are saved. It cannot wake a sleeping Mac.

## What is realistic

- Swing entries need a live quote within 30 seconds of the signal, like the live rules. Late signals are recorded as missed, with the reason.
- The quarterly results check runs when `data/canonical/fundamentals/screener_historical_quarters.csv` exists. It needs a price 15% to 40% below the high of the last 252 sessions. In paper trading a session counts with 300 or more candles, because many stocks have none after 15:15 since August 2026. `config/price-scale-starts.json` lists stocks whose older Rupeezy prices are on another scale. `scripts/rupeezy_veto_check.py` shows what the check would do to every stock.
- The service adds newly published quarterly results once a day at 8:05, with `scripts/refresh_quarterly_results.py`. It needs `scripts/build_quarterly_results.py` and its downloads in `data/fundamentals/nse-filings`. Results published during a session count from the next one. If a refresh fails or loses data, the older file stays in use.
- The 15% ETF stop and 20% trailing stop are checked at every day's close, not only at each month's first close. The trailing peak is the highest close since the purchase. An ETF that breaches one is sold from the next open. They are not live intraday stops. `etf_percentage_stop_review` in the config still says monthly, because changing that file would lock the paper account; `ETF_STOP_REVIEW` in `rupeezy_paper.py` overrides it.
- ETF entries keep trying from the 9:15 open until the 15:30 close, the window in `etf-momentum-algo-execution-spec.md`. Each pick gets one simulated order for its full target (`4 x NAV / 6`), filled in parts as shares are offered. It buys only while the gap between buy and sell prices is 0.25% or less, and never above 2% over the review close. Money set aside for an unfinished ETF order can't be used by swing trades that day. Whatever is unfilled at the close is dropped, listed in the report, and not topped up later.
- The first run with this window upgrades the paper account's stored fill model, and records that in its journal. Older copies of the runner then refuse to open the account.
- Fills use the quoted bid and ask, at most 10% of displayed depth, plus fees and margin interest.
- MTF margin is the percentage returned by Rupeezy's calculator for each stock, reused for up to 30 minutes.

## What is not

- Today's candles are built from sampled quotes. They can differ from official candles, so some signals will differ. Official candles replace them when available.
- Queue position, market impact and broker rejections are not simulated.
- Rupeezy's feed can omit daily price limits. Paper orders then stay inside the current bid and ask.
- Some of Rupeezy's older first-of-session candles open outside their own high-low range. A minute with negative volume, followed by a false spike at least as large, also appears now and then. Since NSE's closing auction began on 3 August 2026, some days also show restated volume after 15:15. The opening candles, both minutes of a volume dip, and the candles from 15:15 on a day with restated volume are left out, not repaired, so the 15-minute and hourly bars containing them are missing too. Any other invalid candle still rejects that stock's download.
- A candle minute seen only partly is left out until official history fills it.
- Prices count as final only if saved at least 10 minutes after the close. The catch-up fetches anything older again, and stocks it could not refresh are skipped.
- If some ETFs still lack yesterday's final price at 9:14, the review uses the available ones, provided at least half are present. It never runs early with a partial list.
- `scripts/rupeezy_price_check.py` checks the saved prices against NSE's daily files. It changes nothing and does not contact Rupeezy.
- `redo-etf-review` withdraws the last review's unused picks, after backing up the account, so the next session picks again. It refuses while a session is running or once those picks could have traded.

## 2027 calendar

`config/nse-ordinary-sessions-2027.provisional.json` was taken from a search summary, not from the NSE circular itself. Check it against NSE CMTR 78111 before relying on it. Only paper trading reads it.
