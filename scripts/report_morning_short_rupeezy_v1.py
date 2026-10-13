"""Build a detailed research report from the new morning-short replay outputs."""
import argparse
import json
import math
from pathlib import Path

import pandas as pd

ROOT=Path(__file__).resolve().parents[1]


def money(value):return f'INR {value:,.2f}'


def table(headers,rows):
    return '\n'.join(['| '+' | '.join(headers)+' |','| '+' | '.join(['---']*len(headers))+' |']+
        ['| '+' | '.join(map(str,row))+' |' for row in rows])


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--out',type=Path,default=ROOT/'reports/morning-short-rupeezy-realistic-v1')
    args=parser.parse_args();out=args.out
    meta=json.loads((out/'metadata.json').read_text())
    prepared=json.loads((out/'preparation.json').read_text())
    margins=json.loads(Path(meta['margin_snapshot']).read_text())
    qa=pd.read_csv(out/'data-quality.csv')
    candidates=pd.read_csv(out/'candidates.csv')
    summaries=[json.loads(p.read_text()) for p in sorted(out.glob('*/summary.json'))]
    for result in summaries:
        assert math.isclose(result['final_equity']-result['initial_cash'],result['net_pnl'],abs_tol=1e-6)
        assert math.isclose(result['gross_pnl']-result['total_fees'],result['net_pnl'],abs_tol=1e-6)
        assert math.isclose(sum(result['fee_breakdown'].values()),result['total_fees'],abs_tol=1e-6)
        assert abs(result['reconciliation_error'])<1e-6
    base=json.loads((out/'rupeezy-2bps/summary.json').read_text())
    trades=pd.read_csv(out/'rupeezy-2bps/trades.csv')
    trades['exit_time']=pd.to_datetime(trades.exit_time,utc=True).dt.tz_convert('Asia/Kolkata')
    curve=pd.read_parquet(out/'rupeezy-2bps/minute-equity.parquet')
    candidate_names=set(candidates.symbol)
    accepted={s:r for s,r in margins['symbols'].items() if r['status']=='accepted'}
    statuses=qa.status.value_counts().to_dict()
    doc=['# Morning Momentum Short: Rupeezy Realistic Replay',
        '',f'Period: **{meta["start"]} to {meta["end"]}**. Starting real capital: **{money(base["initial_cash"])}**.',
        '', 'This is the original direct-stock intraday short implementation, not an options or futures simulation. '
        'Only new research scripts were created. The original script and prior results were not replaced. No broker orders were sent.',
        '', '## Results', '',table(['Replay','Final equity','Net P/L','Return on initial capital','Minute-close drawdown','Trades','Win rate','Profit factor','Fees'],[
            [r['policy'],money(r['final_equity']),money(r['net_pnl']),f'{r["total_return_pct"]:.2f}%',
             f'{r["max_drawdown_minute_close_pct"]:.2f}%',r['trades'],f'{r["win_rate_pct"]:.2f}%',
             f'{r["profit_factor"]:.3f}',money(r['total_fees'])] for r in summaries]),
        '', 'The cash-only run uses 100% margin for the same broker-accepted symbols. The 5% participation run is a liquidity sensitivity, '
        'not a better historical winner. All runs retain the INR 100,000 maximum notional per stock. '
        'The normal liquidity assumption caps quantity at 1% of the completed trigger bar average one-minute volume; '
        'the sensitivity changes only that denominator fraction to 5%. Costs and capital constraints can change which entries fit.',
        '', '### Interpretation', '',
        f'The baseline ends at {money(base["final_equity"])}. On its actual selected trades, '
        f'P/L before modeled slippage and fees is {money(base["pnl_before_slippage_and_fees"])}; '
        f'combined fees and slippage are {money(base["total_fees"]+base["total_slippage_cost"])}. '
        'The small gross trading edge does not cover execution friction. The less restrictive liquidity sensitivity '
        'also nearly exhausts the starting capital, and the cash-only control still loses heavily. '
        'This does not validate the old profitable report or establish that leverage is the only problem.',
        '', 'This retains the original implementation\'s completed-15-minute trigger confirmation. '
        'It does not simulate the video\'s immediate intra-candle breakout execution or nearest-OTM put purchase. '
        'Those would be separate timing/instrument variants, not a reinterpretation of the present results.',
        '', '## Baseline Accounting', '',table(['Component','Amount'],[
            ['Trade P/L before modeled slippage and fees',money(base['pnl_before_slippage_and_fees'])],
            ['Modeled slippage cost, 2 basis points each side',money(base['total_slippage_cost'])],
            ['Trade P/L after slippage, before fees',money(base['gross_pnl'])],
            ['Brokerage and statutory transaction charges',money(base['total_fees'])],
            ['Intraday interest / delivery MTF interest','INR 0.00 / not applicable'],
            ['Net P/L',money(base['net_pnl'])],['Final equity',money(base['final_equity'])],
            ['Ledger reconciliation error',f'{base["reconciliation_error"]:.12f}']]),
        '',table(['Fee component','Amount'],[[k,money(v)] for k,v in base['fee_breakdown'].items()]),
        '', 'No MTF borrowing, pledge fees or delivery DP charges are charged: every cash-stock short must be covered the same morning. '
        'An unclosed short cannot be converted into an MTF-funded long purchase. Personal income tax, optional account-plan fees '
        'and hypothetical auction/default penalties are not modeled.',
        '', '## Exact Forward Rules',
        '', '1. Use the first completed 09:15-09:30 candle. Its open must exceed the 20-period middle Bollinger band; '
        'its high must exceed the upper band; its close must be below session VWAP. Bollinger bands use 20 completed '
        '15-minute closes and two sample standard deviations, matching the original script.',
        '2. Use the first completed subsequent 15-minute candle whose low is below the opening candle low. '
        'The trigger close must remain below the opening candle high. Fill at the next minute open, never the already-known trigger close. '
        'Eligible fills are 09:45 or 10:00; do not enter at or after 10:15.',
        '3. Short quantity is the minimum of the INR 100,000 notional cap, the prior completed-bar volume participation cap, '
        'and the available shared margin after fees and a 2% reserve of usable margin-supporting equity. Use whole shares. '
        'Short-sale proceeds and same-day profits are not added to available funds. Profits become reusable next session; '
        'losses and charges debit buying power immediately. Simultaneous entries are processed alphabetically, not by future P/L.',
        '4. Initial stop is the opening candle high, checked on completed 15-minute closes. When a completed post-entry bar low '
        'shows a 1% gain relative to entry, activate the break-even trail and lower it to the minimum of the previous stop and '
        'that bar low times 1.005. A close above the stop requests an exit at the next minute open. '
        'This remains a closing-basis stop: an intrabar high does not itself force an exit.',
        '5. Cover remaining positions at 10:15 minute open. If marked margin exceeds 98% of usable margin-supporting equity '
        '(marked NAV limited by funds excluding unsettled profits), '
        'reduce the largest margin position at the current observed open. This is an explicit research liquidation rule, '
        'not a claim about Rupeezy historical liquidation ordering.',
        '6. After two realized losing trades on a day, calculated after fees, block new entries. Keep all already-open '
        'positions and their valid exits in the ledger. Reset this counter next session.',
        '', '## Repairs Compared With the Old Profitable Report', '',table(['Old implementation','New implementation'],[
            ['Independent INR 100,000 trades without a shared funding constraint','One real INR 500,000 ledger, broker margin fractions and marked P/L'],
            ['No brokerage, taxes or slippage','Explicit brokerage, STT, exchange, SEBI, IPFT, GST, stamp and slippage'],
            ['Fill at known candle close; timestamp labels candle start','Next executable minute open; actual execution timestamps'],
            ['Finished trades retrospectively filtered after two losses','Chronological kill switch; no removal of already-entered trades'],
            ['Late entries immediately closed at the same known price','Reject entries at or after the mandatory exit'],
            ['Incomplete resampled bars could remain in indicators','Full 15-minute bars and a complete morning execution path required'],
            ['No liquidity sizing bound','Prior-observed-volume quantity cap; exit liquidity warnings retained']]),
        '', 'The earlier report claimed INR 367,612.81 profit (+73.52%) on 4,262 trades, without these constraints. '
        'Its stored trades implied over INR 1.02 crore of overlapping entry notional on one morning, far beyond INR 5 lakh '
        'with up to 5x margin. This repaired replay is not a fees-only adjustment, and differences must not be attributed to fees alone.',
        '', '## Data and Broker Coverage',
        '',f'- Canonical archive: `{ROOT / "data/canonical"}`. Manifest SHA-256: `{prepared["dataset_id"]}`.',
        f'- Universe inspected: {len(prepared["symbols"])} stocks, using the original first-500 universe selection. QA status counts: `{statuses}`.',
        f'- Valid historical candidate trades before funding/eligibility gates: {len(candidates):,}, in {len(candidate_names)} symbols.',
        f'- Candidate morning paths rejected for gaps: {int(qa.get("opening_execution_gaps",pd.Series(dtype=float)).sum()):,}. '
        'Missing bars are not fabricated. Indicators reset their usable window when an expected bar is missing.',
        f'- Margin snapshot: {meta["margin_as_of"]}; {len(margins["symbols"])} symbols queried/recorded, {len(accepted)} accepted. '
        f'{len(candidate_names & set(accepted))} of {len(candidate_names)} candidate symbols have accepted current estimates.',
        f'- Private snapshot SHA-256: `{meta["margin_snapshot_sha256"]}`. Access tokens and API secrets are not included in this report.',
        '',table(['Current effective leverage, accepted symbols','Symbol count'],[
            [f'{leverage:.4f}x',count] for leverage,count in pd.Series(
                [round(r['effective_leverage'],4) for r in accepted.values()]).value_counts().sort_index().items()]),
        '', 'The source is Rupeezy SELL / INTRADAY order-margin estimates at current quoted prices, not its MTF approved-security list. '
        'Rejected or missing estimates are excluded rather than filled with blanket 5x. These estimates are a current snapshot, '
        'not evidence of historical 2023-2026 daily RMS permissions. Changing historical restrictions could change the result.',
        '', '## Capital and Execution Risk', '',table(['Metric','Baseline'],[
            ['Peak sampled short exposure',money(base['peak_short_notional'])],
            ['Peak sampled short notional / contemporaneous marked equity',f'{base["peak_sampled_gross_leverage"]:.3f}x'],
            ['Peak sampled margin used',money(base['peak_margin'])],
            ['Maximum simultaneous positions',base['peak_positions']],
            ['Lowest sampled free marked equity minus margin',money(base['minimum_free_margin'])],
            ['Margin-liquidation exits',base['margin_liquidations']],
            ['Days with two-loss entry halt',base['kill_switch_days']],
            ['Skipped entries',base['rejected_entries']],
            ['Exits exceeding 1% of actual exit-minute volume',base['exit_liquidity_warnings']]]),
        '',table(['Entry rejection reason','Count'],list(base['rejection_reasons'].items())),
        '', 'Exit participation is measured after execution as a diagnostic, not used with hindsight to select trades. '
        'The model still fills the full exit quantity; flagged exits may need more slippage or multiple minutes in reality. '
        'Two losing trades is an entry halt, not a guaranteed daily monetary loss ceiling. Simultaneous trades, '
        'closing-basis stops and price gaps can cause larger losses.',
        '', '## Performance Detail']
    if len(trades):
        byyear=trades.groupby(trades.exit_time.dt.year).agg(trades=('net_pnl','size'),net=('net_pnl','sum'),fees=('fees','sum'))
        equity=base['initial_cash'];rows=[]
        for year,row in byyear.iterrows():
            rows.append([year,int(row.trades),money(equity),money(row.net),f'{row.net/equity*100:.2f}%',money(row.fees)])
            equity+=row.net
        doc+=['',table(['Year','Trades','Starting equity','Net P/L','Return on that year starting equity','Fees'],rows)]
        daily=trades.groupby(trades.exit_time.dt.date).net_pnl.sum().sort_values()
        doc+=['','Worst realized trading days:', '',table(['Date','Net P/L'],[[d,money(v)] for d,v in daily.head(10).items()])]
        thresholds=[]
        for threshold in [250000,100000,10000,1000]:
            hit=curve.loc[curve.equity<threshold]
            if len(hit):thresholds.append([money(threshold),str(hit.iloc[0].timestamp),money(hit.iloc[0].equity)])
        doc+=['','First sampled capital declines:', '',table(['Equity threshold','First below threshold','Marked equity'],thresholds)]
        grouped=trades.groupby('reason').agg(trades=('net_pnl','size'),net=('net_pnl','sum'))
        doc+=['',table(['Exit reason','Trades','Net P/L'],[[r,int(v.trades),money(v.net)] for r,v in grouped.iterrows()])]
        doc+=['','Example actual modeled trade:', '']
        t=trades.iloc[0]
        doc.append(f'{t.symbol}: {t.quantity} shares short at INR {t.entry_price:.4f} on {t.entry_time}; '
            f'covered at INR {t.exit_price:.4f} on {t.exit_time}. Entry notional = quantity x entry price = '
            f'{money(t.quantity*t.entry_price)}. Current snapshot margin fraction = {t.margin_fraction*100:.2f}% '
            f'of reference-open notional ({money(t.quantity*t.entry_reference_open)}); reserved entry margin = {money(t.entry_margin)}. '
            f'Trade P/L after slippage but before fees = {money(t.gross_pnl)}; fees = {money(t.fees)}; '
            f'net P/L = {money(t.net_pnl)}. Exit: {t.reason}.')
    doc+=['','## Remaining Limits', '', '\n'.join('- '+c for c in meta['caveats']),
        '- Calendar is the canonical observed-index-session reference, filtered to regular weekday sessions, not a certified exchange calendar.',
        '- Current universe is survivorship-biased; delisted or renamed securities and historical T2T/surveillance rules are not reconstructed.',
        '- Current published fees are applied throughout. Historical tariff changes, invoice rounding and account-specific charges are not certified.',
        '- No order-book spread/depth, short-sale queue, partial execution, circuit lock, failed cover or auction/default scenario is simulated. '
        'The results are materially more constrained than the original but are not a fully verified executable historical record.',
        '- Warmup uses available pre-start history. Stocks without earlier coverage wait for sufficient complete prior bars; no future bars backfill indicators.',
        '- Session VWAP is a minute-OHLC typical-price times volume approximation, matching the original calculation; true tick/trade VWAP can differ.',
        '', '## Sources',
        '', '- [Rupeezy pricing](https://rupeezy.in/pricing): intraday brokerage is the lower of INR 20/order and 0.1%; '
        'STT is 0.025% on sells; buy stamp duty is 0.003%; published exchange, SEBI, IPFT and GST rates are modeled.',
        '- [Rupeezy intraday leverage](https://support.rupeezy.in/support/solutions/articles/21000004924-how-much-leverage-margin-do-i-get-for-intraday-): '
        'up to 5x, depending on the stock and RMS restrictions, not a universal entitlement.',
        '- [Rupeezy margin API](https://vortex.rupeezy.in/docs/2.1/margin/): read-only margin estimates; no trade-order transport is used.',
        '- [Rupeezy settlement and funds](https://support.rupeezy.in/support/solutions/articles/21000005379-when-can-i-use-the-money-from-a-sale-for-my-next-trade-): '
        'same-day intraday profits cannot fund another position before T+1 settlement. The replay assumes availability at the next observed session open.',
        '', '## Reproduce', '', '```sh',
        '.venv/bin/python scripts/backtest_morning_short_rupeezy_v1.py --reuse-prepared \\',
        '  --margins runtime/rupeezy/research/intraday-margins-20261013.local.json',
        '.venv/bin/python scripts/report_morning_short_rupeezy_v1.py', '```',
        '', 'Outputs: `comparison.csv`, `data-quality.csv`, `candidates.csv`, `preparation.json`, `metadata.json`, '
        'and per-policy `summary.json`, `trades.csv`, `minute-equity.parquet`, `rejected-entries.csv`.']
    (out/'REPORT.md').write_text('\n'.join(doc)+'\n')
    print(out/'REPORT.md')


if __name__=='__main__':main()
