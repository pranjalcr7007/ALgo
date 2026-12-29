import sys,time; sys.path.insert(0,'.')
import pickle,os,pandas as pd
from multiprocessing import get_context
import scripts.tune_etf as t
C='/tmp/lo/tune/data.pkl'
if os.path.exists(C): t.DATA.update(pickle.load(open(C,'rb')))
else:
    t.DATA.update(t.prepare(['/tmp/lo/tune/a.csv','/tmp/lo/tune/b.csv'],'research/full_history_2026-12-28/nifty500.parquet','2022-01-03')); pickle.dump(dict(t.DATA),open(C,'wb'))
T=lambda **k:dict(tweaks=k)
V={'base 4x':{}, **{f'leverage {l}x':dict(leverage=l) for l in (1,1.5,2,2.5,3)},
 **{f'leverage {l}x, cash first':dict(leverage=l,tweaks=dict(cash_first=True)) for l in (1,1.5,2,2.5,3)},
 **{f'slots {n}':T(slots=n) for n in (3,4,8,10)}, **{f'keep to rank {n}':T(keep=n) for n in (8,10,12,15)},
 **{f'corr<{c}':T(max_corr=c) for c in (.7,.8,.9)}, **{f'vol {v}':T(target_vol=v) for v in (.12,.15,.2,.25)},
 **{f'trim {v}':T(trim=v) for v in (0.,.25,.5)},
 **{f'market {n}d x{f}':T(regime=(n,f)) for n in (50,100,200) for f in (0.,.5)},
 **{f'brake {d} x{f}':T(brake=(d,f)) for d,f in ((.15,.5),(.25,.5),(.25,.25))},
 **{f'value>{v:.0e}':T(min_value=v) for v in (1e6,1e7,5e7)},
 'rank 3m':T(weights=(0,1,0,0)),'rank 6m':T(weights=(0,0,1,0)),'rank 12m':T(weights=(0,0,0,1)),'rank equal':T(weights=(.25,)*4),'rank 3m+6m':T(weights=(0,.5,.5,0)),'rank 6m+12m':T(weights=(0,0,.5,.5)),
 'rank by risk':T(risk_adjusted=True), **{f'SMA exit {n}':dict(sma_period=n) for n in (20,30,60,100)}, 'no skip':dict(sma=None)}
if __name__=='__main__':
    x=time.time()
    with get_context('fork').Pool(4) as p: r=t.table(V,t.TUNE,p)
    r.to_csv('/tmp/lo/tune/stage1.csv',index=False); s=t.summary(r)
    print(len(V),time.time()-x); pd.set_option('display.width',250); print(s.sort_values('score',ascending=False).round(3).to_string())
