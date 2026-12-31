# Minute data, 2021 to 28 December 2026

Use `data/canonical-2021-2026-v3`: 500 stocks, 243,564,735 rows, 32,000 minute files, all
running to 28 December 2026. Timestamps are bar starts in Asia/Kolkata, 09:15 to 15:29.
It is built in three steps, each writing a new folder:

1. The [cleaned GitHub archive](indianmarkets-canonical.md), January 2021 to December 2025.
2. `scripts/extend_minutes_with_rupeezy.py` adds Rupeezy candles for 2026 and for 35 stocks
   the archive lacks. The result is `canonical-2021-2026-v2`, which stays unchanged.
3. `scripts/fetch_huggingface_minutes.py` reads a public copy of Upstox candles (3 January 2022
   to 13 November 2026) and `scripts/fill_minute_gaps.py` fills absent minutes from it.

## What version 3 filled

It added 6,689,073 minutes. Nothing is interpolated: each added minute is a traded candle
(volume above zero), and existing candles win. The price scale is measured from minutes both
sources share next to each gap; a gap whose two sides disagree would stay empty (none did).

| What | Filled |
| --- | --- |
| All 500 stocks | 1 to 3 June 2026 |
| HFCL | 1 July to 2 September 2026 |
| PFOCUS | 4 June to 15 July 2026 |
| VEDL, ICICIPRULI (now ICICILIFE) | all of 2026, with Rupeezy from 16 November |
| BERGEPAINT | 21 September 2023, replacing a wrong price scale |
| PERSISTENT, TECHNOE, WELSPUNLIV, SPLPETRO and others | missing sessions since 2022 |
| 52 stocks | older history, back to January 2022 or their listing |

One JWL candle (09:15 on 27 April 2021, at 27.70) was removed because NSE's official high
that day was 17.40. The public dataset does not cover 2021, so it has no replacement.

## What cannot be filled

- **Closing auction:** from 3 August to 4 December 2026, F&O stocks stopped normal trading at
  15:15, so they have no 15:15 to 15:29 candles. NSE moved the auction to 15:30 on 7 December.
  The auction's own closing prints are left out.
- **Quiet minutes:** where neither source has a traded candle, the minute stays absent. This is
  common in thinly traded stocks.
- **FORCEMOT** starts on 14 February 2024, because the public dataset has a long break before it.

## The backtest's stock check

459 of 500 stocks pass, up from 449. Twenty now pass that did not, and ten now fail that did:
eight because the added older history has many quiet minutes, HEGAM for that and its demerger,
and VEDL for its demerger. Of the 41 failures, 37 are only below 98% minute coverage; no stock
has a missing session or an invalid candle. ABFRL (2025-05-22), VEDL (2026-04-30) and HEGAM
(2026-09-07) fall sharply because of real demergers. IFCI's jump on 23 January 2024 appears
only when the Saturday session of 20 January is left out.

## Price basis

16 stocks were rescaled for splits or bonuses that Rupeezy had applied by the end of 2025.
Rupeezy often changes scale inside its own history, commonly on 22 December 2025, so its
older candles must not be joined to newer ones without checking.

`scripts/check_minutes_against_yahoo.py` compared all 500 stocks and left 15 findings
in version 3, all of them also in version 2:

- CGCL, CONCOR, GPIL, MOTILALOFS and TRENT step on 1 January only at Yahoo.
- GMRAIRPORT, LTF, MOTHERSON and RELIANCE are demergers or rights issues left as traded.
- TMPV is adjusted for its October 2025 demerger in our data (earlier prices x0.606), not at Yahoo.
- IRFC (2024-01-15) is a stale Yahoo price. PFIZER (2024-03-27) is an unusual last-minute price.
- JUBLPHARMA (2021-02-12), PNBHOUSING (2021-11-12) and SUZLON (2022-10-03) are smooth in our data.

VEDL, HEGAM and ABFRL are also left as traded across their demergers. Dividends are not
adjusted. The stock list is today's Nifty 500, so survivorship bias remains.
