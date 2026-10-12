# Maximum 2 ATR: 4x ceiling and 10% interest

Completed 2026-10-05. Fresh portfolio 2023-05-02 through 2023-08-31. Initial real equity Rs 500,000; shared virtual reference Rs 5,000,000.

Same original FYERS caches, Maximum 2 ATR stretch swing entry veto, technical/fundamental veto rules, support-only swing exits and ETF SMA40 rotation as the preceding Zerodha run. All transaction fees, settlement restrictions and funded-principal accounting remain from the Zerodha model.

Requested changes: maximum new-exposure leverage 4x, never higher than a symbol's approved allowance; effective margin is max(Zerodha margin, 25%). Unapproved instruments remain cash-only. ETF sizing reference becomes 4 times shared NAV divided by six. Hypothetical annual interest 10%, daily 0.10/365 on funded principal, T+1 through sale. This rate is not Zerodha's published offering. Other real-equity risk limits are unchanged; gaps can breach planned limits.

| Metric | Original Zerodha terms | 4x ceiling, 10% annual |
|---|---:|---:|
| Final marked equity | Rs 527,264.66 | Rs 523,722.13 |
| Net profit | Rs 27,264.66 | Rs 23,722.13 |
| Net return | 5.45% | 4.74% |
| Maximum daily drawdown | 13.05% | 10.48% |
| Interest | Rs 12,423.45 | Rs 11,487.12 |
| Transaction fees | Rs 8,495.72 | Rs 8,191.12 |
| Closed trades | 24 | 24: 16 swing, 8 ETF |
| Modeled margin liquidations | 8 | 11 |

New closed trading P&L after fees before interest Rs 18,996.03, open ETF unrealized P&L Rs 16,213.23, less interest Rs 11,487.12 equals net profit Rs 23,722.13. Ledger error below Rs 0.000000001; transaction fees are already included. Final equity includes open holdings rather than forced end-date liquidation. Changing leverage affects entries, quantities and maintenance decisions, not merely interest. Inherited expectancy/holding/tail fields in summary.json describe swing trades only.

Tests: 245 passed. Original FYERS-only prices avoid the mixed-provider April/May boundary, but corporate-action consistency remains unverified. Daily ETF proxies/stale intraday marks, current approval lists applied retrospectively, survivorship and simplified maintenance/RMS are still limitations. Four months do not establish robust performance. Both variants are hypothetical research; original selected strategy is unchanged.

Outputs: reports/zerodha-fees-2atr-may-aug2023-l4-rate10-v1/. Includes summary, trades, equity, fills, itemized charges, funding mapping, decisions and exact held-minute gap audit. Local cached files only; no external HDD needed.

```sh
.venv/bin/python scripts/backtest_zerodha_2021_2026.py \
  --original-fyers-cache --compact-streams \
  --virtual-capital 5000000 --maximum-stretch 2 \
  --start 2023-05-02 --end 2023-08-31 \
  --leverage-ceiling 4 --annual-interest 0.10 \
  --universe data/fyers/universe.csv \
  --out reports/zerodha-fees-2atr-may-aug2023-l4-rate10-v1 \
  --read-batch-groups 8
```
