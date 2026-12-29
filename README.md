# Nifty 500 strategy research and alerts

**Start with [AGENTS.md](AGENTS.md):** the current strategy, decisions, results and open work. Much of this README describes the September 2026 research.

A working Python/Pandas implementation of the attached Chartink screener, with configurable indicators, one-minute execution backtests, and a persistent buy-signal inbox. FYERS is the default data provider. Start with [FYERS setup and backtest commands](docs/FYERS_QUICKSTART.md); the Upstox instructions below are an optional alternative. This repository places no orders.

The engine and synthetic-data demonstration run locally. Thirty automated tests pass; the synthetic integration run exercises five trades. Authenticated provider downloads and live notification delivery have not been exercised without credentials. A real two-year result requires your chosen provider token, downloaded prices, and point-in-time fundamental records. No market-performance claim is made by the demo.

## Start locally

Dependencies are already installed in `.venv` in this workspace. On a fresh machine:

```bash
python3 -m venv .venv
.venv/bin/python -m pip install -e '.[dev]'
```

```bash
.venv/bin/python -m pytest -q
.venv/bin/python -m nifty_strategy demo --out reports/my-demo
```

The demo uses explicitly synthetic prices, a shorter EMA/DI warmup, and disables fundamentals. Its output tests the plumbing, not profitability. Always choose a new report directory; existing reports are preserved.

## Free Upstox setup

