"""Standalone video-rule research. Reads canonical data; never routes orders."""
import argparse
from collections import Counter
from functools import lru_cache
import hashlib
import json
from pathlib import Path
import sys

import numpy as np
import pandas as pd

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))
from nifty_strategy.canonical import require_dataset,validate_canonical_files
from nifty_strategy.indicators import rma

DATA=ROOT/'data/canonical'
OHLC={'open':'first','high':'max','low':'min','close':'last','volume':'sum'}
START='2023-05-02'
END='2026-08-31'
FEE_BPS=10.
FEE_FLAT=20.


def dump(path,value):
    Path(path).write_text(json.dumps(value,indent=2,default=str,allow_nan=False))


def normalize(frame):
    f=frame.copy()
    if not isinstance(f.index,pd.DatetimeIndex):
        f.index=pd.to_datetime(f.pop('timestamp'))
    f.index=f.index.tz_localize('Asia/Kolkata') if f.index.tz is None else f.index.tz_convert('Asia/Kolkata')
    f=f.sort_index()
    if f.index.has_duplicates or not set(OHLC)<=set(f):
        raise ValueError('duplicate_timestamp_or_missing_OHLCV')
    if not f.index.equals(f.index.floor('min')):raise ValueError('off_minute_timestamp')
    values=f[list(OHLC)].to_numpy(float)
    valid=np.isfinite(values).all(axis=1)&(values[:,:4]>0).all(axis=1)&(values[:,4]>=0)
    valid&=(f.high>=f[['open','close','low']].max(axis=1))&(f.low<=f[['open','close','high']].min(axis=1))
    if not valid.all():raise ValueError('invalid_OHLCV')
    return f.between_time('09:15','15:29')[list(OHLC)]


def read_derivative(path):
    expected=require_dataset(DATA)['files'].get(str(path.relative_to(DATA)),{}).get('sha256')
    if not expected or hashlib.sha256(path.read_bytes()).hexdigest()!=expected:
        raise ValueError('derivative_or_contract_reference_integrity_failed')
    return pd.read_parquet(path)


def bb(series):
    mid=series.rolling(20,min_periods=20).mean()
    return mid,mid+2*series.rolling(20,min_periods=20).std(ddof=0)


def oscillator(series):
    delta=series.diff()
    gain=rma(delta.clip(lower=0),14)
    loss=rma(-delta.clip(upper=0),14)
    return (100-100/(1+gain/loss)).mask(loss.eq(0)&gain.gt(0),100)


def eligibility(daily,sessions,freq):
    # These two indicators use period closes, not the period's intraday extrema.
    # Require the observed final session close and retain missing calendar periods.
    expected=sessions[(sessions>=daily.index.min())&
        (sessions<=daily.index.max()+pd.offsets.MonthEnd(0))]
    final=pd.Series(expected,index=expected).resample(freq).last()
    bars=daily.resample(freq).agg(OHLC).reindex(final.index)
    for label,last in final.items():
        bars.loc[label,'close']=daily.loc[last,'close'] if last in daily.index else np.nan
    _,upper=bb(bars.close)
    ok=(bars.close>upper)&(oscillator(bars.close)>60)
    known=(upper.notna()&oscillator(bars.close).notna())
    return pd.DataFrame({'eligible':ok,'warm':known},index=bars.index)


def period_state(state,days):
    # Calendar-labelled weekly/monthly bars must finish before the trading day.
    return state.reindex(days-pd.Timedelta(days=1),method='ffill').fillna(False).set_axis(days)


