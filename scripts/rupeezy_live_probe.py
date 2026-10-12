"""Bounded read-only broker schema checks; never certifies real execution."""
import argparse
from datetime import datetime
import json
from pathlib import Path
import sys
from zoneinfo import ZoneInfo

import pandas as pd

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))
from nifty_strategy.rupeezy_readonly import BrokerCheckError,RupeezyReadOnly,load_settings
from scripts.rupeezy_preflight import private_json


def shape(value):
    if isinstance(value,dict):
        return dict(type='object',fields=sorted(value))
    if isinstance(value,list):
        return dict(type='array',rows=len(value),fields=sorted({str(k) for row in value if isinstance(row,dict) for k in row}))
    return dict(type=type(value).__name__)


def probe(client,master,*,start,end):
    result=dict(broker_mutations_sent=0,production_certified=False,checks={})
    for name,path in [('funds','/user/funds'),('positions','/trading/portfolio/positions'),
            ('holdings','/trading/portfolio/holdings'),('orders','/trading/orders'),
            ('trades','/trading/trades'),('protection','/trading/orders/gtt'),
            ('equity_report','/reports/trades/EQUITY'),('mtf_report','/reports/trades/MTF'),
            ('interest_report','/reports/mtf_interest'),('charges_report','/reports/turnover/summary/EQUITY')]:
        try:
            body=client.request('GET',path,params=dict(from_date=start,to_date=end) if name.endswith('_report') else None)
            value=body.get('data',body.get('orders',body.get('trades',body)))
            result['checks'][name]=dict(status='read_returned',**shape(value),
                evidence_for_financial_completeness=False)
        except BrokerCheckError as error:
            result['checks'][name]=dict(status='unavailable',reason=str(error))
    selections={}
    for symbol in ['RELIANCE','NIFTYBEES']:
        match=master.loc[master.symbol.eq(symbol)&master.exchange.eq('NSE_EQ')&master.series.eq('EQ')]
        if len(match)==1:
            selections[symbol]=match.iloc[0]
    if selections:
        try:
            body=client.request('GET','/data/quotes',params=[('mode','full')]+[
                ('q','NSE_EQ-'+str(row.token)) for row in selections.values()])
            quotes=body.get('data')
            if not isinstance(quotes,dict):
                raise BrokerCheckError('quote_shape_unverified')
            rows=[]
            for symbol,spec in selections.items():
                quote=quotes.get('NSE_EQ-'+str(spec.token),{})
                rows.append(dict(symbol=symbol,raw_master_tick=str(spec.tick),tick_inr_verified=False,
                    quote_fields=sorted(quote),price_band_scale_verified=False,
                    **{k:quote.get(k) for k in ['last_trade_price','last_update_time','dpr_low','dpr_high','volume']},
                    depth_shape=shape(quote.get('depth'))))
            result['checks']['quotes']=dict(status='schema_observed_not_execution_verified',samples=rows)
        except BrokerCheckError as error:
            result['checks']['quotes']=dict(status='unavailable',reason=str(error))
    result['remaining_certifications']=['Cash and actual loan principal reconciliation',
        'Contract-note taxes and financing charges','Current instrument tick and price-band units',
        'Active partial-fill protection and triggered-child ownership','Whole-universe market-hours forward run']
    return result


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--credentials-file',type=Path,default=ROOT/'runtime/rupeezy/login.local.json')
    parser.add_argument('--session-file',type=Path,default=ROOT/'runtime/rupeezy/session.local.json')
    parser.add_argument('--master',type=Path,default=ROOT/'data/external/rupeezy-2026-10-08/master.csv')
    args=parser.parse_args()
    now=datetime.now(ZoneInfo('Asia/Kolkata'))
    folder=ROOT/'runtime/rupeezy/live-probe'/now.strftime('%Y%m%d-%H%M%S-%f')
    folder.mkdir(parents=True,mode=0o700)
    client=None
    try:
        app,secret,_=load_settings(args.credentials_file)
        client=RupeezyReadOnly(secret)
        client.restore_session(args.session_file,app)
        report=probe(client,pd.read_csv(args.master,dtype=str),start=now.date().replace(day=1).isoformat(),end=now.date().isoformat())
    except (BrokerCheckError,OSError,ValueError,KeyError,TypeError):
        report=dict(status='read_only_probe_stopped',reason='private_session_or_schema_validation_failed',broker_mutations_sent=0)
    finally:
        if client:
            client.close()
    report['as_of']=now.isoformat()
    private_json(folder/'summary.json',report)
    print(json.dumps(dict(report=str(folder/'summary.json'),broker_mutations_sent=0,
        checks={name:row['status'] for name,row in report.get('checks',{}).items()}),indent=2))
    return 0 if report.get('checks') else 2


if __name__=='__main__':
    raise SystemExit(main())
