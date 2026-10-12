"""Read-only strategy audit; writes separate QA artifacts, never original results."""
from pathlib import Path
import importlib.util, ast, hashlib, json, math, platform, contextlib, io
from datetime import datetime, timezone
import pandas as pd
import numpy as np

BASE=Path(__file__).resolve().parents[1]
OUT=BASE/'ETF_Momentum_Output'
QA=OUT/'QA'
QA.mkdir(exist_ok=True)
SCRIPT=BASE/'ETF_Momentum_Test_1.py'
spec=importlib.util.spec_from_file_location('audited_etf',SCRIPT)
engine=importlib.util.module_from_spec(spec)
spec.loader.exec_module(engine)
original_hashes={p.name:hashlib.sha256(p.read_bytes()).hexdigest() for p in [OUT/'ETF_Momentum_Test_1_Results.xlsx',OUT/'ETF_Momentum_Test_1_Report.html',OUT/'data_coverage.json']}
wb=pd.read_excel(OUT/'ETF_Momentum_Test_1_Results.xlsx',sheet_name=None)
summary=dict(wb['Summary'].itertuples(index=False,name=None))
monthly_saved=wb['Monthly_Portfolio']
trades_saved=wb['Closed_Trades']
positions_saved=wb['Open_Positions']
scores_saved=wb['Momentum_Scores']
start=pd.Timestamp(engine.START_DATE);end=pd.Timestamp(engine.END_DATE);warmup=start-pd.Timedelta(days=400)
cache=BASE/'data/fyers/etf_momentum_daily'
raw={}
for symbol in list(engine.UNIVERSE)+['NIFTY500']:
    path=cache/symbol/'daily.csv'
    if path.exists():
        raw[symbol]=pd.read_csv(path,parse_dates=['date']).set_index('date').sort_index().loc[warmup:end]
    else:
        raw[symbol]=pd.DataFrame(columns=['close'],index=pd.DatetimeIndex([],name='date'))
close={s:f.close.astype(float).loc[lambda x:np.isfinite(x)&(x>0)].dropna() for s,f in raw.items()}
prices={s:close[s] for s in engine.UNIVERSE if len(close[s])>=262}
benchmark=close['NIFTY500']
dates=benchmark.loc[start:end].index
rebal_dates=dates.to_series().groupby(dates.to_period('M')).min().tolist()
arrays={s:(p.index.to_numpy(),p.to_numpy()) for s,p in prices.items()}
checks=[]
def checked(name,condition,detail=''):
    checks.append(dict(check=name,passed=bool(condition),detail=detail))
    if not condition:
        raise AssertionError(name+': '+detail)
def now_price(symbol,day):
    ix,values=arrays[symbol]
    pos=np.searchsorted(ix,np.datetime64(day),side='right')-1
    return float(values[pos]),pos,pd.Timestamp(ix[pos])

