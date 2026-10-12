# m.Stock current-schedule funding and cost research

## Scope

The preferred Shared 50 lakh virtual swing + ETF SMA40 strategy is replayed from 2023-05-02 through 2026-08-31 with 500,000 real starting capital. The 4x global strategy ceiling, entry/exit signals, entry priority, risk ceilings and cached execution paths are retained. The optional 2-ATR gate is not added. Current terms are applied retrospectively as a sensitivity, not claimed as historical broker terms or broker-exact account replication.

The supplied `Pay Later (MTF).csv` has 1,048 unique records with funding percentages and rupee exposure limits. Funding is the broker's share, not client margin. Effective client fraction is `max(1 - funding_percent / 100, 1 / 4)`. Missing exact matches are cash-only; no guessed symbol aliases. CSV exposure limits are conservatively interpreted as maximum gross position value, not loan amount.

Two runs isolate scope:

1. `mstock-etf-scope`: apply funding fractions and exposure caps to ETFs; swing funding remains the old 4x assumption. Both sleeves pay the modeled m.Stock costs and interest.
2. `mstock-all-securities`: apply the snapshot to swing stocks as well as ETFs, with shared contribution headroom. Both sleeves pay the modeled m.Stock costs and interest.

The second is the more conservative implementation candidate. The first is comparable in eligibility scope to the earlier ETF-only Zerodha experiment, but the older Zerodha run retained flat fee/interest assumptions. Neither comparison isolates broker choice alone.

## Published-current interest

