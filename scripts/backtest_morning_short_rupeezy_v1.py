"""Chronological stock-short research with one real margin ledger; no order transport."""
import argparse
from collections import Counter
import hashlib
import json
from pathlib import Path
import sys

import numpy as np
import pandas as pd

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))
from nifty_strategy.canonical import DATA,require_dataset,validate_canonical_files
from scripts.backtest_video_bb_momentum_v1 import normalize

START='2023-05-02';END='2026-08-31'
FIELDS=['open','high','low','close','volume']
AGG={'open':'first','high':'max','low':'min','close':'last','volume':'sum'}


def write_json(path,value):
    Path(path).write_text(json.dumps(value,indent=2,default=str,allow_nan=False))


def fees(side,quantity,price):
    value=quantity*price
    brokerage=min(20.,value*.001)
    exchange=value*306.99/10000000
    sebi=value*.000001
    ipft=value*.000000001
    gst=.18*(brokerage+exchange+sebi+ipft)
    stt=value*.00025 if side=='SELL' else 0.
    stamp=value*.00003 if side=='BUY' else 0.
    return dict(brokerage=brokerage,exchange=exchange,sebi=sebi,ipft=ipft,gst=gst,stt=stt,stamp=stamp)


def charge(side,quantity,price):return sum(fees(side,quantity,price).values())


def prepare(out,start,end,symbols):
    dataset_id=hashlib.sha256((DATA/'manifest.json').read_bytes()).hexdigest()
    session_ref=pd.DatetimeIndex(pd.to_datetime(pd.read_csv(DATA/'reference/observed-index-sessions.csv').date)).tz_localize('Asia/Kolkata')
    session_ref=session_ref[session_ref.dayofweek<5]
    begin=pd.Timestamp(start,tz='Asia/Kolkata');finish=pd.Timestamp(end,tz='Asia/Kolkata')
    signals=[];paths=[];qa=[];offsets=np.arange(25)*pd.Timedelta(minutes=15)
    for i,symbol in enumerate(symbols):
        files=[p for p in sorted((DATA/'stocks/minute'/symbol).glob('*.parquet')) if p.stem<=end[:7]]
        if not files:
            qa.append(dict(symbol=symbol,status='missing',candidates=0));continue
        try:
            validate_canonical_files(DATA/'stocks/minute',symbol,files)
            frame=normalize(pd.concat([pd.read_parquet(p,columns=FIELDS) for p in files]))
            sessions=session_ref[(session_ref>=frame.index.min().normalize())&(session_ref<=finish)]
            grid=pd.DatetimeIndex([d+pd.Timedelta(hours=9,minutes=15)+o for d in sessions for o in offsets])
            bars=frame.resample('15min',origin='start_day',offset='15min').agg(AGG).reindex(grid)
            counts=frame.close.resample('15min',origin='start_day',offset='15min').count().reindex(grid)
            bars.loc[counts.ne(15),FIELDS]=np.nan
            mid=bars.close.rolling(20,min_periods=20).mean()
            # Preserve the original script's sample-standard-deviation convention.
            upper=mid+2*bars.close.rolling(20,min_periods=20).std(ddof=1)
            pv=((frame.high+frame.low+frame.close)/3*frame.volume).groupby(frame.index.normalize()).cumsum()
            vol=frame.volume.groupby(frame.index.normalize()).cumsum().replace(0,np.nan)
            vw=(pv/vol).resample('15min',origin='start_day',offset='15min').last().reindex(grid)
            first=(bars.index.time==pd.Timestamp('09:15').time())&(bars.index.normalize()>=begin)
            eligible=bars.loc[first&(bars.open>mid)&(bars.high>upper)&(bars.close<vw)]
            accepted=0;gaps=0
            for at,opening in eligible.iterrows():
                day=at.normalize()
                required=pd.date_range(at,day+pd.Timedelta(hours=10,minutes=17),freq='min')
                morning=frame.reindex(required)
                if morning[FIELDS].isna().any().any():gaps+=1;continue
                entry_at=None
                for label in [at+pd.Timedelta(minutes=15),at+pd.Timedelta(minutes=30)]:
                    bar=bars.loc[label]
                    if bar.low<opening.low:
                        # A close above the original stop already invalidates this setup.
                        if bar.close>=opening.high:break
                        entry_at=label+pd.Timedelta(minutes=15)
                        reference_volume=float(bar.volume)/15
                        break
                if entry_at is None or entry_at>=day+pd.Timedelta(hours=10,minutes=15):continue
                ident=f'{symbol}:{day.date()}'
                signals.append(dict(id=ident,symbol=symbol,date=day.date(),entry_time=entry_at,
                    first_high=float(opening.high),first_low=float(opening.low),
                    known_volume_per_minute=reference_volume))
                f=morning.loc[entry_at:].copy();f['id']=ident;f['symbol']=symbol
                paths.append(f.reset_index(names='timestamp'));accepted+=1
            qa.append(dict(symbol=symbol,status='prepared',first=str(frame.index.min()),last=str(frame.index.max()),
                eligible_mornings=len(eligible),candidates=accepted,opening_execution_gaps=gaps))
        except (ValueError,OSError,KeyError,TypeError) as exc:
            qa.append(dict(symbol=symbol,status='excluded',reason=type(exc).__name__,candidates=0))
        if (i+1)%25==0:print(f'Prepared {i+1}/{len(symbols)} stocks',flush=True)
    pd.DataFrame(signals,columns=['id','symbol','date','entry_time','first_high','first_low','known_volume_per_minute']).to_csv(out/'candidates.csv',index=False)
    if paths:pd.concat(paths,ignore_index=True).to_parquet(out/'candidate-minutes.parquet',index=False)
    else:pd.DataFrame(columns=['timestamp',*FIELDS,'id','symbol']).to_parquet(out/'candidate-minutes.parquet',index=False)
    pd.DataFrame(qa).to_csv(out/'data-quality.csv',index=False)
    write_json(out/'preparation.json',dict(dataset_id=dataset_id,start=start,end=end,symbols=symbols,
        candidates=len(signals),code_version='chronological-stock-short-v1'))
    print('Candidate preparation complete:',len(signals),flush=True)