def prepare_stock(symbol,out,sessions,end):
    root=DATA/'stocks/minute'
    paths=[p for p in sorted((root/symbol).glob('*.parquet')) if p.stem<=end[:7]]
    if not paths:return {'symbol':symbol,'status':'missing','complete_sessions':0}
    validate_canonical_files(root,symbol,paths)
    frame=normalize(pd.concat([pd.read_parquet(p,columns=list(OHLC)) for p in paths]))
    frame=frame.loc[frame.index.normalize()<=pd.Timestamp(end,tz='Asia/Kolkata')]
    counts=frame.groupby(frame.index.normalize()).size()
    full=counts.index[counts.eq(375)]
    daily=frame.resample('D').agg(OHLC).dropna()
    observed_closes=frame.loc[frame.index.time==pd.Timestamp('15:29').time()]
    daily=daily.loc[daily.index.isin(observed_closes.index.normalize())]
    if daily.empty:return {'symbol':symbol,'status':'no_observed_session_close','complete_sessions':len(full)}
    monthly=period_state(eligibility(daily,sessions,'ME'),daily.index)
    weekly=period_state(eligibility(daily,sessions,'W-FRI'),daily.index)
    daily['qualified']=monthly.eligible&weekly.eligible
    daily['warm']=monthly.warm&weekly.warm
    hourly=frame.resample('60min',origin='start_day',offset='15min').agg(OHLC)
    hcount=frame.close.resample('60min',origin='start_day',offset='15min').count()
    hourly=hourly.loc[hcount.eq(60)].dropna()
    # Both candles are complete before the next-minute entry; no final-bar colour lookup.
    hourly['trigger']=(hourly.close>hourly.open)&(hourly.open.shift()>hourly.close.shift())&(
        hourly.close>hourly.high.shift())
    hourly['qualified']=daily.qualified.reindex(hourly.index.normalize()).to_numpy()
    triggers=hourly.loc[hourly.trigger&hourly.qualified].copy()
    triggers['signal_at']=triggers.index+pd.Timedelta(hours=1)
    triggers=triggers.loc[triggers.signal_at.dt.time<pd.Timestamp('15:20').time()]
    target=out/'prepared'/symbol
    target.mkdir(parents=True,exist_ok=True)
    daily.to_parquet(target/'daily.parquet')
    triggers.to_parquet(target/'triggers.parquet')
    return dict(symbol=symbol,status='prepared',first=str(frame.index.min()),last=str(frame.index.max()),
        complete_sessions=len(full),incomplete_sessions=int(counts.ne(375).sum()),
        observed_daily_closes=len(daily),
        first_warm_session=str(daily.loc[daily.warm].index.min()) if daily.warm.any() else None,
        qualified_sessions=int(daily.qualified.sum()),hourly_triggers=len(triggers))


@lru_cache(maxsize=12)
def month_frame(symbol,month):
    path=DATA/'stocks/minute'/symbol/(month+'.parquet')
    return normalize(pd.read_parquet(path,columns=list(OHLC)))


def cost(notional):
    # Deliberately labelled conservative all-in scenario, not a broker fee schedule.
    return FEE_FLAT+notional*FEE_BPS/10000


def measures(equity,trades,initial):
    curve=np.r_[initial,equity.equity.to_numpy(float)]
    draw=curve/np.maximum.accumulate(curve)-1
    pnl=np.array([t['net_pnl'] for t in trades],float)
    daily=equity.equity.pct_change().fillna(equity.equity.iloc[0]/initial-1) if len(equity) else pd.Series(dtype=float)
    return dict(initial_cash=initial,final_equity=float(curve[-1]),net_profit=float(curve[-1]-initial),
        total_return_pct=float((curve[-1]/initial-1)*100),max_drawdown_pct=float(draw.min()*100),
        trades=len(pnl),win_rate_pct=float((pnl>0).mean()*100) if len(pnl) else None,
        profit_factor=float(pnl[pnl>0].sum()/-pnl[pnl<0].sum()) if (pnl<0).any() else None,
        daily_sharpe=float(daily.mean()/daily.std()*np.sqrt(252)) if daily.std()>0 else None,
        total_fees=float(sum(t['fees'] for t in trades)))