The main [m.Stock MTF product page](https://www.mstock.com/margin-trading-facility) specifies these daily rates:

| Modeled funded debit | Daily rate | Advertised annual label |
| --- | ---: | ---: |
| Up to and including 25 lakh | 0.0411% | 14.99% |
| Above 25 lakh, up to and including 5 crore | 0.0274% | 9.99% |
| Above 5 crore | 0.0246% | 8.99% |

The run uses the quoted daily rate, including weekends, on the entire modeled daily outstanding balance according to its band, not progressive tax-style slabs. The denominator is modeled borrowed capital, NOT virtual capital, gross portfolio value or starting cash. Some generic m.Stock articles give conflicting summaries; the main product page is used instead. No discounted plan, promotional brokerage waiver or introductory refund is assumed.

Funding is still represented by the original common negative-cash ledger, using available cash first and immediate sale repayment. Interest reduces this ledger daily, so an unpaid interest debit can increase the subsequent balance. This is NOT a verified per-order funded-principal ledger. Tier reassessment by actual broker, unpaid interest treatment and settlement timing must be checked against the client's plan and statements.

## Fees

Regular tariff source: [m.Stock pricing](https://www.mstock.com/pricing). Each modeled fill is one executed order. Actual itemized fees replace the prior 12-bps per-side charge; that old allowance is retained only as a conservative sizing/risk cushion, not charged again.

- Brokerage: 10 rupees per executed order, both sides.
- Pledge creation/closure: 32 rupees plus GST per modeled event for an approved MTF security. One entry episode is treated as one PSN, with a creation event at purchase and closure at sale. This is not a recurring daily holding fee. No actual PSN identifiers are available; same-day MTF creation/closure is conservatively charged.
- DP: 18 rupees plus GST on a settled sale. Same-day round trips have no modeled DP debit.
- NSE delivery exchange charge: 0.00307% of each side's executed notional, the currently displayed delivery rate.
- SEBI: 10 rupees per crore; IPFT: 0.01 rupee per crore.
- Stamp: 0.015% on planned delivery buys. Same-day exits refund the difference to the 0.003% non-delivery buy stamp assumption.
- GST: 18% on modeled brokerage, exchange, SEBI, DP, pledge and IPFT services. No GST on STT or stamp.

STT treatment follows the classes in [NSE's levies schedule](https://www.nseindia.com/static/invest/first-time-investor-sebi-turnover-fees-stt-other-levies): delivery stock buys/sells 0.1%; equity-oriented ETF buys zero and delivery sells 0.001%; equity non-delivery sells 0.025%. A same-day stock exit refunds provisional delivery buy STT, avoiding double counting. Gold, silver, bond and international ETFs are modeled as non-equity-oriented with no STT; this instrument classification needs contract-note verification.

Tax and charge components are recorded in `charge-breakdown.csv`. Provisional buy-tax refunds appear as negative fee adjustments at the sell event. Fees are already included in closed/open P&L and must not be deducted twice. Income/capital-gains tax on the investor's profits is not modeled.

The published 100-rupee RMS charge refers to intraday square-off; it is not assumed to be a confirmed MTF RMS penalty. MTF-specific forced-exit charges, exact contract-note rounding, order batching, PSN grouping, GST treatment of incidental fees and historical tariffs remain unverified. The 0.049% delayed-payment charge is not stacked on ordinary MTF interest without a separately identified overdue obligation; no external collateral-pledge facility is modeled either.

## Validation and limitations

The contribution budget includes both sleeves and entry costs, so the same real cash cannot finance independent margin budgets twice. Quantities obey instrument caps, existing volume/slippage assumptions, shared contribution headroom and the swing aggregate admission-risk limit. CSV caps apply at entry; price appreciation does not mechanically sell a position solely for crossing its initial exposure cap.

Remaining limitations include daily-proxy ETF marks/fills, immediate sale-credit reuse, marked NAV financing rather than broker-settled cash, approximate funded-principal allocation, missing historical eligibility/margins/charges, missing corporate-action/circuit restrictions and broker-specific RMS behavior. In particular m.Stock's [risk policy](https://www.mstock.com/Content/pdf/Risk-Management-Policy.pdf) describes discretionary MTM/debit-coverage liquidations. Those exact lender rules are not reproduced by this strategy's immediate weighted-margin maintenance.

The source list is undated, so no historical approval is inferred. All old reports and the preferred-strategy selection are preserved.

## Results

Of 49 ETFs, 22 exactly match the m.Stock list and 27 are cash-only. Of the 500 swing-universe stocks, 470 match and 30 are cash-only in the all-securities case. Only stocks with original entry signals can trade, so these universe counts do not equal trade counts.

| Variant | Final real NAV | Net return | CAGR | Maximum daily drawdown | Interest | Itemized fees |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| m.Stock ETF scope; swing funding still assumed 4x | 1,728,984.75 | 245.80% | 45.12% | 32.08% | 186,860.60 | 169,076.26 |
| m.Stock all-securities scope | 2,095,579.32 | 319.12% | 53.74% | 35.46% | 220,609.64 | 164,283.63 |

All amounts are rupees. Fees, modeled slippage and interest are included in final NAV; remaining ETFs are marked, not forcibly sold. Investor income/capital-gains tax is not deducted.

In the all-securities run there are 300 closed trades (200 swing, 100 ETF), with 45 modeled margin liquidations. Borrowing peaked around 2,295,538 rupees and never exceeded 25 lakh. All 785 positive-borrowing calendar-day accruals therefore used 0.0411% daily. The 9.99% and 8.99% advertised tiers were not reached; virtual 50 lakh is not the tier denominator.

The all-securities fee breakdown is: brokerage 6,030.00; exchange 6,772.73; SEBI 220.61; stamp 16,572.01; STT 117,653.96; provisional buy-tax refunds -11,751.57; DP 4,968.00; pledge 17,440.00; IPFT 0.22; GST 6,377.68. Total 164,283.63. This is reconciled to the fill ledger and net P&L rather than subtracted again afterward.

Both ledgers reconcile to within one paisa. The existing no-broker simulator retains its original arithmetic and control results. Validation: 227 tests passed, covering daily interest tier edges, funding/client-margin conversion, shared contribution/exposure limits, same-day tax adjustment and charge reconciliation.

This does not establish that one broker is universally better. The earlier Zerodha ETF-only scenario applied a different list only to ETFs and retained approximate 14% interest/12-bps fees; it is not a matching broker-contract-note comparison. All-securities m.Stock returns also differ from the ETF-scope case through subsequent portfolio allocation and compounding, not just fees on an unchanged trade list.

## Files

- Broker rules and fees: `nifty_strategy/mstock_costs.py`
- Optional execution integration: `nifty_strategy/sr_backtest.py` and `nifty_strategy/shared_etf.py`
- Runner: `scripts/research_shared_capital.py`
- Tests: `tests/test_mstock_costs.py`
- Results: `reports/shared-50l-mstock-current-costs-v1/comparison.csv`
- Source copy/hash and mappings: `approved-securities-source.csv`, `approval-source.json`, `mstock-security-mapping.csv`, `etf-mtf-mapping.csv` in the results directory.
- Per run: summary, metadata, trades, equity, fills, decisions and itemized charge ledger.

```sh
.venv/bin/python scripts/research_shared_capital.py \
  --mstock-approved '/Users/pranjal007/Downloads/Pay Later (MTF).csv' \
  --out reports/shared-50l-mstock-current-costs-v1
```
