"""Append full audited ledgers to narrative and create a self-contained HTML copy."""
from pathlib import Path
import pandas as pd
import json, html, re, ast, hashlib, zipfile, os
BASE=Path(__file__).resolve().parents[1]
QA=BASE/'ETF_Momentum_Output/QA'
report=QA/'ETF_Momentum_Test_1_QA_Report.md'
text=report.read_text()
marker='\n## Appendix A — Evidence inventory'
text=text.split(marker)[0]
meta=json.loads((QA/'audit_manifest.json').read_text())
checks=pd.read_csv(QA/'verification_checks.csv')
frames={p.stem:pd.read_csv(p) for p in QA.glob('*.csv')}

def value(v):
    if pd.isna(v):return '—'
    if isinstance(v,float):
        if v.is_integer():return f'{v:,.0f}'
        return f'{v:,.6f}'.rstrip('0').rstrip('.')
    return str(v).replace('|','\\|').replace('\n',' ')
def table(frame,rename=None):
    frame=frame.copy()
    if rename:frame=frame.rename(columns=rename)
    if frame.empty:return '_No rows._\n'
    headers=list(frame.columns)
    rows=['| '+' | '.join(headers)+' |','| '+' | '.join('---' for _ in headers)+' |']
    rows+=['| '+' | '.join(value(v) for v in row)+' |' for row in frame.itertuples(index=False,name=None)]
    return '\n'.join(rows)+'\n'
def link(name):return f'[{name}]({QA/name})'

