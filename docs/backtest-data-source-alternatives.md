# Additional data sources reviewed (2026-10-05)

These sources were reviewed for the rebuilt Maximum 2 ATR stretch run,
2023-05-02 through 2026-08-31. Source selection must be based on coverage
and quality, not on which source produces the highest portfolio return.

## NseIndiaApi

- Repository: https://github.com/BennyThadikaran/NseIndiaApi
- API reference: https://bennythadikaran.github.io/NseIndiaApi/api.html
- `fetch_equity_historical_data` explicitly returns daily price/volume records.
- Bhavcopies, corporate actions and historical index/F&O endpoints are useful
  for independent QA and identifying price-basis changes.
- It is not a documented historical stock-minute archive. Daily bars cannot
  replace missing execution minutes or determine intraday stop/target ordering.
- The `nse` package is not installed in the project's virtual environment.
  The project already has direct official-archive download tooling in
  `scripts/reconcile_etf_nse.py`; these archives still need price-basis review.
- A fresh official 2023-09-21 bhavcopy request was attempted on 2026-10-05.
  It timed out after network access was enabled. No official-price verification
  or data repair is claimed from that failed request.

## OptionVault

- Repository: https://github.com/QuantDev-stack/OptionVault
- The README advertises historical cash, futures and options minute datasets.
- The public repository supplies samples and documentation. The complete
  advertised dataset is licensed and requires separate access.
- No full-universe data has been acquired from this source. Public samples
  cannot establish complete coverage for our 500-stock execution universe.
- Do not assume the dataset is freely downloadable, nor contact a vendor or
  incur charges automatically.

## Tapetide MCP

- Repository: https://github.com/Tapetide-hq/nse-bse-indian-stock-market-data-mcp
- Documented history is daily/weekly; the service also describes adjustment
  factors, observation status, identifiers and publication-aware fundamentals.
- Requires Google OAuth or a personal token. After the user supplied a token,
  authenticated access was verified: 55 tools in the live catalog.
- Potentially useful for daily/fundamental QA, not a verified minute archive.
- Claims about point-in-time completeness require testing; provider claims do
  not certify revision history or eliminate look-ahead bias by themselves.
- Live search and history requests for LOWVOLIETF returned no match; the
  service explicitly stated its stock tools do not carry ETFs/index funds.
- HAL daily history and its 2023-09-28 split factor were retrieved successfully.
  The adjusted daily close on 2023-09-21 was INR 1957.73; no real split is
  recorded on that date. This supports flagging the FYERS temporary price-scale
  jump, but does not repair its minute data. Most pre-split `raw_close` fields
  were null; they must not be replaced with adjusted closes.
- Non-secret evidence is saved in `data/external/tapetide-qa-2026-10-05`.
  The token is read through a hidden terminal prompt and is not saved in files.

## Current repair policy

Preserve original raw data. Store fresh FYERS downloads separately. Use Yahoo
daily ETF replacements only after coverage, OHLCV and overlapping-price checks.
Never fill stock-minute execution gaps from daily data or rescale anomalous
bars without a verified adjustment basis. Exclude unresolved instruments and
report exclusions explicitly. Whole-period QA exclusion itself introduces a
retrospective universe-selection caveat and is not a live trading rule.
