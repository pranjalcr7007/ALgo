"""Downloaded-price daily hedge overlay diagnostic, not a funded portfolio replay."""
import json
import math
from pathlib import Path

import pandas as pd
import requests

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT/'reports/hedge-pilot-nov2024-v1'
RAW = ROOT/'data/external/nse-hedge-pilot-nov2024'
BASE = ROOT/'reports/combined-50-50-5l-virtual50l-4x-rate14'
ETF = ROOT/'data/canonical/etfs/daily'
EXCLUDED = {'MON100','MONQ50','MAFANG','GOLDBEES','SILVERBEES','LTGILTBEES','EBBETF0430','GILT5YBEES','HNGSNGBEES'}


def fetch(session, instrument, strike=None):
    file = RAW/f'NIFTY-{instrument}-{strike or "future"}.csv'
    if file.exists():
        frame = pd.read_csv(file)
    else:
        params = dict(symbol='NIFTY', expiryDate='28-NOV-2024', instrumentType=instrument,
                      year=2024, **{'from':'01-11-2024','to':'27-11-2024'})
        if strike:
            params.update(strikePrice=f'{strike:.2f}', optionType='PE')
        response = session.get('https://www.nseindia.com/api/historicalOR/foCPV', params=params, timeout=30)
        response.raise_for_status()
        frame = pd.DataFrame(response.json()['data'])
        if frame.empty:
            raise ValueError(f'No data for {params}')
        frame.to_csv(file, index=False)
    frame['date'] = pd.to_datetime(frame.FH_TIMESTAMP, format='%d-%b-%Y')
    frame = frame.set_index('date').sort_index()
    numeric = ['FH_OPENING_PRICE','FH_TRADE_HIGH_PRICE','FH_TRADE_LOW_PRICE','FH_CLOSING_PRICE','FH_TOT_TRADED_QTY','FH_MARKET_LOT','FH_UNDERLYING_VALUE']
    frame[numeric] = frame[numeric].apply(pd.to_numeric, errors='raise')
    if frame.index.has_duplicates or frame[numeric[:-1]].isna().any().any():
        raise ValueError('Duplicate or missing data')
    o,h,l,c = [frame[x] for x in numeric[:4]]
    if ((h<pd.concat([o,l,c],axis=1).max(axis=1)) | (l>pd.concat([o,c],axis=1).min(axis=1)) | (l<0) | (frame.FH_MARKET_LOT<=0)).any():
        raise ValueError('Invalid OHLC or lot size')
    return frame


