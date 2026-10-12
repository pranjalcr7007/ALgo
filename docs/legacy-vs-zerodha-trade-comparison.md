# Why the two QA stretch runs diverged

Compared the completed May 2023-August 2026 ledgers. This is an accounting
and trade-path comparison, not a causal attribution obtained from independent
broker-feature ablation tests.

## Reconciled gap

Legacy final NAV INR 4,865,577.13; Zerodha final NAV INR 1,468,062.30.
Difference: INR 3,397,514.82 (33.98 lakh).

| Contribution to legacy minus Zerodha NAV | INR lakh |
| --- | ---: |
| Closed-trade net P&L difference, before financing | +36.61 |
| Legacy's additional financing cost | -2.95 |
| Open unrealized P&L difference | +0.31 |
| Final NAV difference | +33.98 |

Zerodha paid LOWER absolute modeled charges: 1.52 versus 4.04 lakh transaction
fees and 4.58 versus 7.53 lakh interest. Higher costs do not explain the NAV
gap. Lower turnover/exposure and a different funded-lot model affect these
totals; they are not equal-notional fee comparisons.

## Trade matching

Matched on strategy, symbol and exact entry timestamp, with uniqueness checks:
263 common entries, 28 legacy-only and 16 Zerodha-only. Thirty-six common
entries exited at different times. Unmatched entries' net P&L contribution
to the gap was only 0.49 lakh.

For common entries, let quantity be q and net P&L per unit be u. The exact,
symmetric accounting decomposition is:

`size effect = (q_legacy - q_zerodha) * (u_legacy + u_zerodha) / 2`

`unit-outcome effect = (u_legacy - u_zerodha) * (q_legacy + q_zerodha) / 2`

Summed components: 26.07 lakh sizing effect and 10.05 lakh unit-outcome effect
(exit timing, fill prices and per-unit charges). Together with 0.49 lakh net
unmatched-entry effect, they reconcile the 36.61 lakh closed-trade gap.
These are algebraic decompositions, not independent causal estimates.

ETFs account for 29.96 lakh (81.83%) of that gap; swing accounts for 6.65 lakh.

## Largest symbol contributions

All closed trades per symbol, after transaction fees but before financing:

| Symbol | Legacy P&L, lakh | Zerodha P&L, lakh | Gap, lakh |
| --- | ---: | ---: | ---: |
| SILVERBEES | 12.02 | 0.14 | 11.88 |
| MON100 | 10.67 | 0.30 | 10.37 |
| MAFANG | 7.07 | 2.99 | 4.09 |
| CPSEETF | 3.57 | 0.98 | 2.59 |
| BSE | 1.13 | -0.11 | 1.23 |
| SBIN | 0.84 | -0.36 | 1.19 |

SILVERBEES and MON100 explain approximately 60.75% of the closed-trade gap;
including MAFANG increases that to 71.91%.

## Concrete matched trades

### SILVERBEES: missed size, not missed signal

Entry 2025-07-02 at INR 102.58248. Both exit 2026-02-09 at INR 240.85890
for the same SMA40 rule. Legacy quantity 11,637, Zerodha 1,003. Net trading
profit 16.04 versus 1.39 lakh, a difference of 14.66 lakh on this one trade.

