# Conditional put hedge research

## Scope and conclusion

Test period: 2023-05-02 through 2026-08-31. This is a separate research overlay, not a change to deployed or finalized equity configurations. Existing swing and ETF entries, stops, exits and financing are left unchanged relative to each funded control.

The strongest conditional candidate in this sample was a sustained bear-regime trigger with a NIFTY put approximately 3% out of the money. It modestly improved the original leveraged portfolio, but did not provide the requested half-of-stop-risk protection. Only seven hedge trades occurred; one profitable trade dominates the improvement. These are in-sample findings, not evidence of a validated optimum.

## Funding and fair comparison

Total initial real capital is INR 500,000: swing INR 250,000, ETF INR 225,000 and separate option cash reserve INR 25,000. The control holds that same reserve idle. It is not fair to compare against an ETF account starting with INR 250,000 and simultaneously spend an additional INR 25,000 on puts.

Original profile retains 4x funding limits and 14% MTF interest in the underlying ledgers. Balanced profile uses the previously researched swing 2x/5% aggregate real-equity admission-risk variant and unleveraged ETF SMA40 variant. Option premiums are fully cash-funded, with no borrowing or replenishment. Whole historical lots, domestic exposure notional and prior-day volume constrain purchases. Overseas, commodity and bond exposures are excluded from hedge sizing, although their stop-risk scenario contributes to the requested whole-portfolio target. This mismatch is explicitly not a complete hedge.

## Objective warning signals

All signals use completed daily NIFTY 50 and India VIX observations; orders execute at the next observed session open.

1. Fast weakness: two consecutive closes below SMA20 with five-session return below -2%.
2. Support break: close below the preceding 20-session low and below SMA50.
3. Bear regime: two consecutive closes below SMA200, with SMA50 below its value five sessions earlier; bullish SMA50 recovery must not already be active.
4. VIX confirmation: close below SMA20, five-session return below -2%, and VIX above its preceding 60-session 75th percentile.

These signals identify weakness, not certain impending crashes. Prior highs/lows and VIX thresholds exclude the current observation when constructing thresholds. SMA warmup uses 2022 onward history.

## Put selection and exits

- Select the nearest actually listed monthly expiry at least 14 and at most 90 calendar days away, using the signal day's official derivatives archive. Compare ATM against nearest listed strike to 97% of signal-day NIFTY close.
- Freeze stop-risk at the signal close. Primary risk is positive entry cost minus modeled net stop-sale proceeds, summed across held positions. A separate sensitivity uses current marked value minus net stop-sale proceeds. Neither is current floating loss.
- Profit exit occurs when NET option profit, after premium and modeled entry/exit costs, reaches 50% of frozen risk. Gross proceeds are not profit. This threshold is not continuously reduced to make it easier to hit.
- Two completed closes above SMA20 trigger bullish recovery exit next session open; the bear-regime policy uses SMA50 instead. Exit even if the put has lost money. A fresh bearish transition after bullish rearming can start another hedge.
- Exit two observed trading sessions before expiry. Exit if domestic equity exposure disappears. No immediate re-entry after a target or expiry exit during an uninterrupted bear regime; continuous rolling is a distinct, untested variant.
- Existing equity exits continue unchanged. No equity is sold merely because the put is monetized or a market warning appears.

Two execution sensitivities are provided: an idealized standing-limit fill when daily option high reaches the net target, and a conservative completed-close confirmation followed by next-open sale. Daily OHLC cannot verify exact intraday liquidity, ordering or the user's literal 'as soon as' execution.

## Results

All 86 reported rows (including controls and sensitivities) completed without a held-contract pricing validation failure. This is not equivalent to comprehensive exchange reconciliation or live fill validation.

| Original leveraged profile | Cash-reserve control | Bear regime, 3% OTM put |
| --- | ---: | ---: |
| Final real equity | INR 1,983,505 | INR 2,002,410 |
| CAGR | 51.22% | 51.65% |
| Daily-close maximum drawdown | 48.62% | 45.76% |
| Worst daily return | -19.21% | -18.65% |
| Net hedge P&L | 0 | INR 18,905 |
| Closed hedge trades | 0 | 7 |
| Half-risk targets achieved | 0 | 0 |

The conservative and idealized target-fill modes give the same result for this candidate because no target was reached. Entry-risk and marked-risk sensitivities also agree for it for the same reason.

Seven hedge P&Ls in sequence: -4,470; +4,674; -604; +43,269; -10,111; -6,294; -7,558 rupees. The March 2026 hedge supplies most of the benefit. April 2025 warning was skipped because the remaining reserve/exposure could not fund an admissible whole-lot hedge.

Other original-profile conditional variants lost approximately INR 18,555 to INR 24,437. The balanced profile control finished at INR 918,922 with 15.72% daily drawdown. Fast weakness, support-break and bear-regime variants made no purchases under whole-lot/cash/exposure constraints; they do not demonstrate economic effectiveness or ineffectiveness. VIX-confirmed ATM and OTM variants each traded once and lost INR 13,046 and INR 6,695 respectively.