cash=1e6;active={};next_id=0;prev_day=start;prev_value=1e6;hwm=1e6
entries=[];exits=[];decisions=[];hold_rows=[];score_rows=[];months=[];all_states=[]
for day in rebal_dates:
    cash_before=cash;day_count=(day-prev_day).days
    interest=cash*.05/365*day_count;cash+=interest;prev_day=day
    pre_positions={s:p.copy() for s,p in active.items()}
    for s,p in active.items():
        price,_,price_date=now_price(s,day)
        p['price']=price;p['price_date']=price_date;p['peak']=max(p['peak'],price)
    scores={};details={}
    for s in prices:
        price,pos,price_date=now_price(s,day)
        if pos+1<262:continue
        values=arrays[s][1]
        ret=[100*(price/values[pos-k]-1) for k in [21,63,126,252]]
        score=sum(a*b for a,b in zip(ret,[.15,.40,.30,.15]))
        scores[s]=score
        details[s]=dict(date=day,symbol=s,category=engine.UNIVERSE[s],observations=pos+1,price=price,price_date=price_date,
                        dma200=float(values[pos-199:pos+1].mean()),ret_21_pct=ret[0],ret_63_pct=ret[1],ret_126_pct=ret[2],ret_252_pct=ret[3],score=score)
    ranked=sorted(scores,key=lambda s:-scores[s]);target=ranked[:6]
    sold=[];bought=[];exit_proceeds=0
    for s,p in list(active.items()):
        sl=p['price']<=p['entry_price']*.85;trail=p['price']<=p['peak']*.8;rotation=s not in target
        reason='SL' if sl else 'Trail' if trail else 'Rotation' if rotation else ''
        base=dict(date=day,symbol=s,trade_id=p['id'],qty=p['qty'],price=p['price'],price_date=p['price_date'],
                  entry_price=p['entry_price'],peak=p['peak'],sl_threshold=p['entry_price']*.85,trail_threshold=p['peak']*.8,
                  sl_fired=int(sl),trail_fired=int(trail),rotation_fired=int(rotation),rank=ranked.index(s)+1 if s in ranked else None,
                  score=scores.get(s),dma200=details[s]['dma200'] if s in details else None)
        if reason:
            proceeds=p['qty']*p['price'];cost=p['qty']*p['entry_price'];cash+=proceeds;exit_proceeds+=proceeds
            closed=dict(trade_id=p['id'],symbol=s,category=engine.UNIVERSE[s],entry_date=p['entry_date'],exit_date=day,
                        entry_price=p['entry_price'],exit_price=p['price'],qty=p['qty'],cost=cost,proceeds=proceeds,
                        pnl_inr=proceeds-cost,pnl_pct=100*(p['price']/p['entry_price']-1),hold_days=(day-p['entry_date']).days,
                        peak_price=p['peak'],exit_reason=reason,momentum_score_at_entry=p['entry_score'])
            exits.append(closed);del active[s];sold.append(s)
            decisions.append(dict(**base,phase='EXIT',action='SELL',reason=reason,cash_after=cash))
        else:
            decisions.append(dict(**base,phase='EXIT',action='HOLD',reason='No exit trigger',cash_after=cash))
    sizing_total=cash+sum(p['qty']*p['price'] for p in active.values());allocation=sizing_total/6
    buy_cost=0
    for rank,s in enumerate(target,1):
        d=details[s];price=d['price'];dma=d['dma200'];available_cash=cash
        target_qty=math.floor(allocation/price);cash_qty=math.floor(max(cash,0)/price)
        common=dict(date=day,symbol=s,phase='ENTRY',rank=rank,price=price,price_date=d['price_date'],score=scores[s],
                    dma200=dma,dma_pass=int(price>dma),target_allocation=allocation,target_qty=target_qty,
                    cash_before=cash,affordable_qty=cash_qty)
        if s in active:
            decisions.append(dict(**common,trade_id=active[s]['id'],action='ALREADY_HELD',reason='No resizing; no DMA exit gate',qty=active[s]['qty'],cash_after=cash))
            continue
        if price<=dma:
            decisions.append(dict(**common,action='SKIP',reason='DMA gate failed',qty=0,cash_after=cash));continue
        qty=min(target_qty,cash_qty)
        if qty<=0:
            decisions.append(dict(**common,action='SKIP',reason='No affordable integer unit',qty=0,cash_after=cash));continue
        next_id+=1;cost=qty*price;cash-=cost;buy_cost+=cost
        active[s]=dict(id=next_id,entry_date=day,entry_price=price,entry_score=scores[s],qty=qty,price=price,peak=price,price_date=d['price_date'])
        bought.append(s)
        entry=dict(trade_id=next_id,symbol=s,category=engine.UNIVERSE[s],entry_date=day,entry_price=price,qty=qty,cost=cost,
                   rank=rank,momentum_score=scores[s],dma200=dma,price_date=d['price_date'],target_allocation=allocation,
                   target_qty=target_qty,affordable_qty=cash_qty,cash_limited=int(qty<target_qty),cash_before=available_cash,cash_after=cash)
        entries.append(entry)
        decisions.append(dict(**common,trade_id=next_id,action='BUY',reason='Cash-limited' if qty<target_qty else 'Full target rounded down',qty=qty,cash_after=cash))
    total=cash+sum(p['qty']*p['price'] for p in active.values());hwm=max(hwm,total)
    monthly_return=100*(total/prev_value-1);drawdown=100*(total/hwm-1)
    record=dict(rebal_date=day,month_label=day.strftime('%Y-%m'),portfolio_value=total,cash=cash,n_held=len(active),
                **{'monthly_return%':monthly_return,'cumulative_return%':100*(total/1e6-1),'drawdown%':drawdown},
                holdings=', '.join(active),exits=', '.join(f'{s} ({next(e["exit_reason"] for e in reversed(exits) if e["symbol"]==s and e["exit_date"]==day)})' for s in sold),entries=', '.join(bought),
                cash_before_interest=cash_before,days_interest=day_count,interest=interest,exit_proceeds=exit_proceeds,buy_cost=buy_cost,
                sizing_total=sizing_total,target_allocation=allocation,eligible_count=len(scores),targets=', '.join(target))
    months.append(record);prev_value=total
    all_states.append({s:p.copy() for s,p in active.items()})
    for s,p in active.items():
        hold_rows.append(dict(date=day,symbol=s,trade_id=p['id'],qty=p['qty'],entry_date=p['entry_date'],entry_price=p['entry_price'],
                              close=p['price'],price_date=p['price_date'],value=p['qty']*p['price'],weight_pct=p['qty']*p['price']/total*100,
                              peak_monthly=p['peak'],hard_stop=p['entry_price']*.85,trail_stop=p['peak']*.8,
                              dma200=details[s]['dma200'],below_dma=int(p['price']<=details[s]['dma200'])))
    for rank,s in enumerate(ranked,1):
        score_rows.append(dict(**details[s],rank=rank,top_6=int(s in target),held=int(s in active)))