def cash_baskets(out,sessions,initial,stop,target,slippage,prepared_from=None):
    events={}
    for p in sorted(((prepared_from or out)/'prepared').glob('*/triggers.parquet')):
        d=pd.read_parquet(p)
        for when in d.signal_at:
            if sessions.min()<=when.normalize()<=sessions.max():
                events.setdefault(when,[]).append(p.parent.name)
    cash=initial
    trades=[];baskets=[];curve=[];skips=[]
    for day in sessions:
        day_events=sorted(t for t in events if t.normalize()==day)
        busy_until=None;stopped=False
        for when in day_events:
            if stopped or (busy_until is not None and when<=busy_until):continue
            names=sorted(set(events[when]))
            minutes=pd.date_range(when,day+pd.Timedelta(hours=15,minutes=20),freq='min')
            frames={};known_volume={}
            for s in names:
                raw=month_frame(s,day.strftime('%Y-%m'))
                previous=when-pd.Timedelta(minutes=1)
                if previous not in raw.index:
                    skips.append(dict(date=str(day.date()),symbol=s,reason='completed_liquidity_observation_missing'))
                    continue
                known_volume[s]=float(raw.loc[previous,'volume'])
                f=raw.reindex(minutes)
                if f[list(OHLC)].isna().any().any():
                    skips.append(dict(date=str(day.date()),symbol=s,reason='basket_execution_minutes_missing'))
                else:frames[s]=f
            if not frames or cash<=0:continue
            # One shared cash balance; simultaneous trigger subset, not overlapping shadow trades.
            allocation=cash/len(frames)
            entries={}
            before=cash
            for s,f in frames.items():
                price=float(f.open.iloc[0])*(1+slippage)
                q=min(int(max(0,allocation-FEE_FLAT)/(price*(1+FEE_BPS/10000))),int(known_volume[s]*.01))
                if q<1:continue
                fee=cost(q*price)
                cash-=q*price+fee
                entries[s]=(q,price,fee)
            if not entries:continue
            exposure=sum(q*p for q,p,_ in entries.values())
            reason='intraday_time_exit';exit_index=len(minutes)-1
            for i in range(len(minutes)-1):
                net=sum(q*(float(frames[s].close.iloc[i])*(1-slippage)-p)-ef-
                    cost(q*float(frames[s].close.iloc[i])*(1-slippage)) for s,(q,p,ef) in entries.items())
                if net<=-stop*before or net>=target*exposure:
                    reason='basket_stop' if net<=-stop*before else 'basket_target'
                    exit_index=i+1
                    break
            exit_time=minutes[exit_index]
            basket_pnl=0
            for s,(q,entry,ef) in entries.items():
                price=float(frames[s].open.iloc[exit_index])*(1-slippage)
                fee=cost(q*price)
                cash+=q*price-fee
                pnl=q*(price-entry)-ef-fee;basket_pnl+=pnl
                trades.append(dict(symbol=s,entry_time=when,exit_time=exit_time,quantity=q,
                    entry_price=entry,exit_price=price,net_pnl=pnl,fees=ef+fee,reason=reason,
                    exit_exceeds_one_pct_minute_volume=q>float(frames[s].volume.iloc[exit_index])*.01))
            baskets.append(dict(entry_time=when,exit_time=exit_time,stocks=len(entries),
                equity_before=before,exposure=exposure,net_pnl=basket_pnl,reason=reason))
            busy_until=exit_time;stopped=reason=='basket_stop'
        curve.append(dict(date=day.date(),equity=cash))
    eq=pd.DataFrame(curve)
    tag=f'cash-sl{stop:g}-tp{target:g}'
    folder=out/tag;folder.mkdir(exist_ok=True)
    pd.DataFrame(trades).to_csv(folder/'trades.csv',index=False)
    pd.DataFrame(baskets).to_csv(folder/'baskets.csv',index=False)
    pd.DataFrame(skips).to_csv(folder/'execution-skips.csv',index=False)
    eq.to_csv(folder/'equity.csv',index=False)
    report=measures(eq,trades,initial)
    report.update(policy=tag,baskets=len(baskets),stop_fraction_of_starting_basket_NAV=stop,
        target_fraction_of_deployed_purchase_notional=target,mtf_interest=0)
    dump(folder/'summary.json',report)
    return report


