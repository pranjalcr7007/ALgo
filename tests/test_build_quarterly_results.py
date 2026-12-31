from datetime import datetime
import json

import pandas as pd

from nifty_strategy.fundamental_screen import apply_screen, load_quarters
from scripts import build_quarterly_results as b

XML = b'''<x><in-bse-fin:DateOfStartOfReportingPeriod contextRef="OneD">2025-10-01</in-bse-fin:DateOfStartOfReportingPeriod>
<in-bse-fin:DateOfEndOfReportingPeriod contextRef="OneD">2025-12-31</in-bse-fin:DateOfEndOfReportingPeriod>
<in-bse-fin:RevenueFromOperations contextRef="OneD" unitRef="INR" decimals="-7">1000000000</in-bse-fin:RevenueFromOperations>
<in-bse-fin:ProfitLossForPeriod contextRef="OneD" unitRef="INR" decimals="-7">-50000000</in-bse-fin:ProfitLossForPeriod>
<in-bse-fin:RevenueFromOperations contextRef="FourD" unitRef="INR" decimals="-7">9000000000</in-bse-fin:RevenueFromOperations></x>'''


def filing(**change):
    return dict(dict(symbol='AAA', isin='INE1', quarter_end='2025-12-31', published_at=datetime(2026, 1, 20, 19, 5), standalone=True,
                     filing_id='7', url='https://nsearchives.nseindia.in/corporate/xbrl/a.xml'), **change)


def test_reads_the_quarter_not_the_year_to_date():
    row, reason = b.result_from_facts(filing(), b.read_facts(XML))
    assert reason is None
    assert (row['revenue_cr'], row['net_profit_cr'], row['revenue_basis']) == (100, -5, 'sales')
    assert row['published_at'] == '2026-01-20 19:05:00+05:30'


def test_unusable_files_are_left_out_with_a_reason():
    facts = b.read_facts(XML)
    assert b.result_from_facts(filing(), {'_404': 1})[1] == 'file missing'
    assert b.result_from_facts(filing(quarter_end='2025-09-30'), facts)[1] == 'different quarter in file'
    assert b.result_from_facts(filing(), dict(facts, DateOfStartOfReportingPeriod='2025-04-01'))[1] == 'not a three-month period'
    assert b.result_from_facts(filing(), dict(facts, NatureOfReportStandaloneConsolidated='Consolidated'))[1] == 'consolidated file'
    assert b.result_from_facts(filing(), {k: v for k, v in facts.items() if k != 'ProfitLossForPeriod'})[1] == 'figures missing'


def test_listing_uses_the_latest_time_nse_gives_and_only_standalone():
    old = dict(consolidated='Non-Consolidated', period='Quarterly', toDate='31-Dec-2024', seqNumber='1', xbrl='x/a.xml',
               broadCastDate='16-Jan-2025 20:20:21', exchdisstime='16-Jan-2025 20:20:54')
    new = dict(consolidated='Standalone', qe_Date='31-DEC-2025', seq_Id='2', xbrl='x/b.xml', broadcast_Date=None,
               revised_Date='10-FEB-2026 13:20:17', creation_Date='10-Feb-2026 13:20:52')
    listing = dict(legacy=[old, dict(old, consolidated='Consolidated')], integrated=dict(data=[new, dict(new, consolidated='Consolidated')]))
    rows = [r for r in b.listed_filings(listing, 'AAA', 'INE1') if r['standalone']]
    assert [r['published_at'] for r in rows] == [datetime(2025, 1, 16, 20, 20, 54), datetime(2026, 2, 10, 13, 20, 52)]


def test_update_adds_each_new_filing_once(tmp_path, monkeypatch):
    (tmp_path/'listings').mkdir()
    (tmp_path/'listings/AAA.json').write_text(json.dumps(dict(legacy=[], integrated=dict(data=[dict(symbol='AAA', seq_Id='1')]))))
    rows = [dict(symbol='AAA', seq_Id='2'), dict(symbol='AAA', seq_Id='1'), dict(symbol='ZZZ', seq_Id='3')]
    monkeypatch.setattr(b, '_json', lambda url, params: dict(data=rows, totalCount=3))
    assert b.update_listings(tmp_path, datetime(2026, 1, 1), ['AAA']) == 1
    assert b.update_listings(tmp_path, datetime(2026, 1, 1), ['AAA']) == 0