month_df=pd.DataFrame(months);trade_df=pd.DataFrame(exits);entry_df=pd.DataFrame(entries);decision_df=pd.DataFrame(decisions);holds=pd.DataFrame(hold_rows);scores=pd.DataFrame(score_rows)
# Comparisons use keys, not incidental spreadsheet ordering for equal exit dates.
checked('68 monthly dates reproduced',len(months)==68)
for column in ['portfolio_value','cash','n_held','monthly_return%','cumulative_return%','drawdown%']:
    checked('Monthly '+column,np.allclose(month_df[column].astype(float),monthly_saved[column].astype(float),rtol=1e-11,atol=1e-6))
for column in ['holdings','exits','entries']:
    checked('Monthly '+column,month_df[column].fillna('').equals(monthly_saved[column].fillna('')))
expected=trades_saved.set_index('trade_id').sort_index();actual=trade_df.set_index('trade_id').sort_index()
for column in engine.TRADE_FIELDS[1:]:
    if pd.api.types.is_numeric_dtype(expected[column]):
        checked('Closed trade '+column,np.allclose(actual[column],expected[column],rtol=1e-11,atol=1e-6))
    else:checked('Closed trade '+column,actual[column].equals(expected[column]))
expected_scores=scores_saved.set_index(['rebal_date','symbol']).sort_index();actual_scores=scores.rename(columns={'date':'rebal_date'}).set_index(['rebal_date','symbol']).sort_index()
checked('All momentum-score keys reproduced',expected_scores.index.equals(actual_scores.index))
for src,dst in [('score','momentum_score'),('top_6','top_6'),('held','held')]:
    checked('Score '+dst,np.allclose(actual_scores[src],expected_scores[dst],rtol=1e-11,atol=1e-9))
checked('No negative cash',month_df.cash.min()>=0)
checked('Integer positive quantities',entry_df.qty.gt(0).all() and (entry_df.qty%1==0).all())
checked('No more than six holdings',month_df.n_held.max()<=6)
checked('107 sequential entry IDs',entry_df.trade_id.tolist()==list(range(1,108)))

segments=[];daily_holds=[]
for i,row in month_df.iterrows():
    right=month_df.iloc[i+1].rebal_date if i+1<len(month_df) else end+pd.Timedelta(days=1)
    seg=dates[(dates>=row.rebal_date)&(dates<right)]
    value=pd.Series(row.cash,index=seg,dtype=float)
    for s,p in all_states[i].items():
        marks=prices[s].reindex(seg,method='ffill');value+=marks*p['qty']
        for d,mark in marks.items():
            source_day=prices[s].index[prices[s].index.searchsorted(d,side='right')-1]
            daily_holds.append(dict(date=d,symbol=s,trade_id=p['id'],qty=p['qty'],price=mark,price_date=source_day,
                                    price_age_calendar_days=(d-source_day).days,value=mark*p['qty']))
    segments.append(value)
