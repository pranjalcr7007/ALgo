# Minute data, 2021 to 28 December 2026

Use `data/canonical-2021-2026-v2`. It joins the [cleaned GitHub archive](indianmarkets-canonical.md)
(January 2021 to December 2025) with Rupeezy candles for 2026 and for 35 stocks the
archive lacks. Build it with `scripts/extend_minutes_with_rupeezy.py`; the readers accept
it as a complete dataset. Timestamps are bar starts in Asia/Kolkata, 09:15 to 15:29.

The 28 December 2026 build has 500 stocks and 236,875,663 rows, 49,356,724 of them from
Rupeezy. All 31,163 minute files matched their checksums.

## Known gaps

| What | Missing |
| --- | --- |
| Most or all stocks | 1 to 3 June 2026 (Rupeezy has no data; Yahoo shows them as trading days) |
| HFCL | 1 July to 2 September 2026 |
| PFOCUS | 4 June to 15 July 2026 |
| VEDL, ICICIPRULI | everything after 31 December 2025 |
| Many stocks since 3 August 2026 | 15:15 to 15:29, believed to be NSE's closing auction |

VEDL is not extended because Rupeezy rescaled it around its April 2026 demerger.
ICICIPRULI trades as ICICILIFE, for which Rupeezy only has data from 23 October 2026.

## Price basis

16 stocks were rescaled for splits or bonuses that Rupeezy had applied by the end of 2025.
Rupeezy often changes scale inside its own history, commonly on 22 December 2025, so its
older candles must not be joined to newer ones without checking.

`scripts/check_minutes_against_yahoo.py` compared all 500 stocks and left 16 findings:

- CGCL, CONCOR, GPIL, MOTILALOFS and TRENT step on 1 January only at Yahoo.
- GMRAIRPORT, LTF, MOTHERSON, RELIANCE and TMPV are demergers or rights issues left as traded.
- IRFC (2024-01-15) is a stale Yahoo price. PFIZER (2024-03-27) is an unusual last-minute price.
- JUBLPHARMA (2021-02-12), PNBHOUSING (2021-11-12) and SUZLON (2022-10-03) are smooth in our data.
- BERGEPAINT is on the wrong scale on 2023-09-21. That build still contains the day; the
  corrections file now removes it from later builds.

Dividends are not adjusted. The stock list is today's Nifty 500, so survivorship bias remains.
