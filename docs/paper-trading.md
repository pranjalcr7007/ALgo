# All-day paper trading

Runs the swing and ETF strategies on live Rupeezy prices with simulated money. It has no code path that sends an order. It uses only price data, history and the read-only margin calculator.

## Setup

Install the dependencies and put a fresh Rupeezy login in place (`scripts/rupeezy_refresh_session.py`). The first history download can take 10 minutes or more:

```bash
python scripts/rupeezy_paper.py prepare
```

Stocks with no existing price history need about 15 requests each, so a completely empty history takes over two hours.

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
- A candle minute seen only partly is left out until official history fills it.
- If fewer than all ETFs have yesterday's price by 9:14, the review uses the available ones, provided at least half are present.

## 2027 calendar

`config/nse-ordinary-sessions-2027.provisional.json` was taken from a search summary, not from the NSE circular itself. Check it against NSE CMTR 78111 before relying on it. Only paper trading reads it.