daily=pd.DataFrame({'portfolio_value':pd.concat(segments)})
daily['cash']=month_df.set_index('rebal_date').cash.reindex(daily.index,method='ffill')
daily['benchmark_value']=1e6*benchmark.reindex(daily.index)/benchmark.loc[dates[0]]
daily['drawdown_pct']=100*(daily.portfolio_value/daily.portfolio_value.cummax().clip(lower=1e6)-1)
daily['benchmark_drawdown_pct']=100*(daily.benchmark_value/daily.benchmark_value.cummax()-1)
daily.index.name='date'
daily_hold_df=pd.DataFrame(daily_holds)
checked('Final daily value reproduced',np.isclose(daily.portfolio_value.iloc[-1],summary['Final_Value'],rtol=1e-11))
checked('Daily maximum drawdown reproduced',np.isclose(daily.drawdown_pct.min(),summary['Daily_MaxDD% (chart)'],rtol=1e-11))
final_rows=[]
for s,p in active.items():
    price=float(prices[s].loc[:end].iloc[-1]);cost=p['qty']*p['entry_price'];value=p['qty']*price
    final_rows.append(dict(trade_id=p['id'],symbol=s,category=engine.UNIVERSE[s],entry_date=p['entry_date'],entry_price=p['entry_price'],
                           current_price=price,qty=p['qty'],cost=cost,current_value=value,unrealised_pnl_inr=value-cost,
                           **{'unrealised_pnl%':100*(price/p['entry_price']-1)},hold_days=(end-p['entry_date']).days))
final_positions=pd.DataFrame(final_rows)
for c in engine.OPEN_FIELDS:
    a=final_positions.set_index('symbol')[c] if c!='symbol' else final_positions.symbol
    b=positions_saved.set_index('symbol')[c] if c!='symbol' else positions_saved.symbol
    checked('Open position '+c,np.allclose(a,b,rtol=1e-11,atol=1e-6) if pd.api.types.is_numeric_dtype(b) else a.equals(b))
checked('Final profit decomposition',np.isclose(1e6+trade_df.pnl_inr.sum()+final_positions.unrealised_pnl_inr.sum()+month_df.interest.sum(),summary['Final_Value']))

coverage=[];gaps=[];raw_checks=[]
for s in list(engine.UNIVERSE)+['NIFTY500']:
    f=raw[s];p=close[s]
    first=p.index[0] if len(p) else pd.NaT;last=p.index[-1] if len(p) else pd.NaT
    bounded=benchmark.index[(benchmark.index>=first)&(benchmark.index<=last)] if len(p) else pd.DatetimeIndex([])
    missing=bounded.difference(p.index);extra=p.index.difference(benchmark.index)
    for day in missing:gaps.append(dict(symbol=s,date=day,kind='ETF missing benchmark-observed session'))
    for day in extra:gaps.append(dict(symbol=s,date=day,kind='Instrument session absent from benchmark'))
    eligible_at=p.index[261] if len(p)>=262 else pd.NaT
    first_rebal=next((d for d in rebal_dates if pd.notna(eligible_at) and d>=eligible_at),pd.NaT)
    coverage.append(dict(symbol=s,category=engine.UNIVERSE.get(s,'Benchmark'),yf_symbol=engine.YFINANCE_SYMBOLS.get(s,'^CRSLDX'),
                         fyers_symbol='NSE:NIFTY500-INDEX' if s=='NIFTY500' else f'NSE:{s}-EQ',rows=len(p),first=first,last=last,
                         loaded=int(s in prices or s=='NIFTY500'),history_262_date=eligible_at,first_eligible_rebalance=first_rebal,
                         missing_sessions=len(missing),extra_sessions=len(extra),observations_at_start=int((p.index<=start).sum())))
    if len(f):
        numeric=f[['open','high','low','close','volume']].apply(pd.to_numeric,errors='coerce')
        finite=np.isfinite(numeric).all(axis=1)
        positive=numeric[['open','high','low','close']].gt(0).all(axis=1)&numeric.volume.ge(0)
        bounds=numeric.high.ge(numeric[['open','low','close']].max(axis=1))&numeric.low.le(numeric[['open','high','close']].min(axis=1))
        raw_checks.append(dict(symbol=s,duplicate_dates=int(f.index.duplicated().sum()),nonfinite_rows=int((~finite).sum()),
                               invalid_positive_rows=int((~positive).sum()),invalid_ohlc_bounds=int((~bounds).sum()),zero_volume_rows=int(numeric.volume.eq(0).sum())))
