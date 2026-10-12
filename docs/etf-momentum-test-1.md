# ETF Momentum Test 1

Run from the repository root:

```bash
.venv/bin/python ETF_Momentum_Test_1.py
```

The standalone script also supports `python ETF_Momentum_Test_1.py` on a fresh
machine and installs missing libraries. Edit `START_DATE`, `END_DATE`, and
`INITIAL_CAPITAL` near the top. Both existing output files trigger an immediate
skip, before library installation or data access. To run with changed inputs,
move the previous Excel and HTML files into an archive folder first.

Outputs are next to the script in `ETF_Momentum_Output`:

- `ETF_Momentum_Test_1_Results.xlsx`: five requested worksheets.
- `ETF_Momentum_Test_1_Report.html`: offline Plotly charts and sortable tables.
- `data_coverage.json`: loaded-symbol dates, exclusions, and data conventions.

The original C54 ETF universe and all fixed strategy parameters are retained.
The user approved exact 21/63/126/252-observation lookbacks, cash-limited integer
purchases, and Sortino using monthly excess return times the square root of 12.
A stopped ETF may re-enter on the same rebalance date if still in the top six
and above its DMA, following the specified exit-then-entry sequence.

## Cache-first Fyers data

Data uses Fyers instead of Yahoo, as requested. It never substitutes Nifty 500
constituent stocks for the C54 ETFs. The benchmark is the actual Nifty 500 spot
index, `NSE:NIFTY500-INDEX`, corresponding to the original `^CRSLDX` identifier.

The loader reads complete regular sessions from `data/fyers/candles/SYMBOL` and
`data/fyers/ema5-indices/SYMBOL` when present. It aggregates 375 observed regular
minute starts to daily OHLC and uses the last minute Close. Incomplete sessions
are downloaded as daily candles instead. Fyers daily closing prices may differ
from last-minute closes. No independent split adjustment is applied.

New daily OHLC lives in `data/fyers/etf_momentum_daily/SYMBOL/daily.csv`.
Successful requested windows, including empty pre-listing periods, are recorded
in `requests.json`. An interrupted download resumes without discarding previous
successful windows. Existing minute caches are never changed. Benchmark trading
dates establish the rebalance schedule and missing ETF sessions; price gaps are
forward-filled only after downloading missing history. Authentication, rate
limit, and network errors stop the run instead of silently excluding ETFs.

Saved credentials are read from `data/fyers/auth.json`, or the existing Fyers
environment variables. When the saved login expires, renew it locally:

```bash
.venv/bin/python -m nifty_strategy.fyers_login
```

Enter the App ID and Secret ID in the local terminal and finish browser login.
Then rerun the backtest. Do not paste credentials into chat.

## Performance conventions

Monthly returns compare consecutive first-trading-day snapshots and are labelled
by the later rebalance month. Initial capital anchors the first snapshot return
and drawdown. The Summary/KPI MaxDD and risk metrics use these monthly snapshots,
per the prompt. The daily chart has its own daily drawdown minimum. Standard
deviations use sample `ddof=1`; insufficient observations produce N/A.

Final value is the last available daily mark within the inclusive end date.
CAGR uses that value with elapsed requested calendar days divided by 365.25.
Calendar-year returns use final daily marks, including partial years. Cash is
constant between rebalances in the daily curve; only rebalance dates accrue
interest. There is no additional terminal cash accrual, forced liquidation,
transaction fee, slippage, or tax.

Focused offline verification:

```bash
.venv/bin/python -m pytest tests/test_etf_momentum_test_1.py -q
```
