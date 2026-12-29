exec(open("research/etf_tuning_2026-12-30/versions_1.py").read().split("\nif __name__")[0]); V={}
S=lambda l,n,**k:dict(leverage=l,sma_period=n,tweaks=dict(cash_first=True,**k))
for n in (80,100,120,150,200):
    for l in (2,4): V[f'{l}x sma{n}']=S(l,n)
    V[f'cash sma{n}']=dict(borrow=False,sma_period=n)
for l in (1.5,2,3,4):
    V[f'{l}x sma100 cap']=S(l,100,gross_cap=True); V[f'{l}x sma100 trim.25']=S(l,100,trim=.25); V[f'{l}x sma100 cap trim.25']=S(l,100,gross_cap=True,trim=.25); V[f'{l}x sma100 cap trim.5']=S(l,100,gross_cap=True,trim=.5)
if __name__=='__main__':
    pd.set_option('display.width',250)
    with get_context('fork').Pool(4) as p: r=t.table(V,t.TUNE,p)
    r.to_csv('/tmp/lo/tune/stage3.csv',index=False); print(len(V)); print(t.summary(r).round(3).to_string())
