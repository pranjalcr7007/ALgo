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

## What is realistic

- Entries need a live quote within 30 seconds of the signal, like the live rules. Late signals are recorded as missed, with the reason.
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
