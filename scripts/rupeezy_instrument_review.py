"""Cross-check public instrument identities/ticks without enabling order routing."""
import argparse
from decimal import Decimal
import hashlib
import json
from pathlib import Path
import sys
import pandas as pd
import requests

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))
from nifty_strategy.canonical import UNIVERSE
from nifty_strategy.etf_rotation import UNIVERSE as ETFS
from nifty_strategy.live_market_data import atomic_json,LIVE_CACHE_RESERVE_BYTES
from nifty_strategy.rupeezy_marketdata import ensure_space
from scripts.rupeezy_live_data import select_instruments


def cross_check(row,kite):
    matches=kite.loc[kite.exchange.eq('NSE')&kite.instrument_type.eq('EQ')&
        kite.tradingsymbol.eq(row.symbol)&kite.exchange_token.eq(str(row.token))]
    item=dict(symbol=row.symbol,token=int(row.token),isin=row.isin_code,exchange='NSE_EQ',series='EQ',
        instrument_name='EQUITIES',lot_size=int(row.lot_size),rupeezy_tick_raw=str(row.tick),
        identity_cross_checked=False,tick_cross_checked=False,tick_inr=None,price_band_scale=None,verified=False)
    if len(matches)==1:
        other=matches.iloc[0]
        item['identity_cross_checked']=int(other.lot_size)==int(row.lot_size)
        tick=Decimal(str(other.tick_size))
        if item['identity_cross_checked'] and tick>0 and Decimal(str(row.tick))/100==tick:
            item.update(tick_cross_checked=True,tick_inr=float(tick),tick_reference='kite_public_instrument_dump')
    return item


def main():
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('--master',required=True,type=Path)
    args=p.parse_args()
    now=pd.Timestamp.now(tz='Asia/Kolkata')
    out=ROOT/'runtime/rupeezy/instrument-review'/now.strftime('%Y%m%d-%H%M%S-%f')
    out.mkdir(parents=True,mode=0o700)
    ensure_space(out,LIVE_CACHE_RESERVE_BYTES)
    r=requests.get('https://api.kite.trade/instruments/NSE',headers={'X-Kite-Version':'3'},timeout=45)
    r.raise_for_status()
    if len(r.content)>25*1024**2:raise ValueError('Oversized public instrument response')
    ensure_space(out,LIVE_CACHE_RESERVE_BYTES+len(r.content))
    reference=out/'kite-nse.csv';reference.write_bytes(r.content);reference.chmod(0o600)
    kite=pd.read_csv(reference,dtype=str)
    config=json.loads((ROOT/'config/rupeezy-production.json').read_text())
    selected,missing=select_instruments(pd.read_csv(args.master,dtype=str),pd.read_csv(UNIVERSE,dtype=str),
        [s for s in ETFS if s not in config['etf_excluded_symbols']])
    records=[cross_check(row,kite) for row in selected.itertuples()]
    result=dict(as_of=now.isoformat(),references={str(path):hashlib.sha256(path.read_bytes()).hexdigest()
        for path in [args.master,reference]},records=records,missing=missing,
        mapped=len(records),identity_cross_checked=sum(r['identity_cross_checked'] for r in records),
        tick_cross_checked=sum(r['tick_cross_checked'] for r in records),
        execution_specs_verified=False,remaining='Daily price-band units/values and current live books still unverified',
        broker_mutations_sent=0)
    atomic_json(out/'summary.json',result)
    print(json.dumps({k:v for k,v in result.items() if k not in ['records','references']}|{'report':str(out/'summary.json')},indent=2))


if __name__=='__main__':main()