coverage_df=pd.DataFrame(coverage);gaps_df=pd.DataFrame(gaps,columns=['symbol','date','kind']);raw_check_df=pd.DataFrame(raw_checks)
# Per-lot daily Close diagnostics: observed breaches do NOT imply actual monthly exits.
trade_diagnostics=[]
for lot in entry_df.itertuples():
    closed=trade_df.loc[trade_df.trade_id==lot.trade_id]
    last=closed.iloc[0].exit_date if len(closed) else end
    history=prices[lot.symbol].loc[lot.entry_date:last]
    actual_peak=history.max();mae=100*(history.min()/lot.entry_price-1);mfe=100*(actual_peak/lot.entry_price-1)
    breach=history.loc[history<=lot.entry_price*.85]
    trail=history.loc[history<=history.cummax()*.8]
    stored_peak=float(closed.iloc[0].peak_price) if len(closed) else active[lot.symbol]['peak']
    trade_diagnostics.append(dict(trade_id=lot.trade_id,symbol=lot.symbol,entry_date=lot.entry_date,last_date=last,
                                  status='CLOSED' if len(closed) else 'OPEN',mae_close_pct=mae,mfe_close_pct=mfe,
                                  actual_daily_close_peak=actual_peak,stored_monthly_peak=stored_peak,
                                  peak_understatement_pct=100*(actual_peak/stored_peak-1),hard_stop_breach_days=len(breach),
                                  first_daily_hard_stop_breach=breach.index[0] if len(breach) else pd.NaT,
                                  daily_peak_trail_breach_days=len(trail),first_daily_peak_trail_breach=trail.index[0] if len(trail) else pd.NaT))
trade_diag=pd.DataFrame(trade_diagnostics)
trough=daily.drawdown_pct.idxmin();peak=daily.loc[:trough].portfolio_value.idxmax()
recover=daily.loc[trough:];recover=recover.loc[recover.portfolio_value>=daily.loc[peak,'portfolio_value']]
returns=month_df['monthly_return%']/100
elapsed_years=(end-start).days/365.25
computed_metrics={
 'CAGR%':100*((daily.portfolio_value.iloc[-1]/1e6)**(1/elapsed_years)-1),
 'MaxDD%':float(month_df['drawdown%'].min()),
 'Sharpe':math.sqrt(12)*(returns.mean()-.005)/returns.std(ddof=1),
 'Sortino':math.sqrt(12)*(returns.mean()-.005)/returns.loc[returns<0].std(ddof=1),
 'Volatility%':returns.std(ddof=1)*math.sqrt(12)*100,
 'WinRate_M%':(returns>0).mean()*100,
 'BM_CAGR%':100*((daily.benchmark_value.iloc[-1]/1e6)**(1/elapsed_years)-1),
 'Final_Value':daily.portfolio_value.iloc[-1],
 'N_Trades':len(trade_df),'Trade_WR%':trade_df.pnl_inr.gt(0).mean()*100,
 'Avg_Hold_Days':trade_df.hold_days.mean(),'Avg_PnL%':trade_df.pnl_pct.mean(),
 'Best_Trade%':trade_df.pnl_pct.max(),'Worst_Trade%':trade_df.pnl_pct.min(),
 'Exit_SL':trade_df.exit_reason.eq('SL').sum(),'Exit_Trail':trade_df.exit_reason.eq('Trail').sum(),
 'Exit_Rotation':trade_df.exit_reason.eq('Rotation').sum(),
}
computed_metrics['Alpha%']=computed_metrics['CAGR%']-computed_metrics['BM_CAGR%']
computed_metrics['Calmar']=computed_metrics['CAGR%']/abs(computed_metrics['MaxDD%'])
for key,value in computed_metrics.items():
 checked('Summary formula '+key,np.isclose(value,summary[key],rtol=1e-11,atol=1e-8))
