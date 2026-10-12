# Cash-Funded ETFs After INR 20 Lakh Shared NAV

Research experiment, 2 May 2023 to 31 August 2026. Weekly ETF review, SMA40 exit after two completed daily confirmations, monthly percentage stops, 43 qualified ETFs, same swing signals and Rupeezy Trader funding and modeled fees. Real initial capital INR 500,000; shared virtual sizing reference INR 5,000,000. Preferred configuration unchanged.

## Policy

- Monitor available shared real NAV, including marked unrealized gains and after modeled debt and accrued financing, not virtual capital or gross exposure.
- At the first observation of NAV at least INR 2,000,000, permanently latch new ETF purchases to cash delivery. Do not restore ETF leverage after a subsequent NAV decline.
- New ETF targets are NAV / 6, rather than 4 * NAV / 6; full margin contribution is reserved, using modeled delivery charges. No new funded ETF lots or pledge charges.
- Existing leveraged ETF holdings are not sold or converted at the threshold; retain their funding and interest until normal exits. This is a gradual transition, not immediate elimination of all ETF loans.
- Swing financing and risk rules unchanged; shared funding constraints still apply.

## Results

| Metric | Weekly SMA40 baseline | Threshold policy |
|---|---:|---:|
| Final equity INR | 4,254,948.46 | 4,221,666.33 |
| Net return | 750.99% | 744.33% |
| CAGR | 90.15% | 89.70% |
| Maximum daily drawdown | 37.03% | 35.31% |
| Financing including GST INR | 1,685,718.66 | 1,201,383.01 |
| Transaction charges INR | 253,456.73 | 324,147.65 |
| Simulated margin liquidations | 21 | 21 |

Threshold first reached 12 September 2025 at 09:15 IST. All 82 later ETF purchases verified cash-funded; no post-trigger ETF purchase pledge charges. Existing positions remained grandfathered. Full accounting reconciliation error zero. Full suite 277 tests passed, including cash funding, irreversible threshold and preservation of swing loans.

Report: `reports/qa-stretch-2atr-rupeezy-trader-weekly-etf-cash-after20l-2023-2026-v1`.

## Interpretation and Limitations

Financing fell by INR 484,335.65; final equity fell by INR 33,282.13. Less interest alone does not equal additional profit because exposure, subsequent funding allocation and delivery fees change. Drawdown improved by 1.72 percentage points, but the count of margin liquidations did not improve.

Development-period comparison, not independent validation. Daily ETF proxy, stale intraday marks, current tariff retrospectively applied, unverified corporate actions and survivorship bias remain. Net NAV is not the same as realized cash; the threshold can trigger on unrealized gains. Cash allocation reserves real margin while swing positions may continue to carry debt. Broker settlement and liquidation treatment are simplified, not certified for live use.