Upstox documents a free, read-only **Analytics Token**, valid for one year, supporting historical data without a static IP. Generate it from the Analytics tab at [Developer Apps](https://account.upstox.com/developer/apps). Follow the account/access requirements shown there. Store credentials locally, never in this repository or chat.

In zsh, read a token without displaying it or putting its literal value in shell history:

```bash
read -s 'UPSTOX_ACCESS_TOKEN?Upstox analytics token: '
export UPSTOX_ACCESS_TOKEN
```

Download the current official Nifty 500 list and map by ISIN to Upstox instrument keys:

```bash
.venv/bin/python -m nifty_strategy universe --provider upstox
```

The official constituent CSV endpoint returned an HTML 404 during local verification. The command detects this explicitly; it does not invent or silently substitute a stock list. If this persists, download **Index Constituent** from the official Nifty 500 page and run `universe --provider upstox --constituents /absolute/path/ind_nifty500list.csv`. Mapping still uses the public Upstox ISIN master.

Download a two-year research window plus indicator warmup. These example dates fit the request on 27 September 2026; update them for later runs:

```bash
.venv/bin/python -m nifty_strategy download \
  --provider upstox --start 2024-06-01 --end 2026-09-25
```

Requests are split into 28-day chunks, within Upstox's one-month limit for one-minute history. Completed past-date chunks are checkpointed, so rerunning the same range resumes downloads; remove `data/candles/upstox_chunks.json` deliberately if you need to refresh vendor corrections. Files are partitioned by symbol/month in `data/candles`. Repeated imports merge timestamps and replace overlapping observations with the newest data. Do not mix providers or adjustment conventions in one directory. Downloads for the full universe can take substantial time and disk space: roughly 94 million minute rows for 500 stocks over 500 trading sessions, before warmup.

Upstox advertises minute/hour history from January 2022 and daily/weekly/monthly history from January 2000; actual instrument coverage must be audited. One-minute candles can be aggregated into any integer interval from 1 through 375 trading minutes. **375 means one regular NSE day**, not a 24-hour bar. The engine uses the 09:15–15:30 Asia/Kolkata session and includes the shortened final intraday bin. Special sessions are not supported.

Sources checked 27 September 2026:

- [Upstox Analytics Token](https://upstox.com/developer/api-documentation/analytics-token/)
- [Historical V3 intervals, depth, request limits](https://upstox.com/developer/api-documentation/v3/get-historical-candle-data/)
- [Current-day candle endpoint](https://upstox.com/developer/api-documentation/v3/get-intra-day-candle-data/)
- [Instrument identifiers](https://upstox.com/developer/api-documentation/instruments/)
- [Official Nifty 500 universe](https://niftyindices.com/indices/equity/broad-based-indices/nifty-500)

## Change your strategy

Edit `config/strategy.json`. To change Supertrend(10,3) to Supertrend(14,3), change only:

```json
"supertrend_period": 14,
"supertrend_multiplier": 3.0
```

| Setting | Default | Meaning |
|---|---:|---|
| `signal_minutes` | 15 | Entry/crossover timeframe; 1–375 |
| `trend_minutes` | 60 | Trend/filter timeframe; 1–375 |
| `ema_period` | 200 | Trend EMA length |
| `di_period` | 14 | Wilder directional-indicator length |
| `min_turnover` | 10000000 | Hourly volume × close, strictly greater; ₹1 crore |
| `fundamental_min_score` | 6 | Minimum score out of 9 |
| `supertrend_filter` | `positive_line` | Literal screenshot; `bullish` optionally requires direction +1 |
| `weekday_entries_only` | false | If true, suppress new entries on Saturday/Sunday special sessions |
| `shares_rule` | `literal_self_equality` | Literal screenshot; alternatives `unchanged_yoy`, `no_dilution` |
| `initial_cash` | 1000000 | Shared simulated capital in rupees |
| `risk_per_trade` | 0.005 | Risk budget as fraction of portfolio equity |
| `max_position_fraction` | 0.1 | Maximum fraction of equity allocated per stock |
| `max_positions` | 10 | Simultaneous positions |
| `stop_loss_pct` | 0.05 | Initial stop 5% below entry |
| `target_pct` | 0.10 | Target 10% above entry |
| `trailing_stop_pct` | 0.07 | Trailing stop 7% below the highest observed price after entry |
| `trend_exit` | true | Exit when closed trend candle is below Supertrend |
| `trend_exit_condition` | `hourly_supertrend_bearish` | Conditional exit; alternatives `signal_close_below_supertrend`, `rsi_below_50` |
| `intraday` | false | If true, close at first available minute from square-off time |
| `square_off` | `15:20` | Intraday exit time, IST |
| `slippage_bps` | 5 | Adverse slippage on each fill |
| `fee_bps_per_side` | 12 | Approximate aggregate costs per side; calibrate to delivery/intraday |
| `max_volume_participation` | 0.01 | Entry cap based on previous observed minute's volume |

The screenshot has no exits or sizing rules. The current requested assumptions are a 5% initial stop, 10% target and 7% trailing stop, plus the configurable trend exit. The trailing stop ratchets upward after a new intrabar high and never moves downward. A gap can lose more than the configured risk budget.

### Entry rules transcribed

All conditions must hold:

1. The fundamental score is at least 6.
2. The closed 15-minute close crosses above the latest **closed** hourly Supertrend(10,3). Cross means `close[t] > ST[t]` and `close[t-1] <= ST[t-1]`, after backward alignment to available hourly data.
3. Closed hourly close is above hourly EMA(200).
4. Hourly Supertrend's **line value** is greater than zero.
5. Hourly DI+(14) > DI−(14). No separate ADX-strength threshold was in the screenshot.
6. Hourly close > previous hourly close.
7. Hourly volume × hourly close > ₹10,000,000.

The previous-day-high and previous-month-high filters are disabled in the screenshot and default off. They can be enabled independently. Month-high means the previous calendar month's high.

**Two source ambiguities remain explicit:** the share-count comparison in the image appears to compare current annual shares with themselves, awarding a point whenever shares are known. Also, Supertrend > 0 usually holds for a valid positive price line, regardless of direction. Both literal behaviors are preserved. Change the configuration only if you intend a different rule.

The nine annual score points are: positive reported net profit; positive operating cash flow; improving ROA; declining unsecured loans; improving current ratio; improving gross margin; improving asset turnover; the selected share-count rule; and operating cash flow greater than reported net profit. This resembles, but is not the standard Piotroski score.

## Fundamentals and historical membership

Price candles do not supply the financial statements needed by this screenshot. The implementation accepts a CSV with records as actually known on each publication date. `config/fundamentals.example.csv` shows the schema with fictitious values; it is not market data.

Required fields:

```text
symbol,published_at,net_profit,operating_cash_flow,roa,previous_roa,
unsecured_loans,previous_unsecured_loans,current_ratio,previous_current_ratio,
gross_margin,previous_gross_margin,asset_turnover,previous_asset_turnover,
shares,previous_shares
```

`published_at` must include a timezone and be the time the information became public, not the financial year end. Each row is a complete annual snapshot; `previous_*` values must be from the prior fiscal year as known then. Use consistent monetary units, share units, ratio conventions and consolidated/standalone basis. Revisions need their own publication timestamp. Never backdate a subsequently restated annual report. Missing fields fail validation; non-finite financial values block eligibility. A snapshot expires after `fundamental_max_age_days` (550 default).

For an explicitly **technical-only** experiment, use `config/technical-only.json`. Its reports label the fundamental omission. It does not reproduce the entire screenshot.

For point-in-time universe membership, supply a CSV with `symbol,effective_from,effective_to`. Dates are local session dates; `effective_to` is exclusive and may be blank. Supply a universe covering the union of historical members and candles for former constituents as well. A current Nifty 500 snapshot alone creates survivorship bias; the report says so. The included current-universe downloader cannot reconstruct historical membership or former instrument identities.

## Two-year backtest

Full screenshot, after you provide dated fundamentals:

```bash
.venv/bin/python -m nifty_strategy backtest \
  --start 2024-09-26 --end 2026-09-25 \
  --fundamentals data/fundamentals.csv \
  --out reports/two-years
```

Optional: add `--membership data/membership.csv` for historical universe intervals.

Technical-only baseline:

```bash
.venv/bin/python -m nifty_strategy --config config/technical-only.json backtest \
  --start 2024-09-26 --end 2026-09-25 --out reports/technical-two-years
```

The simulator processes events across symbols with shared cash, rather than allocating a fresh starting balance to each stock. It prepares one stock at a time and streams Parquet batches for execution. Signals use closed candles; entries and trend exits occur at the next observed one-minute open. Simultaneous entries are ordered alphabetically. One position per symbol, no leverage or shorts. Sizes use current opening marks and previous-minute volume, never the entry minute's future close/volume. Both stop and target touched within a minute means stop first; gap stops fill at the opening price with adverse slippage. Intrabar exits cannot fund entries at the same minute's earlier open. Remaining positions are liquidated at their last supplied candle's close.

Output files:

- `summary.json`: net return, CAGR (windows ≥365 days), marked drawdown, daily zero-risk-free Sharpe, win rate, profit factor, rejected entries, configuration and limitations.
- `trades.csv`: quantities, costs, entry/exit times, prices, exit reasons, P&L.
- `equity.csv`: daily marked portfolio value and cash.
- `coverage.csv`: per-symbol date coverage, incomplete sessions, warmup counts and signals.
- `universe.csv`: exact universe used.
- `execution/`: reproducible intermediate one-minute execution inputs.

Caveats that affect a serious two-year study: validate corporate actions and price/volume adjustment consistency; audit missing sessions and delisted stocks; match indicator seeding and candle boundaries to Chartink; replace approximate fees with your trading costs. No corporate-action ledger or exchange holiday calendar is implemented. Exits assume liquidity, and minute OHLC cannot model queue priority or market impact. Missing bars do not get synthesized. An entire missing trading session cannot be detected from candles alone. Daily marked equity may contain stale prices for stocks with missing data.

Keep a final untouched test period, e.g. last six months. Choose parameters on earlier data, freeze them, and run the final period with prior warmup retained. Stress fees and slippage and compare against a suitable total-return benchmark before relying on the result. The software does not optimize parameters or claim statistical significance.

## Alerts

First download enough prior history for the hourly EMA and supply current dated fundamentals. Scan cached closed candles once:

```bash
.venv/bin/python -m nifty_strategy scan --fundamentals data/fundamentals.csv
```

Poll Upstox's current-day candles while the process is running:

```bash
.venv/bin/python -m nifty_strategy watch --provider upstox \
  --fundamentals data/fundamentals.csv --poll-seconds 60
```

Signals print to the terminal and are stored in `data/alerts.sqlite`, deduplicated by symbol, close timestamp and configuration fingerprint, including across restarts. A buy signal is an entry candidate, not a live portfolio/risk approval. The scanner does not track your actual positions or suppress signals based on holdings. The default monitor stops on data failures so they are visible; restart after resolving them. Weekdays/session hours are checked; holiday freshness is determined from received candles.

For phone notifications, configure your own Telegram bot with `TELEGRAM_BOT_TOKEN` and `TELEGRAM_CHAT_ID` environment variables before running. No messages are sent unless both are set. Pending delivery persists in SQLite. Telegram can duplicate a message after a crash between sending and marking delivered (at-least-once delivery). Start with a fresh inbox if you do not want to deliver previously queued alerts.

This initial monitor polls the entire universe sequentially, so a 500-symbol cycle takes more than the configured sleep interval. It is suitable for research and delayed candle alerts; it is **not a guaranteed one-minute-latency feed**. A WebSocket candle collector is the next step for reliable full-universe one-minute live operation. No background daemon or scheduled task has been started for you.

## Other data paths

CSV or Parquet import:

```bash
.venv/bin/python -m nifty_strategy import /absolute/path/RELIANCE.csv --symbol RELIANCE
```

Required price columns: `timestamp,open,high,low,close,volume`. Timestamps are minute **starts**, timezone aware, such as `2025-01-02T09:15:00+05:30`; volume is shares. Rejects duplicate timestamps, non-finite prices, invalid OHLC bounds and out-of-session rows. Never import coarse bars as minute candles.

Kite is optional. Zerodha currently lists live/historical API data at ₹500/month; a regular Kite account alone is insufficient. With an enabled app, set `KITE_API_KEY` and `KITE_ACCESS_TOKEN` locally, then use `universe --provider kite` and `download --provider kite`. Use a separate universe CSV/data directory for each provider. Token acquisition/renewal follows [Kite authentication](https://kite.trade/docs/connect/v3/user/); no passwords are stored. [Zerodha API pricing](https://www.zerodha.com/products/api/) · [Kite historical API](https://kite.trade/docs/connect/v3/historical/)
