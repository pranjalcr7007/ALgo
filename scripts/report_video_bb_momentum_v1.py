"""Summarise independent video-strategy runs without changing any trading code."""
from pathlib import Path
import argparse
import subprocess
import sys
import pandas as pd

ROOT=Path(__file__).resolve().parents[1]
BASE=ROOT/'reports/video-bb-momentum-v2'


def main():
    cases={
        'stress':BASE,
        'lower_cost':ROOT/'reports/video-bb-momentum-low-friction-v1',
        'zero_friction':ROOT/'reports/video-bb-momentum-zero-friction-v1',
    }
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--rerun',action='store_true')
    args=parser.parse_args()
    if args.rerun:
        for name,fee,slip,flat in [('stress',10,10,20),('lower_cost',2,2,20),('zero_friction',0,0,0)]:
            subprocess.run([sys.executable,str(ROOT/'scripts/backtest_video_bb_momentum_v1.py'),
                '--prepared-from',str(BASE),'--out',str(cases[name]),'--fee-bps',str(fee),
                '--slippage-bps',str(slip),'--fee-flat',str(flat)],check=True,cwd=ROOT)
    combined=[]
    for name,path in cases.items():
        frame=pd.read_csv(path/'comparison.csv')
        frame['cost_scenario']=name
        combined.append(frame)
    data=pd.concat(combined,ignore_index=True)
    data.to_csv(BASE/'cost-sensitivity.csv',index=False)
    rows=[]
    for policy,group in data.loc[data.policy.str.startswith('cash-')].groupby('policy',sort=False):
        r=group.set_index('cost_scenario')
        rows.append('| '+policy+' | '+' | '.join(f'{r.loc[c,"total_return_pct"]:.2f}%' for c in
            ['zero_friction','lower_cost','stress'])+f' | {r.loc["lower_cost","max_drawdown_pct"]:.2f}% |')
    qa=pd.read_csv(BASE/'data-quality.csv')
    low=cases['lower_cost']/'cash-sl0.01-tp0.025'
    trades=pd.read_csv(low/'trades.csv')
    baskets=pd.read_csv(low/'baskets.csv')
    option=pd.read_csv(BASE/'morning-nifty-puts/trades.csv')
    text='''# Video Momentum Strategy: Final Research Report

## Scope

Requested interval: **2 May 2023 to 31 August 2026**. Each independent test
starts with **INR 500,000**. This is not an allocation of shared capital between
strategies. All inputs come from the local canonical snapshot. No broker calls,
live orders or changes to the existing production strategy were made.

## Equity Basket Results

| Stop / target policy | Zero friction return | Lower-cost return | Stress-cost return | Lower-cost daily drawdown |
| --- | ---: | ---: | ---: | ---: |
'''+ '\n'.join(rows)+'''

Stop is a percentage of real cash NAV immediately before that basket opens.
Target is a percentage of the basket's deployed entry purchase notional.
Returns are percentages of initial INR 500,000. Drawdown is measured from
end-of-day NAV peaks, **not** intraminute or intraday peaks.

- Zero friction: no fees and no slippage. A diagnostic upper-bound assumption,
  not a tradable result.
- Lower cost: 2 bps slippage per side; assumed INR 20 per fill plus 2 bps of
  turnover per side for all charges. This is an illustrative sensitivity,
  not a verified broker tariff or complete options-tax model.
- Stress cost: 10 bps slippage per side; INR 20 per fill plus 10 bps of turnover
  per side for all charges. Do not attribute these assumed fees to Rupeezy.

Even the zero-friction equity variants lost money under these interpretations.
The lowest historical loss was the 1% stop / 2.5% target combination; this is
not an out-of-sample parameter recommendation.

## Exact Interpretation

1. The prior completed monthly AND weekly closes must each exceed BB(20,2)'s
   upper band and have Wilder RSI(14) above 60. Population standard deviation
   is used. Missing period closes do not get filled or skipped in the clock.
2. Hourly bars are anchored at 09:15, and require 60 genuine minute bars. The
   previous candle is red; the immediately following completed candle is green
   and closes above that red candle's high. Fill at the next minute open.
3. Only stocks triggering at that same timestamp form the basket. Scanner
   stocks without the trigger are not bought. This is a conservative completed-
   candle interpretation, not the video's immediate intrabar breakout.
4. Real available cash is divided equally among the trigger subset, including
   estimated entry fees; integer shares and a 1% previous-completed-minute volume cap apply.
   There is no MTF, shorting, borrowing, or overnight equity holding.
5. Basket stop/target uses completed minute-close liquidation value after
   estimated fees, then exits at the following minute open. A gap can overshoot
   the threshold. If neither fires, all positions exit at 15:20.
6. Only one basket can be open. A stopped-out basket prevents new baskets that
   day; otherwise a later non-overlapping basket is allowed.

The transcript's simultaneous 5-8-stock basket is an example, not a specified
minimum. Requiring a minimum basket size would be a different experiment.

## Data Coverage

'''
    text+=f'- {qa.status.eq("prepared").sum()} stocks prepared; missing: '+', '.join(qa.loc[qa.status.ne('prepared'),'symbol'])+'.\n'
    text+=f'- {qa.first_warm_session.notna().sum()} stocks eventually had enough monthly/weekly history.\n'
    text+=f'- {qa.qualified_sessions.gt(0).sum()} stocks qualified at least once; {int(qa.hourly_triggers.sum())} completed-hour trigger observations.\n'
    text+='- Most files begin May 2023: their 20-month warm-up cannot be borrowed from future data. Most usable gates start in 2025; earlier capital often remains idle. Some stocks have earlier real history.\n'
    text+=f'- In the lower-cost 1% / 2.5% variant: {len(baskets)} baskets, {len(trades)} position trades; median basket size {baskets.stocks.median():g}.\n'
    text+=f'- {int(trades.exit_exceeds_one_pct_minute_volume.sum())} exits exceeded the 1% minute-volume diagnostic. These exit fills are not liquidity-certified.\n'
    text+='''
The session calendar is an observed index-date reference, not a certified
exchange calendar. Corporate actions/price adjustments and historical universe
membership have not been independently verified. Current membership creates
survivorship bias. Missing execution paths are excluded, never fabricated.

## Morning Put Setup: Limited Coverage Only

The underlying index minute data and dated option contract masters overlap only
in August 2026. This is **not** a full 2023-2026 options backtest.

The test waits for the first complete 09:15-09:30 bar. Its open exceeds BB20's
middle band, high exceeds the upper band, and close is below session VWAP.
The first subsequent completed minute breaking its low triggers a next-minute
put purchase. One strike below rounded nearest ATM is selected from the nearest
dated expiry, with the actual master lot size; no missing-contract substitution.

Underlying stop: a completed 15-minute close above the first bar's high, exiting
at the next option minute open. The optional conservative VWAP/entry-high stop
is not used because the transcript presents it as an alternative. Mandatory
exit is 10:15. Trailing activates at INR 900 gain per lot, first moves to cost,
then advances in INR 450/lot steps from completed closes. These amounts are
explicit assumptions; the transcript does not prescribe the trailing step.

Premium allocation is one-fifth of current real NAV, maximum INR 100,000 for
this one trade, and never exceeds the INR 500,000 deployment ceiling. There is
at most one Nifty setup per session, hence no same-day revenge re-entry.

'''
    for name in ['zero_friction','lower_cost','stress']:
        r=data.loc[data.cost_scenario.eq(name)&data.policy.eq('morning-nifty-puts')].iloc[0]
        text+=f'- {name}: {int(r.trades)} trades; net P&L INR {r.net_profit:,.2f}; sample return {r.total_return_pct:.2f}% of initial capital.\n'
    text+='\nObserved put trades:\n\n| Date | Contract | Stress-scenario net P&L | Exit |\n| --- | --- | ---: | --- |\n'
    for row in option.itertuples():text+=f'| {row.date} | {row.contract} | INR {row.net_pnl:,.2f} | {row.reason} |\n'
    text+='''
Same-day contract masters are assumed known before open; actual historical
publication timestamps are missing. Option bid/ask and volume-unit validation
are unavailable. Nifty spot is not itself exchange-traded: the supplied index
volume is a vendor proxy, so its VWAP and resulting put trades are diagnostic,
not a validated tradable setup. No futures P&L is claimed without matching dated margin and
lot evidence. Bank Nifty and stock-option results are not substituted from
Nifty puts. Daily options cannot establish these minute-level fills.

Index-volume limitation: [Zerodha explains why spot indices have no native
trading volume](https://support.zerodha.com/category/trading-and-markets/charts-and-orders/charts/articles/volume-indicator-on-indices).

## Reproduce And Files

New runner: `scripts/backtest_video_bb_momentum_v1.py`.
New report builder: `scripts/report_video_bb_momentum_v1.py`.
New tests: `tests/test_video_bb_momentum_v1.py` (five focused tests passed).

Primary QA/preparation: `reports/video-bb-momentum-v2/data-quality.csv`.
Paired comparison: `reports/video-bb-momentum-v2/cost-sensitivity.csv`.
Each scenario contains per-policy trade, basket, equity, skip and summary files.

```sh
.venv/bin/python scripts/backtest_video_bb_momentum_v1.py --out reports/video-bb-momentum-fresh
```

Use a fresh output folder. Existing strategy files remain unchanged. Do not
promote this research implementation into production based on these results.

Fee context: [published Zerodha intraday brokerage](https://support.zerodha.com/category/account-opening/resident-individual/ri-charges/articles/what-is-the-brokerage-at-zerodha-for-equity)
and [statutory STT](https://support.zerodha.com/category/account-opening/resident-individual/ri-charges/articles/how-is-the-securities-transaction-tax-stt-calculated).
Those sources explain real charge components; the sensitivity assumptions
above do not claim to reproduce their schedules.
'''
    (BASE/'FINAL_REPORT.md').write_text(text)
    print(BASE/'FINAL_REPORT.md')


if __name__=='__main__':main()
