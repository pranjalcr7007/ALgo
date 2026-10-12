"""Predeclared daily-SMA exit grid; no claim to test hourly support exits."""
import argparse
import json
import subprocess
import sys
from pathlib import Path

import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from scripts.combine_strategy_reports import combine

PERIODS = (10, 20, 30, 40, 50, 60, 75, 100, 125, 150, 200)


def interval_metrics(equity, start, end, initial=None):
    frame = equity[(equity.index >= start) & (equity.index <= end)]
    previous = equity.loc[equity.index < start]
    base = initial if initial is not None else float(previous.equity.iloc[-1])
    final = float(frame.equity.iloc[-1])
    dd = float((frame.equity / frame.equity.cummax().clip(lower=base) - 1).min())
    return dict(net_return=final / base - 1, drawdown=dd, initial=base, final=final)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--out', type=Path, required=True)
    args = parser.parse_args()
    args.out.mkdir(parents=True, exist_ok=False)
    rows = []
    for period in (None, *PERIODS):
        name = 'monthly_baseline' if period is None else f'sma{period}'
        out = args.out / name / 'etf'
        command = [sys.executable, str(ROOT/'scripts/backtest_etf_rotation.py'),
            '--data', 'data/canonical/etfs/daily',
            '--start', '2023-05-02', '--end', '2026-08-31', '--capital', '250000',
            '--fee-bps', '12', '--slippage-bps', '10',
            '--exclude-symbols', 'MOVALUE,HNGSNGBEES,GILT5YBEES,FMCGIETF,DIVOPPBEES',
            '--mtf-leverage', '4', '--mtf-annual-rate', '.14', '--virtual-capital', '2500000',
            '--acknowledge-daily-proxy', '--out', str(out.resolve())]
        if period is not None:
            command += ['--daily-momentum-exit', '--momentum-sma-period', str(period)]
        print(f'Running {name}', flush=True)
        result = subprocess.run(command, cwd=ROOT, capture_output=True, text=True)
        (args.out / f'{name}.log').write_text(result.stdout + result.stderr)
        result.check_returncode()
        summary = json.loads((out/'summary.json').read_text())
        equity = pd.read_csv(out/'equity.csv', index_col='date')
        equity.index = pd.to_datetime(equity.index)
        train = interval_metrics(equity, pd.Timestamp('2023-05-02'), pd.Timestamp('2025-12-31'), 250000)
        later = interval_metrics(equity, pd.Timestamp('2026-01-01'), pd.Timestamp('2026-08-31'))
        combined = combine(dict(swing=ROOT/'reports/combined-50-50-5l-virtual50l-4x-rate14/swing/quality_reversion/support_only', etf=out.resolve()), args.out/name, common_marks=True)
        rows.append(dict(policy=name, sma_period=period, train_return=train['net_return'], train_drawdown=train['drawdown'],
            later_2026_return=later['net_return'], later_2026_drawdown=later['drawdown'],
            etf_final=summary['final_equity'], etf_interest=summary['interest_paid'], etf_fees=summary['total_transaction_fees'],
            etf_drawdown=summary['max_drawdown_daily_marks'], trades=summary['trades'], win_rate=summary['win_rate'],
            profit_factor=summary['profit_factor'], margin_exits=summary['margin_liquidations'],
            combined_final=combined['final_equity'], combined_cagr=combined['cagr'], combined_drawdown=combined['max_drawdown_daily_marks']))
        pd.DataFrame(rows).to_csv(args.out/'comparison.csv', index=False)
    table = pd.DataFrame(rows)
    candidates = table[table.policy != 'monthly_baseline']
    selected = candidates.sort_values('train_return', ascending=False).iloc[0]
    (args.out/'research_summary.json').write_text(json.dumps(dict(
        selected_by='Highest ETF net return over May 2023 through December 2025',
        selected=selected.to_dict(), periods=PERIODS,
        support_exit_status='Not tested: no hourly/minute ETF cache; daily SMA is not a support-break substitute',
        caveats=['2026 is previously inspected data, not pristine out-of-sample.',
            'Later-period returns use continuing accounts, not reset starting capital.',
            'Identical monthly entry rules and opportunities, not identical realized trades; exits change capital availability.',
            'Single grid exploration; no claim of a universal optimum or live readiness.']), indent=2, default=str))
    print(table.to_string(index=False), flush=True)
    print(f"Selected on training return: {selected['policy']}", flush=True)


if __name__ == '__main__':
    main()
