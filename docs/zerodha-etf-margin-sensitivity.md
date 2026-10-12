# ETF margin limits from the supplied Zerodha list

## Scope

The approved-securities CSV supplied on 2026-10-04 is an undated snapshot, not a historical margin schedule. Source: `/Users/pranjal007/Downloads/Zerodha - Approved Securities for MTF.csv`. The research output preserves the original bytes and SHA-256 in `reports/shared-50l-zerodha-etf-margin-v1/`.

This change adds an optional ETF-specific margin constraint to the preferred Shared 50 lakh virtual strategy. It does not replace the preferred selection, add the 2-ATR entry gate, change swing security eligibility, raise the 4x global strategy ceiling or turn on live trading.

## Mapping and validation

The snapshot contains 1,478 unique symbols. Required fields, positive finite margins, finite leverage and consistency of rounded leverage with `100 / margin_percent` are validated. Exact ETF symbol matches must have category `etf`; no guessed aliases or first-match duplicate resolution is used.

Of the existing 49-ETF universe, 31 match this snapshot and 18 do not. Unmatched names are cash-only (100% client contribution), retained in the momentum ranking. Absence is not proof of historical ineligibility, and a renamed symbol requires an independently verified identity mapping before receiving leverage.

| ETF | Supplied client margin | Supplied rounded leverage | Effective strategy limit |
| --- | ---: | ---: | ---: |
| NIFTYBEES | 20.00% | 5.00x | 4.00x |
| PHARMABEES | 26.50% | 3.77x | about 3.77x |
| AUTOBEES | 26.50% | 3.77x | about 3.77x |
| GOLDBEES | 28.01% | 3.57x | about 3.57x |
| SILVERBEES | 37.15% | 2.69x | about 2.69x |
| GROWWHOSPI | 50.00% | 2.00x | 2.00x |
| MAFANG / MON100 | No exact match | Not available | cash-only, 1.00x |

Calculations use the margin percentage rather than the rounded leverage column. Effective contribution fraction is `max(supplied margin / 100, 1 / 4)`; unmatched ETFs use `1`. Zerodha's published MTF example confirms that required client margin is purchase value divided by leverage: [MTF FAQ](https://support.zerodha.com/category/trading-and-markets/margins/margin-trading-facility/articles/margin-trading-facility-mtf-faqs). Official list: [Approved MTF securities](https://zerodha.com/mtf-approved-securities/).

## Shared-account sensitivity model

```
Required contribution = sum(swing marked value / 4)
                      + sum(ETF marked value * effective contribution fraction)

Required contribution <= shared real marked NAV
```

Every entry includes its own fees/slippage in the available-headroom calculation. ETF target allocation remains `4 * shared real NAV / 6`; the actual quantity is restricted by the ETF's required contribution, common remaining headroom, volume and gap limits. This prevents independent per-ETF budgets from counting the same capital twice. Swing entries also consume the remaining weighted headroom.

Margin maintenance uses this weighted contribution constraint at existing observable execution events. Daily-proxy ETF fills, largest-executable-whole-position liquidation and intraday stale ETF marks remain unchanged. A gap or unavailable executable holding can still cause a temporary shortfall.

Example: 100,000 rupees of SILVERBEES requires 37,150 rupees of client contribution, not the 25,000 assumed by uniform 4x leverage. A 100,000-rupee unmatched ETF consumes the full 100,000 contribution. The fraction applies to the purchase/marked holding value, not the virtual 50 lakh reference.

## What this does not establish

This is explicitly a **current-snapshot ETF margin sensitivity**, not a historical or broker-exact Zerodha backtest. The shared NAV/negative-cash borrowing proxy remains. It does not model initial margin frozen at purchase, per-lot funded principal, only-negative daily MTM, eligibility changes, settled-cash availability or broker RMS deadlines.

To isolate the leverage change, interest remains 14% annual with the existing calendar-day model and modeled percentage fees. Zerodha currently quotes 0.04% daily interest on funded amounts starting T+1, separate brokerage/pledge charges, and T+1 availability of MTF sale proceeds; these differ from the existing immediate-credit and negative-cash interest assumptions. See the same [MTF FAQ](https://support.zerodha.com/category/trading-and-markets/margins/margin-trading-facility/articles/margin-trading-facility-mtf-faqs). Those differences require a separate broker-accounting implementation, not just a leverage lookup.

## Results

Research period: 2023-05-02 through 2026-08-31; starting real capital 500,000 rupees. No 2-ATR entry gate was added. Values include modeled fees/slippage/interest and marked open ETFs.

| Variant | Final real NAV | Net return | CAGR | Maximum daily drawdown | Interest | Closed trades |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| Preferred, blanket 4x ETFs | 4,460,187.47 | 792.04% | 92.86% | 37.41% | 814,686.12 | 303 |
| Supplied ETF margins, unmatched cash-only | 1,718,453.20 | 243.69% | 44.85% | 29.09% | 243,304.51 | 291 |

The large difference demonstrates sensitivity to the original universal-funding assumption. Do not interpret the lower result as an exact historical Zerodha outcome: approvals, funding, MTM, settlement and charges are not historical broker records. New modeled margin liquidations increased from 20 to 47 because the weighted contribution constraint is stricter, even though average daily gross exposure decreased from about 2.10x to 1.33x.

The new result comprises 197 closed swing trades and 94 closed ETF trades, 1,451,944.69 net closed trade P&L, 9,813.03 marked open P&L, less 243,304.51 interest. This reconciles to 1,218,453.20 profit over starting capital. Transaction fees of 266,561.83 are already deducted and must not be subtracted twice. Validation: 217 tests passed; original isolated swing and ETF control replays matched their saved records.

## Files and command

- Loader/validation: `nifty_strategy/mtf_eligibility.py`
- Optional ETF contributions: `nifty_strategy/shared_etf.py`
- Shared entry/maintenance constraint: `nifty_strategy/sr_backtest.py`
- Runner: `scripts/research_shared_capital.py`
- Tests: `tests/test_mtf_eligibility.py`
- Outputs: `reports/shared-50l-zerodha-etf-margin-v1/comparison.csv`, `etf-mtf-mapping.csv`, `approval-source.json`, the preserved source CSV and the per-run ledgers.

```sh
.venv/bin/python scripts/research_shared_capital.py \
  --etf-mtf-approved '/Users/pranjal007/Downloads/Zerodha - Approved Securities for MTF.csv' \
  --out reports/shared-50l-zerodha-etf-margin-v1
```
