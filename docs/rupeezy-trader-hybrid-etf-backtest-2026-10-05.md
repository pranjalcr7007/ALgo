# Rupeezy Trader hybrid ETF rerun

Completed 5 October 2026. Period 2 May 2023-31 August 2026; INR 500,000 initial
real capital; shared INR 5,000,000 virtual sizing reference. Same 2 ATR stretch,
swing risk 2.4% virtual / position 40% virtual / aggregate stop risk 10% real NAV,
ETF SMA40 and 4 * NAV / 6 allocation reference. Funding remains per symbol.

484 qualified stocks; 47 qualified ETFs (43 previous plus four Yahoo-primary
hybrid series). SELECTIPO and QUAL30IETF remain blocked. Stocks reuse the frozen
FYERS-plus-repairs preparation, no GitHub minute execution inputs.

Rupeezy Trader modeled interest 14.99% annually on funded principal plus 18%
GST, effective simple financing rate 17.6882%. Brokerage and applicable modeled
STT, exchange, SEBI, stamp, IPFT, DP, pledge and service GST remain unchanged.
Current tariff and eligibility snapshots are applied retrospectively, not as
verified historical broker schedules.

| Metric | Previous 43 ETFs | Hybrid 47 ETFs |
| --- | ---: | ---: |
| Final equity | INR 3,623,856.48 | INR 2,741,775.45 |
| Net return | 624.77% | 448.36% |
| CAGR | 81.20% | 66.65% |
| Maximum daily drawdown | 34.76% | 35.47% |
| Closed trades | 290 | 285 |
| Swing / ETF trades | 185 / 105 | 183 / 102 |
| Win rate (trade PNL before financing) | 56.21% | 56.49% |
| Profit factor (before financing) | 2.896 | 2.489 |
| Financing including GST | INR 1,158,092.21 | INR 1,063,898.98 |
| Transaction fees including trading GST | INR 192,828.46 | INR 190,141.42 |
| Simulated margin liquidations | 9 | 10 |

Hybrid result is INR 882,081.03 lower. Direct newly added ETF trades were two
MIDSELIETF trades net -3,984.62 and one PVTBANIETF trade +36,030.10 before
financing. Direct added-trade PNL cannot explain the whole difference: changing
ranking competitors changes rotation and shared capital, which compounds into
different quantities and trades. No causal trade attribution has yet been run.
Do not remove newly available ETFs solely because this development run earned
less; that would select the universe using future outcomes.

## Verification

- Ledger reconciliation error -1.02e-8 INR.
- Itemized charges versus fill fee difference 2.91e-11 INR.
- All 47 ETF candidates accepted at runner QA; four hybrid providers confirmed.
- Four of 183 swing trades have unobserved regular-minute-slot flags. These
  may be no-trade minutes/halts; no outcomes removed or fills fabricated.
- Source precedence fixed and regression tested: an explicitly selected hybrid
  series cannot be overwritten by old FYERS repair evidence. The aborted first
  attempt was not used as a completed result.

## Caveats

ETFs remain daily OHLCV execution proxies with stale intraday marks. Bid/ask,
exit liquidity and broker RMS/settlement are not fully replicated. Calendar,
corporate actions, historical funding eligibility and point-in-time financial
values remain incompletely verified. Drawdown is not certified intraday risk.
Better source continuity and recent overlap are not universal price validation.
This is a development comparison, not fresh out-of-sample evidence or live-ready.

Run output: `reports/qa-stretch-2atr-rupeezy-trader-hybrid-etf-2023-2026-v1`.
Source selection: `docs/hybrid-etf-source-selection.md`.
