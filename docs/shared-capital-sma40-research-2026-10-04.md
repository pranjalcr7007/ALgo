# Shared capital: finalized swing + ETF SMA40

User selection on 2026-10-04: **Shared 50 lakh virtual** is now the preferred research baseline. See `docs/preferred-strategy.md` and `config/preferred-strategy.json`. Selection does not enable live trading.

## Scope and outcomes

Research interval: 2023-05-02 through 2026-08-31, the same interval as the selected isolated-account comparison. All results are after modeled fees, slippage and interest. Open ETFs remain marked, not forcibly sold.

| Funding arrangement | Final real NAV | Net return | CAGR | Maximum daily drawdown | MTF interest | Closed trades | Margin liquidations |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| Original isolated 50/50 accounts | 2,029,220.32 | 305.84% | 52.26% | 27.90% | 342,079.07 | 263 | 6 |
| Shared 50 lakh virtual reference | 4,460,187.47 | 792.04% | 92.86% | 37.41% | 814,686.12 | 303 | 20 |
| Shared 1 crore virtual reference | 4,424,901.95 | 784.98% | 92.40% | 37.41% | 811,805.07 | 302 | 20 |

The larger virtual reference did not improve performance. Virtual sizing ceilings are not financing: common borrowing headroom, observed volume and real-equity risk limits constrain entries. Entry competition and changing position sizes can change later opportunities.

This is higher-return, higher-drawdown historical behavior, not a validated replacement for the baseline. Uniform ETF MTF eligibility, instantaneous sale-credit reuse and idealized liquidation remain material assumptions.

## Shared money and unchanged signals

- Start with exactly 500,000 real cash in one ledger. No 50/50 sleeve reserves remain.
- Both strategies use the same current marked real NAV as collateral. Profits increase future funding capacity; losses reduce it.
- Gross new exposure is restricted by 4 times real NAV after entry fees/slippage. Negative cash is borrowing, charged 14% annual interest daily, including weekends. Proceeds repay this balance immediately.
- Virtual capital is one swing sizing reference, either 5,000,000 or 10,000,000; it is not credited to cash. Swing uses the existing loss-sensitive virtual sizing formula, 2.4% risk and 40% position ceiling.
- Swing's existing aggregate planned stop-risk admission limit is 10% of shared real NAV. This is NOT a hard portfolio loss guarantee and does NOT cover ETF monthly stops.
- ETF new positions retain the existing allocation of 4 times shared real NAV divided by 6, volume cap and entry gap collar. ETFs do not use the virtual reference numerically. Existing holdings are not continuously resized.
- All scheduled exits are processed before discretionary new entries. At a common open, ETF entries have priority, followed by swing entries in original symbol order. This priority is a modeling choice, not a demonstrated optimum.
- Margin maintenance sells the largest executable whole position. Swing is executable at observed minute opens; ETF maintenance is modeled at daily open/close only. Gaps and unavailable ETF intraday prices can temporarily take exposure over 4 times NAV (observed peak about 4.044 times).

Swing entry: existing cached RSI 55-70, bullish hourly Supertrend, hourly turnover threshold and quarterly fundamental veto (missing/stale fundamentals skip the check). Existing support-only exits: 6% hard stop, 6% target, entry-frozen confirmed support break on completed hourly candle below lower boundary minus 0.1 ATR, and 10 observed-session holding limit. No added momentum or hedge rules.

ETF: unchanged monthly momentum ranking/top-six rotation and SMA200 entry gate. Exit after two completed daily closes below SMA40 at next observed session open; re-entry requires a later monthly signal. Monthly stop/trailing/rotation checks remain unchanged.

## Validation and limitations

The reduced cached swing event stream reproduced all 155 original isolated swing trades, quantities and times, final NAV and interest. It retains every minute throughout every potential entry's maximum holding window, and daily boundary bars outside those windows. Stocks without an entry signal cannot trade under this frozen strategy and need no simulated holding path.

The isolated ETF replay reproduces the original 108 trades and aggregate trading P&L. Its final NAV differs only by approximately 191.79 of final-calendar-day interest: the original ETF runner stopped interest at the start of the final day; the shared swing engine charges through that day. This discrepancy is explicitly recorded, not attributed to investment performance.

Both shared ledgers reconcile closed net trade P&L plus marked open P&L minus interest to ending equity minus starting capital. Transaction fees are already included in trade P&L and must not be deducted twice. Summary tests pass with the existing suite (204 tests).

Daily drawdown is the comparable measure. ETF intraday marks are stale until daily close; these are NOT fully minute-accurate combined risk measurements. Two special ETF-only sessions are included in the shared clock but omitted by the old common-date combined baseline. Current universe, price adjustment, fundamental availability and selection biases remain. No settlement delays, historical spreads/depth, circuit restrictions, verified MTF eligibility or broker-specific haircuts have been added.

No repeated-search outcome here is fresh out-of-sample evidence. More capital use also resulted in more margin liquidations and higher financing costs. Do not interpret 4 times leverage as a guaranteed risk ceiling during gaps.

## Files and reproduction

- Runner: `scripts/research_shared_capital.py`
- Shared ETF event implementation: `nifty_strategy/shared_etf.py`
- Optional shared-account integration: `nifty_strategy/sr_backtest.py` (default isolated path preserved)
- Tests: `tests/test_shared_etf.py`
- Original prepared swing source: `reports/full/execution/quality_reversion/` and `reports/full/levels-*.csv`
- Reused ETF score cache: `reports/risk-balance-research-v1/etf-l4-sma40/etf/scores.csv`
- Results: `reports/shared-capital-sma40-v1/comparison.csv`
- Each run: `summary.json`, `metadata.json`, `trades.csv`, `equity.csv`, `fills.csv`, decision logs and `open-holdings.csv` in `shared-50l/` or `shared-1cr/`.
- Replay validation: `cache-validation.json` and `etf-cache-validation.json`.

Run from the repository root:

```sh
.venv/bin/python scripts/research_shared_capital.py
```

This reuses the reduced cache and regenerates these research outputs. If source prepared candles/configuration change, use a fresh `--out` directory to rebuild the cache; do not reuse a stale reduced cache.
