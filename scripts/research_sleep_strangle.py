"""Download expired FYERS minute options and run an August 2026 strangle pilot."""
import argparse
import hashlib
import json
from pathlib import Path
import re
import sys
import time
import threading
from concurrent.futures import ThreadPoolExecutor

import pandas as pd
import requests

sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from nifty_strategy.fyers import credentials
from nifty_strategy.sleep_strangle import simulate_pair

BASE = 'https://api-t1.fyers.in/data/'


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--out',type=Path,required=True)
    parser.add_argument('--data',type=Path,default=Path('data/external/sleep-strangle-fyers-aug2026'))
    parser.add_argument('--exhaustive',action='store_true',help='Download and scan all discovered option strikes')
    parser.add_argument('--geometry',choices=['noninverted','fixed_premium','strict_strangle'],default='noninverted')
    parser.add_argument('--tick',type=float,default=None,help='Adverse fill/stop rounding; use verified contract tick')
    args = parser.parse_args()
    args.out.mkdir(parents=True,exist_ok=False)
    args.data.mkdir(parents=True,exist_ok=True)
    app, token = credentials()
    http = requests.Session()
    http.headers['Authorization'] = app+':'+token
    rate_lock = threading.Lock()
    next_request = [0.]
    local = threading.local()
    def api(endpoint, params):
        for attempt in range(4):
            with rate_lock:
                delay=max(0.,next_request[0]-time.monotonic())
                if delay:
                    time.sleep(delay)
                next_request[0]=time.monotonic()+.3
            if not hasattr(local,'http'):
                local.http=requests.Session()
                local.http.headers['Authorization']=app+':'+token
            response = local.http.get(BASE+endpoint, params=params, timeout=35)
            if response.status_code in (401,403):
                raise PermissionError('FYERS authentication rejected')
            if response.status_code == 429 or response.status_code >= 500:
                time.sleep(2**attempt)
                continue
            if response.status_code != 200:
                raise RuntimeError(f'FYERS HTTP {response.status_code}')
            result = response.json()
            if result.get('s') == 'no_data' and endpoint.endswith('historical-data'):
                return result
            if result.get('s') != 'ok':
                raise RuntimeError(f'FYERS API rejected request; code {result.get("code")}')
            time.sleep(.15)
            return result
        raise RuntimeError('FYERS rate limit/unavailable')
    def json_cache(name, endpoint, params):
        path = args.data/name
        if path.exists():
            return json.loads(path.read_text())
        value = api(endpoint,params)
        path.write_text(json.dumps(value,indent=2))
        return value
    def candles(symbol, expired=True, expiry=None):
        path = args.data/(symbol.replace(':','-')+'.parquet')
        if path.exists():
            return pd.read_parquet(path)
        missing = path.with_suffix('.no-data.json')
        if missing.exists():
            return None
        params = dict(symbol=symbol,resolution='1',date_format='1',range_from='2026-08-01',range_to='2026-08-31')
        if expiry:
            params['range_to'] = expiry
        if expired:
            params.update(include_greeks='0',include_oi='1')
        result = api('history/fno/expired/historical-data' if expired else 'history',params)
        rows = result.get('candles',[])
        if not rows:
            if result.get('s') == 'no_data':
                missing.write_text(json.dumps(dict(symbol=symbol,params=params,status='no_data')))
                return None
            raise ValueError('No historical candles returned')
        columns = ['timestamp','open','high','low','close','volume']+(['oi'] if len(rows[0]) == 7 else [])
        if len(rows[0]) != len(columns):
            raise ValueError('Unexpected candle schema')
        frame = pd.DataFrame(rows,columns=columns)
        frame['timestamp'] = pd.to_datetime(frame.timestamp,unit='s',utc=True).dt.tz_convert('Asia/Kolkata')
        frame = frame.set_index('timestamp').sort_index()
        if frame.index.has_duplicates:
            raise ValueError('Duplicate candle timestamps')
        frame.to_parquet(path,compression='zstd')
        return frame
    metadata = dict(status='running',period='2026-08',strategy='sleep_strangle',
        sizing='one lot per leg per setup: NIFTY 65 units, SENSEX 20; historical margin not verified',
        config=dict(entries=['09:22','09:29'],exit='15:15',stop_multiplier=1.5,slippage_per_side=.008,
            selection='exhaustive listed chain, nearest premium before liquidity check' if args.exhaustive else 'sampled 5% spot strike window',
            geometry=args.geometry,tick=args.tick,
            targets=dict(NIFTY=75,SENSEX=225),DTE='expiry day and previous observed session; Monday-Thursday only'),
        caveats=['Small independent pilot, not reproduction of advertised multi-year Stockmock returns.',
            'Expiry and contract lists are FYERS historical discovery, not assumed current weekdays.',
            'Lot quantities and current charges are frozen pilot assumptions; margin/SPAN and historical collateral NAV not modeled.',
            'No capital ROI, no fictitious mutual-fund yield, no MTF interest, no personal income tax estimate.',
            'One-minute candles cannot establish order of cross-leg stop triggers. Two stop-timing sensitivities are reported.',
            'Short options have unbounded call risk; per-leg stops do not guarantee maximum loss.',
            'Exhaustive mode scans every discovered contract; sampled mode assumes local premium monotonicity.' if args.exhaustive else 'Adaptive premium search assumes local monotonicity across strikes and checks neighboring strikes, not every strike.',
            'Nearest-premium implementation may yield equal-strike straddles; document does not explicitly require OTM legs.',
            '1% prior-minute volume participation is an implementation assumption; exhaustive mode has no spot-distance window.' if args.exhaustive else 'A 5%-of-spot strike search window and 1% prior-minute volume participation are explicit implementation assumptions.',
            'Missing execution minutes reject entire setups retrospectively; coverage-selection bias remains.',
            'No bid/ask, order rejection, circuits, live margin liquidation or latency simulation.'],
        code_hashes={str(p):hashlib.sha256(p.read_bytes()).hexdigest() for p in [Path(__file__),Path('nifty_strategy/sleep_strangle.py')]})
    (args.out/'metadata.json').write_text(json.dumps(metadata,indent=2))
    if args.exhaustive:
        tasks=[]
        for name,underlying in [('NIFTY','NSE:NIFTY50-INDEX'),('SENSEX','BSE:SENSEX-INDEX')]:
            discovery=json_cache(name+'-expiries.json','history/fno/expired/expiry-dates',dict(symbol=underlying,range_from='2026-08-01',range_to='2026-08-31',date_format='1'))
            for expiry in discovery['data']['expiry_dates']['options']:
                contracts=json_cache(name+'-'+expiry+'-contracts.json','history/fno/expired/underlying-symbols',dict(symbol=underlying,expiry_date=expiry))['data']['contracts']['options']
                tasks.extend((s,expiry) for s in contracts)
        def fetch(task):
            s,expiry=task
            f=candles(s,True,expiry)
            return dict(symbol=s,expiry=expiry,status='no_data' if f is None else 'downloaded',rows=0 if f is None else len(f))
        with ThreadPoolExecutor(max_workers=3) as pool:
            records=[]
            for i,record in enumerate(pool.map(fetch,tasks),1):
                records.append(record)
                if i%100==0:
                    print(f'Full-chain download {i}/{len(tasks)}',flush=True)
        pd.DataFrame(records).to_csv(args.out/'contract-download-coverage.csv',index=False)
    trades, charges, curves, audit = {m:[] for m in ('next_bar','same_bar_conservative')}, {m:[] for m in ('next_bar','same_bar_conservative')}, {m:[] for m in ('next_bar','same_bar_conservative')}, []
    for index, underlying, target, lot in [('NIFTY','NSE:NIFTY50-INDEX',75.,65),('SENSEX','BSE:SENSEX-INDEX',225.,20)]:
        discovery = json_cache(index+'-expiries.json','history/fno/expired/expiry-dates',dict(symbol=underlying,range_from='2026-08-01',range_to='2026-08-31',date_format='1'))
        spot = candles(underlying,False)
        sessions = sorted(set(spot.index.normalize()))
        for expiry in discovery['data']['expiry_dates']['options']:
            day = pd.Timestamp(expiry,tz='Asia/Kolkata')
            contracts = json_cache(index+'-'+expiry+'-contracts.json','history/fno/expired/underlying-symbols',dict(symbol=underlying,expiry_date=expiry))['data']['contracts']['options']
            mapping = {'CE':{},'PE':{}}
            for symbol in contracts:
                match = re.fullmatch(r'(?:NSE:NIFTY|BSE:SENSEX)(?:\d{2}[A-Z]{3}|\d{2}[1-9OND]\d{2})(\d+)(CE|PE)',symbol)
                if not match:
                    raise ValueError('Unrecognized historical option symbol format')
                mapping[match[2]][int(match[1])] = symbol
            prior = [d for d in sessions if d < day]
            days = ([prior[-1]] if prior else [])+([day] if day in sessions else [])
            for trade_day in days:
                if trade_day.weekday()>3:
                    continue
                for minute in (562,569):
                    entry = trade_day+pd.Timedelta(minutes=minute)
                    signal = entry-pd.Timedelta(minutes=1)
                    print(f'{index} {entry}: selecting premiums',flush=True)
                    if signal not in spot.index:
                        audit.append(dict(index=index,entry=entry,status='missing_spot_signal'))
                        continue
                    spot_price = spot.loc[signal,'close']
                    selected = {}
                    for side in ('CE','PE'):
                        strikes = sorted(mapping[side]) if args.exhaustive else sorted(k for k in mapping[side] if spot_price*.95<=k<=spot_price*1.05)
                        lo, hi, sampled = 0,len(strikes)-1,{}
                        def sample(i):
                            if i not in sampled:
                                symbol = mapping[side][strikes[i]]
                                f = candles(symbol,True,expiry)
                                sampled[i] = (float(f.loc[signal,'close']),symbol,f) if f is not None and signal in f.index else None
                            return sampled[i]
                        while not args.exhaustive and lo<=hi:
                            mid = (lo+hi)//2
                            value = sample(mid)
                            if value is None:
                                # Search toward ATM when far-OTM contracts lack any quotes.
                                if side=='CE':
                                    hi=mid-1
                                else:
                                    lo=mid+1
                                continue
                            if (value[0]>target) == (side=='CE'):
                                lo = mid+1
                            else:
                                hi = mid-1
                        for i in (range(len(strikes)) if args.exhaustive else range(max(0,lo-2),min(len(strikes),lo+3))):
                            sample(i)
                        candidates = [v for v in sampled.values() if v is not None and v[0]>0 and (args.exhaustive or v[2].loc[signal,'volume']*.01>=lot)]
                        if not candidates:
                            break
                        selected[side] = min(candidates,key=lambda v:(abs(v[0]-target),v[1]))
                    if len(selected)!=2:
                        audit.append(dict(index=index,entry=entry,status='no_premium_or_liquidity_match'))
                        continue
                    if any(v[2].loc[signal,'volume']*.01<lot for v in selected.values()):
                        audit.append(dict(index=index,entry=entry,status='nearest_premium_liquidity_rejected'))
                        continue
                    call_strike = next(k for k,v in mapping['CE'].items() if v==selected['CE'][1])
                    put_strike = next(k for k,v in mapping['PE'].items() if v==selected['PE'][1])
                    if (args.geometry=='noninverted' and call_strike<put_strike) or (args.geometry=='strict_strangle' and call_strike<=put_strike):
                        audit.append(dict(index=index,entry=entry,status='inverted_fixed_premium_strikes',CE_strike=call_strike,PE_strike=put_strike))
                        continue
                    try:
                        outputs = {mode:simulate_pair(selected['CE'][2],selected['PE'][2],entry,index,lot,mode=mode,tick=args.tick) for mode in trades}
                    except ValueError as exc:
                        audit.append(dict(index=index,entry=entry,status='execution_dq_rejected',reason=str(exc)))
                        continue
                    audit.append(dict(index=index,entry=entry,status='accepted',CE=selected['CE'][1],PE=selected['PE'][1],CE_signal=selected['CE'][0],PE_signal=selected['PE'][0],
                        geometry='straddle' if call_strike==put_strike else 'strangle' if call_strike>put_strike else 'inverted'))
                    for mode,(t,c,curve,ambiguity) in outputs.items():
                        for row in t:
                            row.update(symbol=selected[row['option_type']][1],expiry=expiry,mode=mode)
                        trades[mode].extend(t)
                        charges[mode].extend(dict(row,index=index,entry=entry,mode=mode) for row in c)
                        curves[mode].append(curve)
    pd.DataFrame(audit).to_csv(args.out/'data-quality.csv',index=False)
    summaries=[]
    for mode in trades:
        t = pd.DataFrame(trades[mode])
        t.to_csv(args.out/(mode+'-trades.csv'),index=False)
        pd.DataFrame(charges[mode]).to_csv(args.out/(mode+'-charges.csv'),index=False)
        if t.empty:
            summaries.append(dict(policy=mode,status='no_complete_setups'))
            continue
        daily = t.groupby(pd.to_datetime(t.entry_time,utc=True).dt.tz_convert('Asia/Kolkata').dt.strftime('%Y-%m-%d')).pnl.sum()
        daily.to_csv(args.out/(mode+'-daily-pnl.csv'))
        combined = pd.concat([c.pnl.rename(i) for i,c in enumerate(curves[mode])],axis=1,sort=True).sort_index().ffill().fillna(0).sum(axis=1)
        combined.to_csv(args.out/(mode+'-minute-pnl.csv'))
        summaries.append(dict(policy=mode,status='complete_pilot',net_pnl=float(t.pnl.sum()),
            fees=float(t.fees.sum()),trading_days=len(daily),legs=len(t),setups=len(t)//2,
            win_rate_days=float((daily>0).mean()),worst_day=float(daily.min()),best_day=float(daily.max()),
            max_drawdown_rupees=float((combined-combined.cummax().clip(lower=0)).min()),
            mean_day_pnl=float(daily.mean()),margin_verified=False,live_ready=False))
    pd.DataFrame(summaries).to_csv(args.out/'comparison.csv',index=False)
    (args.out/'summary.json').write_text(json.dumps(summaries,indent=2))
    metadata['status']='complete_pilot'
    metadata['data_hashes']={p.name:hashlib.sha256(p.read_bytes()).hexdigest() for p in args.data.iterdir() if p.is_file()}
    (args.out/'metadata.json').write_text(json.dumps(metadata,indent=2))
    print(json.dumps(summaries,indent=2))


if __name__=='__main__':
    main()