The desired payout was much larger than the reserve: for the profitable March 2026 trade, premium including entry costs was INR 21,003, net profit INR 43,269, but the frozen half-risk target was INR 207,620. It exited before expiry, not because half the stop-risk was recovered.

## Research and evidence

[NSE India VIX documentation](https://www.nseindia.com/static/products-services/indices-indiavix-index) defines VIX as option-implied expected volatility over the next 30 calendar days, not market direction or crash probability. Therefore VIX was used only alongside declining prices.

[AQR: Tail Risk Hedging, Contrasting Put and Trend Strategies](https://www.aqr.com/insights/research/white-papers/tail-risk-hedging-contrasting-put-and-trend-strategies) examines the cost and reliability tradeoffs of put and trend hedges. Its empirical findings motivate comparing explicit option costs and trend filters; they do not establish an edge for our Indian-market timing rules.

[AQR: Time Series Momentum](https://www.aqr.com/Insights/Research/Journal-Article/Time-Series-Momentum) provides broader empirical evidence on trend persistence across futures markets. This is not direct validation of short-horizon NIFTY puts.

[Fidelity DMI guide](https://www.fidelity.com/learning-center/trading-investing/technical-analysis/technical-indicator-guide/DMI) is practitioner guidance: ADX measures strength rather than direction. We did not add an ADX gate simply to multiply indicators.

[Options Industry Council protective put reference](https://prd-web.optionseducation.org/strategies/all-strategies/protective-put-married-put) explains protective-put mechanics. A NIFTY put against mixed equities and ETFs has basis risk unlike a matched stock/put position.

## Data, costs and limitations

Official Nifty Indices benchmarks and NSE contract archives/history were downloaded. Signal-day listed contracts, historical lot sizes and actual expiry dates are used rather than today's contract specifications. The raw directory name contains '2024' for historical reasons; its actual coverage extends through August 2026. Source URLs and hashes are retained beside raw files.

Option assumptions: 2% adverse premium slippage each side, 0.12% premium fee each side, INR 20 per lot each side. These approximate transaction costs, not a date-specific broker statutory-charge reconciliation. Sale proceeds settle next observed session, cannot finance a same-session new purchase, and remain included in account NAV while receivable. Underlying financing and charges already present in the original ledgers are not double-counted.

Gaps, circuits, delayed fills and monthly ETF stop reviews can exceed the modeled stop-risk. It must not be called a hard maximum possible loss. NIFTY may fall differently from individual stocks and non-domestic ETFs. Daily marks hide intraday drawdowns. The known observed benchmark calendar is a proxy, not a fully reconstructed point-in-time exchange announcement calendar. Signals can arrive after the crash; puts may then be expensive and lose money on a rebound.

There is no fresh out-of-sample period in this study, no exhaustive parameter optimization, no continuous-roll test and no independent reserve-size sensitivity. Several variants share nearly identical trades; 86 rows are not 86 independent pieces of evidence. A larger reserve would require a separately funded underlying control, not extra free money.

Recommendation: keep bear-regime/3% OTM as a research candidate only. Do not claim it insures half of portfolio loss. Next validation should freeze these rules, examine fresh data with intraday option bid/ask observations, and separately test a funded reserve/rolling policy. Reducing leverage remains a materially stronger drawdown intervention in the existing research.

## Files and reproduction

- `scripts/download_hedge_benchmarks.py`: official benchmark download and validation.
- `scripts/prepare_tactical_hedges.py`: causal exposure/stop-risk reconstruction from cached equity ledgers.
- `scripts/download_tactical_puts.py`: signal-date contract discovery and historical option downloads.
- `nifty_strategy/tactical_hedge.py`: signal, risk, sizing and target helpers.
- `scripts/research_tactical_hedges.py`: funded overlays, controls, sensitivities and reports.
- `tests/test_tactical_hedges.py`: causality, net targets, lot/cash constraints, recovery exits and expiry timing.
- `reports/tactical-hedge-research-v1/comparison.csv`: complete comparison.
- `reports/tactical-hedge-research-v1/annual-comparison.csv`: continuous-account calendar breakdown, not independent annual resets.
- `reports/tactical-hedge-research-v1/policies/`: per-variant daily NAV, hedge trades, skipped decisions and audit.
- `data/external/tactical-hedge-2024/`: raw benchmarks, discovery snapshots, contract histories and source metadata.

Cached research rerun from the repository root:

```sh
.venv/bin/python scripts/research_tactical_hedges.py
.venv/bin/python -m pytest tests/test_tactical_hedges.py tests/test_funded_hedges.py -q
```

Validation completed: 18 tests passed. No finalized strategy configuration was replaced.
