"""Reconcile and describe a completed production-config historical simulation."""
import argparse
import hashlib
import json
import math
from pathlib import Path

import pandas as pd


def summarize(root):
    root = Path(root)
    metadata = json.loads((root/'metadata.json').read_text())
    summary = json.loads((root/'summary.json').read_text())
    config = json.loads((root/'production-config.json').read_text())
    if metadata['status'] != 'complete' or metadata.get('production_config') != config:
        raise ValueError('Completed matching production-config report required')
    if (summary['initial_cash'] != config['initial_real_capital']
            or summary['mtf']['virtual_capital'] != config['virtual_capital']
            or not math.isclose(summary['mtf']['annual_rate'], config['annual_interest_before_gst']*(1+config['financing_gst']))):
        raise ValueError('Reported capital or financing does not match the frozen production config')
    trades = pd.read_csv(root/'trades.csv')
    fills = pd.read_csv(root/'fills.csv')
    charges = pd.read_csv(root/'charges.csv')
    curve = pd.read_csv(root/'equity.csv').sort_values('date').drop_duplicates('date', keep='last')
    stocks = pd.read_csv(root/'stock-qa.csv')
    etfs = pd.read_csv(root/'etf-qa.csv')
    errors = dict(ledger=float(trades.pnl.sum()+summary['open_unrealized_pnl']-summary['interest_paid']
        -(summary['final_equity']-summary['initial_cash'])),
        fill_fees=float(fills.fees.sum()-summary['total_transaction_fees']),
        itemized_charges=float(charges.total.sum()-fills.fees.sum()))
    if any(abs(error) > .001 for error in errors.values()):
        raise ValueError(f'Financial reconciliation failed: {errors}')
    count = max(1, math.ceil(len(trades)*.05))
    summary.update(expectancy_pnl=float(trades.pnl.mean()), worst_trade_pnl=float(trades.pnl.min()),
        tail_5pct_mean_pnl=float(trades.pnl.nsmallest(count).mean()), tail_5pct_count=count,
        mean_net_bps=float(trades.return_bps.mean()),
        mean_holding_calendar_days=float(trades.holding_calendar_days.mean()),
        open_position_pnl=summary['open_unrealized_pnl'],
        metric_scope='Combined closed swing and ETF trades; trade PNL includes trading fees, excludes shared financing',
        stock_universe_accepted=int(stocks.status.eq('accepted').sum()),
        etf_universe_accepted=int(etfs.status.eq('accepted').sum()))
    for name in ('summary.json',):
        (root/name).write_text(json.dumps(summary, indent=2, allow_nan=False, default=str)+'\n')
    pd.DataFrame([summary]).to_csv(root/'comparison.csv', index=False)
    sleeves = trades.groupby('strategy').agg(trades=('pnl', 'size'),
        closed_pnl_after_trading_fees_before_financing=('pnl', 'sum'),
        win_rate_before_financing=('pnl', lambda x: x.gt(0).mean()),
        worst_trade=('pnl', 'min'), mean_holding_calendar_days=('holding_calendar_days', 'mean'))
    sleeves['all_fill_fees'] = fills.groupby('strategy').fees.sum()
    sleeves.to_csv(root/'strategy-breakdown.csv')
    nav = curve.set_index(pd.to_datetime(curve.date)).equity
    ends = nav.resample('ME').last().dropna()
    previous = ends.shift().fillna(summary['initial_cash'])
    pd.DataFrame(dict(equity=ends, net_pnl=ends-previous, net_return=ends/previous-1)).to_csv(root/'monthly.csv')
    values = pd.concat([pd.Series([summary['initial_cash']]), curve.equity], ignore_index=True)
    trough = int((values/values.cummax()-1).idxmin())
    peak = int(values.iloc[:trough+1].idxmax())
    risk = dict(reconciliation_errors=errors, peak_equity_before_worst_daily_drawdown=float(values.iloc[peak]),
        trough_equity=float(values.iloc[trough]),
        peak_to_trough_rupee_loss=float(values.iloc[peak]-values.iloc[trough]),
        minimum_daily_equity=float(curve.equity.min()),
        data_quality=dict(stock_status_counts=stocks.status.value_counts().to_dict(),
            etf_status_counts=etfs.status.value_counts().to_dict()),
        charges_by_component={key: float(charges[key].sum()) for key in
            ('brokerage','stt','exchange','sebi','stamp_duty','ipft','dp','pledge','gst') if key in charges})
    repo = Path(__file__).resolve().parents[1]
    sources = ['scripts/backtest_qa_stretch.py', 'nifty_strategy/sr_backtest.py',
        'nifty_strategy/shared_etf.py', 'nifty_strategy/rupeezy_costs.py',
        'nifty_strategy/zerodha_costs.py', 'nifty_strategy/strategy.py',
        'nifty_strategy/fundamental_screen.py', 'nifty_strategy/support_resistance.py',
        config['signal_config']]
    risk['source_code_sha256'] = {name: hashlib.sha256((repo/name).read_bytes()).hexdigest() for name in sources}
    (root/'validation.json').write_text(json.dumps(risk, indent=2, allow_nan=False)+'\n')
    lines = ['# Frozen Rupeezy production rules: historical research replay', '',
        f"Period: {summary['start']} through {summary['end']}.",
        'No real broker orders were sent. This is a development backtest, not a live-execution certificate.', '',
        '## Frozen Strategy', '',
        f"- Initial real capital: INR {config['initial_real_capital']:,.0f}; shared virtual sizing reference: INR {config['virtual_capital']:,.0f}. Virtual capital is not cash.",
        '- Start with a flat simulated account and the configured nominal capital. Do not import the actual broker balance or manual BERGEPAINT holding into this historical account.',
        '- Swing: RSI/Supertrend/turnover technical entry, missing-data-skipping fundamental veto, maximum 2 ATR hourly stretch.',
        '- Swing risk: 2.4% of fixed virtual capital per trade; 40% of fixed virtual capital position ceiling; aggregate planned stop risk at most 10% of marked shared real NAV.',
        '- Swing exits: 6% stop, 6% target, completed hourly close below entry-frozen support lower boundary minus 0.1 ATR, or first executable open after 10 observed sessions.',
        '- ETF review: first open session of each week at its completed close; execute on the next session open. Daily SMA40 exit requires two completed closes below SMA40.',
        '- ETF monthly percentage exits remain 15% entry loss / 20% peak drawdown; weekly reviews do not turn these into hard intraday stops.',
        '- New ETF target: 4 times shared marked real NAV divided by 6. At the first NAV observation of INR 2,000,000, permanently change new purchases to DELIVERY and NAV divided by 6; existing MTF positions retain normal exits.',
        '- Current per-symbol MTF margins, not a uniform 4x allowance. MTF-ineligible entries are rejected, not silently converted to delivery before the ETF cash-only latch.',
        '- All exits before ETF entries before swing entries. No added daily loss cutoff.', '',
        '## Net Results', '', '| Metric | Result |', '| --- | ---: |',
        f"| Final marked real equity, after modeled costs and financing | INR {summary['final_equity']:,.2f} |",
        f"| Net P/L | INR {summary['final_equity']-summary['initial_cash']:,.2f} |",
        f"| Net return / starting real capital | {summary['total_return']:.2%} |",
        f"| CAGR | {summary['cagr']:.2%} |",
        f"| Maximum daily marked drawdown / prior peak NAV | {summary['max_drawdown_daily']:.2%} |",
        f"| Maximum sampled mixed-grain drawdown / prior peak NAV | {summary['max_drawdown_minute_marks']:.2%} |",
        f"| Closed trades | {len(trades)} |",
        f"| Win rate before shared financing | {summary['win_rate']:.2%} |",
        f"| Transaction charges, including trading GST | INR {summary['total_transaction_fees']:,.2f} |",
        f"| MTF interest before financing GST | INR {summary['financing_interest_before_gst']:,.2f} |",
        f"| Financing GST | INR {summary['financing_gst']:,.2f} |",
        f"| Financing total | INR {summary['interest_paid']:,.2f} |",
        f"| Open holdings unrealized P/L | INR {summary['open_unrealized_pnl']:,.2f} |",
        f"| Simulated margin liquidations | {summary['margin_liquidations']} |", '',
        f"The cash-only ETF latch {'triggered at '+str(summary.get('etf_cash_only_since')) if summary.get('etf_cash_only_since') else 'did not trigger; marked real NAV never reached INR 2,000,000'}. Existing financing therefore remained material.", '',
        'The frequency of modeled forced margin exits is a material rollout risk, not a readiness pass. The idealized maintenance-liquidation model cannot certify the broker\'s actual RMS behavior.', '',
        '## QA and Reproducibility', '',
        f"- Stock QA: {risk['data_quality']['stock_status_counts']}; ETF QA: {risk['data_quality']['etf_status_counts']}.",
        f"- Current canonical manifest ID: {metadata['config']['canonical_dataset_id']}.",
        f"- Frozen production config SHA256: {hashlib.sha256((root/'production-config.json').read_bytes()).hexdigest()}.",
        '- Per-symbol QA, source hashes, ETF daily sources, execution caches, trades, fills, charges, monthly performance and decision logs are stored alongside this report.',
        f"- Reconciliation errors in INR: {errors}.", '',
        '## Limits of This Replay', '',
        '- The published current tariff and current public funding snapshot are applied retrospectively. They are not historical eligibility or actual account contract-note evidence.',
        '- Trader financing is modeled at 14.99% / year plus 18% GST, on funded purchase lots by elapsed calendar day. Repayment cutoff and next-day sale margin release are assumptions.',
        '- Current public tariff reference: https://rupeezy.in/pricing . Published eligibility reference: https://rupeezy.in/api/mtf-stocks .',
        '- Stock executions use minute OHLCV; ETFs use daily open/close proxies. ETF marks are stale intraday. Slippage is modeled, not measured bid/ask or queue position.',
        '- Daily candle timing cannot reproduce the live 2-second quote checks, 10% ask-depth cap, tick rounding, circuit limits, partial fills, order rejection, native GTT cancellation races or protection gaps.',
        '- Stop-first ambiguous minute bars and idealized broker liquidations remain assumptions. Real stop-limit orders can fail to fill through a gap; real drawdown can be worse.',
        '- Production entry expiry and prior-20-minute median volume are represented where minute timestamps permit. The observed-session calendar and publication timestamps are not independently certified.',
        '- Unresolved missing sessions, invalid prices, large price discontinuities and below-99% observed-minute coverage exclude stocks before performance analysis. This changes the testable universe; it does not prove every intended stock is supported.',
        '- Surviving corporate-action adjustments, point-in-time fundamentals and current-universe survivorship remain unverified. This period has already been used for strategy development; it is not fresh out-of-sample evidence.',
        '- Trade win rate and strategy closed P/L exclude shared financing. Portfolio final equity includes financing. Open holdings are marked, not all sold with hypothetical final-sale fees.', '',
        '## Strategy Breakdown Before Shared Financing', '',
        '| Strategy | Trades | Closed P/L after trading fees | Win rate | All fill fees |',
        '| --- | ---: | ---: | ---: | ---: |']
    lines.extend(f"| {name} | {int(row.trades)} | INR {row.closed_pnl_after_trading_fees_before_financing:,.2f} | {row.win_rate_before_financing:.2%} | INR {row.all_fill_fees:,.2f} |"
        for name, row in sleeves.iterrows())
    broker_model = json.loads((root/'rupeezy-model.json').read_text()) if (root/'rupeezy-model.json').exists() else {}
    if broker_model:
        lines.extend(['', '## Reproduce Using the Frozen Cache', '',
            'Run from the ALgo project directory; choose a new output directory. The saved config is used rather than a later edited production config.', '',
            '```sh', '.venv/bin/python scripts/backtest_qa_stretch.py \\',
            f"  --production-config {root/'production-config.json'} \\",
            f"  --rupeezy-approvals {broker_model['approval_source']} \\",
            '  --reuse-prepared \\', f"  --prepared-source {metadata['prepared_source']} \\",
            '  --out reports/rupeezy-production-replay-new', '```', '',
            'Then run `scripts/summarize_production_backtest.py` with the new output directory. No broker orders are involved.'])
    (root/'report.md').write_text('\n'.join(lines)+'\n')
    return summary


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('report', type=Path)
    args = parser.parse_args()
    result = summarize(args.report)
    print(json.dumps({k: result[k] for k in ('initial_cash','final_equity','total_return','cagr',
        'max_drawdown_daily','trades','win_rate','interest_paid','total_transaction_fees')}, indent=2))
