# Zerodha Current-Terms Retrospective Backtest

## Completed Run

Period: 2021-01-01 through 2026-08-31. Starting real capital: INR 500,000. Shared virtual sizing reference: INR 50,000,000, not spendable cash. Preferred saved strategy was not changed.

| Metric | Result |
| --- | ---: |
| Final equity, including remaining holdings | INR 621,359.63 |
| Net gain | INR 121,359.63 |
| Total return | 24.27% |
| CAGR | 3.91% |
| Daily-close maximum drawdown | 44.07% |
| Minute-mark maximum drawdown | 46.15% |
| Closed trades | 214 (24 swing, 190 ETF) |
| Win rate | 43.93% |
| Funded interest | INR 260,804.26 |
| Itemized transaction charges | INR 45,382.91 |
| Modeled margin liquidations | 41 |
| Remaining unrealized P&L | INR 3,924.81 |

Ledger reconciliation error was below INR 0.000001. Exact timestamp audit found no unobserved regular-session minute slots during the 24 executed swing trades. This does not validate all unused candles or ETF intraday prices. Some inherited diagnostic fields in summary.json describe swing trades only; use the combined ledger for portfolio conclusions.

## Strategy and Data

Original RSI/Supertrend/turnover swing entries, bullish hourly Supertrend, RSI14 between 55 and 70, hourly turnover above INR 1 billion. Added maximum 2 ATR stretch relative to hourly EMA20. Quarterly quality-reversion veto rejects known failing fundamentals; missing or stale data skips that veto. Before quarterly coverage, entries are technical-only.

Swing virtual sizing retains 2.4% risk and 40% position rules, subject to funding capacity and a real-equity risk cap of 10% shared NAV. Baseline 6% stop, 6% target, support-only hybrid exits and maximum ten-session holding remain in place. Confirmed daily support zones use causal pivots and reactions; settings are recorded in metadata.json. ETF monthly selection and SMA40 early exits remain unchanged: two completed daily closes below SMA40 lead to the next observed-session open exit. Monthly 15% stop and 20% peak trail remain applicable.

Only 74 swing symbols and 46 ETFs qualified. Sixteen swing stocks have observed data from the start; 58 start later. The 90% threshold means observed minute slots divided by expected regular-session slots AFTER first observed history, not 90% of the entire 2021-2026 range. Minimum admitted coverage was about 91.76%. Any remaining invalid OHLCV rejected an entire swing series, as did excessive missing-session runs or insufficient history. This strict rule excludes many stocks; this is not a complete Nifty500 backtest.

GitHub raw candles, original FYERS files, and FYERS gap-fill files were combined with newer-source duplicate timestamps taking precedence. Missing bars were not fabricated. ETF daily histories were screened separately. Regular-session calendar excludes known Muhurat sessions. Provider corporate-action adjustment consistency and actual listing dates remain unverified.

## Financing and Charges

The supplied Zerodha approved-securities CSV determines security-specific initial margins. Unmatched symbols are cash-only. There is no additional artificial 4x ceiling; the maximum approved leverage in this snapshot is 5x. Funding capacity remains distinct from the INR 5 crore virtual sizing reference.

Funded principal is tracked by purchase lot, rather than estimated from negative account cash. Calendar-day interest is 0.04% of outstanding funded principal from T+1 through the sale date. Sale proceeds repay the closed lot's borrowing; its own-equity buying-power credit is held until the next observed session. Positive cash alone does not automatically eliminate funding on other lots.

Modeled charges include MTF brokerage (0.3% or INR 20, whichever is lower), stamp duty, STT, exchange and SEBI charges, GST, DP charges, pledge/unpledge charges, and modeled RMS liquidation charges. Charge grouping and security tax classification are approximations. Account AMC, subscriptions, personal taxes and extraordinary penalties are excluded.

Sources: [Zerodha charges](https://zerodha.com/charges), [MTF FAQs](https://support.zerodha.com/category/trading-and-markets/margins/margin-trading-facility/articles/margin-trading-facility-mtf-faqs), [MTF launch](https://zerodha.com/z-connect/featured/introducing-margin-trade-funding-mtf-on-kite).

These are CURRENT terms applied retrospectively, including dates before Zerodha launched MTF. This is hypothetical, not a claim that the trades were historically executable with this broker.

## Maintenance Sensitivity and Limitations

Primary maintenance uses a simplified weighted-margin proxy. Unsettled sale credit restricts new purchases but is not added to this approximate maintenance test. Capacity-blocked ETF purchases are skipped rather than automatically retried after settlement.

A saved sensitivity also counted unsettled sale credit against maintenance: final equity INR 632,743.94, return 26.55%, daily drawdown 46.27%, interest INR 208,395.15 and 77 modeled liquidations. It is preserved under conservative-settlement-maintenance/. Neither treatment reproduces historical VAR/ELM changes or discretionary broker RMS. This material uncertainty should be resolved before live use, not optimized for the more profitable backtest.

Full-period quality selection and current universe membership create survivorship and future-data selection bias. ETF execution uses daily proxies and stale intraday marks, not verified executable quotes. Bid/ask, circuits, gap-stop execution and exit liquidity are not fully reproduced. This is not fresh out-of-sample validation, and is not comparable directly to the prior INR 48.37 lakh result because the universe, period and financing differ. The large drawdown remains a risk warning despite a positive terminal return.

## Reproduction and Artifacts

```sh
.venv/bin/python scripts/select_complete_history.py --min-minute-coverage .9 --out reports/history-90pct-2021-2026
.venv/bin/python scripts/backtest_zerodha_2021_2026.py
# Replay frozen preparations instead of rebuilding indicators and zones:
.venv/bin/python scripts/backtest_zerodha_2021_2026.py --reuse-prepared
.venv/bin/python scripts/audit_zerodha_trade_gaps.py
```

Results directory: reports/zerodha-2atr-90pct-2021-aug2026-v1/. Includes comparison.csv, summary.json, metadata.json, trades.csv, fills.csv, equity.csv, charge-breakdown.csv, funding-mapping.csv, exclusion audits, decisions, open holdings, execution caches and exact-trade-gap-flags.csv.

Implementation: scripts/backtest_zerodha_2021_2026.py, scripts/select_complete_history.py, scripts/audit_zerodha_trade_gaps.py, nifty_strategy/zerodha_costs.py, nifty_strategy/sr_backtest.py and nifty_strategy/shared_etf.py. Latest verification: 232 tests passed.