def main():
    RAW.mkdir(parents=True, exist_ok=True)
    OUT.mkdir(parents=True, exist_ok=True)
    if (OUT/'audit.json').exists():
        raise ValueError('Completed report exists; preserve it')
    session = requests.Session()
    session.headers.update({'User-Agent':'Mozilla/5.0','Referer':'https://www.nseindia.com/report-detail/eq_security'})
    session.get('https://www.nseindia.com/report-detail/eq_security', timeout=30).raise_for_status()
    future = fetch(session,'FUTIDX')
    signal = pd.Timestamp('2024-11-04')
    spot = float(future.loc[signal,'FH_UNDERLYING_VALUE'])
    if not math.isfinite(spot) or spot<=0:
        raise ValueError('Missing signal-day underlying value')
    strikes = [round(spot/50)*50, round(spot*.97/50)*50, round(spot*.92/50)*50]
    options = {strike:fetch(session,'OPTIDX',strike) for strike in strikes}
    print('Downloaded strikes',strikes,'based on November 4 close',spot,flush=True)
    equity = pd.read_csv(BASE/'equity.csv',index_col='date')
    equity.index = pd.to_datetime(equity.index)
    days = future.index[(future.index>signal)&(future.index<=pd.Timestamp('2024-11-27'))].intersection(equity.index)
    if len(days)<5:
        raise ValueError('Insufficient aligned option data')
    swing = pd.read_csv(BASE/'swing/quality_reversion/support_only/equity.csv',index_col='date')
    swing.index = pd.to_datetime(swing.index)
    etf = pd.read_csv(BASE/'etf/equity.csv',index_col='date')
    etf.index = pd.to_datetime(etf.index)
    fills = pd.read_csv(BASE/'etf/fills.csv')
    fills['timestamp']=pd.to_datetime(fills.timestamp)
    eligible = 0.
    for symbol, group in fills[fills.timestamp<=signal].groupby('symbol'):
        if symbol in EXCLUDED:
            continue
        units = sum(r.quantity*(1 if r.side=='buy' else -1) for r in group.itertuples())
        if units:
            prices=pd.read_csv(ETF/symbol/'daily.csv').set_index('date')
            eligible+=units*float(prices.loc[str(signal.date()),'close'])
    exposures = dict(swing=float(swing.loc[signal,'equity']-swing.loc[signal,'cash']),etf=eligible)
    lot_sizes={int(f.FH_MARKET_LOT.iloc[0]) for f in options.values()}
    if len(lot_sizes)!=1:
        raise ValueError('Contract lot sizes differ')
    lot=lot_sizes.pop()
    # Notional beta-one sizing is illustrative; does not match option delta.
    sleeve_lots={s:math.floor(v/(spot*lot)) for s,v in exposures.items()}
    contracts=sum(sleeve_lots.values())
    rows=[]
    for name,long,short in [('atm_put',strikes[0],None),('otm3_put',strikes[1],None),('atm_put_spread',strikes[0],strikes[2])]:
        quantity=contracts*lot
        long_frame=options[long]
        legs=[(1,long_frame)]+([] if short is None else [(-1,options[short])])
        if any(not days.isin(f.index).all() for _,f in legs):
            rows.append(dict(policy=name,status='skipped_missing_contract_sessions',missing_dates=sorted({str(day.date()) for _,f in legs for day in days.difference(f.index)})))
            continue
        if any((f.loc[days,'FH_TOT_TRADED_QTY']<=0).any() for _,f in legs):
            raise ValueError('Untraded option bars; do not assume execution')
        entry=sum(direction*float(f.loc[days[0],'FH_OPENING_PRICE'])*(1+.02*direction) for direction,f in legs)
        entry_fee=20*contracts*len(legs)+sum(float(f.loc[days[0],'FH_OPENING_PRICE'])*quantity*.0012 for _,f in legs)
        debit=entry*quantity+entry_fee if contracts else 0.
        path=[]
        for day in days:
            mark=sum(direction*float(f.loc[day,'FH_CLOSING_PRICE']) for direction,f in legs)
            profit=mark*quantity-debit
            if day==days[-1] and contracts:
                exit_value=sum(direction*float(f.loc[day,'FH_CLOSING_PRICE'])*(1-.02*direction) for direction,f in legs)
                exit_fee=20*contracts*len(legs)+sum(float(f.loc[day,'FH_CLOSING_PRICE'])*quantity*.0012 for _,f in legs)
                profit=exit_value*quantity-debit-exit_fee
            path.append(dict(date=str(day.date()),baseline=float(equity.loc[day,'equity']),hedge_pnl=profit,overlay_equity=float(equity.loc[day,'equity'])+profit))
        frame=pd.DataFrame(path)
        frame.to_csv(OUT/f'{name}-equity.csv',index=False)
        base=float(equity.loc[signal,'equity'])
        cash_checks={s:dict(lots=n, cash=float((swing if s=='swing' else etf).loc[signal,'cash']), premium_required=debit*n/contracts if contracts else 0.) for s,n in sleeve_lots.items()}
        feasible=contracts>0 and all(r['cash']>=r['premium_required'] for r in cash_checks.values() if r['lots'])
        rows.append(dict(policy=name,status='diagnostic_complete',contracts=contracts,quantity=quantity,entry_cost=debit,hedge_pnl=float(frame.hedge_pnl.iloc[-1]),
            baseline_return=float(frame.baseline.iloc[-1]/base-1),overlay_return=float(frame.overlay_equity.iloc[-1]/base-1),
            overlay_drawdown=float((frame.overlay_equity/frame.overlay_equity.cummax().clip(lower=base)-1).min()),
            cash_feasible_at_entry=feasible,cash_checks=cash_checks))
    pd.DataFrame([{k:v for k,v in row.items() if k!='cash_checks'} for row in rows]).to_csv(OUT/'comparison.csv',index=False)
    audit=dict(status='diagnostic_only_not_funded_replay',start=str(days[0].date()),end=str(days[-1].date()),signal_date=str(signal.date()),
        underlying=spot,strikes=strikes,market_lot=lot,eligible_exposures=exposures,results=rows,
        caveats=['Frozen beta-one notional exposure; no estimated beta or delta coverage.',
            'Original underlying positions preserved; option premium reduces overlay equity but cash reserve, subsequent entries, financing and broker liquidation are NOT replayed.',
            'An unfundable overlay is not an executable portfolio result; no additional capital is authorized.',
            'Daily opening/closing price proxies; 2% option slippage, INR20 per lot per leg per side and 12bps charge approximation, not itemized statutory costs.',
            'Hold to November 27 close, before expiry; only one pilot window, not evidence of general hedge performance.',
            'Overseas, gold, silver and bond holdings excluded; index hedge does not insure individual stocks.'])
    (OUT/'audit.json').write_text(json.dumps(audit,indent=2))
    print(json.dumps(audit,indent=2),flush=True)


if __name__=='__main__':
    main()
