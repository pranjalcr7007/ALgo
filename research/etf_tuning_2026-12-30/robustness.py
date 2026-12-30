exec(open("research/etf_tuning_2026-12-30/finalists.py").read().split("\nif __name__")[0])
F={'4x now (2 PM, skip)':{},**{f'{l}x tuned':S(l,100,trim=.25) for l in (2,3,4)},'cash tuned':dict(borrow=False,sma_period=100)}
tab=pd.concat([pd.read_csv(f'/tmp/lo/tune/{x}.csv',parse_dates=['date']) for x in 'ab']).sort_values(['symbol','date'])
tab['prev']=tab.groupby('symbol').close.shift()
def variant(out=(),locked=False):
    d=pickle.load(open(C,'rb')); n=0
    lock={(r.symbol,r.date) for r in tab[(abs(tab.fill/tab.known-1)<2e-4)&(tab.fill>=tab.high*.9998)&(tab.fill>tab.prev*1.01)].itertuples()} if locked else set()
    for day,x in d['reviews'].items():
        if out:
            q=x['scores']; q=q[~q.symbol.isin(out)].copy(); q['rank']=q['rank'].rank(); q['target']=q['rank']<=6; x['scores']=q
        for s in list(x['fills']):
            if (s,day) in lock:
                n+=1; x['scores'].loc[x['scores'].symbol==s,'median_volume']=0.   # cannot be bought; can still be sold
    t.DATA.clear(); t.DATA.update(d); return n
US=('MAFANG','MON100','MONQ50')
if __name__=='__main__':
    pd.set_option('display.width',250); rows=[]
    for n,o,l in (('all',(),False),('no locked buys',(),True),('no MONQ50',('MONQ50',),True),('no overseas',US+('HNGSNGBEES',),True)):
        k=variant(o,l)
        with get_context('fork').Pool(4) as p: r=t.table(F,t.ALL,p)
        r['check']=n; rows.append(r); print(n,'locked review fills',k); print(t.summary(r).round(3).to_string())
    pd.concat(rows).to_csv('research/etf_tuning_2026-12-30/robustness.csv',index=False)
    m=tab[(tab.symbol=='MONQ50')&tab.date.between('2026-03-20','2026-09-30')]; print(m[['date','open','high','low','close','volume','known','fill']].iloc[::6].to_string()); print(m.tail(16)[['date','open','high','low','close','volume']].to_string())
