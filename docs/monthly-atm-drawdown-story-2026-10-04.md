# Why the monthly-ATM hedged portfolio lost INR 1.284 million from its peak

## Which run this explains

Dashboard: `hedge-allocation-research-v1/dashboard/original4x-timing-monthly-atm`.
Daily-close peak: 2026-01-29, INR 2,883,106.94.
Daily-close trough: 2026-03-23, INR 1,599,544.49.
Difference: INR 1,283,562.45, or 44.52% of that peak.

This was not a loss below initial INR 500,000. It was mostly surrendering previously accumulated gains. These are simulated cached-price observations, not a reconstruction of verified live fills or a claim about the news responsible for the price moves.

## Exact ETF rules in this run

The ETF account began with INR 225,000, with INR 25,000 separately reserved for puts and INR 250,000 in the swing account.

ETF signals were evaluated at the close of the first available session of each month. Each ETF's weighted return score was:

```text
15% * preceding 21-session return
+40% * preceding 63-session return
+30% * preceding 126-session return
+15% * preceding 252-session return
```

Rank the eligible universe, retain the top six, and require price above the 200-session moving average for a new purchase. Orders use the next observed session open plus modeled costs, subject to entry gap and prior-volume constraints. No daily trend exit was enabled.

New positions target `4 * current real ETF NAV / 6`, constrained by funding/volume. Existing winners are not automatically resized to equal weights at every monthly review. Consequently a winning position can become much larger than one-sixth of the portfolio.

At monthly review, exit if price is at or below 85% of entry, at or below 80% of the highest observed monthly-review price, or outside the top six. These are a 15%-of-entry stop and a 20%-from-monthly-observed-peak trailing rule, not intraday stop orders. Monthly peaks can miss large mid-month highs. On a signal, execute next session rather than at the threshold itself.

Maximum funding leverage remains 4x; borrowing accrues 14% annual interest daily, including calendar days between sessions. Daily open/close maintenance checks can liquidate a whole position if gross holdings exceed four times net account equity. Profit-triggered deleveraging was disabled. The separate swing 2.4%-virtual-risk/40%-virtual-position framework must not be mistaken for this ETF sizing rule.

## Phase 1: winners grew into concentration

Gold had been held since 2025-05-05 and silver since 2025-07-02. At the January 29 peak, the ETF holdings were:

| ETF | Units | Close | Marked value |
| --- | ---: | ---: | ---: |
| SILVERBEES | 4,771 | 351.91 | INR 1,678,963 |
| GOLDBEES | 5,143 | 146.53 | INR 753,604 |
| PSUBNKBEES | 7,776 | 100.45 | INR 781,099 |
| AUTOBEES | 2,245 | 272.54 | INR 611,852 |
| MONQ50 | 2,108 | 99.12 | INR 208,945 |

Total gross holdings were approximately INR 4,034,463. Borrowing was approximately INR 1,833,772, leaving net ETF equity INR 2,200,691. Actual gross/net exposure at that instant was about 1.83x, not the maximum permitted 4x.

Gold and silver together made up approximately 60.3% of ETF gross holdings. Silver alone accounted for 41.6%. Six available slots did not ensure six equal current risk exposures. The run did not trim these winners or lock a portion of their accumulated profits.

## Phase 2: the first falls did not trigger daily exits

In the cached SILVERBEES series, close fell from 351.91 on January 29 to 286.48 on January 30, then 252.50 on February 1. The monthly rule had observed 214.95 on January 1, not the mid-month 351.91 peak. The February close was still above the January review level and far above the original entry around 102.58.

At February 1 review, SILVERBEES still ranked first and GOLDBEES second. Their scores reflected large earlier gains; silver's preceding 126- and 252-session returns were approximately 130.55% and 184.76%. The system therefore recorded RETAIN, with neither monthly stop nor trailing flag set.

The price could be falling sharply from a recent high while remaining a strong long-horizon momentum leader. That is the precise lag mechanism here, not a failed daily SMA exit: daily momentum exits were off.