def replay(candidates,minutes,margins,*,capital=500000,slippage_bps=2,
        participation=.01,margin_buffer=.02,notional_limit=100000):
    candidates=candidates.copy()
    candidates['entry_time']=pd.to_datetime(candidates.entry_time,utc=True).dt.tz_convert('Asia/Kolkata')
    minutes=minutes.copy()
    minutes['timestamp']=pd.to_datetime(minutes.timestamp,utc=True).dt.tz_convert('Asia/Kolkata')
    market_days=minutes.groupby(minutes.timestamp.dt.normalize(),sort=False)
    curves=[];trades=[];skips=[];cash=capital;peak_exposure=0.;peak_margin=0.;peak_positions=0
    minimum_free=float('inf');kill_days=0;margin_liquidations=0
    slip=slippage_bps/10000
    for day,daily in candidates.groupby(candidates.entry_time.dt.normalize(),sort=True):
        market=market_days.get_group(day)
        by_id={key:d.set_index('timestamp') for key,d in market.groupby('id')}
        entry_groups={when:d.sort_values('symbol') for when,d in daily.groupby('entry_time')}
        active={};losses=0;halt=False
        funding_cash=cash
        clock=pd.date_range(day+pd.Timedelta(hours=9,minutes=45),day+pd.Timedelta(hours=10,minutes=17),freq='min')
        def close_position(key,when,reason):
            nonlocal cash,losses,halt,margin_liquidations,funding_cash
            pos=active.pop(key);row=by_id[key].loc[when]
            price=float(row.open)*(1+slip)
            exit_parts=fees('BUY',pos['quantity'],price)
            exit_fee=sum(exit_parts.values())
            gross=pos['quantity']*(pos['entry_price']-price)
            raw_pnl=pos['quantity']*(pos['entry_open']-float(row.open))
            cash+=gross-exit_fee
            # Realized intraday gains settle next session, not into today's buying power.
            funding_cash+=min(0.,gross)-exit_fee
            net=gross-pos['entry_fee']-exit_fee
            if net<0:losses+=1
            if losses>=2:halt=True
            if reason=='margin_liquidation':margin_liquidations+=1
            trades.append(dict(id=key,symbol=pos['symbol'],entry_time=pos['entry_time'],exit_time=when,
                quantity=pos['quantity'],entry_price=pos['entry_price'],exit_price=price,
                entry_reference_open=pos['entry_open'],
                gross_pnl=gross,net_pnl=net,fees=pos['entry_fee']+exit_fee,
                pnl_before_slippage_and_fees=raw_pnl,slippage_cost=raw_pnl-gross,
                entry_margin=pos['margin'],margin_fraction=pos['fraction'],reason=reason,
                exit_volume_participation=pos['quantity']/max(float(row.volume),1),
                exit_liquidity_warning=pos['quantity']>float(row.volume)*participation,
                **{'fee_'+k:pos['entry_parts'][k]+exit_parts[k] for k in exit_parts}))
        for when in clock:
            # All exits resolve first; already-open positions survive the kill switch.
            for key,pos in list(active.items()):
                if pos['pending_exit'] is not None and pos['pending_exit']<=when:
                    close_position(key,when,pos['exit_reason'])
                elif when.time()>=pd.Timestamp('10:15').time():
                    close_position(key,when,'10_15_time_exit')
            mark={key:float(by_id[key].loc[when,'open']) for key in active}
            equity=cash+sum(p['quantity']*(p['entry_price']-mark[k]) for k,p in active.items())
            available=min(equity,funding_cash+min(0.,equity-cash))
            used=sum(p['quantity']*mark[k]*p['fraction'] for k,p in active.items())
            # A short's proceeds never become available cash. Model changing MTM margin.
            while active and used>available*(1-margin_buffer):
                key=max(active,key=lambda k:active[k]['quantity']*mark[k]*active[k]['fraction'])
                close_position(key,when,'margin_liquidation')
                mark.pop(key)
                equity=cash+sum(p['quantity']*(p['entry_price']-mark[k]) for k,p in active.items())
                available=min(equity,funding_cash+min(0.,equity-cash))
                used=sum(p['quantity']*mark[k]*p['fraction'] for k,p in active.items())
            for row in entry_groups.get(when,pd.DataFrame()).itertuples():
                reason=None
                record=margins.get(row.symbol)
                if halt:reason='two_realized_losses_kill_switch'
                elif not record or record.get('status')!='accepted':reason='intraday_margin_unavailable_or_rejected'
                if reason:
                    skips.append(dict(id=row.id,time=when,reason=reason));continue
                fraction=max(.2,float(record['margin_fraction']))
                price=float(by_id[row.id].loc[when,'open'])*(1-slip)
                if price>=row.first_high or price<=0:
                    skips.append(dict(id=row.id,time=when,reason='entry_gap_invalidates_stop'));continue
                reference_open=float(by_id[row.id].loc[when,'open'])
                free=max(0,available*(1-margin_buffer)-used)
                quantity=min(int(notional_limit/price),int(row.known_volume_per_minute*participation),
                    int(free/(reference_open*fraction+price*.0013)))
                while quantity>0 and quantity*reference_open*fraction+charge('SELL',quantity,price)>free:quantity-=1
                if quantity<1:
                    skips.append(dict(id=row.id,time=when,reason='capital_or_observed_liquidity_limit'));continue
                entry_parts=fees('SELL',quantity,price);fee=sum(entry_parts.values())
                cash-=fee;funding_cash-=fee
                equity-=fee+quantity*(reference_open-price);used+=quantity*reference_open*fraction
                available=min(equity,funding_cash+min(0.,equity-cash))
                active[row.id]=dict(symbol=row.symbol,entry_time=when,entry_price=price,
                    entry_open=float(by_id[row.id].loc[when,'open']),quantity=quantity,
                    fraction=fraction,margin=quantity*reference_open*fraction,entry_fee=fee,entry_parts=entry_parts,
                    stop=row.first_high,trail_active=False,pending_exit=None,exit_reason=None)
            # Only now are this minute's closing prices visible to the decision logic.
            for key,pos in active.items():
                path=by_id[key]
                if when.minute in (14,29,44,59):
                    recent=path.loc[when-pd.Timedelta(minutes=14):when]
                    if len(recent)==15:
                        low=float(recent.low.min());close=float(recent.close.iloc[-1])
                        if (pos['entry_price']-low)/pos['entry_price']>=.01:
                            if not pos['trail_active']:pos['stop']=pos['entry_price'];pos['trail_active']=True
                            pos['stop']=min(pos['stop'],low*1.005)
                        if close>pos['stop']:
                            pos['pending_exit']=when+pd.Timedelta(minutes=1)
                            pos['exit_reason']='closing_trail' if pos['trail_active'] else 'closing_stop'
            exposure=sum(p['quantity']*float(by_id[k].loc[when,'close']) for k,p in active.items())
            equity=cash+sum(p['quantity']*(p['entry_price']-float(by_id[k].loc[when,'close'])) for k,p in active.items())
            used=sum(p['quantity']*float(by_id[k].loc[when,'close'])*p['fraction'] for k,p in active.items())
            peak_exposure=max(peak_exposure,exposure);peak_margin=max(peak_margin,used);peak_positions=max(peak_positions,len(active))
            minimum_free=min(minimum_free,equity-used)
            curves.append(dict(timestamp=when,equity=equity,realized_cash=cash,gross_short_exposure=exposure,
                margin_used=used,settlement_usable_cash=funding_cash,
                open_positions=len(active),realized_losses=losses,entry_halt=halt))
        if active:raise ValueError('unclosed_intraday_position')
        if halt:kill_days+=1
    curve=pd.DataFrame(curves)
    values=np.r_[capital,curve.equity.to_numpy(float)] if len(curve) else np.array([capital])
    dd=values/np.maximum.accumulate(values)-1
    net=np.array([t['net_pnl'] for t in trades])
    result=dict(initial_cash=capital,final_equity=cash,net_pnl=cash-capital,total_return_pct=(cash/capital-1)*100,
        max_drawdown_minute_close_pct=float(dd.min()*100),trades=len(trades),kill_switch_days=kill_days,
        win_rate_pct=float((net>0).mean()*100) if len(net) else None,
        profit_factor=float(net[net>0].sum()/-net[net<0].sum()) if (net<0).any() else None,
        total_fees=sum(t['fees'] for t in trades),gross_pnl=sum(t['gross_pnl'] for t in trades),
        total_slippage_cost=sum(t['slippage_cost'] for t in trades),
        pnl_before_slippage_and_fees=sum(t['pnl_before_slippage_and_fees'] for t in trades),
        fee_breakdown={name:sum(t['fee_'+name] for t in trades) for name in fees('SELL',1,1)},
        peak_short_notional=peak_exposure,peak_margin=peak_margin,peak_positions=peak_positions,
        peak_sampled_gross_leverage=float((curve.gross_short_exposure/curve.equity).max()) if len(curve) else 0.,
        minimum_free_margin=minimum_free if np.isfinite(minimum_free) else capital,
        rejected_entries=len(skips),rejection_reasons=dict(Counter(s['reason'] for s in skips)),
        margin_liquidations=margin_liquidations,interest_paid=0,delivery_positions=0,broker_orders_sent=0,
        intraday_profits_reusable_same_day=False,
        reconciliation_error=cash-capital-sum(t['net_pnl'] for t in trades),
        exit_liquidity_warnings=sum(t['exit_liquidity_warning'] for t in trades))
    return result,pd.DataFrame(trades),curve,pd.DataFrame(skips)


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--out',type=Path,default=ROOT/'reports/morning-short-rupeezy-realistic-v1')
    p.add_argument('--prepare-only',action='store_true');p.add_argument('--reuse-prepared',action='store_true')
    p.add_argument('--margins',type=Path);p.add_argument('--capital',type=float,default=500000)
    p.add_argument('--start',default=START);p.add_argument('--end',default=END)
    args=p.parse_args();out=args.out;out.mkdir(parents=True,exist_ok=True)
    require_dataset(DATA)
    symbols=pd.read_csv(DATA/'reference/universe.csv').symbol.tolist()[:500]
    if not args.reuse_prepared:
        if (out/'preparation.json').exists():raise ValueError('Use --reuse-prepared or a fresh output folder')
        prepare(out,args.start,args.end,symbols)
    meta=json.loads((out/'preparation.json').read_text())
    if meta['dataset_id']!=hashlib.sha256((DATA/'manifest.json').read_bytes()).hexdigest() or meta['start']!=args.start or meta['end']!=args.end:
        raise ValueError('Candidate dataset/date binding changed')
    if args.prepare_only:return
    if not args.margins:raise ValueError('--margins current broker snapshot required')
    margin_data=json.loads(args.margins.read_text());margins=margin_data['symbols']
    if margin_data.get('status')!='complete':raise ValueError('Margin snapshot collection is incomplete')
    candidates=pd.read_csv(out/'candidates.csv');minutes=pd.read_parquet(out/'candidate-minutes.parquet')
    results=[]
    for policy,slippage,mapping,participation in [('rupeezy-2bps',2,margins,.01),('rupeezy-5bps',5,margins,.01),
        ('cash-only-2bps',2,{s:dict(r,margin_fraction=1.) for s,r in margins.items()},.01),
        ('rupeezy-2bps-participation5pct',2,margins,.05)]:
        print('Replaying '+policy,flush=True)
        summary,trades,curve,skips=replay(candidates,minutes,mapping,capital=args.capital,
            slippage_bps=slippage,participation=participation)
        summary.update(policy=policy,slippage_bps_each_side=slippage,prior_volume_participation_fraction=participation)
        folder=out/policy;folder.mkdir(exist_ok=True)
        write_json(folder/'summary.json',summary);trades.to_csv(folder/'trades.csv',index=False)
        curve.to_parquet(folder/'minute-equity.parquet',index=False);skips.to_csv(folder/'rejected-entries.csv',index=False)
        results.append(summary)
    pd.DataFrame(results).to_csv(out/'comparison.csv',index=False)
    write_json(out/'metadata.json',dict(start=args.start,end=args.end,initial_cash=args.capital,
        rules='Original stock-short proxy; closing BB20 ddof1, session VWAP, first 15m rejection, subsequent 15m low break, next-minute entry, 1% activation / 0.5% closing trail, 10:15 exit.',
        margin_snapshot=str(args.margins),margin_as_of=margin_data['as_of'],margin_snapshot_is_historical=False,
        margin_snapshot_sha256=hashlib.sha256(args.margins.read_bytes()).hexdigest(),
        per_stock_notional_cap=100000,entry_participation=.01,margin_buffer_fraction=.02,
        fee_schedule='Current Rupeezy published equity-intraday tariff applied throughout; statutory taxes included, personal income tax excluded.',
        caveats=['Current symbol margin snapshot is not historical broker RMS/eligibility evidence.',
            'Historical corporate actions, short-sale restrictions and circuit bands are not independently verified.',
            'Fixed slippage and prior-volume participation approximate fills; no bid/ask, queue, circuit-lock or auction model.',
            'Minute-close drawdown cannot capture intra-minute peaks; all morning execution paths must be present.',
            'Alphabetical simultaneous-entry priority is deterministic and does not use future trade outcomes.',
            'Kill switch counts realized net losses only; already-open positions continue to their valid exit.',
            'Short sale proceeds and same-day realized gains are not spendable; gains are made available next session, losses/fees immediately.',
            'No overnight short is converted to MTF. Delivery/MTF borrowing is inapplicable to this strategy.'],
        sources=['https://rupeezy.in/pricing','https://support.rupeezy.in/support/solutions/articles/21000004924-how-much-leverage-margin-do-i-get-for-intraday-',
            'https://vortex.rupeezy.in/docs/2.1/margin/',
            'https://support.rupeezy.in/support/solutions/articles/21000005379-when-can-i-use-the-money-from-a-sale-for-my-next-trade-']))
    print(pd.DataFrame(results)[['policy','final_equity','total_return_pct','max_drawdown_minute_close_pct','trades','total_fees']].to_string(index=False))
    print('Results:',out/'comparison.csv')


if __name__=='__main__':main()