parts=[text]
parts.append('\n## Appendix A — Evidence inventory\n')
evidence=[
('rebalance_ledger.csv','68 dates; original monthly fields plus pre-interest cash, interest days, credited interest, sell proceeds, buy cost, sizing value, target allocation, eligible count and target list.'),
('entry_ledger.csv','107 episodes; entry ID, rank, score, DMA, observed price date, desired/affordable/actual quantity, cost, cash restriction and cash before/after.'),
('exit_ledger.csv','101 closed trades; all original 16 trade-record fields, independently reconstructed.'),
('decision_ledger.csv','Every existing-position exit/hold check and every top-six entry/held/skip check; simultaneous exit flags, thresholds, ranks, DMA and cash calculation fields.'),
('holding_snapshots.csv','Every post-trade monthly position; ID, quantity, entry details, close/source date, value, weight, stored peak, stops and DMA.'),
('momentum_components.csv','All 1,939 eligible ETF/date observations; source close/date, history length, four percentage-return components, weighted score, rank, DMA, top-six and held flags.'),
('daily_equity.csv','All 1,404 benchmark-observed dates; portfolio, cash, benchmark-equivalent value and strategy/benchmark drawdown.'),
('daily_holding_marks.csv','Every held ETF on each valuation date; episode ID, quantity, source-price date/age, close and marked value.'),
('final_positions.csv','Six final open episodes including reconstructed original entry IDs, valuation, cost, PnL and holding days.'),
('universe_coverage.csv','All 54 ETFs plus benchmark; identities, row counts, observed endpoints, 262nd observation, first eligible rebalance and calendar-gap counts.'),
('calendar_gaps.csv','All index/ETF observed-session discrepancies within each instrument historical span; warmup included.'),
('raw_ohlcv_checks.csv','Per-instrument duplicates, finiteness, positivity, OHLC bounds and zero-volume row counts.'),
('fill_liquidity_diagnostics.csv','208 simulated fills; daily reported volume and quantity/full-day-volume ratio when volume is positive.'),
('trade_path_diagnostics.csv','107 episodes; daily-close MAE/MFE, daily versus stored monthly peak, observed hard-stop/trail breach dates and counts. These do not change actual trades.'),
('same_day_reentries.csv','One SILVERBEES stop/re-entry case.'),
('annual_returns.csv','Strategy and benchmark calendar-year endpoint returns and exact first/last mark dates.'),
('verification_checks.csv',f'{len(checks)} reproducibility/preservation checks; all pass.'),
('audit_manifest.json','Input/artifact SHA-256 fingerprints, audit environment versions, original result hashes and audit statistics. No credentials.'),
('audit_context.json','Non-secret context used to generate the narrative.'),
('Original_User_Prompt.txt','Original pasted user specification, retained verbatim.'),
]
parts.append(table(pd.DataFrame([{'Evidence file':link(name),'Contents':desc} for name,desc in evidence])))
parts.append('\nCSV floats are exported with 12 significant digits for review; raw cache CSVs and the original workbook retain their own precision. The recorded numeric comparisons occur before CSV formatting. Pandas date-only columns use YYYY-MM-DD. “—” in this narrative means absent/not applicable, not zero.\n')
parts.append('\n## Appendix B — Environment, source map and complete summary\n')
parts.append(table(pd.DataFrame([{'Package':'Python','Version':meta['python']}]+[{'Package':k,'Version':v} for k,v in meta['packages'].items()])))
tree=ast.parse((BASE/'ETF_Momentum_Test_1.py').read_text())
parts.append(table(pd.DataFrame([{'Function':n.name,'Source line':n.lineno,'Source':f'[{n.name}]({BASE/"ETF_Momentum_Test_1.py"}:{n.lineno})'} for n in tree.body if isinstance(n,ast.FunctionDef)])))
original=pd.read_excel(BASE/'ETF_Momentum_Output/ETF_Momentum_Test_1_Results.xlsx',sheet_name='Summary')
parts.append(table(original))
parts.append('\nAnnual benchmark returns below are additional QA calculations from the saved index closes, not extra baseline strategy trades.\n')
parts.append(table(frames['annual_returns']))
parts.append('\n## Appendix C — Every instrument and first possible eligibility\n')
parts.append('All observations are confined to 2019-11-28 through 2026-08-31. The first observed date is not claimed to be a verified inception date. A globally loaded symbol may have no eligible rebalance when it reaches 262 observations only after the final rebalance.\n')
parts.append(table(frames['universe_coverage']))
master=pd.read_csv(BASE/'data/fyers/etf_momentum_daily/NSE_CM.csv',header=None)
provider_names=dict(zip(master[9].astype(str),master[1].astype(str)))
parts.append('\nSaved symbol-master descriptions are copied below for identity review; spelling/spacing comes from the saved provider file.\n')
coverage=frames['universe_coverage']
parts.append(table(pd.DataFrame([{'Symbol':row.symbol,'Prescribed category':row.category,'Provider description':provider_names.get(row.fyers_symbol,'Not present in saved master')} for row in coverage.itertuples()])))
parts.append('\n## Appendix D — Every rebalance, in chronological order\n')
parts.append('This is the full monthly trading story. Each month shows beginning cash, interest, eligible universe, all held-position exit checks, all six target entry checks and final quantities/weights. EXIT/HOLD checks use pre-entry position state; post-trade holdings include any fresh episode. The ENTRY table includes already-held targets because keeping them without resizing is itself a decision. No omitted lower-ranked ETF is purchased; all lower ranks and score components are in momentum_components.csv.\n')
months=frames['rebalance_ledger'];decisions=frames['decision_ledger'];holds=frames['holding_snapshots'];entries=frames['entry_ledger'];closed=frames['exit_ledger']
for row in months.itertuples(index=False):
    day=row.rebal_date
    parts.append(f'\n### {day} — {row.month_label}\n')
    parts.append(f'Eligible ETFs: **{row.eligible_count}**. Ranked target list: **{row.targets}**.\n')
    parts.append(f'Beginning cash ₹{row.cash_before_interest:,.6f}; elapsed interest days {row.days_interest}; credited interest ₹{row.interest:,.6f}. Sell proceeds ₹{row.exit_proceeds:,.6f}; purchase cost ₹{row.buy_cost:,.6f}. Post-exit sizing value ₹{row.sizing_total:,.6f}; one-sixth target ₹{row.target_allocation:,.6f}.\n')
    d=decisions.loc[decisions.date==day]
    exit_columns=['symbol','trade_id','qty','entry_price','price','peak','sl_threshold','trail_threshold','sl_fired','trail_fired','rotation_fired','rank','action','reason']
    parts.append('\nExisting-position exit checks (priority: SL, Trail, Rotation):\n')
    parts.append(table(d.loc[d.phase=='EXIT',exit_columns]))
    entry_columns=['rank','symbol','price','dma200','dma_pass','score','action','reason','trade_id','target_qty','affordable_qty','qty','cash_before','cash_after']
    parts.append('\nTop-six entry checks (desired quantities for ALREADY_HELD are diagnostic only and were not executed):\n')
    parts.append(table(d.loc[d.phase=='ENTRY',entry_columns]))
    parts.append('\nPost-trade holdings (all prices are same-date in this completed run):\n')
    parts.append(table(holds.loc[holds.date==day,['symbol','trade_id','qty','entry_date','entry_price','close','value','weight_pct','peak_monthly','hard_stop','trail_stop','dma200','below_dma']]))
    record=months.loc[months.rebal_date==day].iloc[0]
    parts.append(f'Ending cash **₹{row.cash:,.6f}**; holdings **{row.n_held}**; portfolio **₹{row.portfolio_value:,.6f}**. Snapshot return **{record["monthly_return%"]:.6f}%**, cumulative return **{record["cumulative_return%"]:.6f}%**, monthly drawdown **{record["drawdown%"]:.6f}%**.\n')
    parts.append(f'Recorded sales: {row.exits if pd.notna(row.exits) else "none"}. Recorded purchases: {row.entries if pd.notna(row.entries) else "none"}.\n')
