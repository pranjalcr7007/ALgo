# Rupeezy funding and tariff sensitivity

Public rules and symbol list retrieved 2026-10-05. Strategy period remains
2023-05-02 through 2026-08-31, with INR 500,000 initial real capital and
INR 5,000,000 shared virtual sizing reference. Original entry, stretch,
support-only exit, risk and slippage rules remain unchanged.

## Published allowance snapshot

The public table's own API is `https://rupeezy.in/api/mtf-stocks` with
`page`, `pageSize` and `search` parameters. All 23 pages were fetched, totaling
2,274 unique NSE EQ symbols. Rows at 1x or lower provide no funding and are
treated as cash-only; leverage below 1 is not negative funding. Margin is
the reciprocal of the PUBLIC reported multiplier, which can be rounded.

Snapshot: `data/external/rupeezy-2026-10-05/approved.csv`, accompanied by raw
page JSON and public HTML/JavaScript evidence. `pledge_margin` is NOT the
MTF contribution requirement and is not used to calculate leverage.

Within the QA-qualified universe, 480 of 484 stocks and all 43 ETFs have
reported funding above 1x. No hypothetical funding is assigned to unmatched
symbols. Individual broker allowances are enforced without a uniform 4x cap.

| Instrument | Reported maximum leverage |
| --- | ---: |
| MON100 | 5.00x |
| MAFANG | 3.53x |
| SILVERBEES | 2.69x |
| GOLDBEES | 3.57x |
| CPSEETF | 3.77x |
| PSUBNKBEES | 3.73x |

ETF POSITION TARGET is independently fixed at `4 * shared NAV / 6` in all
new comparisons. A 5x allowance is funding headroom, not an instruction to
raise that target to 5x. Quantities may be reduced by per-symbol margin,
shared available contribution, liquidity, settlement locks and fees.

## Current tariffs used

| Component | Investor plan | Trader plan |
| --- | ---: | ---: |
| MTF brokerage per order | 0.2% of order value | INR 20 flat |
| Annual financing rate before GST | 10.99% | 14.99% |
| GST on financing | 18% | 18% |
| Annual simple financing rate including GST | 12.9682% | 17.6882% |

Daily financing uses annual rate / 365 on modeled outstanding FIFO funded
principal, with interest GST included in the daily NAV debit. Report fields
separate pre-GST financing and financing GST. `interest_paid` includes BOTH;
do not add `financing_gst` to it again.

Pledge/unpledge modeled at INR 25 plus GST each, one pledge per acquisition
day/ISIN. Depository sale cost assumes INR 25 broker + INR 4 NSDL, plus GST.
Delivery cash brokerage is 0.1%; cash same-day brokerage is lower of INR 20
or 0.1%. Exchange, SEBI, stamp, STT, IPFT and GST are itemized. Statutory ETF
tax treatment retains the equity/non-equity distinction in the existing
engine; the site's generic equity table is not used to label gold ETFs as
company shares. Auto-liquidation adds modeled INR 25 plus GST per order.

Primary sources:
- https://rupeezy.in/margin-trading-facility/mtf-stock-lists
- https://rupeezy.in/pricing
- https://support.rupeezy.in/support/solutions/articles/21000000870-what-is-the-rupeezy-s-mtf-interest
- https://support.rupeezy.in/support/solutions/articles/21000005016-how-does-brokerage-affect-your-mtf-costs-
- https://support.rupeezy.in/support/solutions/articles/21000004908-how-are-pledge-and-unpledge-charges-calculated-

The current July 2026 support article confirms BOTH interest rates attract
GST. An older alias page still describes 0.03% daily and an older RMS PDF
quotes another tariff. Those are not silently substituted for the current
plan table; this is explicitly a CURRENT-plan retrospective sensitivity.
No promotional T+5 interest-free borrowing is substituted for MTF.

## What is not broker-certified

These runs reuse a common funded-lot and maintenance framework, not the full
Rupeezy RMS or contract-note system. Next-day release of sale contribution,
T+1 start of funding interest and same-day sale interest are explicit shared
simulation assumptions, not independently confirmed Rupeezy operational rules.
Actual interest/settlement cutoffs need a contract-note or support confirmation.