trim=returns.iloc[1:]
same_day=[]
for e in trade_df.itertuples():
    newer=entry_df.loc[(entry_df.symbol==e.symbol)&(entry_df.entry_date==e.exit_date)]
    for n in newer.itertuples():same_day.append(dict(symbol=e.symbol,date=e.exit_date,old_trade_id=e.trade_id,new_trade_id=n.trade_id,exit_reason=e.exit_reason))
annual=[];prev=1e6;bm_prev=float(benchmark.loc[dates[0]])
for year,g in daily.groupby(daily.index.year):
    bm_last=benchmark.loc[g.index[-1]]
    annual.append(dict(year=year,first_date=g.index[0],last_date=g.index[-1],strategy_pct=100*(g.portfolio_value.iloc[-1]/prev-1),benchmark_pct=100*(bm_last/bm_prev-1)))
    prev=g.portfolio_value.iloc[-1];bm_prev=bm_last
annual_df=pd.DataFrame(annual)
for record in annual:
    checked('Annual return '+str(record['year']),np.isclose(record['strategy_pct'],summary['Annual_Return_'+str(record['year'])+'%'],rtol=1e-11,atol=1e-8))
# Save all evidence independently of narrative formatting.
tables={'rebalance_ledger':month_df,'entry_ledger':entry_df,'exit_ledger':trade_df,'decision_ledger':decision_df,
        'holding_snapshots':holds,'momentum_components':scores,'daily_equity':daily.reset_index(),
        'daily_holding_marks':daily_hold_df,'final_positions':final_positions,'universe_coverage':coverage_df,
        'calendar_gaps':gaps_df,'raw_ohlcv_checks':raw_check_df,'trade_path_diagnostics':trade_diag,
        'same_day_reentries':pd.DataFrame(same_day,columns=['symbol','date','old_trade_id','new_trade_id','exit_reason']),
        'annual_returns':annual_df,'verification_checks':pd.DataFrame(checks)}
for name,frame in tables.items():frame.to_csv(QA/(name+'.csv'),index=False,float_format='%.12g')
# Input content fingerprints omit all authentication files and environment values.
files=[SCRIPT,BASE/'tests/test_etf_momentum_test_1.py',BASE/'docs/etf-momentum-test-1.md',
       OUT/'ETF_Momentum_Test_1_Results.xlsx',OUT/'ETF_Momentum_Test_1_Report.html',OUT/'data_coverage.json',cache/'NSE_CM.csv']
files+=sorted(cache.glob('*/daily.csv'))+sorted(cache.glob('*/requests.json'))
manifest=[]
for p in files:
    manifest.append(dict(path=str(p.relative_to(BASE)),bytes=p.stat().st_size,sha256=hashlib.sha256(p.read_bytes()).hexdigest()))