parts.append('\n## Appendix E — Every purchase and every closed trade\n')
parts.append('Entry IDs are assigned at purchase, including episodes still open at the end. There are 107 IDs. The 101 closed IDs therefore have gaps where an episode remains open; closed-trade row order is not the trade-ID sequence. Re-entry assigns a new ID and resets entry cost/peak. Quantities do not change within an episode.\n')
parts.append('\n### All 107 entries\n')
parts.append(table(entries))
parts.append('\n### All 101 closed episodes, ordered by exit date then entry ID\n')
parts.append(table(closed.sort_values(['exit_date','trade_id'])))
parts.append('\n### All six final open episodes\n')
positions=frames['final_positions'].copy()
positions['weight_pct']=100*positions.current_value/float(original.loc[original.metric=='Final_Value','value'].iloc[0])
parts.append(table(positions))
parts.append('\n### Category attribution on closed trades only\n')
category=closed.groupby('category').agg(closed_trades=('trade_id','count'),realised_pnl_inr=('pnl_inr','sum'),mean_trade_pnl_pct=('pnl_pct','mean'),win_rate_pct=('pnl_inr',lambda x:100*(x>0).mean())).reset_index()
parts.append(table(category))
parts.append('Category PnL here is realized closed-trade PnL, not total sector performance or time-weighted attribution. Ending open-position profit is excluded. These category names retain the original prescribed labels.\n')
parts.append('\n## Appendix F — Liquidity, path and calendar diagnostics\n')
fills=frames['fill_liquidity_diagnostics']
parts.append('\n### Every zero-volume fill\n');parts.append(table(fills.loc[fills.daily_volume==0]))
parts.append('\n### Ten largest positive-volume participation ratios\n');parts.append(table(fills.nlargest(10,'participation_pct')))
parts.append('\n### Every episode with an observed daily-close hard-stop breach\n');parts.append(table(frames['trade_path_diagnostics'].loc[lambda f:f.hard_stop_breach_days>0]))
parts.append('\n### Ten largest daily-versus-monthly peak discrepancies\n');parts.append(table(frames['trade_path_diagnostics'].nlargest(10,'peak_understatement_pct')))
parts.append('The full path CSV contains all 107 episodes. Hard-stop observations compare raw daily closes with the original entry price; trail diagnostics compare daily closes with their own running daily-close peak. Neither diagnostic inserts any trade into the monthly strategy. All path checks include the exit-date close, and open episodes extend through the final mark. Intraday low/high excursions are not measured.\n')
parts.append('\n### Same-date stop/re-entry\n');parts.append(table(frames['same_day_reentries']))
parts.append('\n### All raw daily OHLCV checks\n');parts.append(table(frames['raw_ohlcv_checks']))
parts.append('\n### All observed-session discrepancies\n');parts.append(table(frames['calendar_gaps']))
parts.append('\n## Appendix G — Verification checklist and missing test plan\n')
parts.append(f'**{len(checks)} audit assertions passed; nine existing offline tests passed.** The assertion list below distinguishes calculation reproducibility from market-data/execution validation.\n')
parts.append(table(checks))
planned=[
('T01','Full replay prefix invariance','Truncate future prices after each checkpoint and compare all earlier scores, orders, quantities, cash and states; distinguish global inclusion from point-in-time eligibility.'),
('T02','Same-close execution alternative','Decide signal timestamp, order timestamp and price; test an explicit next-open or previous-close variant without relabeling it baseline.'),
('T03','Daily stop alternative','Rebuild peak updates and stop execution daily with defined gap handling; compare episodes and cash paths rather than retroactively editing exit labels.'),
('T04','Corporate-action oracle','Match independently verified split/dividend dates, pre/post prices, unit counts and cost bases; document vendor price-adjustment lineage.'),
('T05','Renamed-ticker history','Map ETF identities by reliable identifiers; check older aliases and identical 2023-12-20 start dates; verify duplicate/overlap stitching.'),
('T06','Exchange-calendar oracle','Confirm first sessions, budget/weekend/special sessions and benchmark gaps using an independent exchange schedule.'),
('T07','Missing sessions and halted trading','Remove an eligible trade-day bar, define stale-age/tradability limits and compare raw-observation versus calendar-forward-filled score semantics.'),
('T08','Volume and execution','Validate volume units; verify all zero-volume endpoints and MOM50 151.52% fill; apply feasible participation/spread/impact assumptions.'),
('T09','Threshold boundaries','Test exact SL/trail equality, simultaneous triggers, DMA equality, score ties and target rank 6 versus rank 7.'),
('T10','Cash and entry order','Test multiple new targets with insufficient cash, desired qty zero and scarce cash; verify fixed denominator six, rank-order allocation and no borrowing.'),
('T11','Initial/final dates','Start on holiday/weekend and mid-month; end before a later first monthly session or with missing last data; define cash accrual and CAGR elapsed span.'),
('T12','Metric oracles','Hand-calculate all metrics for short portfolios, constant returns, no downside, one downside observation and alternate conditional/RMS downside definitions.'),
('T13','Artifact skip/transaction','Change parameters with both outputs present; corrupt one/both files; interrupt between writing Excel and HTML; reject mismatched run identities.'),
('T14','Cache refresh and errors','Exercise corrupt ledgers, partial empty windows, vendor repairs, wrong-provider cached rows, nonnumeric prices, repeated timestamps and rate-limit retry exhaustion.'),
('T15','Minute-cache conversion','Test correct aware/naive timestamp rules, each exact minute, duplicates, nonregular sessions, short sessions and differences versus official daily Close.'),
('T16','HTML/browser visual checks','Open offline with network disabled; inspect every plot, empty-state case, year/heatmap label, sorting column, date/numeric sort and wide-table layout.'),
('T17','Comparison consistency','Match starting/ending marks, dividends, fees, fractional versus integer holdings and open/final-liquidated treatment for strategy and benchmark.'),
]
parts.append(table(pd.DataFrame(planned,columns=['Test ID','Purpose','Acceptance target'])))
parts.append('\n## Appendix H — Audit conclusion\n')
parts.append('The frozen-input implementation is reproducible: all purchases, sales, quantities, cash, scores, marks and reported formulas match the saved baseline. Material execution and data-quality assumptions remain unresolved, especially same-close fills, zero/reported-insufficient volume, historical ticker coverage and corporate-action parity. The daily risk is materially larger than the monthly KPI. This report preserves those distinctions and supplies a complete evidence trail for QA; it does not declare the backtest market-validated or silently repair it.\n')
text='\n'.join(parts)
report.write_text(text)
# A small local Markdown renderer for this report's paragraphs, headings, tables,
# inline emphasis/code/links and lists; no external library or network resources.
anchor_counts={};toc=[]
def inline(s):
    tokens={}
    def protect(value):
        k=f'ZZZINLINE{len(tokens)}ZZZ';tokens[k]=value;return k
    s=re.sub(r'`([^`]+)`',lambda m:protect('<code>'+html.escape(m.group(1))+'</code>'),s)
    def render_link(match):
        target=match.group(2)
        if target.startswith(str(BASE)+'/'):
            target=re.sub(r':\d+$','',target)
            target=os.path.relpath(target,QA)
        return protect('<a href="'+html.escape(target,quote=True)+'">'+html.escape(match.group(1))+'</a>')
    s=re.sub(r'\[([^\]]+)\]\(([^)]+)\)',render_link,s)
    s=html.escape(s)
    s=re.sub(r'\*\*([^*]+)\*\*',r'<strong>\1</strong>',s)
    s=re.sub(r'(?<!\w)_([^_]+)_(?!\w)',r'<em>\1</em>',s)
    for k,v in tokens.items():s=s.replace(k,v)
    return s
