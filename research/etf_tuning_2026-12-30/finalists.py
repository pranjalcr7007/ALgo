exec(open("research/etf_tuning_2026-12-30/versions_3.py").read().split("\nif __name__")[0])
F={'4x now (2 PM, skip)':{},'4x sma100':dict(sma_period=100),**{f'{l}x sma100 trim.25':S(l,100,trim=.25) for l in (1.5,2,3,4)},'2x now rules':dict(leverage=2),'cash sma40':dict(borrow=False),'cash sma100':dict(borrow=False,sma_period=100),'cash sma100 trim.25':dict(borrow=False,sma_period=100,tweaks=dict(trim=.25)),'cash sma200':dict(borrow=False,sma_period=200)}
if __name__=='__main__':
    pd.set_option('display.width',250); f=pd.DataFrame()
    with get_context('fork').Pool(4) as p:
        for n,P in (('CHECK',t.CHECK),('ALL',t.ALL)):
            r=t.table(F,P,p); r.to_csv(f'/tmp/lo/tune/final2-{n}.csv',index=False); print(n); print(t.summary(r).round(3).to_string())
            if n=='ALL':
                g=r[r.version.isin(['4x now (2 PM, skip)','2x sma100 trim.25','cash sma100'])]; print(g.pivot_table(index=['version','cost'],columns='order',values='final').round(-3).to_string())
    for v in ('4x now (2 PM, skip)','2x sma100 trim.25','4x sma100 trim.25','cash sma100'):
        s=dict(F[v]); tw=s.pop('tweaks',{}); res,line,tr,each=t.simulate(tw,*t.ALL,.001,'rank',**s); e=line.equity; y=e.groupby(e.index.year).last(); y=y/y.shift().fillna(1e5)-1
        print(v,round(res['final']),y.round(2).to_dict(),'interest',round(res['interest']),'fees',round(res['fees']),each.sort_values().tail(3).round().to_dict(), 'trough',(e/e.cummax()).idxmin().date(), 'topsym',each.groupby(level=0).sum().sort_values().tail(3).round().to_dict())