## Phase 3: February rotation added risk after the initial decline

At February review AUTOBEES left the top six. It sold on February 2, eventually recording approximately INR 56,778 total trade loss from its original entry. Its incremental contribution after January 29 was only about -INR 7,147; those are different windows.

The same February 2 rotation bought 88,972 METALIETF units and 1,695 BANKBEES units, each with entry debit of approximately INR 1.03 million. Both met the monthly ranking and 200-day entry gate. Some lower-ranked instruments were not purchased; this was not a discretionary decision to average losers.

Borrowing increased to approximately INR 3,293,367. ETF net closing equity was INR 1,375,477 and gross holdings INR 4,668,844, about 3.39x net equity. The account had therefore moved closer to its leverage ceiling after the initial fall. Exposure size follows the current monthly rotation's financing rules; there was no crash-regime entry veto or permanent profit deleveraging in this run.

## Phase 4: why puts did not cover January and February

The monthly-ATM policy considers a purchase after the first monthly session's close. It targets estimated delta coverage but also imposes a conservative full-index-notional cap against eligible domestic-equity exposure. Gold and silver are excluded from that exposure, because a NIFTY put does not directly hedge their underlying commodity prices.

| Signal | Eligible domestic exposure | One NIFTY lot's nominal value | Estimated one-lot entry debit | Result |
| --- | ---: | ---: | ---: | --- |
| 2026-01-01 | INR 1,131,156 | INR 1,699,526 | INR 11,215 | Zero lots under nominal cap |
| 2026-02-01 | INR 1,340,115 | INR 1,613,654 | INR 27,236 | Zero lots under nominal cap |

Reserve cash was approximately INR 43,291. Budgets were approximately INR 40,897 and INR 44,596. Thus cash alone could buy a lot. The simulator's generic `unfundable` label hid the binding reason: eligible domestic exposure was smaller than a whole lot's full nominal value. It did not mean the entire portfolio was too small or the cash reserve empty.

This conservative cap intentionally prevented an oversized index hedge. It also left the broader account without puts during the first leg of the decline. The alternative expanded nominal-cap tests did not robustly solve the problem; larger hedge quantities can consume reserve earlier.

## Phase 5: the March review still retained the biggest winners

At March 2 review, SILVERBEES closed at 274.65 and GOLDBEES at 138.32. They still ranked first and second. The system raised their observed monthly peaks to those prices and retained them. PSUBNKBEES ranked third, METALIETF fourth, and ICICIB22 sixth.

MONQ50 and BANKBEES fell outside the top six and sold on March 4. ICICIB22 was purchased that day. METALIETF remained held. This is exact monthly relative-momentum behavior: rotate weaker-ranked names, retain relative leaders, and add eligible replacements, rather than exit everything when market conditions weaken.

By March 23 SILVERBEES was 193.52, below 80% of its March monthly-observed peak (219.72). GOLDBEES was 110.72, only just above 80% of its March peak (110.656). Silver's boundary breach was not evaluated immediately because the monthly strategy was waiting for the next review. Its original entry stop also could not protect a gain that had already expanded far above entry.

The January 29 to March 23 SILVERBEES decline was approximately 45.0%; GOLDBEES declined approximately 24.4%. They still remained above their historical entry prices. Profitable lifetime trades can cause severe interim portfolio drawdown.

## Phase 6: the March hedge helped, but it was not metals insurance

A new eligible monthly signal finally admitted one NIFTY 24,850 put expiring March 30. It entered March 4, quantity 65, entry debit INR 39,847.74. At the March 23 trough, its option mark was INR 149,045; the separate hedge account was worth INR 152,488.74.

The account's value had been INR 43,291.48 at the January peak. Therefore it improved by INR 109,197.26 over the peak-to-trough interval. This is marked hedge-account improvement, not already realized sale profit. The actual March 25 sale later realized INR 68,931.73 on that put, less than its earlier marked gain.