Zerodha's supplied margin is 37.15%, equivalent to 2.6918x, not 4x. Its NAV
was already lower (10.996 versus 17.538 lakh on the prior day's close).
The allocator bought GOLDBEES first: 11,477 units in Zerodha, then reduced
SILVERBEES to the remaining shared margin. Only two INFRAIETF units fit next.
The result reflects remaining headroom plus path-dependent NAV, not just the
ratio 2.6918/4 applied mechanically to the legacy holding.

### MON100: cash-only and near-empty remaining headroom

Entry 2026-04-02 at INR 239.02879. Both exit 2026-06-30 at INR 325.39428.
Legacy quantity 11,042, Zerodha 159. Profit 9.46 versus 0.14 lakh.

MON100 is absent from the supplied MTF list and therefore needs 100% cash
contribution. Earlier-ranked SILVERBEES, GOLDBEES, MONQ50 and CPSEETF already
consumed margin. METALIETF, processed after MON100, received just eight units.
NAV also differed: 39.80 versus 14.28 lakh at the prior close, compounding
the reduction in position sizes.

### GOLDBEES: early forced exit

Entry 2025-09-02 at INR 87.48740. Legacy held 14,820 units until 2026-03-18,
exiting for SMA40 at INR 127.75212: 5.93 lakh profit. Zerodha held 10,168
units and the simulated margin rule liquidated them on 2025-12-02 at
INR 105.52437: 1.83 lakh profit. Both smaller size and early exit contributed.
This was a profitable forced exit that nevertheless gave up later upside.

## Where divergence began

On 2023-05-03 both purchased 5,445 MAFANG units, roughly 2.69 lakh notional.
Legacy required roughly one quarter of that as margin; Zerodha treated it
as cash-only and needed the full amount. This immediately reduced capacity:

- ICICIB22: 2,545 legacy units versus 17 Zerodha units.
- CPSEETF: entered in legacy, absent from that day's Zerodha fills.
- PSUBNKBEES: Zerodha bought 8,989 units, then its margin simulation forced
  an exit at that day's close. Legacy bought 7,191 and did not exit that day.

From this point, differing profits and cash availability changed future
allocations. This feedback compounded through the later large ETF rallies.

## Broker effects and a sizing confound

Same signals and ETF scores do NOT imply the same trading portfolio:

- Fourteen eligible ETFs are cash-only in the Zerodha snapshot, including
  MON100 and MAFANG. SILVERBEES allowance is 2.69x, GOLDBEES 3.57x,
  CPSEETF 3.77x and PSUBNKBEES 3.73x.
- Current funded-lot interest remains payable even when account cash is
  positive. The legacy model instead finances net account debit.
- Modeled sale-margin release is delayed until the next day, not immediate.
- Margin liquidations increased from 10 to 34: swing 8 to 27, ETF 2 to 7.
  ETF funding-capacity rejection records increased from 1 to 15.
- Existing allocation is sequential in rank order, NOT an equal allocation
  of available contribution money. It permits economically tiny residual
  positions. No minimum meaningful order or portfolio margin buffer was added.

IMPORTANT: The Zerodha replay also replaced the global ETF target reference
with the maximum approved leverage, 5x. Its target was `5 * NAV / 6` instead
of legacy `4 * NAV / 6`, before symbol-specific funding caps. Early candidates
can therefore seek more allocation and crowd out later candidates. This is a
sizing change and confounds a strict broker-only comparison. It must be
disclosed, not described as exclusively a fees-and-interest change.

The 34 liquidation events follow OUR simplified maintenance rule. They are
not verified historical Zerodha RMS executions, grace periods or margin calls.
Today's approvals applied retrospectively and existing data caveats remain.

## What can be concluded

The enormous difference is mostly reduced exposure to later profitable ETF
trades, compounded by earlier capital-path divergence and changed exits. It
is not evidence that Zerodha transaction fees consumed 34 lakh of profit.
Exact independent impact of symbol margins, settlement, funded-lot interest
and the 5x sizing reference cannot be recovered from these two runs alone.

The appropriate next controlled comparison keeps the ETF target at 4x NAV/6
while using Zerodha's actual per-symbol contributions and fees. Separate
diagnostic runs can then change settlement and interest one at a time. A
subsequent allocator experiment could reserve a margin buffer and distribute
contribution capital across all selected ETFs, without borrowing beyond
approved allowances. None of those changes has been deployed here.

Artifacts: `reports/qa-stretch-2atr-zerodha-2023-2026-v1/trade-comparison/`
contains `attribution.json`, `matched-trades.csv`, `unmatched-trades.csv` and
`symbol-attribution.csv`. Reproduce with
`.venv/bin/python scripts/compare_qa_broker_trades.py`.
