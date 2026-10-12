# C54 ETF strategy: research implementation

This is a separate research strategy; no live broker orders, no capital-sharing decision, and no changes to the swing strategy. The rulebook remains `docs/etf-momentum-algo-execution-spec.md`.

## Implemented

- Exact ordered 54-symbol universe and weighted 21/63/126/252-observation momentum.
- At least 262 observations, point-in-time slicing, strict 200-close DMA entry gate, top six with deterministic ties, no positivity filter or replacement by rank seven.
- Monthly signal on the first benchmark-cache session; next-session execution proxy.
- Monthly peak and exit priority SL (15%), Trail (20%), Rotation. Retained quantities drift; stopped targets can re-enter after full closure.
- Sell-first processing; unresolved required exits block purchases.
- Frozen post-exit NAV/6, Decimal cash accounting, integer units, fee reserve, 1% median prior-20-session-volume entry cap, no leverage or cash yield.
- No fabricated daily marks, no historical data overwrites. Active-window gaps block the entire monthly ranking.
- Final holdings remain marked and are reported separately. Realized and unrealized P&L reconcile to NAV.
- Independent fail-closed quote-check helper covers freshness, spreads, gap/collars, tick/lot rounding, price bands and volume/depth caps. The daily proxy cannot exercise those quote checks and does not pretend to.

## Not implemented or validated for live use

No broker adapter, durable order-intent/fill journal, restart reconciliation, cancellation races, account lock, authentic funds/settlement mapping, verified identity/action records, exchange calendar, actual ETF quote-depth execution, or itemized dated charge schedule. Live trading is not enabled. Acknowledge that a research engine plus quote checks is not the complete live rulebook implementation.

## Research command

```bash
.venv/bin/python scripts/backtest_etf_rotation.py \
  --start 2023-05-02 --end 2026-08-31 --capital 500000 \
  --fee-bps 12 --slippage-bps 10 --acknowledge-daily-proxy \
  --out reports/etf-c54-nextsession-daily-proxy-5l-v3
```

Costs here are research assumptions, not broker-certified rates. Fills use next-session open with adverse slippage, not the specified 09:20 execution quote. Daily volume on the execution session is not used for sizing or pre-open eligibility: doing so would use future information. Prior volume caps do not prove actual execution liquidity. Sale proceeds are immediately reusable only in this disclosed proxy, not a claim about broker settlement buying power.

The benchmark's cached dates are a session-calendar proxy; official calendars must be reconciled. First cache dates are not certified listing dates. Insufficient history is reported, never backfilled with fabricated observations. Adjustment basis and historical distributions still need verification.

## Known blocker

MOVALUE is missing 2023-03-21, 2023-04-06, 2023-07-05 and 2023-07-19 relative to cached NIFTY500 sessions. The initial strict run blocked 11 monthly ranking cycles from October 2023 through August 2024. These require vendor/exchange reconciliation; do not delete MOVALUE or forward-fill it merely to improve results. Review `scores.csv` and `decisions.csv` before interpreting returns.

## Next stages

1. Reconcile ETF gaps, verified listing boundaries, corporate actions/adjustments, and official calendar.
2. Obtain suitable timestamped ETF execution data and dated costs. Replay the specified windows, quotes, partial fills, cancellations and cash capacity.
3. Add and acceptance-test a paper broker adapter with durable idempotent order/fill accounting and recovery. No live activation without separate authorization.
4. Compare standalone daily NAV with swing NAV on identical dates; examine correlation, simultaneous drawdowns and costs before choosing allocation. Do not simply average headline CAGRs or count the same capital twice.
