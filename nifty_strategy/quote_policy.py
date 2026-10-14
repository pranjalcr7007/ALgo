"""Explicit handling of unavailable broker circuit limits; never invents bands."""
from .execution import decimal

BOUNDED_LIMIT_POLICY = 'broker_enforced_limit_only'


def book_values(quote):
    bid,ask=decimal(quote['bid']),decimal(quote['ask'])
    if not 0<bid<=ask:
        raise ValueError('Valid executable bid/ask required')
    low,high=quote.get('band_low'),quote.get('band_high')
    if low is None and high is None:
        if (quote.get('price_band_policy')!=BOUNDED_LIMIT_POLICY
                or quote.get('price_band_status')!='not_provided_by_broker'
                or quote.get('quote_source')!='rupeezy_full_websocket'):
            raise ValueError('Explicit broker-enforced missing-band policy required')
        tick=decimal(quote['tick_inr'])
        if tick<=0 or bid%tick or ask%tick:
            raise ValueError('Executable book must match reviewed tick grid')
        for key in ('bid_quantity','ask_quantity','cumulative_volume'):
            value=quote[key]
            if type(value) is not int or value<0 or (key!='cumulative_volume' and value==0):
                raise ValueError('Executable depth and observed volume required')
        return None,bid,ask,None
    if low is None or high is None:
        raise ValueError('Partial circuit limits are invalid')
    low,high=decimal(low),decimal(high)
    if not 0<low<=bid<=ask<=high:
        raise ValueError('Reviewed current book and price bands required')
    return low,bid,ask,high


def check_regular_limit(request,quote,spec):
    low,bid,ask,high=book_values(quote)
    price=decimal(request['price'])
    tick=decimal(spec['tick_inr'])
    if tick<=0 or price<=0 or price%tick:
        raise ValueError('Positive tick-aligned limit required')
    if low is not None:
        if not low<=price<=high:
            raise ValueError('Order limit outside current price bands')
        return
    if (request.get('variety')!='RL' or decimal(request.get('trigger_price',0))!=0
            or request.get('transaction_type') not in {'BUY','SELL'}):
        raise ValueError('Missing circuit limits permit ordinary limit orders only')
    if not bid<=price<=ask:
        raise ValueError('Missing-band order limit must stay inside the fresh bid/ask envelope')


def check_protective_limits(request,spec):
    tick=decimal(spec['tick_inr'])
    if tick<=0:
        raise ValueError('Positive protection tick required')
    for kind in ('stoploss','profit'):
        leg=request[kind]
        price,trigger=decimal(leg['price']),decimal(leg['trigger_price'])
        if leg.get('variety')!='RL' or min(price,trigger)<=0 or price%tick or trigger%tick:
            raise ValueError('Protective GTT legs must remain positive tick-aligned limits')