def morning_signals(frame):
    counts=frame.groupby(frame.index.normalize()).size()
    complete=counts.index[counts.eq(375)]
    frame=frame.loc[frame.index.normalize().isin(complete)]
    typical=(frame.high+frame.low+frame.close)/3
    vwap=(typical*frame.volume).groupby(frame.index.normalize()).cumsum()/frame.volume.groupby(frame.index.normalize()).cumsum().replace(0,np.nan)
    bars=frame.resample('15min',origin='start_day',offset='15min').agg(OHLC).dropna()
    mid,upper=bb(bars.close)
    v=vwap.resample('15min',origin='start_day',offset='15min').last()
    rows=[]
    for day,minutes in frame.groupby(frame.index.normalize()):
        at=day+pd.Timedelta(hours=9,minutes=15)
        first=bars.loc[at]
        if not(first.open>mid.loc[at] and first.high>upper.loc[at] and first.close<v.loc[at]):continue
        later=minutes.loc[day+pd.Timedelta(hours=9,minutes=30):day+pd.Timedelta(hours=10,minutes=13)]
        broken=later.loc[later.low<first.low]
        if broken.empty:continue
        # Trigger observed in the completed minute; execute at next minute open.
        entry_at=broken.index[0]+pd.Timedelta(minutes=1)
        stop_bars=bars.loc[entry_at.floor('15min'):day+pd.Timedelta(hours=10)].copy()
        exits=stop_bars.loc[stop_bars.close>first.high]
        exit_at=min(exits.index[0]+pd.Timedelta(minutes=15),day+pd.Timedelta(hours=10,minutes=15)) if len(exits) else day+pd.Timedelta(hours=10,minutes=15)
        rows.append(dict(date=day.date(),entry_time=entry_at,exit_time=exit_at,first_high=float(first.high),
            first_low=float(first.low),spot_entry=float(minutes.loc[entry_at,'open']),
            exit_reason='underlying_closing_stop' if exit_at<day+pd.Timedelta(hours=10,minutes=15) else '10_15_time_exit'))
    return rows


def puts(out,start,end,initial,slippage):
    spot_path=DATA/'derivatives/minute/fyers-options/NSE-NIFTY50-INDEX.parquet'
    trades=[];skips=[];cash=initial;signals=[]
    if spot_path.exists():
        spot=normalize(read_derivative(spot_path))
        signals=morning_signals(spot)
        for signal in signals:
            day=pd.Timestamp(signal['date'])
            if not pd.Timestamp(start)<=day<=pd.Timestamp(end):continue
            masters=sorted((DATA/'reference/derivative-contracts').glob('contracts-*.parquet'))
            known=[p for p in masters if p.stem[-8:]<=day.strftime('%Y%m%d')]
            if not known:
                skips.append(dict(**signal,reason='dated_contract_master_missing'));continue
            master=read_derivative(known[-1])[['TckrSymb','StockNm','OptnTp','XpryDt','StrkPric','NewBrdLotQty']]
            master=master.loc[master.TckrSymb.eq('NIFTY')&master.OptnTp.eq('PE')].copy()
            master['expiry']=pd.to_datetime(master.XpryDt,unit='s',origin='1980-01-01').dt.normalize()
            master['strike']=master.StrkPric/100
            # The prompt explicitly specifies one strike below nearest ATM.
            strike=np.floor(signal['spot_entry']/50+.5)*50-50
            contracts=master.loc[master.strike.eq(strike)&master.expiry.ge(day)].sort_values('expiry')
            if contracts.empty:
                skips.append(dict(**signal,reason='nearest_OTM_contract_missing'));continue
            contract=contracts.iloc[0]
            p=DATA/'derivatives/minute/fyers-options'/('NSE-'+contract.StockNm+'.parquet')
            if not p.exists():
                skips.append(dict(**signal,reason='selected_contract_minute_history_missing'));continue
            option=normalize(read_derivative(p))
            prior=signal['entry_time']-pd.Timedelta(minutes=1)
            if prior not in option.index:
                skips.append(dict(**signal,reason='completed_option_liquidity_observation_missing'));continue
            known_volume=float(option.loc[prior,'volume'])
            times=pd.date_range(signal['entry_time'],signal['exit_time'],freq='min')
            option=option.reindex(times)
            if option[list(OHLC)].isna().any().any():
                skips.append(dict(**signal,reason='selected_contract_execution_gap'));continue
            lot=int(contract.NewBrdLotQty)
            entry=float(option.open.iloc[0])*(1+slippage)
            # Five equal premium slots, bounded by actual cash and the INR 5 lakh cap.
            budget=min(cash/5,100000,500000)
            lots=min(int(max(0,budget-FEE_FLAT)/(entry*lot*(1+FEE_BPS/10000))),int(known_volume*.01/lot))
            if lots<1:
                skips.append(dict(**signal,reason='premium_or_volume_budget_cannot_buy_one_lot'));continue
            q=lots*lot;trail=None;last=len(option)-1;reason=signal['exit_reason']
            for i in range(1,len(option)):
                if trail is not None and float(option.low.iloc[i])<=trail:
                    last=i;reason='premium_trail';break
                # Activate at INR 900 per lot; move in INR 450/lot steps using only completed closes.
                gain=(float(option.close.iloc[i])-entry)*lot
                if gain>=900:
                    next_stop=entry+max(0,np.floor((gain-900)/450))*450/lot
                    trail=max(trail or entry,next_stop)
            exit_price=float(option.open.iloc[last])
            if reason=='premium_trail':exit_price=min(exit_price,trail)
            exit_price*=1-slippage
            fees=cost(q*entry)+cost(q*exit_price)
            pnl=q*(exit_price-entry)-fees;cash+=pnl
            trades.append(dict(**signal,contract=contract.StockNm,strike=strike,expiry=contract.expiry,
                lots=lots,lot_size=lot,quantity=q,entry_price=entry,exit_price=exit_price,
                actual_exit_time=option.index[last],reason=reason,fees=fees,net_pnl=pnl,premium_spent=q*entry))
    curve=[];nav=initial
    for day in pd.date_range(start,end,freq='B'):
        nav+=sum(t['net_pnl'] for t in trades if t['date']==day.date())
        curve.append(dict(date=day.date(),equity=nav))
    folder=out/'morning-nifty-puts';folder.mkdir(exist_ok=True)
    pd.DataFrame(signals).to_csv(folder/'underlying-signals.csv',index=False)
    pd.DataFrame(skips).to_csv(folder/'skipped-signals.csv',index=False)
    pd.DataFrame(trades).to_csv(folder/'trades.csv',index=False)
    eq=pd.DataFrame(curve);eq.to_csv(folder/'equity.csv',index=False)
    summary=measures(eq,trades,initial)
    summary.update(policy='morning-nifty-puts',research_status='limited_option_minute_coverage_NOT_full_period_backtest',
        underlying_signal_days=len(signals),skipped_signals=len(skips),
        available_spot_start=str(spot.index.min()) if spot_path.exists() else None,
        available_spot_end=str(spot.index.max()) if spot_path.exists() else None)
    dump(folder/'summary.json',summary)
    return summary


