# ETF profit-triggered deleveraging experiment

Period: 2023-05-02 to 2026-08-31. Swing unchanged and reused its completed
independent account report. ETF starts with INR 250,000 at 4x maximum leverage.
Sale proceeds already offset negative cash immediately in both baseline and
variant. This is a model assumption, not verified broker repayment mechanics.

At the first completed daily close with net marked equity >= INR 500,000,
permanently reduce maximum ETF leverage to 2x at the next session open.
Threshold includes unrealized gains, fees and accrued interest. It triggered
2023-12-26. New allocation remains current leverage times own NAV / 6.
Check reduced exposure limit at daily open and close. Sell the largest whole
position when necessary, with modeled fees/slippage. Eight exits were caused
by this policy; none breached the original 4x broker margin assumption.
No change to monthly ETF ranking, strategy stops, universe or financing rate.

| Metric | Constant 4x | Reduce to 2x after doubling |
| --- | ---: | ---: |
| ETF final net equity | 1,609,217.30 | 1,047,800.32 |
| ETF interest | 854,910.58 | 249,737.62 |
| ETF trading fees | 79,734.31 | 36,586.32 |
| ETF daily drawdown | -56.46% | -41.45% |
| Combined final equity | 2,238,806.75 | 1,677,389.78 |
| Combined CAGR | 56.82% | 43.80% |
| Combined daily drawdown | -49.82% | -35.39% |

Interest saved: INR 605,172.96, about 70.8%. Net final equity also falls by
INR 561,416.42. Lower interest is not free incremental profit; lower exposure
reduces both upside and downside. Returns include open unrealized holdings.

Final report: reports/combined-profit-deleverage-2x-v2/. The earlier
reports/combined-profit-deleverage-2x/ has identical financial results but
mislabels reduced-policy-cap exits as broker margin exits; use v2.

Runner option: scripts/backtest_etf_rotation.py --profit-deleverage-to 2.
Sixteen existing focused tests passed; reduced end-of-day leverage bounds and
combined P&L reconciliation independently checked. Daily execution, idealized
liquidations, uniform funding eligibility and historical data caveats remain.
This is a research variant, not a replacement for either saved final strategy.
