# Daily ETF momentum exit experiment

Period: 2023-05-02 through 2026-08-31. Initial combined real capital INR
500,000, split equally; virtual references INR 2,500,000 per sleeve.
ETF maximum leverage stays 4x and daily financing rate stays 14% annual.
Profit-triggered deleveraging is disabled. Original swing report is reused,
unchanged, with independent capital and collateral.

## Exact additional exit

- Compute SMA50 from the last 50 completed session closes, including that day.
- Two consecutive completed closes strictly below their own SMA50 trigger exit.
- Missing sessions interrupt confirmation; no forward-filled input prices.
- Only held ETFs generate exit orders. Execute at the next observed session
  open with existing adverse slippage and fees. No same-close executions.
- An exited ETF cannot re-enter from the same monthly signal; it needs a later
  monthly ranking signal and the original entry gates.
- Monthly stops, ranking and target selection remain in place. Broker margin
  maintenance takes precedence at the execution open.
- Sale proceeds already offset borrowing immediately, as in the baseline.
- This is a trend-break proxy, not a claim to directly measure momentum decay.

## Observed results

| Metric | Monthly baseline | Daily momentum exit |
| --- | ---: | ---: |
| ETF final equity | 1,609,217.30 | 1,370,947.61 |
| ETF interest | 854,910.58 | 387,237.17 |
| ETF trading fees | 79,734.31 | 105,987.28 |
| ETF closed trades | 57 | 98 |
| ETF win rate | 57.89% | 54.08% |
| ETF daily drawdown | -56.46% | -41.54% |
| ETF margin liquidations | 3 | 5 |
| Combined final equity | 2,238,806.75 | 2,000,537.06 |
| Combined CAGR | 56.82% | 51.61% |
| Combined daily drawdown | -49.82% | -36.66% |

78 ETF trades exited via the daily momentum rule. Interest saved INR 467,673.41
(54.7%), trading fees increased INR 26,252.97, and final net wealth declined
INR 238,269.68. Lower interest therefore does not imply higher net profits.
Five idealized margin exits remain: it is not a hard risk cap.

Against the earlier 2x-after-doubling experiment, combined final equity is
higher (2,000,537.06 versus 1,677,389.78), but drawdown is slightly worse
(36.66% versus 35.39%) and financing costs are higher.

Combined reconciliation: closed P&L after trading costs 1,910,285.39 + open
P&L 6,650.91 - interest 416,399.23 = equity gain 1,500,537.06.
End equity includes unrealized gains. No account income tax is modeled.

## Artifacts and verification

- reports/combined-daily-momentum-sma50-v1/summary.json
- reports/combined-daily-momentum-sma50-v1/comparison.csv
- reports/combined-daily-momentum-sma50-v1/etf/decisions.csv
- scripts/backtest_etf_rotation.py --daily-momentum-exit
- nifty_strategy/etf_rotation.py: momentum_exit_flags
- tests/test_etf_momentum_exit.py

19 focused tests passed, including completed-close confirmation, missing-session
handling and prefix invariance against future data. Combined ledger reconciles.
Daily proxy execution, corporate actions, approximate charges, current universe
bias, idealized fills and uniform funding eligibility remain limitations.
Combined drawdown uses common daily marks, omitting two ETF-only special
sessions as in the baseline. No fresh out-of-sample validation was performed.
Neither saved final strategy has been replaced by this experiment.
