"""Explicit-denominator budgets and illustrative European-put delta estimates."""
import math


def put_model(spot, strike, years, volatility, rate=.06):
    if min(spot, strike, years, volatility) <= 0:
        raise ValueError('Positive model inputs required')
    normal = lambda z: .5 * (1 + math.erf(z / math.sqrt(2)))
    d1 = (math.log(spot / strike) + (rate + volatility**2 / 2) * years) / (volatility * math.sqrt(years))
    d2 = d1 - volatility * math.sqrt(years)
    return strike * math.exp(-rate * years) * normal(-d2) - spot * normal(-d1), normal(d1) - 1


def implied_delta(spot, strike, years, premium):
    """Infer IV from a prior close, assuming 6% rate and zero dividend yield."""
    lower, upper = .005, 3.
    if not put_model(spot, strike, years, lower)[0] <= premium <= put_model(spot, strike, years, upper)[0]:
        raise ValueError('Premium outside assumed model bounds')
    for _ in range(55):
        middle = (lower + upper) / 2
        if put_model(spot, strike, years, middle)[0] < premium:
            lower = middle
        else:
            upper = middle
    iv = (lower + upper) / 2
    return iv, abs(put_model(spot, strike, years, iv)[1])


def funded_lots(cash, budget, exposure, spot, lot, premium, volume, delta, coverage, slippage=.02,
                notional_multiple=1.):
    if not 0 < delta <= 1 or not 0 < coverage <= 1:
        raise ValueError('Invalid delta or coverage fraction')
    debit = premium * (1+slippage) * lot * 1.0012 + 20
    desired = math.ceil(coverage * exposure / (delta * spot * lot))
    # Both delta and nominal caps apply; a low-delta tail put is not risk-free.
    return max(0, min(desired, math.floor(notional_multiple * exposure / (spot * lot)),
                      math.floor(exposure / (delta * spot * lot)),
                      math.floor(min(cash, budget) / (debit + 20)),
                      math.floor(volume * .01 / lot)))


def partial_lots(lots, fraction):
    if not 0 < fraction <= 1 or lots < 1:
        raise ValueError('Invalid partial sale')
    return lots if fraction == 1 else math.floor(lots * fraction)
