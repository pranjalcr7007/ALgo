"""Accounting attribution for the legacy versus Zerodha QA stretch replays."""
import json
from pathlib import Path

import pandas as pd


def main():
    root = Path('reports')
    aroot = root/'qa-stretch-2atr-4x-rate14-2023-2026-v1'
    broot = root/'qa-stretch-2atr-zerodha-2023-2026-v1'
    a, b = pd.read_csv(aroot/'trades.csv'), pd.read_csv(broot/'trades.csv')
    sa, sb = json.loads((aroot/'summary.json').read_text()), json.loads((broot/'summary.json').read_text())
    keys = ['strategy', 'symbol', 'entry_time']
    matched = a.merge(b, on=keys, how='outer', suffixes=('_legacy', '_zerodha'), indicator=True, validate='one_to_one')
    common = matched.loc[matched._merge.eq('both')].copy()
    ua = common.pnl_legacy/common.quantity_legacy
    ub = common.pnl_zerodha/common.quantity_zerodha
    common['size_component'] = (common.quantity_legacy-common.quantity_zerodha)*(ua+ub)/2
    common['unit_outcome_component'] = (ua-ub)*(common.quantity_legacy+common.quantity_zerodha)/2
    common['pnl_difference'] = common.pnl_legacy-common.pnl_zerodha
    onlya, onlyb = matched.loc[matched._merge.eq('left_only')], matched.loc[matched._merge.eq('right_only')]
    bysymbol = a.groupby(['strategy', 'symbol']).agg(legacy_pnl=('pnl','sum'), legacy_trades=('pnl','size')).join(
        b.groupby(['strategy','symbol']).agg(zerodha_pnl=('pnl','sum'), zerodha_trades=('pnl','size')), how='outer').fillna(0)
    bysymbol['pnl_difference'] = bysymbol.legacy_pnl-bysymbol.zerodha_pnl
    attribution = dict(final_equity_difference=sa['final_equity']-sb['final_equity'],
        closed_trading_pnl_difference=a.pnl.sum()-b.pnl.sum(),
        interest_advantage_zerodha=sa['interest_paid']-sb['interest_paid'],
        open_pnl_difference=sa['open_unrealized_pnl']-sb['open_unrealized_pnl'],
        common_entries=len(common), legacy_only_entries=len(onlya), zerodha_only_entries=len(onlyb),
        matched_pnl_difference=common.pnl_difference.sum(),
        matched_size_component=common.size_component.sum(), matched_unit_outcome_component=common.unit_outcome_component.sum(),
        legacy_only_pnl=onlya.pnl_legacy.sum(), zerodha_only_pnl=onlyb.pnl_zerodha.sum(),
        matched_changed_exit=int(common.exit_time_legacy.ne(common.exit_time_zerodha).sum()))
    check = (attribution['matched_pnl_difference']+attribution['legacy_only_pnl']-attribution['zerodha_only_pnl'])
    assert abs(check-attribution['closed_trading_pnl_difference']) < .001
    assert abs(check-attribution['interest_advantage_zerodha']+attribution['open_pnl_difference']-attribution['final_equity_difference']) < .001
    dest = broot/'trade-comparison'
    dest.mkdir(exist_ok=True)
    (dest/'attribution.json').write_text(json.dumps(attribution, indent=2))
    common.sort_values('pnl_difference', ascending=False).to_csv(dest/'matched-trades.csv', index=False)
    matched.loc[matched._merge.ne('both')].to_csv(dest/'unmatched-trades.csv', index=False)
    bysymbol.sort_values('pnl_difference', ascending=False).to_csv(dest/'symbol-attribution.csv')
    print(json.dumps(attribution, indent=2))
    print('\nLargest symbol contributions:\n', bysymbol.sort_values('pnl_difference', ascending=False).head(15).to_string())
    columns = keys+['quantity_legacy','quantity_zerodha','exit_reason_legacy','exit_reason_zerodha','pnl_legacy','pnl_zerodha','size_component','unit_outcome_component']
    print('\nLargest matched differences:\n', common.sort_values('pnl_difference',ascending=False)[columns].head(12).to_string(index=False))
    for label, data in [('Legacy',a), ('Zerodha',b)]:
        print('\n',label,'exit reasons:\n',data.groupby(['strategy','exit_reason']).agg(trades=('pnl','size'),pnl=('pnl','sum')).to_string())
    print('\nLegacy-only biggest trades:\n',onlya.sort_values('pnl_legacy',ascending=False)[keys+['quantity_legacy','pnl_legacy','exit_reason_legacy']].head(10).to_string(index=False))


if __name__ == '__main__':
    main()
