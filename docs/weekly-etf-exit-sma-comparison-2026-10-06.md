# Weekly ETF Exit SMA Comparison

Development experiments, 2 May 2023 through 31 August 2026. Initial real capital INR 500,000; shared virtual sizing reference INR 5,000,000. Same 484 qualified stock universe and 43-ETF universe, Rupeezy Trader per-symbol funding and modeled fees. Financing includes GST. No preferred strategy or live configuration changed.

Weekly ETF ranking at the first trading session close of each week; execute next session. Exit after two consecutive completed daily closes below the selected SMA, next executable session open. Monthly 15% stop and 20% trailing checks unchanged. Swing entries, exits and sizing unchanged; realized allocations change through shared capital.

| Exit SMA | Final equity INR | Net return | Maximum daily drawdown | Financing INR | Transaction fees INR | ETF closed trades | Margin liquidations |
|---|---:|---:|---:|---:|---:|---:|---:|
| 10 | 3,564,165.65 | 612.83% | 42.99% | 1,330,503.84 | 301,964.14 | 429 | 18 |
| 20 | 4,245,733.35 | 749.15% | 39.86% | 1,527,327.84 | 280,515.98 | 331 | 21 |
| 30 | 2,895,356.00 | 479.07% | 39.48% | 1,263,279.90 | 236,828.48 | 280 | 30 |
| 40 | 4,254,948.46 | 750.99% | 37.03% | 1,685,718.66 | 253,456.73 | 248 | 21 |

SMA40 leads in historical final equity and drawdown. SMA20 pays INR 158,390.82 less financing, but final equity is INR 9,215.12 lower and drawdown is 2.83 percentage points deeper. Lower financing alone does not imply a better net portfolio.

## Reports

- SMA10: `reports/qa-stretch-2atr-rupeezy-trader-weekly-sma10-43etf-2023-2026-v1`
- SMA20: `reports/qa-stretch-2atr-rupeezy-trader-weekly-sma20-43etf-2023-2026-v1`
- SMA30: `reports/qa-stretch-2atr-rupeezy-trader-weekly-sma30-43etf-2023-2026-v1`
- SMA40: `reports/qa-stretch-2atr-rupeezy-trader-weekly-43etf-2023-2026-v1`

Each report includes summary, trades, fills, charges, equity and metadata. All accounting reconciliation errors below INR 0.001; exit labels verified against the configured period. Full test suite: 274 tests passed.

## Limitations

Repeated development-period selection is not fresh out-of-sample validation. Daily ETF price proxies, current broker rules applied historically, survivorship bias and unverified corporate-action adjustment remain. Margin liquidations are modeled, not a broker-certified RMS simulation. Costs and drawdowns should not be interpreted as precise future outcomes.