lines=text.splitlines();blocks=[];i=0
while i<len(lines):
    line=lines[i]
    if not line.strip():i+=1;continue
    match=re.match(r'^(#{1,6}) (.+)$',line)
    if match:
        level=len(match.group(1));title=match.group(2)
        anchor=re.sub(r'[^a-z0-9]+','-',title.lower()).strip('-');n=anchor_counts.get(anchor,0);anchor_counts[anchor]=n+1
        if n:anchor+=f'-{n}'
        blocks.append(f'<h{level} id="{anchor}">{inline(title)}</h{level}>')
        if level==2:toc.append((anchor,title))
        i+=1;continue
    if line.startswith('|'):
        rows=[]
        while i<len(lines) and lines[i].startswith('|'):
            cells=[c.strip().replace('\\|','|') for c in re.split(r'(?<!\\)\|',lines[i].strip())[1:-1]]
            if not all(re.fullmatch(r':?-+:?',c) for c in cells):rows.append(cells)
            i+=1
        rendered='<div class="table-wrap"><table><thead><tr>'+''.join('<th>'+inline(c)+'</th>' for c in rows[0])+'</tr></thead><tbody>'
        rendered+=''.join('<tr>'+''.join('<td>'+inline(c)+'</td>' for c in row)+'</tr>' for row in rows[1:])
        blocks.append(rendered+'</tbody></table></div>');continue
    list_match=re.match(r'^(- |\d+\. )(.+)',line)
    if list_match:
        ordered=list_match.group(1)!='- ';tag='ol' if ordered else 'ul';items=[]
        while i<len(lines) and re.match(r'^(- |\d+\. )(.+)',lines[i]):
            m=re.match(r'^(- |\d+\. )(.+)',lines[i]);items.append('<li>'+inline(m.group(2))+'</li>');i+=1
        blocks.append(f'<{tag}>'+''.join(items)+f'</{tag}>');continue
    para=[line];i+=1
    while i<len(lines) and lines[i].strip() and not re.match(r'^(#|\||- |\d+\. )',lines[i]):para.append(lines[i]);i+=1
    blocks.append('<p>'+inline(' '.join(para))+'</p>')
