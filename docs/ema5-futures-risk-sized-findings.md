# Risk-sized EMA5 follow-up

Period: April 1 through June 30, 2026. This follow-up removes the old swing
strategy's Rs200,000 cash, virtual-capital sizing, 40% position cap, 2.4%
risk and MTF interest assumptions. It does not use any of them.

The supplied written strategy specifies mechanical entries/stops, but does
not specify account size, risk fraction, a historical margin schedule or a
unique target. Therefore it cannot define an exact account reproduction.
The selected implementation choices are not attributed to the video author.

## Implementation choices

- Four independent experiments, each starting with Rs1,000,000 cash.
- Five-minute alerts for both directions, exactly as the supplied index rules.
- Strict entire candle separation from EMA5; next-candle-only activation.
- Alert-extreme stop, 3R primary target; 2R comparison reported regardless of outcome.
- Integer lots sized to at most 0.5% of current cash at the planned stop,
  including stop slippage and estimated round-trip fees. Gaps may exceed this.
- Margin proxy of 20% of notional; only 80% of account cash available for
  opening margin, leaving a 20% reserve. This is NOT verified historical SPAN.
- No entry if even one lot does not fit both the risk and margin budgets.
- Stop taking entries after three stop-loss exits per index per day. This
  rule comes from the previously supplied original lesson transcript; it is
  an additional rule relative to the later short written summary.
- One open position per index, intraday square-off at 15:20; no MTF interest.
- Cash carries across monthly contract rolls and sizes shrink following losses.
- Same conservative one-minute sequencing, data exclusions and estimated
  fees as documented in `ema5-futures-quarter-experiment.md`.

NSE requires upfront SPAN and extreme-loss margin, rather than a universal
fixed leverage multiplier. Source:
https://www.nseindia.com/static/trade/members-faqs-margin-collection-and-reporting

## Results

| Index | Target | Trades | Final cash | Net return | Win rate |
| --- | --- | --- | --- | --- | --- |
| Nifty | 2R | 233 | 668,220 | -33.18% | 28.33% |
| Nifty | 3R | 212 | 703,040 | -29.70% | 22.17% |
| Bank Nifty | 2R | 216 | 734,280 | -26.57% | 30.09% |
| Bank Nifty | 3R | 191 | 727,295 | -27.27% | 20.94% |

Gross P&L after slippage, before fees, remains negative in all four runs.
These are separate accounts, not a combined portfolio. Account cash and
planned entry affordability are modeled; historical intraday margin calls,
mark-to-market equity drawdown, tick sequencing, depth, and daily exchange
calendar completeness are not. Excluded sessions are in the cache audit.
This remains a preliminary mechanical test, not a faithful reconstruction
of the discretionary trader's individual decisions or options execution.
No parameter was selected for deployment and no claim about the trader's
personal profitability follows from these results.

## Reproduce

```bash
.venv/bin/python scripts/backtest_ema5_futures.py \
  --capital 1000000 \
  --risk-fraction 0.005 \
  --margin-fraction 0.20 \
  --daily-stop-limit 3 \
  --out reports/ema5-futures-apr-jun2026-risk-sized-v2
```

Script: `scripts/backtest_ema5_futures.py`.
Tests: `tests/test_ema5_futures_experiment.py` (five focused tests).
Results: `reports/ema5-futures-apr-jun2026-risk-sized-v2/comparison.csv`.
Trade ledger: same report directory, `trades.csv`.
Original fixed-lot report remains untouched.
