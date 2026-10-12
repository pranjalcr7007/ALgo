# Current preferred strategy

New price-source policy (7 October 2026): use the local canonical archive in
`data/canonical` for fresh backtests. See `docs/canonical-data.md`. Historical
results below retain their original data basis; old prepared caches do not
automatically become canonical runs. Strategy rules were not changed by this
data consolidation.

Selected by the user on 2026-10-04: **Shared 50 lakh virtual: swing + ETF SMA40**.

Use this as the baseline for subsequent research unless explicitly changed. Previous finalized component strategies and historical reports remain preserved. This selection does not authorize live trading.

## Funding and rules

- Initial real capital: 500,000 rupees.
- Shared virtual swing sizing reference: 5,000,000 rupees, not cash.
- One real funding ledger accessible to both strategies; no isolated 50/50 allocation.
- Maximum new-exposure funding leverage: 4 times current real NAV; 14% annual MTF interest charged daily. Proceeds immediately reduce borrowing.
- Swing: existing 2.4% virtual risk / 40% virtual position ceilings, with aggregate planned swing stop risk limited to 10% of shared real NAV on entry.
- Swing: existing technical entries and fundamental veto, support-only exit framework, 6% stop, 6% target and 10-session holding limit.
- ETF: unchanged monthly rotation, six-position maximum, new allocation 4 times shared real NAV divided by six, and two completed daily closes below SMA40 triggering next-session-open exit.
- Common-open ordering: scheduled exits first, ETF entries second, swing entries third.
- No put hedge added. ETF monthly stops are not subject to the swing aggregate risk cap.

## Selected historical result

2023-05-02 through 2026-08-31: final marked equity 4,460,187.47 rupees from 500,000; net return 792.04%; CAGR 92.86%; maximum daily drawdown 37.41%; interest 814,686.12; 303 closed trades; 20 modeled margin liquidations. Fees, slippage and interest are included; open ETF holdings remain marked.

These are development backtest results, not a forecast. Daily-proxy ETF execution, uniform MTF eligibility, immediate settlement credit, historical data limitations and gap risk remain unresolved. Sharing funding increased drawdown versus the isolated baseline.

Selection record: `config/preferred-strategy.json`.
Detailed rules, evidence, validation and reproduction: `docs/shared-capital-sma40-research-2026-10-04.md`.
Selected report: `reports/shared-capital-sma40-v1/shared-50l/`.