The published RMS document permits margin calls and discretionary liquidation,
including loss triggers and corporate-action-related closeouts. Our common
immediate maintenance-shortfall liquidation model does NOT reproduce its
three/five-working-day discretion, 25% deposited-margin loss trigger or
pre-corporate-action closeouts. Results are funding/charge sensitivities,
not live-ready backtests. Dynamic historical eligibility is unavailable.

Actual NSDL/CDSL splitting can create multiple pledge charges for one purchase;
one pledge is a lower-complexity assumption. Order fragmentation, exact demat
scheme discounts, AMC, penalties, income taxes and tariff changes are not
fully represented. Existing daily-ETF proxy, minute-gap, corporate-action,
survivorship and modeled-quarter-availability caveats remain.

## Reproduction

```sh
.venv/bin/python scripts/download_rupeezy_mtf.py
.venv/bin/python scripts/backtest_qa_stretch.py \
  --reuse-prepared \
  --prepared-source reports/qa-stretch-2atr-4x-rate14-2023-2026-v1 \
  --rupeezy-approvals data/external/rupeezy-2026-10-05/approved.csv \
  --rupeezy-plan investor --etf-allocation-leverage 4 \
  --out reports/qa-stretch-2atr-rupeezy-investor-2023-2026-v1
# Repeat with --rupeezy-plan trader and a separate trader output directory.
```

The matched-sizing Zerodha comparator likewise uses
`--zerodha-approvals '/Users/pranjal007/Downloads/Zerodha - Approved Securities for MTF.csv'`
and `--etf-allocation-leverage 4`, keeping original historical outputs intact.
Model files store approval-source hashes; charge ledgers and QA remain auditable.

Verification: 253 tests pass, including the independent allocation reference,
both Rupeezy plan rates, financing GST, cash-only charges and symbol mapping.

## Completed comparison

All three new runs use `4 * shared NAV / 6` as the ETF target reference and
the same verified source preparation and ETF scores. Current broker allowances
still determine feasible position sizes; the 4x TARGET is not a global
restriction on actual symbol funding. No preferred/live strategy was changed.

| Metric | Zerodha, fixed sizing | Rupeezy Investor | Rupeezy Trader |
| --- | ---: | ---: | ---: |
| Initial real capital | INR 500,000 | INR 500,000 | INR 500,000 |
| Final equity | INR 1,661,426.06 | INR 2,651,283.63 | INR 3,623,856.48 |
| Net return | 232.29% | 430.26% | 624.77% |
| CAGR | 43.39% | 64.98% | 81.20% |
| Maximum daily drawdown | 26.53% | 34.10% | 34.76% |
| Financing debit, including any interest GST | INR 462,040.71 | INR 746,167.07 | INR 1,158,092.21 |
| Transaction fees, including trading GST | INR 149,596.74 | INR 819,690.83 | INR 192,828.46 |
| Closed trades | 275 | 289 | 290 |
| Simulated margin liquidations | 32 | 14 | 9 |

Investor financing separates INR 632,344.98 base interest and INR 113,822.10
GST; Trader separates INR 981,434.08 and INR 176,658.13. Those taxes are
already included in the financing-debit row and not transaction-fee row.
Investor brokerage totals INR 548,546.46 versus Trader INR 12,367.52.
This is an observed difference between changing portfolio paths, not an
equal-notional causal isolation of the plans' fee effects.

Trader performed better in this modeled sample, but had higher drawdown than
the matched-sizing Zerodha comparator. Rupeezy's broader ETF funding permits
exposure absent under the Zerodha snapshot. More funding is not intrinsically
safer. The old uniform 4x/no-symbol-restriction result remains a separate,
less broker-constrained reference, not a matched real-broker test.

NAV and itemized charge reconciliation passed for all runs. Four swing trades
have missing-minute flags in each Rupeezy run; these were not removed. The
remaining QA limitations above still apply despite the large modeled returns.

Report directories:
- `reports/qa-stretch-2atr-rupeezy-investor-2023-2026-v1`
- `reports/qa-stretch-2atr-rupeezy-trader-2023-2026-v1`
- `reports/qa-stretch-2atr-zerodha-fixed-sizing-2023-2026-v1`

The earlier Zerodha run used a 5x ETF target and returned 193.61%; matching
the 4x target raises its result to 232.29%. The earlier result is preserved,
not overwritten or quietly relabeled as a controlled comparison.

RMS reference reviewed:
https://static.rupeezy.in/cms/file_resource/2026/02/26/RMS_POLICY_2602026.pdf
