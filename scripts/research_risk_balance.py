"""Small risk grid; ETF runs use unchanged cached data and original swing ledger."""
import json
import subprocess
import sys
from pathlib import Path

import pandas as pd

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))
from scripts.combine_strategy_reports import combine
from scripts.research_etf_sma_exits import interval_metrics


def main():
    out=ROOT/'reports/risk-balance-research-v1'
    out.mkdir(exist_ok=True)
    rows=[]
    for leverage in (1,2,3,4):
        for period in (None,30,40,60):
            name=f'etf-l{leverage}-'+('monthly' if period is None else f'sma{period}')
            path=out/name/'etf'
            command=[sys.executable,str(ROOT/'scripts/backtest_etf_rotation.py'),
                '--data','data/canonical/etfs/daily',
                '--start','2023-05-02','--end','2026-08-31','--capital','250000',
                '--fee-bps','12','--slippage-bps','10','--exclude-symbols','MOVALUE,HNGSNGBEES,GILT5YBEES,FMCGIETF,DIVOPPBEES',
                '--mtf-leverage',str(leverage),'--mtf-annual-rate','.14','--virtual-capital','2500000',
                '--acknowledge-daily-proxy','--out',str(path)]
            if period:
                command+=['--daily-momentum-exit','--momentum-sma-period',str(period)]
            print(name,flush=True)
            if not (path/'summary.json').exists():
                result=subprocess.run(command,cwd=ROOT,capture_output=True,text=True)
                (out/f'{name}.log').write_text(result.stdout+result.stderr)
                result.check_returncode()
            summary=combine(dict(swing=ROOT/'reports/combined-50-50-5l-virtual50l-4x-rate14/swing/quality_reversion/support_only',etf=path),out/name,common_marks=True)
            frame=pd.read_csv(out/name/'equity.csv',index_col='date')
            frame.index=pd.to_datetime(frame.index)
            train=interval_metrics(frame,pd.Timestamp('2023-05-02'),pd.Timestamp('2025-12-31'),500000)
            years=(pd.Timestamp('2025-12-31')-frame.index[0]).days/365.25
            cagr=(1+train['net_return'])**(1/years)-1
            ledger=pd.read_csv(path/'trades.csv')
            train_cap_exits=int(((pd.to_datetime(ledger.exit_time)<=pd.Timestamp('2025-12-31')) &
                                 (ledger.exit_reason=='mtf_margin_liquidation')).sum())
            rows.append(dict(policy=name,leverage=leverage,sma=period,final=summary['final_equity'],cagr=summary['cagr'],drawdown=summary['max_drawdown_daily_marks'],
                interest=summary['interest_paid'],margin_calls=summary['margin_liquidations'],train_return=train['net_return'],train_drawdown=train['drawdown'],
                train_funding_limit_exits=train_cap_exits,
                train_calmar=cagr/abs(train['drawdown']) if train['drawdown'] else 0))
            pd.DataFrame(rows).to_csv(out/'risk-grid.csv',index=False)
    candidates=pd.DataFrame(rows)
    qualified=candidates[(candidates.train_drawdown>=-.30)&(candidates.train_funding_limit_exits==0)]
    if qualified.empty:
        qualified=candidates
    best=qualified.sort_values('train_calmar',ascending=False).iloc[0]
    (out/'selected.json').write_text(json.dumps(dict(selection='Highest train Calmar; prefer train daily drawdown <=30% and no train funding-limit exits. Previously inspected data, not a fresh validation.',candidate=best.to_dict(),not_fresh_out_of_sample=True),default=str,indent=2))
    print(candidates.to_string(index=False),flush=True)
    print('Candidate:',best.policy,flush=True)


if __name__=='__main__':
    main()