css='''body{margin:0;background:#0d1b2a;color:#e5e7eb;font:16px/1.65 system-ui,sans-serif}main{max-width:1500px;margin:auto;padding:32px}h1,h2{color:#ffb547}h2{margin-top:64px;border-top:1px solid #334155;padding-top:24px}h3{margin-top:40px;color:#85d8c5}h4{color:#e5e7eb}a{color:#7dd3fc}code{background:#162a40;padding:2px 5px;border-radius:4px}.table-wrap{overflow:auto;border:1px solid #334155;margin:18px 0;max-height:800px}table{border-collapse:collapse;width:100%;font-size:12px;line-height:1.5}th,td{text-align:left;padding:9px 12px;border-bottom:1px solid #334155;vertical-align:top}th{background:#162a40;position:sticky;top:0;white-space:nowrap}td{max-width:550px}tr:nth-child(even){background:#102238}nav{background:#162a40;padding:20px;border-radius:8px}nav a{display:inline-block;margin:4px 12px 4px 0;font-size:13px}p{max-width:1100px}.top{position:fixed;bottom:20px;right:20px;background:#334155;padding:10px;border-radius:8px}@media print{body{background:white;color:black;font-size:10pt}main{padding:0}h1,h2,h3{color:black}nav,.top{display:none}.table-wrap{max-height:none;overflow:visible}th{position:static;background:#eee;color:black}table{font-size:7pt}a{color:black}h2,h3{break-after:avoid}}'''
nav='<nav id="contents"><strong>Contents</strong><br>'+''.join(f'<a href="#{a}">{html.escape(t)}</a>' for a,t in toc)+'</nav>'
doc='<!doctype html><html><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>ETF Momentum Test 1 — Complete QA Audit</title><style>'+css+'</style></head><body><main>'+blocks[0]+nav+''.join(blocks[1:])+'</main><a class="top" href="#contents">Contents ↑</a></body></html>'
(QA/'ETF_Momentum_Test_1_QA_Report.html').write_text(doc)
attachment=Path('/Users/pranjal007/.codex/attachments/8213c8bf-10be-4258-ac81-0cfc50a64ecb/Pasted text.txt')
if attachment.exists():(QA/'Original_User_Prompt.txt').write_bytes(attachment.read_bytes())
# Expand the audit manifest to include the exact audit/review helpers and QA artifacts.
meta['audit_helper_files']=[dict(path=str(p.relative_to(BASE)),sha256=hashlib.sha256(p.read_bytes()).hexdigest(),bytes=p.stat().st_size) for p in [BASE/'scratch/build_etf_qa_report.py',BASE/'scratch/render_etf_qa_report.py']]
meta['qa_files']=[dict(path=str(p.relative_to(BASE)),sha256=hashlib.sha256(p.read_bytes()).hexdigest(),bytes=p.stat().st_size) for p in sorted(QA.iterdir()) if p.is_file() and p.suffix!='.zip' and p.name!='audit_manifest.json']
(QA/'audit_manifest.json').write_text(json.dumps(meta,indent=2))
# Portable evidence package: use an allowlist rather than zipping any auth directory.
archive=QA/'ETF_Momentum_Test_1_QA_Evidence.zip'
with zipfile.ZipFile(archive,'w',compression=zipfile.ZIP_DEFLATED) as z:
    for record in meta['current_file_manifest']:
        p=BASE/record['path'];z.write(p,p.relative_to(BASE))
    for p in [BASE/'scratch/build_etf_qa_report.py',BASE/'scratch/render_etf_qa_report.py']:
        z.write(p,p.relative_to(BASE))
    for p in sorted(QA.iterdir()):
        if p.is_file() and p.suffix!='.zip':z.write(p,p.relative_to(BASE))
assert '<script src=' not in doc
assert len(re.findall(r'^### \d{4}-\d{2}-\d{2} — ',text,flags=re.M))==68
assert len(entries)==107 and len(closed)==101
print(json.dumps({'markdown_words':len(text.split()),'markdown_bytes':report.stat().st_size,'html_bytes':len(doc.encode()),'sections':len(toc),'monthly_chapters':68,'audit_checks':len(checks),'archive_mb':archive.stat().st_size/1024/1024},indent=2))