def test_results_count_only_after_they_are_published(tmp_path):
    ends = pd.to_datetime(['2024-12-31', '2025-03-31', '2025-06-30', '2025-09-30', '2025-12-31'])
    frame = pd.DataFrame(dict(isin='INE1', symbol='AAA', quarter_end=ends.strftime('%Y-%m-%d'),
        published_at=[(e + pd.Timedelta(days=20)).strftime('%Y-%m-%d 19:05:00+05:30') for e in ends], filing_id=range(5),
        statement_scope='Non-Consolidated', revenue_cr=[100, 100, 100, 100, 90], revenue_basis='sales', net_profit_cr=[5, 5, 5, 5, 6],
        eps_inr=1, source_url='x', figure_source='filing', date_source='nse'), columns=b.COLUMNS)
    b.write_csv(frame, tmp_path/'q.csv')
    when = pd.DatetimeIndex(['2026-01-20 15:15', '2026-01-21 09:30'], tz='Asia/Kolkata')
    result = apply_screen(pd.DataFrame(dict(close=100., buy=True), index=when), pd.DataFrame(), load_quarters(tmp_path/'q.csv'), 'profit_growth')
    assert result.buy.tolist() == [True, False]


def quarter(end, revenue, profit, published):
    return dict(symbol='AAA', isin='INE1', quarter_end=end, published_at=published, filing_id='1', statement_scope='Non-Consolidated',
                revenue_cr=revenue, revenue_basis='sales', net_profit_cr=profit, eps_inr=1, source_url='x/2.xml', figure_source='filing', date_source='nse')


def test_a_missing_quarter_comes_from_the_year_to_date_column():
    rows = [quarter('2022-09-30', 120, 12, '2022-10-20 20:00:00+05:30')]
    facts = {'YTD:DateOfStartOfReportingPeriod': '2022-04-01', 'YTD:DateOfEndOfReportingPeriod': '2022-09-30',
             'YTD:RevenueFromOperations': '2200000000', 'YTD:ProfitLossForPeriod': '200000000'}
    group = filing(quarter_end='2022-06-30', standalone=False, published_at=datetime(2022, 7, 26, 18, 44, 7))
    row, = b.year_sum_rows(rows, [group], lambda url: facts)
    assert (row['quarter_end'], row['revenue_cr'], row['net_profit_cr'], row['published_at']) == ('2022-06-30', 100, 8, '2022-07-26 18:44:07+05:30')
    row, = b.year_sum_rows(rows, [], lambda url: facts)
    assert row['published_at'] == '2022-10-20 20:00:00+05:30'
    assert b.year_sum_rows(rows, [], lambda url: dict(facts, **{'YTD:RevenueFromOperations': '1200000000'})) == []


def test_screener_fills_gaps_only_where_its_sales_agree():
    screen = [dict(quarter_end=e, sales=v, net_profit=5, eps=1) for e, v in (('2025-06-30', 100), ('2025-09-30', 110))]
    listed = [filing(quarter_end='2025-09-30', published_at=datetime(2025, 10, 30, 18, 0))]
    agree = b.screener_rows('AAA', 'INE1', [quarter('2025-06-30', 100.4, 5, 'x')], listed, screen)
    assert [(r['quarter_end'], r['published_at'], r['date_source']) for r in agree] == [('2025-09-30', '2025-10-30 18:00:00+05:30', 'nse')]
    assert b.screener_rows('AAA', 'INE1', [quarter('2025-06-30', 140, 5, 'x')], listed, screen) == []
    insurer = b.screener_rows('AAA', 'INE1', [], [], screen)
    assert [r['published_at'][:10] for r in insurer] == ['2025-08-29', '2025-11-29'] and insurer[0]['date_source'] == 'estimated'


def test_latest_quarter_waits_sixty_days():
    assert b.latest_quarter(pd.Timestamp('2026-11-28')) == '2026-06-30'
    assert b.latest_quarter(pd.Timestamp('2026-11-30')) == '2026-09-30'


def test_a_filing_in_the_wrong_unit_is_scaled_but_a_split_is_not():
    ends = [e.strftime('%Y-%m-%d') for e in pd.date_range('2022-03-31', periods=7, freq='QE-DEC')]
    rows = [dict(quarter(e, 100 + i, 10, e + ' 20:00:00+05:30'), source_url=e) for i, e in enumerate(ends)]
    rows[3].update(revenue_cr=1.03, net_profit_cr=.1)
    rows[5].update(eps_inr=.1)                              # ten-for-one split: sales unchanged
    assert b.fix_units(rows) == {ends[3]: -2}
    assert (rows[3]['revenue_cr'], rows[3]['net_profit_cr'], rows[3]['figure_source']) == (103, 10, 'filing_units_fixed')
    assert rows[5]['revenue_cr'] == 105