def main():
    global FEE_BPS,FEE_FLAT
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--start',default=START);parser.add_argument('--end',default=END)
    parser.add_argument('--capital',type=float,default=500000)
    parser.add_argument('--slippage-bps',type=float,default=10)
    parser.add_argument('--fee-bps',type=float,default=10)
    parser.add_argument('--fee-flat',type=float,default=20)
    parser.add_argument('--out',type=Path,default=ROOT/'reports/video-bb-momentum-v1')
    parser.add_argument('--reuse-prepared',action='store_true')
    parser.add_argument('--prepared-from',type=Path)
    parser.add_argument('--limit-symbols',type=int)
    args=parser.parse_args()
    if args.capital<=0 or min(args.slippage_bps,args.fee_bps,args.fee_flat)<0 or args.start>args.end:parser.error('Invalid dates/capital/costs')
    FEE_BPS,FEE_FLAT=args.fee_bps,args.fee_flat
    require_dataset(DATA)
    out=args.out;out.mkdir(parents=True,exist_ok=True)
    dataset_id=hashlib.sha256((DATA/'manifest.json').read_bytes()).hexdigest()
    all_sessions=pd.DatetimeIndex(pd.to_datetime(pd.read_csv(DATA/'reference/observed-index-sessions.csv').date)).tz_localize('Asia/Kolkata')
    sessions=all_sessions[(all_sessions>=pd.Timestamp(args.start,tz='Asia/Kolkata'))&(all_sessions<=pd.Timestamp(args.end,tz='Asia/Kolkata'))]
    symbols=pd.read_csv(DATA/'reference/universe.csv').symbol.tolist()
    if args.limit_symbols:symbols=symbols[:args.limit_symbols]
    identity=dict(dataset_id=dataset_id,start=args.start,end=args.end,symbols=symbols)
    source=args.prepared_from or out
    if args.reuse_prepared or args.prepared_from:
        if json.loads((source/'preparation.json').read_text())!=identity:raise ValueError('Preparation identity mismatch')
    else:
        if (out/'prepared').exists():raise ValueError('Use a fresh output directory or --reuse-prepared')
        qa=[]
        for i,symbol in enumerate(symbols):
            try:record=prepare_stock(symbol,out,all_sessions,args.end)
            except (ValueError,OSError,KeyError,TypeError) as exc:
                record=dict(symbol=symbol,status='excluded',reason=type(exc).__name__)
            qa.append(record)
            if (i+1)%25==0:print(f'Prepared {i+1}/{len(symbols)} stocks',flush=True)
        pd.DataFrame(qa).to_csv(out/'data-quality.csv',index=False)
        dump(out/'preparation.json',identity)
    qa=pd.read_csv(source/'data-quality.csv')
    results=[]
    for stop in [.01,.015]:
        for target in [.025,.03,.04]:
            results.append(cash_baskets(out,sessions,args.capital,stop,target,args.slippage_bps/10000,source))
    results.append(puts(out,args.start,args.end,args.capital,args.slippage_bps/10000))
    pd.DataFrame(results).to_csv(out/'comparison.csv',index=False)
    metadata=dict(status='research_complete',start=args.start,end=args.end,initial_cash_per_independent_strategy=args.capital,
        slippage_bps_each_side=args.slippage_bps,
        fee_model=f'Assumed INR{args.fee_flat:g} per fill + {args.fee_bps:g}bps of turnover per side; not actual broker charges',
        prepared_symbols=int(qa.status.eq('prepared').sum()),qa_status_counts=qa.status.value_counts().to_dict(),
        dataset_id=dataset_id,mutations_sent=0,caveats=[
            'Reported portfolio drawdown is daily end-of-session, not intraminute peak-to-trough drawdown.',
            'Current Nifty500 snapshot introduces survivorship bias; corporate actions are not independently verified.',
            'Higher-timeframe indicators require actual final-session 15:29 closes; missing period closes reset warm-up.',
            'Entry candles need 60 observed minute bars; trade paths require every minute until exit; special sessions excluded.',
            'Monthly BB20 requires 20 completed months; no fabricated pre-2023 warm-up or relaxed gate.',
            'Equity uses completed hourly red then green closing above red high, with next-minute open fills.',
            'A basket contains only simultaneous hourly-trigger stocks, not scanner stocks without a trigger.',
            'Basket stop denominator is start-of-basket cash NAV; target denominator is deployed entry notional.',
            'Stops/targets checked on completed minute closes, executed next minute; gaps can exceed thresholds.',
            'End-of-day exit fixed at 15:20; one stop-out disables new baskets for the rest of that session.',
            'Cash only, no MTF; integer shares, 1% previous-completed-minute volume cap; exit-volume breaches reported, not liquidity-certified.',
            'Nifty spot VWAP uses vendor index-volume proxy; true exchange-traded index volume is unavailable, so put results are diagnostic.',
            'Put test is Nifty only and limited to observed spot/selected-option/dated-master overlap, not full 2023-2026 evidence.',
            'Same-day contract master assumed published before open; historical publication timestamps unavailable.',
            'Option trailing uses 900 INR gain per lot, 450 INR steps; these are explicit interpretations, not tuned winners.',
            'Put candles do not contain bid/ask; flat slippage and conservative fee sensitivity do not replicate execution.',
            'No futures PnL claimed without dated margins and sufficient historical lot evidence.',
            'No signal completion or greenness inferred from future candles; current 15-minute BB evaluated after 09:30.'
        ])
    dump(out/'metadata.json',metadata)
    text='# Video BB Momentum Research\n\n'+pd.DataFrame(results).to_string(index=False)+'\n\n## Assumptions And Gaps\n\n'
    text+='\n'.join('- '+c for c in metadata['caveats'])
    (out/'REPORT.md').write_text(text+'\n')
    print(pd.DataFrame(results)[['policy','final_equity','total_return_pct','max_drawdown_pct','trades']].to_string(index=False))
    print('Results:',out/'comparison.csv')


if __name__=='__main__':main()
