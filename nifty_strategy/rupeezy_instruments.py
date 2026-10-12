"""Cash-order specifications from the broker master and a tick-unit reference."""
from decimal import Decimal
import re

import pandas as pd


def build_specs(master,stocks,etfs,tick_reference,*,as_of,master_sha256,fee_reserve=500):
    required={'symbol','exchange','instrument_name','series','isin_code','token','tick','lot_size','ticker'}
    if not required<=set(master):raise ValueError('Incomplete Rupeezy instrument master')
    if not {'symbol','isin'}<=set(stocks):raise ValueError('Stock symbols and ISINs required')
    if fee_reserve<=0:raise ValueError('Positive fee reserve required')
    expected=dict(zip(stocks.symbol,stocks['isin']))
    expected.update({s:expected.get(s) for s in etfs})
    cash=master.loc[master.exchange.eq('NSE_EQ')&master.instrument_name.eq('EQUITIES')&master.series.eq('EQ')]
    specs,omissions={},[]
    for symbol,isin in sorted(expected.items()):
        try:
            rows=cash.loc[cash.symbol.eq(symbol)]
            if isin and pd.notna(isin):rows=rows.loc[rows.isin_code.eq(isin)]
            if len(rows)!=1:raise ValueError('missing_or_ambiguous_EQ_identity')
            row=rows.iloc[0]
            if not re.fullmatch(r'[A-Z]{2}[A-Z0-9]{10}',str(row.isin_code)):
                raise ValueError('missing_ISIN')
            token,lot=int(row.token),int(row.lot_size)
            if token<=0 or lot<=0:raise ValueError('invalid_token_or_lot')
            reference=tick_reference.loc[tick_reference.exchange.eq('NSE')&
                tick_reference.instrument_type.eq('EQ')&tick_reference.tradingsymbol.eq(symbol)&
                tick_reference.exchange_token.eq(str(token))]
            if len(reference)!=1:raise ValueError('tick_unit_reference_unavailable')
            other=reference.iloc[0]
            tick=Decimal(str(row.tick))/100
            if tick<=0 or tick!=Decimal(str(other.tick_size)) or lot!=int(other.lot_size):
                raise ValueError('tick_units_or_lot_disagree')
            specs[symbol]=dict(symbol=symbol,broker_symbol=symbol,ticker=row.ticker,
                exchange='NSE_EQ',token=token,series='EQ',instrument_name='EQUITIES',
                isin=row.isin_code,lot_size=lot,tick_inr=float(tick),price_band_scale=.01,
                fee_reserve_inr=fee_reserve,verified=True,as_of=as_of,
                source='rupeezy_master',master_sha256=master_sha256,
                tick_reference='kite_public_instrument_dump',
                price_band_reference='rupeezy_NSE_EQ_quote_paise_encoding')
        except (ValueError,TypeError,KeyError) as exc:
            omissions.append(dict(symbol=symbol,reason=str(exc)))
    # A token cannot represent two separately sized holdings.
    tokens={}
    for symbol,spec in list(specs.items()):
        identity=(spec['exchange'],spec['token'])
        if identity in tokens:
            omissions.append(dict(symbol=symbol,reason='duplicate_broker_identity'))
            del specs[symbol]
        else:tokens[identity]=symbol
    return specs,omissions