Its profit target was 50% of frozen principal stop risk: about INR 207,620 of NET option profit, not 50% of the accumulated portfolio giveback. The option did not reach that target. It ultimately exited under the pre-expiry rule. The earlier stop-risk versus marked-value-to-stop distinction matters: at the January peak those whole-portfolio measures were approximately INR 245,847 and INR 1,399,925, respectively.

NIFTY close fell about 11.4% between January 29 and March 23 in the cached benchmark. Silver fell about 45.0%. Neither put delta sizing nor a large percentage gain on the put can turn a NIFTY contract into a matching hedge of the metals exposure.

## Phase 7: leverage forced a liquidation

On March 23 the simulated ETF maintenance rule liquidated METALIETF. Its full trade loss was approximately INR 64,893, or 6.30% of entry debit. This was an aggregate leverage-maintenance exit, not the 15%-of-entry strategy stop being hit.

The simplified broker model sells the largest marked whole position until the account meets its 4x funding cap. It is not an exchange-verified reconstruction of a particular broker's margin process. Existing holdings remained exposed, and the account continued paying interest.

## Reconciled peak-to-trough attribution

Contribution here means change in marked position value plus net sales minus entry debits during January 29 through March 23. It includes realized and unrealized movements and recorded transaction costs. It must not be replaced with each trade's lifetime P&L.

| ETF component | Contribution |
| --- | ---: |
| SILVERBEES | -INR 755,679 |
| GOLDBEES | -INR 184,171 |
| ICICIB22 | -INR 103,781 |
| PSUBNKBEES | -INR 69,051 |
| METALIETF | -INR 64,893 |
| AUTOBEES | -INR 7,147 |
| MONQ50 | -INR 2,815 |
| BANKBEES | +INR 971 |
| Financing over the interval | -INR 63,909 |
| **ETF account change** | **-INR 1,250,474** |

Silver and gold contributed approximately INR 939,850, about 75% of the ETF net decline. This was not primarily an interest-only loss or a broad swing-stock failure.

| Account | Peak-to-trough change |
| --- | ---: |
| ETF | -INR 1,250,474 |
| Swing | -INR 142,285 |
| Hedge | +INR 109,197 |
| **Combined** | **-INR 1,283,562** |

The hedge offset approximately 7.84% of the combined equity-account decline over this interval. It improved the outcome, but did not make the underlying portfolio low risk.

## What this teaches, without changing strategy

The main interacting mechanisms were winner concentration, monthly-only observation of peaks/stops, a long-horizon momentum score that retained recent fallers, continued leveraged entry opportunities, a mismatched intermittent NIFTY hedge, and daily financing costs. Daily momentum exits and profit deleveraging existed as alternative experiments but were disabled here. No automatic trim restored equal current risk weights.

An actual event/news attribution would require independent research; this document does not infer causes such as geopolitical news from the price data alone. The raw ETF identity, adjustment basis and extreme price moves also remain subject to the existing data-quality caveats. A real-life model still needs verified bid/ask fills, broker-specific ETF MTF eligibility, haircuts and liquidation rules; assumed uniform 4x ETF eligibility is not a live authorization.

The best historical put overlay was selected while holding risky underlying ledgers fixed. It was never the best combined low-drawdown portfolio. Logical next tests would isolate concentration caps, faster completed-bar exits, profit deleveraging, and instrument-matched protection one at a time. None is silently implemented by this explanation.

## Source files

- `nifty_strategy/etf_rotation.py`: weighted ranking, 200-day entry gate, monthly stop/trailing/rotation rules.
- `scripts/backtest_etf_rotation.py`: position sizing, borrowing accrual, optional exits and maintenance.
- `reports/risk-balance-research-v1/etf-reserve10-trading4x/etf/`: exact metadata, scores, decisions, fills, equity and trades used in the hedge control.
- `scripts/research_hedge_allocation.py`: monthly option timing, budget/caps and next-open exits.
- `reports/hedge-allocation-research-v1/original4x/timing-monthly-atm/`: hedge equity, trades and skipped decisions.
- `reports/tactical-hedge-research-v1/original4x-exposure.csv`: combined account and planned-stop-risk marks.