versions={p:importlib.import_module(p).__version__ for p in ['pandas','numpy','openpyxl','plotly','pyarrow','requests','yfinance']}
stats=dict(months=len(month_df),entries=len(entry_df),closed=len(trade_df),open=len(final_positions),
           score_rows=len(scores),daily_dates=len(daily),same_day_reentries=same_day,
           cash_limited_entries=int(entry_df.cash_limited.sum()),dma_skips=int(((decision_df.phase=='ENTRY')&(decision_df.reason=='DMA gate failed')).sum()),
           zero_quantity_skips=int(((decision_df.phase=='ENTRY')&(decision_df.reason=='No affordable integer unit')).sum()),
           negative_score_entries=int((entry_df.momentum_score<0).sum()),held_below_dma_snapshots=int(holds.below_dma.sum()),
           stale_rebalance_score_rows=int((scores.date>scores.price_date).sum()),
           stale_rebalance_hold_rows=int((holds.date>holds.price_date).sum()),
           stale_daily_holding_marks=int(daily_hold_df.price_age_calendar_days.gt(0).sum()),
           hard_stop_breached_lots=int(trade_diag.hard_stop_breach_days.gt(0).sum()),
           peak_understated_lots=int(trade_diag.peak_understatement_pct.gt(1e-9).sum()),
           total_interest=float(month_df.interest.sum()),realised_pnl=float(trade_df.pnl_inr.sum()),unrealised_pnl=float(final_positions.unrealised_pnl_inr.sum()),
           final_cash=float(cash),daily_dd=float(daily.drawdown_pct.min()),dd_peak=str(peak.date()),dd_trough=str(trough.date()),
           dd_recovery=str(recover.index[0].date()) if len(recover) else None,
           benchmark_final=float(daily.benchmark_value.iloc[-1]),
           final_segment_return_pct=100*(daily.portfolio_value.iloc[-1]/month_df.iloc[-1].portfolio_value-1),
           omitted_terminal_interest=cash*.05/365*(end-month_df.iloc[-1].rebal_date).days,
           monthly_final=float(month_df.iloc[-1].portfolio_value),
           cagr_using_final_monthly=100*((month_df.iloc[-1].portfolio_value/1e6)**(365.25/(end-start).days)-1),
           sharpe_excluding_initial=math.sqrt(12)*(trim.mean()-.06/12)/trim.std(ddof=1),
           daily_dd_calmar=summary['CAGR%']/abs(daily.drawdown_pct.min()),
           quarterly_score_eligible_first=int(month_df.iloc[0].eligible_count))
metadata=dict(audit_created_utc=datetime.now(timezone.utc).isoformat(),python=platform.python_version(),packages=versions,
              inputs={'start':'2021-01-01','end':'2026-08-31','capital':1e6,'warmup_start':str(warmup.date())},
              reconstruction='Independent NumPy-indexed replay from frozen downloaded CSVs; no API access and no strategy changes',
              original_result_hashes=original_hashes,current_file_manifest=manifest,statistics=stats,
              limitations=['Current source fingerprint captured at audit time, not at original execution time.',
                           'Same-input replay is not independent market-data validation or proof of executable fills.',
                           'No historical corporate-action or renamed-symbol reconciliation performed.'])
(QA/'audit_manifest.json').write_text(json.dumps(metadata,indent=2,default=str))
for p in [OUT/'ETF_Momentum_Test_1_Results.xlsx',OUT/'ETF_Momentum_Test_1_Report.html',OUT/'data_coverage.json']:
    checked('Original artifact unchanged: '+p.name,hashlib.sha256(p.read_bytes()).hexdigest()==original_hashes[p.name])
pd.DataFrame(checks).to_csv(QA/'verification_checks.csv',index=False)
# Persist a compact, non-secret narrative context for the report author.
context={'stats':stats,'summary':summary,'versions':versions,'checks_passed':len(checks),
         'raw_ohlcv_totals':raw_check_df.drop(columns='symbol').sum().to_dict(),
         'gaps':gaps_df.to_dict('records'),
         'first_rebalance':month_df.iloc[0].to_dict(),
         'first_entries':entry_df.loc[entry_df.entry_date==start].to_dict('records'),
         'trail_exits':trade_df.loc[trade_df.exit_reason=='Trail'].to_dict('records'),
         'hard_stop_breached_lots':trade_diag.loc[trade_diag.hard_stop_breach_days>0].to_dict('records'),
         'top_daily_peak_gaps':trade_diag.nlargest(5,'peak_understatement_pct').to_dict('records'),
         'dma_skips':decision_df.loc[decision_df.reason=='DMA gate failed'].to_dict('records')}
(QA/'audit_context.json').write_text(json.dumps(context,indent=2,default=str))
print(json.dumps({'stats':stats,'checks_passed':len(checks),'raw_ohlcv_totals':context['raw_ohlcv_totals'],
                  'gaps':context['gaps'],'first_entries':context['first_entries'],
                  'trail_exits':context['trail_exits'],'hard_stop_breached_lots':context['hard_stop_breached_lots'],
                  'top_daily_peak_gaps':context['top_daily_peak_gaps']},indent=2,default=str))
