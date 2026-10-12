# Original 5 EMA lesson: quarter test specification

Requested evaluation: 2026-04-01 through 2026-06-30. No new backtest has
been executed under this specification. Existing cash-stock results are not
a reproduction of this lesson.

Primary source: https://www.youtube.com/watch?v=uu3zGIXaG8g
Local extracted captions: `docs/ema5-original-lesson-transcript.txt`.
Captions contain translation errors; verify ambiguous numbers against the
video/chart before implementing them.

## Explicit rules and alternatives

- 02:33-03:12: five-minute bearish setups; fifteen-minute bullish setups.
  Indicator is EMA5 on the respective timeframe.
- 03:40-04:46: short alert candle lies entirely above EMA5. Enter on a
  subsequent break below its low. Replace an untriggered alert with a newer
  qualifying candle. Stop at alert high or the last swing high (alternative).
- 07:47-08:04: Bank Nifty example widens a very small stop to approximately
  30-40 points; this is not a percentage stock stop or an exact universal rule.
- 12:49-13:36: long alert candle lies entirely below EMA5. Enter on a
  subsequent break above its high.
- 13:37-13:59: a large long stop may instead use the breakout candle;
  approximately 40-50 points is discussed. Using the eventual completed
  breakout-candle low at an earlier intrabar entry would be look-ahead.
- 04:49-04:56 and 14:14-14:29: minimum objective 3R. Alternatives include
  taking profit, partial profit, or trailing. Speaker describes discretionary
  candle-wise trailing; no deterministic update formula or partial fraction.
  Moving stop to cost at 1R and to 1R at 2R is described as others' practice,
  not his declared personal trailing algorithm.
- 11:53-12:03: stop after three stop-losses in a day. 15:08-15:24 allows both
  sides and mentions three trades each, while typically observing three/four
  trades. The later supplied modified lesson caps personal trading at three
  or four trades and discourages automatic direction reversal.
- 15:39-15:46: optional larger bearish quantity, not fixed risk sizing.
- 16:30-16:54: ATM option buying, ATM/slightly OTM option selling, and
  futures are alternatives. No fixed expiry/roll/strike-selection procedure.
- 16:58-19:35: stocks require liquidity and optionally news/gap context;
  scanning all 500 stocks without that selection is not his exact process.

## Missing inputs preventing an exact P&L reproduction

1. Exact traded index and product: futures, long options, or short options.
2. Contract expiry, strike selection and roll rules if derivatives are used.
3. A deterministic choice among the described stop/target/trailing variants.
4. Numerical definitions of discretionary gap/range confluence and sizing
   in the modified lesson; resolve differences between lessons explicitly.
5. Verified index signal candles and actual traded-contract minute prices
   for the quarter, with warmup, historical lot sizes, margins and charges.

Repository checks found no Nifty/Bank Nifty candle folders under
`data/fyers`, `data/indianmarkets`, or `data/external`. The existing prepared
cache is a cash-stock universe, not evidence of derivative price coverage.
External disk coverage has not been exhaustively checked.

An index-points/R-multiple test can evaluate objective signals once index
candles are available. It cannot be labelled options/futures account P&L.
Any mechanical exit variant must be labelled as a declared interpretation,
not an exact replication of discretionary historical trading.

## Validation requirements

Use completed alert candles only; chronological replacement and trigger
handling; exchange-calendar session times; conservative gap fills; explicit
same-minute ambiguity bounds; no assumed 4x mark-to-market liquidation
threshold; costs appropriate to the selected product and historical dates.
Keep the swing strategy, old reports and old execution cache unchanged.

## Research update: 2026-10-02

### Downloaded signal data

`data/fyers/ema5-indices/{NIFTY50,BANKNIFTY}` now contains March-June 2026
minute spot-index candles. Each index has 29,625 bars including March warmup;
April-June has 22,500 bars across 60 observed sessions. Download validation
found no invalid OHLCV, duplicates, off-session bars, or observed sessions
with fewer than 375 minutes. This does not independently verify the complete
exchange calendar or fidelity of every provider value. See the local
`download_audit.json`. These are not tradable contract prices.

### Contract and cost sources

- NSE circular FAOP70616 sets NIFTY lots to 65 and BANKNIFTY lots to 30,
  with the transition completed for the covered contracts before this quarter.
  Verify against each downloaded contract master before using quantities:
  https://nsearchives.nseindia.com/content/circulars/FAOP70616.pdf
- Current NSE contract specifications describe Tuesday expiries, monthly
  BANKNIFTY contracts and weekly/monthly NIFTY options. Actual expiry dates
  must come from the historical master, including holiday adjustments:
  https://www.nseindia.com/static/products-services/equity-derivatives-contract-specifications
- STT effective 2026-04-01: futures sell-side 0.05% of traded notional;
  options sell-side 0.15% of premium; exercised bought options 0.15% of
  intrinsic value. Do not use pre-April rates for this quarter:
  https://www.nseindia.com/static/products-services/equity-derivatives-securities-transaction-tax
- Current m.Stock tariff lists INR 10/order, plus statutory charges. It
  cannot establish the user's April-June brokerage plan; historical contract
  notes or dated tariff are needed. Cash MTF's 4x/10% interest assumptions
  do not define futures/options margin or funding:
  https://www.mstock.com/pricing

### Actual expired contract data

Preferred access route: Upstox Plus expired-instrument API. Fetch expiry
dates, then expired futures/options masters, then 1-minute candles for each
actual contract. This preserves identity across the lifetime of a trade.
Documentation and entitlement:
https://upstox.com/developer/api-documentation/expired-instruments/
https://upstox.com/developer/api-documentation/get-expired-historical-candle-data/
https://upstox.com/developer/api-documentation/announcements/expired-instruments-api/

Alternative: Dhan rolling expired options endpoint. Provides minute OHLC,
strike, spot, volume and optional IV/OI, with up to 30 days per request and
noninclusive end date. ATM-relative histories must not be treated as a single
held contract: strike/expiry identity and continuity require verification.
If a held strike cannot be recovered after ATM changes, that trade cannot
have trustworthy realized P&L from the rolling series alone:
https://dhanhq.co/docs/v2/expired-options-data/

No Upstox/Dhan/Kite credential environment variables were present during
the check; no derivative download or subscription purchase has occurred.
FYERS index downloads succeeded. Its published support says expired
derivative candles are unavailable:
https://fyers.in/community/t/how-to-get-expired-future-and-option-symbol-details-and-candles/22228

### What research cannot recover

Neither supplied lesson reveals a complete historical decision log or an
exact deterministic rule for candle-wise trailing, partial fraction,
discretionary stop tightening, confluence sizing or contract choice. Public
rules can support a clearly labelled mechanical minimum-3R variant, but
cannot reproduce the speaker's actual discretionary trades or prove his
historical profitability. No quarter backtest has been run yet.

Next external requirement: locally configured data-enabled Upstox Plus
access (or a contract-specific vendor export). Never paste access tokens into
chat. No permission to purchase data is inferred from a download request.
