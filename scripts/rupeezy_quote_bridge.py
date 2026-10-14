"""Read-only full websocket books for separately operator-reviewed requests."""
from dataclasses import asdict
import argparse
import json
import os
from pathlib import Path
import sys
import tempfile
import time

import pandas as pd

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))
from nifty_strategy.live_execution import fingerprint
from nifty_strategy.live_market_data import LIVE_CACHE_RESERVE_BYTES
from nifty_strategy.rupeezy_events import quote_from_tick
from nifty_strategy.rupeezy_marketdata import collect_live
from nifty_strategy.rupeezy_readonly import BrokerCheckError,RupeezyReadOnly,load_settings
from nifty_strategy.runtime_supervisor import RuntimeLease
from nifty_strategy.quote_policy import BOUNDED_LIMIT_POLICY,book_values
from scripts.rupeezy_live import private_object


def publish(path,account,quotes,*,now):
    path=Path(path)
    if path.is_symlink():
        raise ValueError('Quote snapshot symlink refused')
    path.parent.mkdir(parents=True,exist_ok=True,mode=0o700)
    fd,name=tempfile.mkstemp(prefix='.quotes-',dir=path.parent)
    try:
        with os.fdopen(fd,'w') as stream:
            os.fchmod(stream.fileno(),0o600)
            json.dump(dict(source='rupeezy_full_websocket',account=account,as_of=now,quotes=quotes),stream,allow_nan=False)
            stream.flush()
        os.replace(name,path)
    finally:
        Path(name).unlink(missing_ok=True)


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--symbols',nargs='+',help='Defaults to all prepared stock and ETF specifications')
    parser.add_argument('--duration',type=int,default=300)
    parser.add_argument('--review',type=Path,default=ROOT/'runtime/rupeezy/live/review.local.json')
    parser.add_argument('--credentials-file',type=Path,default=ROOT/'runtime/rupeezy/login.local.json')
    parser.add_argument('--session-file',type=Path,default=ROOT/'runtime/rupeezy/session.local.json')
    parser.add_argument('--master',type=Path,default=ROOT/'runtime/rupeezy/instrument-specs/master.csv')
    args=parser.parse_args()
    if not 1<=args.duration<=21600 or (args.symbols is not None and not 1<=len(set(args.symbols))<=1000):
        parser.error('At most 1,000 symbols and six supervised hours per run')
    client=None
    try:
        review=private_object(args.review)
        allow_missing_bands=review.get('missing_price_bands_policy')==BOUNDED_LIMIT_POLICY
        quote_path=Path(review['quote_file'])
        if quote_path.is_symlink() or not quote_path.resolve().is_relative_to(ROOT/'runtime/rupeezy/quote-bridge'):
            raise ValueError('Isolated private quote snapshot required')
        specs=private_object(review['instrument_file'])
        symbols=sorted(set(args.symbols) if args.symbols else specs)
        if not 1<=len(symbols)<=1000:raise ValueError('One to 1000 mapped symbols required')
        master=pd.read_csv(args.master,dtype=str)
        selected=[]
        for symbol in symbols:
            spec=specs[symbol]
            rows=master.loc[master.symbol.eq(symbol)&master.exchange.eq('NSE_EQ')&master.series.eq('EQ')&
                master.instrument_name.eq('EQUITIES')]
            if (len(rows)!=1 or spec.get('verified') is not True or spec.get('exchange')!='NSE_EQ'
                    or spec.get('series')!='EQ' or spec.get('instrument_name')!='EQUITIES'
                    or int(rows.iloc[0].token)!=spec['token'] or rows.iloc[0].isin_code!=spec['isin']
                    or int(rows.iloc[0].lot_size)!=spec['lot_size'] or not spec.get('price_band_scale')):
                raise ValueError('Current master and independently reviewed quote units required')
            selected.append(rows.iloc[0])
        instruments=pd.DataFrame(selected)
        tickers=dict(zip(instruments.ticker,instruments.symbol))
        app,secret,_=load_settings(args.credentials_file)
        client=RupeezyReadOnly(secret)
        client.restore_session(args.session_file,app)
        account=fingerprint(client)
        root=ROOT/'runtime/rupeezy/quote-bridge'
        out=root/pd.Timestamp.now(tz='Asia/Kolkata').strftime('%Y%m%d-%H%M%S-%f')
        out.mkdir(parents=True,mode=0o700)
        quotes={}
        rejected=dict(missing_price_bands=0,invalid_book=0,stale_quote=0)
        fallback_ticks=0
        last_write=0
        with RuntimeLease(root,'live-shadow') as lease:
            lease.update(status='observing')
            def consume(row):
                nonlocal last_write,fallback_ticks
                symbol=tickers[row['ticker']]
                spec=specs[symbol]
                now=pd.Timestamp.now(tz='Asia/Kolkata')
                if not allow_missing_bands and (not row.get('dpr_low') or not row.get('dpr_high')):
                    rejected['missing_price_bands']+=1
                    return
                try:
                    book=quote_from_tick(row,symbol,price_band_scale=spec['price_band_scale'],
                        allow_missing_price_bands=allow_missing_bands)
                    book.validate(allow_missing_price_bands=allow_missing_bands)
                    if not 0<=(now-pd.Timestamp(book.updated_at)).total_seconds()<=2:
                        rejected['stale_quote']+=1
                        return
                except (ValueError,KeyError,TypeError):
                    rejected['invalid_book']+=1
                    return
                quote=dict(asdict(book),as_of=book.updated_at,token=spec['token'],exchange=spec['exchange'],
                    tick_inr=spec['tick_inr'],price_band_scale=spec['price_band_scale'],ask_quantity=book.ask_quantity,
                    quote_source='rupeezy_full_websocket',
                    price_band_status='not_provided_by_broker' if book.band_low is None else 'broker_provided',
                    price_band_policy=BOUNDED_LIMIT_POLICY if book.band_low is None else 'broker_provided')
                try:book_values(quote)
                except (ValueError,KeyError,TypeError):
                    rejected['invalid_book']+=1
                    return
                if book.band_low is None:fallback_ticks+=1
                quotes[symbol]=quote
                if time.monotonic()-last_write>=.1:
                    publish(review['quote_file'],account,quotes,now=now.isoformat())
                    last_write=time.monotonic()
                    lease.update(last_valid_quote_at=book.updated_at)
            result=collect_live(client,instruments,out,args.duration,out/'master.csv',consumer=consume,
                reserve_bytes=LIVE_CACHE_RESERVE_BYTES)
        status=result['status'] if quotes else 'no_executable_quotes'
        print(json.dumps(dict(status=status,feed_status=result['status'],
            failure_category=result.get('failure_category'),rejected_ticks=rejected,
            broker_mutations_sent=0,quotes=len(quotes),
            bounded_limit_fallback_ticks=fallback_ticks,
            snapshot=review['quote_file'],duration_seconds=args.duration),indent=2))
        return 0 if quotes and result['status'] in {'captured','captured_shutdown_unconfirmed'} else 2
    except (BrokerCheckError,ValueError,OSError,KeyError,TypeError):
        print('Read-only quote bridge stopped: private inputs, reviewed units or broker schema unavailable. No orders sent.')
        return 2
    finally:
        if client:
            client.close()


if __name__=='__main__':
    raise SystemExit(main())
