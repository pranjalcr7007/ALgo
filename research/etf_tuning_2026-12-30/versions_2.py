exec(open('research/etf_tuning_2026-12-30/versions_1.py').read().split("if __name__")[0])
import json
V={}
for l in (1,1.5,2,2.5,3,4):
    for n in (20,30,40,60,100):
        for m,g in (('-',None),('50/0',(50,0.)),('50/.5',(50,.5))):
            V[f'{l}x sma{n} mkt{m}']=dict(leverage=l,sma_period=n,tweaks=dict(cash_first=True,regime=g))
for n in (20,40,60,100):
    for m,g in (('-',None),('50/0',(50,0.))): V[f'cash sma{n} mkt{m}']=dict(borrow=False,sma_period=n,tweaks=dict(regime=g))
if __name__=='__main__':
    x=time.time()
    with get_context('fork').Pool(4) as p: r=t.table(V,t.TUNE,p)
    r.to_csv('/tmp/lo/tune/stage2.csv',index=False); s=t.summary(r); print(len(V),time.time()-x); pd.set_option('display.width',250)
    q=s.copy(); q[['lev','sma','mkt']]=[k.split() for k in q.index]
    for c in ('score','cagr','fall'): print(c); print(q.pivot(index=['lev','mkt'],columns='sma',values=c).round(2).to_string())
    print(s.sort_values('score',ascending=False).head(25).round(3).to_string())
    i=t.DATA['index'].loc[t.TUNE[0]:t.TUNE[1]]; print('nifty500',i.iloc[-1]/i.iloc[0],(i/i.cummax()-1).min())
