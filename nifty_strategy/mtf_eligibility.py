"""Validate a supplied current MTF snapshot; never infer historical approval."""
import numpy as np
import pandas as pd


def etf_margin_snapshot(path, symbols, strategy_leverage=4.):
    source = pd.read_csv(path, dtype={'tradingsymbol': str, 'isin': str})
    required = {'tradingsymbol', 'isin', 'category', 'margin', 'leverage'}
    if not required <= set(source.columns):
        raise ValueError('Missing MTF snapshot columns')
    if source[list(required)].isna().any().any() or source.tradingsymbol.duplicated().any():
        raise ValueError('Missing or duplicate MTF snapshot records')
    for name in ('margin', 'leverage'):
        source[name] = pd.to_numeric(source[name], errors='raise')
    if (not np.isfinite(source[['margin', 'leverage']]).all().all() or
            not source.margin.between(0, 100, inclusive='right').all() or
            not source.leverage.ge(1).all()):
        raise ValueError('Invalid MTF margin/leverage')
    if (np.abs((100/source.margin).round(2)-source.leverage) > .011).any():
        raise ValueError('MTF leverage inconsistent with margin percentage')
    matched = pd.DataFrame({'symbol': list(symbols)}).merge(source, left_on='symbol', right_on='tradingsymbol', how='left', validate='one_to_one')
    matched['approved_in_supplied_snapshot'] = matched.margin.notna()
    if matched.loc[matched.approved_in_supplied_snapshot, 'category'].ne('etf').any():
        raise ValueError('ETF symbol matched a non-ETF approval')
    matched['effective_margin_fraction'] = matched.margin.fillna(100).div(100).clip(lower=1/strategy_leverage)
    matched['effective_max_leverage'] = 1/matched.effective_margin_fraction
    matched['funding_policy'] = np.where(matched.approved_in_supplied_snapshot, 'approved_margin_capped_at_strategy_limit', 'cash_only_unmatched')
    return dict(zip(matched.symbol, matched.effective_margin_fraction)), matched
