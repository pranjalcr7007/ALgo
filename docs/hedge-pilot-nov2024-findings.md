# Downloaded-price hedge pilot: November 2024

Status: diagnostic overlay only, NOT a funded portfolio backtest.
Requested data were downloaded from NSE's daily contract-history API, using
the interface inspected in jugaad-data. No fabricated option premiums.

Signal: 2024-11-04 close. Next-session proxy entry: 2024-11-05 open.
Close hedges: 2024-11-27 close, before November 28 expiry.
Nifty signal spot 23,995.35; historical market lot 25.
Downloaded November 2024 futures plus 24,000, 23,300 and 22,100 puts.
Daily prices, positive trading quantities and OHLC bounds checked. Missing
underlying marks on other dates were retained, not filled; only observed
signal-day underlying value was used for strike selection.

## Exposure and financing

Use original 4x monthly ETF account plus unchanged swing account, NOT an SMA
or profit-deleveraged variant. Domestic ETF notional at signal INR 921,590.56;
swing had no open positions at that particular signal date. Overseas, metals
and bond ETF positions were excluded from Nifty sizing. Frozen beta assumed
one for illustrative notional sizing, NOT estimated beta or delta matching.
Floor per-sleeve exposure / (spot * lot) gives one ETF put lot, no swing lot.
That lot represents roughly INR 600,000 underlying notional, not complete
protection for INR 921,591 holdings. OTM put initial delta protection is smaller.

ETF signal-day cash: INR -1,755,397.12. Available spare cash for options: none.
Swing cash INR 452,216.40 cannot be silently transferred under the independent
account assumption. Thus these overlays FAIL entry cash affordability.
Borrowed MTF buying power is not treated as cash to fund option premiums.

## Price-only diagnostic outcomes

| Candidate | Premium plus entry charges | Net option P&L | Combined price-overlay return |
| --- | ---: | ---: | ---: |
| No hedge | 0 | 0 | +3.4636% |
| ATM 24,000 put | 9,185.27 | -8,985.04 | +2.7266% |
| 3%-OTM 23,300 put | 3,594.20 | -3,583.61 | +3.1696% |

ATM overlay daily drawdown -7.3861%; OTM overlay -7.9777%. These are not
validated account drawdowns because underlying entries, cash, financing and
forced liquidations were not replayed after paying the premium.
Assumed option slippage 2% per fill, charge INR20 per lot per leg per side
plus 12bps approximation. These are explicit research assumptions, not an
actual statutory/broker fee schedule. Premium is paid once, then actual daily
option closes mark the hedge. Final marked hedge is sold with adverse proxy
slippage and exit charges. Overlay equity equals baseline equity plus hedge
net P&L; it is not additional free profit or additional authorized capital.

ATM-to-8%-OTM put spread skipped: 22,100 short-leg history is missing seven
required sessions November 5-13. No forward-fill or intrinsic-value substitute.
Two long puts have aligned observations for the pilot; this does not prove
all strikes or all periods have usable data.

## What is and is not established

The NSE endpoint works for expired option premiums and historical lot details.
Insurance has real premium drag, and lot granularity and funding matter.
This single limited window cannot establish crash protection or optimal strikes.
Swing protection was not tested because it had no positions at the frozen
signal; a dynamic exposure schedule is required. Missing option-chain coverage,
historical bid/ask, beta and actual settlement capacity remain unresolved.

Next funded implementation requires an explicit cash reserve and fewer
underlying positions when necessary, with hedge payments sharing the original
real-capital ledger. Compare that against a no-hedge control with the same
reserve; re-evaluate entries, interest and margin calls. Do not label current
price-only overlays an executable strategy or put them in the main dashboard
as ordinary funded backtests.

## Artifacts

- scripts/research_hedge_pilot.py
- data/external/nse-hedge-pilot-nov2024/ (raw contract observations)
- reports/hedge-pilot-nov2024-v1/audit.json
- reports/hedge-pilot-nov2024-v1/comparison.csv
- reports/hedge-pilot-nov2024-v1/atm_put-equity.csv
- reports/hedge-pilot-nov2024-v1/otm3_put-equity.csv

Original backtests and final strategy definitions were not changed.
