# Hybrid daily ETF research snapshot

Created 5 October 2026, without overwriting earlier FYERS snapshots or reports.
Snapshot: `data/etf/hybrid-yahoo-fyers-2026-10-05`.

Yahoo daily history is preferred for six previously excluded ETFs. Remaining
symbols retain frozen FYERS daily history and existing FYERS repair rules.
Stock minute inputs remain FYERS plus validated repairs, not the GitHub archive.

## Qualified additions

MIDSELIETF, PVTBANIETF, LOWVOLIETF and NV20IETF pass the snapshot checks. Each
Yahoo series lacks 2024-08-27, 2024-10-30 and 2024-11-05. These 12 candles were
copied from valid FYERS daily rows, without interpolation or rescaling. Both
adjacent Yahoo/FYERS open/high/low/close values must agree within 0.5% before
copying a row. Provenance and source hashes are recorded in fyers-donor-dates.csv.

This supports a prospective research universe of 47 ETFs (prior 43 plus four),
subject to the runner's remaining checks; no portfolio backtest was executed.
Calendar completeness remains measured using the existing benchmark calendar.
Neighbor agreement is evidence of compatible local scale, not independent
certification of every corporate action or traded-volume value.

## Still blocked

- QUAL30IETF: 2023-10-06 is absent from both selected sources. Three other Yahoo
  missing rows could be filled, but the incomplete series remains quarantined.
- SELECTIPO: one missing row has incompatible adjacent OHLC evidence (not just
  closes); also more than 20% of its rows show zero volume. The 20% threshold is
  an explicit provisional data-QA safeguard, not a trading alpha or universal
  ETF illiquidity rule. Independent evidence is needed before acceptance.

Their Yahoo files remain in the snapshot for audit, but manifest QA prevents
the backtest runner from accepting them. Do not fabricate the missing rows.

## Select the snapshot explicitly

The existing backtest runner now accepts:

```sh
--etf-data data/etf/hybrid-yahoo-fyers-2026-10-05
```

Example prospective Rupeezy Trader research run:

```sh
.venv/bin/python scripts/backtest_qa_stretch.py \
  --reuse-prepared \
  --prepared-source reports/qa-stretch-2atr-4x-rate14-2023-2026-v1 \
  --rupeezy-approvals data/external/rupeezy-2026-10-05/approved.csv \
  --rupeezy-plan trader --etf-allocation-leverage 4 \
  --etf-data data/etf/hybrid-yahoo-fyers-2026-10-05 \
  --out reports/qa-stretch-2atr-rupeezy-trader-hybrid-etf-2023-2026-v1
```

The default remains the original FYERS snapshot for reproducibility. Mixed
source provenance is reported, snapshot hashes are checked, and blocked rows
are excluded. No live system configuration was changed. Daily data still cannot
certify minute ETF stop execution, spreads or intraday drawdown.
