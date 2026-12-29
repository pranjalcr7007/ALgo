# ALgo: project memory for AI agents

Read this before doing anything in this repository. It records what the project is, what was decided, what was found and what is
still open, for an agent with no other context. Covers the work of 25 to 29 December 2026, plus the background it needs.

**Last updated: 30 December 2026, 00:45 IST.** Dates and times are Indian time (IST). "The owner" is Pranjal. "Rs 1 lakh" is Rs 100,000.

**Keep this file current.** The rules for updating it are [at the end](#keeping-this-file-current).

## 1. The project in one minute

- A research and trading system for Indian (NSE) stocks and ETFs. The broker is Rupeezy.
- One strategy with two parts sharing one account: **swing trades** in Nifty 500 stocks and a **weekly ETF rotation**, both able to
  borrow through the broker's margin trading facility (MTF).
- **Paper trading is live** on the owner's Mac since 28 December 2026: real prices, simulated money, no real orders.
- **Honest summary of the evidence:** after correcting bad prices, the current strategy is not proven. It roughly tripled Rs 1 lakh from
  April 2021 to December 2026 if ETF buys cost 0.1%, and lost money or broke even if they cost 0.5%, with falls of 63% to 74% on the way.

## 2. Rules for any agent

1. **Never place real orders or turn on live trading** unless the owner asks for exactly that. `live_enabled` stays `false`.
2. **This repository is public.** Never commit passwords, API secrets, tokens, account identifiers, balances or alert topic names.
   Secrets are typed by the owner into their own Terminal, never sent through a chat.
3. **The production strategy in section 3 is the reference.** Code, paper trading and backtests must follow it. Do not change a rule
   because a test looked good: show the result and let the owner choose.
4. **Do not edit `config/rupeezy-production.json`.** The paper account is tied to that file's contents and refuses to open if it changes.
   Paper-only overrides go in `scripts/rupeezy_paper.py`.
5. **Do not disturb paper trading.** Do not restart it or install code in market hours (9:15 to 15:30) unless the owner asks. Back up the files
   you replace, and the paper account's journal.
6. **Do not quote the invalid backtest results** listed in section 5.
7. Say whether a result came from real prices, simulated prices or paper trading, and state its limits.
8. The owner wants simple language and Mac steps as commands to copy, in order.

## 3. The production strategy (set by the owner on 29 December 2026)

Rs 1 lakh of starting cash; Rs 20 lakh is only a reference for sizing swing trades ("virtual capital"). NAV is the account's real value.

### Swing trades

| Rule | Value |
|---|---|
| Entry | 15-minute close crosses above the 60-minute Supertrend(10, 3), with that Supertrend bullish |
| Filters | 15-minute RSI(14) from 55 to 70; hourly turnover above Rs 100 crore |
| Skip if overextended | Last completed hourly close more than 2 ATR above its EMA20 |
| Quarterly results check ("fundamental veto") | On. See below |
| Size | Risk 2.4% of virtual capital per trade, position at most 40% of virtual capital, also limited by the broker's margin for that stock |
| Total risk | Planned stop losses of all swing positions at most 10% of real NAV |
| Exits | 6% stop, 6% target, confirmed hourly close below the entry's support minus 0.1 ATR, or 10 sessions |

The results check blocks a buy unless the last four quarters were profitable, the latest quarter's sales and profit beat the same quarter a
year earlier, and the price is 15% to 40% below its one-year high. If the results are missing, incomplete or over 180 days old, the check is
skipped and the buy is **allowed**. If the results are usable but there are under 200 days of prices, the buy is blocked.

### ETF trades

| Rule | Value |
|---|---|
| Universe | 54 ETFs in `nifty_strategy/etf_rotation.py`, minus 11 excluded in the config. Two of the rest (MOM100, MOM50) have no price match in paper trading |
| Ranking | 15% × 21-day + 40% × 63-day + 30% × 126-day + 15% × 252-day return; needs 262 days of prices |
| Buy | Top six, only if the price is above its 200-day average |
| Timing | Review at the close of the week's first session (normally Monday); buy and sell at the next session |
| Size | Target per ETF = 4 × real NAV / 6. Once NAV reaches Rs 20 lakh, new ETF buys use cash only, permanently |
| Exits | Leaves the top six at a review; two closes below the 40-day average (SMA40); 15% stop; 20% trailing stop. All sell at the next open |

### Decided by the owner

| Date | Decision |
|---|---|
| 28 Dec | No rule against ETFs priced above the value of their holdings (NAV of the fund). "Strictly follow the strategy." Do not ask again |
| 28 Dec | Paper trading runs all day by itself, with one Rupeezy login each trading day; automatic login may be built |
| 29 Dec | The strategy above is the production strategy |
| 29 Dec | The quarterly results check is part of it |
| 29 Dec | ETF buys keep trying from 9:15 to 15:30 on the buying day, while the bid-ask gap is at most 0.25% and the price at most 2% above the review close. No retry on later days, no topping up |
| 29 Dec | The 15% and 20% ETF stops are checked at every daily close (before: monthly). They are not live intraday stops |

The config still says `etf_percentage_stop_review: monthly`. That is expected: `ETF_STOP_REVIEW = 'daily'` in `scripts/rupeezy_paper.py`
(PR 5) overrides it.

### Not decided. Do not implement without the owner's yes

- Rank and buy ETFs on Monday at 2 PM instead of Tuesday morning. The owner's idea; asked on 29 December, no answer yet. If yes, it has to be
  built before Monday 4 January 2027.
- Skip an ETF whose SMA40 exit is already on when it is ranked.
- Borrow less, such as 2× instead of 4×.
- Drop the swing trades, or trade any strategy with real money.
- Paper trade the gold idea in section 6.

**In progress on 29 December:** a separate test of ETF changes (borrowing, limits per ETF, fewer rotations, other ranking periods). Versions are
chosen on January 2022 to June 2024 and checked on July 2024 to November 2026. Code: `scripts/tune_etf.py` in PR 1. Early finding for the ETF
part alone, over the whole period from Rs 1 lakh: 2× borrowing with a slower exit (100-day instead of 40-day average) made Rs 3.89 to 5.04 lakh with
a typical worst fall of 35%, against Rs 2.36 to 4.23 lakh and 49% for Monday 2 PM with skipping at 4×. Without three US ETFs (MON100, MAFANG,
MONQ50) the 2× version made only Rs 1.55 lakh. 182 versions were tried, so expect some luck. Runs together with the swing trades are not finished.

## 4. Where the code is

Much of this work is **not on `main` yet**. Check each pull request's state first, because this table goes out of date.

| Pull request | Branch | What it holds | State on 30 Dec |
|---|---|---|---|
| 2, 3, 4 | | Minute data rebuild, paper trading runner, dashboard | Merged 28 Dec |
| [1](https://github.com/pranjalcr7007/ALgo/pull/1) | `claude/project-thread-5q5sj3` | All December backtests, results and write-ups | Open |
| [5](https://github.com/pranjalcr7007/ALgo/pull/5) | `claude/project-thread-p4554r` | 24/7 service, results check in paper trading, all-day ETF buying, daily stops | Open, **already running on the Mac** |
| [6](https://github.com/pranjalcr7007/ALgo/pull/6) | `claude/project-thread-gwx7t7` | Quarterly results builder | Open, **already used on the Mac** |
| [7](https://github.com/pranjalcr7007/ALgo/pull/7) | `claude/project-thread-bws9u0` | Minute data version 3 (gap filling) | Open |
| [8](https://github.com/pranjalcr7007/ALgo/pull/8) | `claude/project-thread-4zyixq` | Gold and Nifty 50 liquidity sweep tests | Open |

Paper trading depends on PR 5 and PR 6 together. `main` alone is older than what runs on the Mac.

Main files (PR number where not on `main`):

| Path | Purpose |
|---|---|
| `config/rupeezy-production.json` | Production settings; `config/support-only-quality-reversion.json` holds the swing signal settings |
| `nifty_strategy/live_signals.py` | Swing and ETF decisions used by paper trading |
| `nifty_strategy/etf_rotation.py`, `fundamental_screen.py` | ETF ranking; quarterly results check |
| `nifty_strategy/trading_runtime.py`, `paper_broker.py`, `paper_session.py` | Paper account, simulated fills, daily session |
| `scripts/rupeezy_paper.py` | Paper trading runner |
| `scripts/rupeezy_paper_service.py` (PR 5) | Mac login item that runs it every trading day |
| `scripts/rupeezy_connect.py` | Daily Rupeezy login |
| `scripts/paper_dashboard.py` | Dashboard and order alerts |
| `scripts/rupeezy_veto_check.py` (PR 5) | Shows the results check for every stock |
| `scripts/build_quarterly_results.py` (PR 6) | Builds and updates the quarterly results file |
| `scripts/backtest_full_system.py` (PR 1) | Full backtest of swing and ETFs |

Tests: `python -m pytest -q`. One failure is known and unrelated to this work, a date type problem with pandas 3:
`tests/test_strategy.py::test_fundamentals_are_available_only_after_publication`.

`README.md` and most of `docs/` describe work from September and October 2026. Where they disagree with this file, this file is newer. In
particular, `docs/preferred-strategy.md` (Rs 5 lakh, Rs 50 lakh reference, monthly rotation) is no longer the strategy, and older notes that
use `data/canonical` refer to data that was lost.

## 5. Backtest results

### Valid

Rs 1 lakh, after charges and interest, one-minute prices, results check on, over four different buying orders. Source:
`docs/current-strategy-2021-2026.md` in PR 1.

| 1 April 2021 to 28 December 2026 | ETF buys cost 0.1% | ETF buys cost 0.5% | Worst fall |
|---|---:|---:|---:|
| **Strategy as paper trading runs it** | Rs 2.83 to 3.46 lakh | Rs 0.62 to 1.00 lakh | -63% to -74% |
| Same, skip ETFs already due to be sold | Rs 2.14 to 3.90 lakh | Rs 1.07 to 1.69 lakh | -65% to -73% |
| Nifty 500 (no charges or dividends) | Rs 1.90 lakh | Rs 1.90 lakh | -19% |

| 3 January 2022 to 13 November 2026 | ETF buys cost 0.1% | ETF buys cost 0.5% |
|---|---:|---:|
| Buy Tuesday morning (now) | Rs 1.23 to 2.05 lakh | Rs 0.30 to 0.93 lakh |
| Buy Monday 2 PM | Rs 2.15 to 3.42 lakh | Rs 0.75 to 1.33 lakh |
| Buy Monday 2 PM, skip ETFs already due to be sold | Rs 3.59 to 4.89 lakh | Rs 2.08 to 2.82 lakh |
| Nifty 500 | Rs 1.56 lakh | Rs 1.56 lakh |

- **The buying cost decides the result.** Compare it with real paper trading fills.
- One silver ETF trade (October 2025 to February 2026) made Rs 2.04 lakh of the Rs 2.46 lakh profit in the main run.
- In that run 226 of 497 ETF trades were sold one session after buying, because the ETF was already below its SMA40.
- Extra stop losses on ETF buys (5%, 10%, 15%) did not clearly help.
- Monday buying won every comparison, but all of them share one market history, and falls stayed above 60%.
- About 17% of ETF trades in the full period use estimated opening prices, because minute prices start in January 2022.
- The rules were chosen on part of this period, today's Nifty 500 list is used for past years, and paper trading never forces a sale when
  margin runs short, as a broker would.

### Invalid. Never quote these as results

Rs 20.04 lakh (+1,904%), +826%, +859%, Rs 6.06 lakh, ETFs alone at +727% to +1,834%, the first stop loss test, and the reruns of the October
backtests (+873%, +762%, +751%). They used the opening prices in NSE's daily ETF files, which contain odd prints that no real order could
fill at. Treat every ETF result dated before the evening of 29 December 2026 with the same doubt, including `docs/etf-only-findings.md` and
the October documents.

## 6. Other ideas tested

| Idea | Result | Details |
|---|---|---|
| Six swing setups from a Velotrade article | None beat the Nifty 500 in both periods tested. Closest: EMA pullback and Fibonacci with a 2R target | `docs/velotrade-swing-strategies.md` (PR 1) |
| Current swing part alone, no margin and no results check, May 2023 to Dec 2025 | About +9% against +56% for the Nifty 500 | `docs/velotrade-vs-current-swing.md` (PR 1) |
| YouTube gold "liquidity sweep", 5-minute | Loses after fees: 229 trades, 36% wins, -0.58R per trade | `docs/gold-liquidity-sweep.md` (PR 8) |
| 462 variations of it | None reliably profitable. Best: 1-hour trend-side sweep, +0.13R in 2015-26 (within luck), -0.14R in 2026 | `docs/gold-sweep-improvements.md` (PR 8) |
| The same idea on Nifty 50 stocks, 2021 to 2026 | Best version made Rs 1.45 lakh from Rs 1 lakh with delivery and Rs 0.33 lakh with 4× MTF; holding the same stocks made Rs 2.18 lakh | `docs/nifty50-sweeps.md` (PR 8) |

R is the amount risked per trade. Lessons that apply to new ideas:

- Compare trading cost with the stop size first. Stops of about 0.2% cannot survive a round-trip cost of about 0.14%.
- Long holds make MTF interest expensive.
- When there are more signals than slots, test several buying orders. Alphabetical order skews results.
- Trying many versions produces lucky winners. Choose on an earlier period and check once on a later one.

## 7. Data

**The original data was lost.** The old ALgo folder on the Mac, with the FYERS minute archive, was deleted in December 2026 and had no backup.
Everything below was rebuilt. None of it is in Git.

| Data | Where | Notes |
|---|---|---|
| 1-minute stocks | Mac: `~/ALgo-main/data/canonical-2021-2026-v3` | 500 stocks, 243,564,735 rows, January 2021 to 28 December 2026. **Use this one.** Only copy; a backup is still to be made |
| Older version | `…-v2`, same place | Earlier December backtests used it. Leave it unchanged |
| 1-minute ETFs | Mac: `~/Documents/algo-etf-minutes/stocks` | 54 ETFs, 3 January 2022 to 13 November 2026 |
| Quarterly results | Mac: `~/ALgo-main/data/canonical/fundamentals/screener_historical_quarters.csv` | From NSE filings with real publication times, September 2019 on. The name is old; the content is the new file |
| Daily prices | Download with `scripts/download_nse_bhavcopy.py` or `download_yahoo_daily.py` (PR 1) | NSE's daily ETF opening prices are not usable as fills |

Sources and their quirks:

- **GitHub `rahulkanadia/IndianMarkets_DataBackfill`:** 465 stocks, 2018 to 2025. Splits are not adjusted, so use the cleaned build.
- **Rupeezy history:** one request a second, up to 12 months of minutes per request. Its price scale changes partway, often on 22 December
  2025, so never join older and newer candles unchecked.
- **Hugging Face `bsakash137/indian-stock-market-minute-data`:** a public copy of Upstox candles from 2022, used to fill gaps and for ETFs.
- **FYERS:** the source before December. Full history now needs its paid plan.
- **Real gaps:** stocks with futures and options have no 15:15 to 15:29 candles from 3 August to 4 December 2026, because of NSE's closing auction.
  Quiet minutes with no trade are absent. Never fill gaps with invented candles.
- Real demerger drops, not errors: ABFRL (22 May 2025), VEDL (30 April 2026), HEGAM (7 September 2026).
- NSE's website is now `www.nseindia.in`. About 20 filings were entered in the wrong unit; the builder corrects them.

Details: `docs/minute-data-2021-2026.md` (PR 7 version) and `docs/quarterly-results.md` (PR 6).

## 8. Paper trading on the Mac

Installed in `~/ALgo-main`, which is **not a Git folder**. Files are copied in from PR 5 and PR 6, last from commit `22adea4`. Full guide:
`docs/paper-trading.md` on PR 5's branch.

A normal trading day:

1. The service (`com.algo.paper-trading`) wakes up at 8:05, adds new quarterly results and opens the Rupeezy login page.
2. The owner logs in once, before 9:00. Sessions end at about 8:00 each morning.
3. ETF orders are prepared at 9:14. Trading runs 9:15 to 15:30, and swing signals are checked every 15 minutes.
4. After the close it writes a report and saves the final candles.

```bash
cd ~/ALgo-main
.venv/bin/python scripts/rupeezy_paper_service.py status      # also: install, uninstall
.venv/bin/python scripts/rupeezy_paper.py status
.venv/bin/python scripts/rupeezy_veto_check.py --help         # results check for every stock; needs the candle folder and results file
```

By hand, if the service fails: `uninstall` it, then before 9:00 run `scripts/rupeezy_connect.py` and `scripts/rupeezy_paper.py run`.

- **Dashboard:** http://127.0.0.1:8768/ on the Mac only. Order alerts go to the Mac and, through the ntfy app, to the owner's iPhone.
- **Account journal:** `runtime/rupeezy/paper-live/forward.sqlite3`. Never delete it. Reports and logs are beside it.
- **Service log:** `runtime/rupeezy/paper-service/service.log`.
- **Restart after changing files**, outside market hours: `launchctl kill TERM gui/$(id -u)/com.algo.paper-trading`. Stop a manual run with
  Ctrl+C, never Ctrl+Z.
- **The Mac must be on, signed in, online, with the lid open.** It has little free disk space, and the runner stops below 2 GB.
- The Rupeezy login and request limit are shared with data downloads. Run downloads only between about 16:15 and 8:00.
- Automatic login (`scripts/rupeezy_autologin.py`) is installed but off. Rupeezy marks that login method as due to be retired, and whether they
  allow it is unconfirmed.

State after the close on 29 December: six ETFs held (BANKBEES, PHARMABEES, MODEFENCE, MOCAPITAL, MAFANG, MONQ50). MAFANG and MONQ50 are due to
be sold at the open on 30 December, because both were already below their SMA40 when bought. This follows the rules. The next ETF review is the
close of Monday 4 January 2027. The results check allowed 145 of 500 stocks on 29 December.

## 9. Timeline

| Date | What happened |
|---|---|
| Sep to Oct 2026 | Strategy research, first production config and Rupeezy tools built. Real trading was prepared but never certified |
| 25 Dec | Project restarted. Velotrade setups tested |
| 27 Dec | Data loss found. Minute data for 465 stocks rebuilt from a public archive |
| 28 Dec | Paper trading started at 12:14. Dashboard and alerts built. 2026 data and 35 missing stocks added. PRs 2, 3 and 4 merged. 24/7 service installed at night |
| 29 Dec | First automatic session. Production strategy set. Results check, all-day ETF buying and daily stops turned on. False ETF opening prices found, and results corrected. Monday 2 PM, gold and Nifty 50 tests done |

## 10. Still to do

- The owner's answer on Monday 2 PM buying, wanted before 4 January 2027.
- Finish the ETF improvement test (section 3).
- Merge the open pull requests, PR 5 and PR 6 first, so `main` matches the Mac.
- Compare paper fills of ETF buys with the 0.1% and 0.5% assumptions.
- Back up the version 3 minute data to another drive.
- Check `config/nse-ordinary-sessions-2027.provisional.json` against NSE's official 2027 holiday circular.
- If VEDL passes the results check, review it by hand first: its price scale is wrong on 30 April 2026.

## Keeping this file current

Update this file in the same pull request as any work that changes one of these:

- a strategy rule or a decision by the owner (section 3): record the date and move it out of "Not decided";
- a pull request's state or where code lives (section 4);
- a backtest result, or one found to be wrong (sections 5 and 6): move wrong results to "Invalid" instead of deleting them;
- a dataset or source (section 7), or how paper trading runs (section 8).

How to do it:

1. Correct the old text instead of adding a second version below it. Add one line to the timeline for each day with real changes.
2. Check facts against the code, the config or a saved result. Write "not confirmed" when you could not.
3. Record something as decided only if the owner said so.
4. Keep details in `docs/` and link to them. Aim to keep this file under 350 lines.
5. Change the "Last updated" line. Keep secrets, balances and personal details out.

`CLAUDE.md` only points here, so edit this file and not that one.
