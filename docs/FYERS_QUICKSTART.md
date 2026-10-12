# FYERS → first backtest

The project now defaults to FYERS. It uses the official v3 History REST endpoint, so no additional FYERS SDK installation is required. Existing Upstox/Kite adapters remain available when selected explicitly. Commands below isolate FYERS files from other providers.

30 offline tests passed, including API errors, authentication failures, rate-limit retry, epoch conversion, download resumption and CLI routing. Real data access requires your credentials; mocked tests do not verify account access, historical coverage or latency. The existing monitor supports FYERS polling; a live WebSocket collector has not been implemented.

## 1. Connect through your browser

For the app shown in your dashboard, keep redirect URL `http://127.0.0.1:8000/callback` exactly as configured. From the project folder, run:

```bash
unset FYERS_APP_ID FYERS_ACCESS_TOKEN FYERS_ACCESS_TOKEN_FILE
.venv/bin/python -m nifty_strategy.fyers_login
```

Enter the App ID and Secret ID locally when prompted (the secret input is hidden). Open the generated browser link, sign in to FYERS, and approve the app. The local callback listener runs for up to five minutes on port 8000. After token exchange succeeds, credentials are saved to gitignored `data/fyers/auth.json` with owner-only permissions. The secret is not saved. The downloader reads this file automatically when environment credentials are unset. Complete the small download below to verify historical-data access. This login flow has offline tests; a real login still requires your participation.

### Alternative: use your existing FYERS credentials

Open Terminal and run:

```bash
cd /Users/pranjal007/Documents/ChatGPT/ALgo
read 'FYERS_APP_ID?FYERS App ID (including -100 if present): '
export FYERS_APP_ID
read -s 'FYERS_ACCESS_TOKEN?FYERS access token: '
export FYERS_ACCESS_TOKEN
```

Use the raw access token produced by your existing FYERS login script, not your API secret or the authorization code. Paste credentials only in your local terminal. Keep this terminal open: environment variables belong to this shell and are not automatically inherited by an already-running Codex app.

If your existing script writes `fyers_token.txt`, you can use that file instead:

```bash
unset FYERS_ACCESS_TOKEN
export FYERS_ACCESS_TOKEN_FILE='/absolute/path/to/fyers_token.txt'
```

The downloader reads the file when making requests. Renew an expired token using your existing login flow. Keep token files outside the repository; `fyers_token.txt` is also gitignored.

## 2. Verify one small download

This built-in list contains RELIANCE, INFY and HDFCBANK. It does not depend on the Nifty website being available.

```bash
.venv/bin/python -m nifty_strategy download --provider fyers \
  --universe config/fyers-smoke.csv --data data/fyers/candles \
  --start 2026-09-25 --end 2026-09-25
```

Expect `Downloaded/resumed` for each stock. A successful request with no candles prints `No candles`; it is not proof of coverage. Authentication failures stop the run; other symbol failures are saved to `data/fyers/candles/fyers_errors.json`. No trades or orders are placed.

## 3. Download the three-stock two-year sample with warmup

```bash
.venv/bin/python -m nifty_strategy download --provider fyers \
  --universe config/fyers-smoke.csv --data data/fyers/candles \
  --start 2024-06-01 --end 2026-09-25
```

One-minute data is requested in 95-day chunks. Completed past chunks are checkpointed. To resume an interrupted download, rerun the same command. Successful empty ranges are recorded with zero rows in `fyers_chunks.json`; review them for missing coverage. To deliberately refresh vendor corrections, remove that checkpoint file and rerun. OHLCV is retained in per-symbol monthly Parquet files; source timestamps are converted from epoch seconds to Asia/Kolkata minute starts. Unfinished current minutes are excluded.

## 4. Run the technical-only backtest

```bash
.venv/bin/python -m nifty_strategy --config config/technical-only.json backtest \
  --universe config/fyers-smoke.csv --data data/fyers/candles \
  --start 2024-09-26 --end 2026-09-25 \
  --out reports/fyers-three-stock-v1
```

This first run excludes the screenshot's fundamental score. It exercises the technical rules, exits and shared capital. It is a connection/coverage/engine validation on three stocks, not a representative Nifty 500 performance study.

Read `summary.json`, `trades.csv`, `equity.csv` and `coverage.csv` in the report directory. Check that each symbol covers the intended period and has adequate warmup; audit incomplete sessions. Zero trades can be a valid result. Use a new report directory name for every run.

## 5. Expand to Nifty 500

```bash
.venv/bin/python -m nifty_strategy universe --provider fyers \
  --out data/fyers/universe.csv
```

This reuses the NSE archive URL in your pasted code and falls back to the other official constituent endpoint. If both endpoints fail, download the official Index Constituent CSV and supply it:

```bash
.venv/bin/python -m nifty_strategy universe --provider fyers \
  --constituents /absolute/path/ind_nifty500list.csv \
  --out data/fyers/universe.csv
```

The universe maps tickers to `NSE:TICKER-EQ` following your original method. The History API validates availability during download. This is a current constituent snapshot, not historical membership.

```bash
.venv/bin/python -m nifty_strategy download --provider fyers \
  --universe data/fyers/universe.csv --data data/fyers/candles \
  --start 2024-06-01 --end 2026-09-25

.venv/bin/python -m nifty_strategy --config config/technical-only.json backtest \
  --universe data/fyers/universe.csv --data data/fyers/candles \
  --start 2024-09-26 --end 2026-09-25 \
  --out reports/fyers-nifty500-v1
```

The first three stocks are reused when ranges match. Allow significant download and simulation time for roughly 100 million rows. Do not mix other brokers' data in this cache.

To reproduce the screenshot's full strategy, use `config/strategy.json` and add `--fundamentals data/fundamentals.csv`. Financial publication dates are required; price history cannot substitute for them. Historical universe intervals, corporate actions and coverage audits remain necessary for an unbiased study. See the main README.

## Optional FYERS polling alerts

After downloading warmup history:

```bash
.venv/bin/python -m nifty_strategy --config config/technical-only.json watch \
  --provider fyers --universe data/fyers/universe.csv \
  --data data/fyers/candles --inbox data/fyers/alerts.sqlite
```

This is sequential polling, not a guaranteed one-minute-latency WebSocket feed. Nothing has been started in the background. Terminal/SQLite alerts are local; Telegram is optional and requires your own environment configuration.

Sources: [FYERS market-data API](https://github.com/FyersDev/fyers-skills/blob/master/skills/fyers-trading/references/market-data.md), [free data access](https://support.fyers.in/portal/en/kb/articles/do-i-need-to-pay-for-datafeeds).
