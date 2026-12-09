import sys,numpy as np,pandas as pd
br=lambda p,y: np.mean((p-y)**2)
k=['week','player','market','line','dir','book']
A=pd.read_parquet(sys.argv[1]); B=pd.read_parquet(sys.argv[2])
A=A[A.played]; B=B[B.played]
m=A.merge(B[k+['p_model']],on=k,suffixes=('_a','_b'))
m=m[m.in_range|(m.market=='Anytime TD')]
print('common rows',len(m))
nv=m[m.novig]
print(f"Brier both-sides n={len(nv)}: A {br(nv.p_model_a,nv.hit):.4f}  B {br(nv.p_model_b,nv.hit):.4f}  book {br(nv.p_mkt,nv.hit):.4f}")
for mk,s in nv.groupby('market'): print(f"  {mk:20s} n={len(s):5d} A {br(s.p_model_a,s.hit):.4f} B {br(s.p_model_b,s.hit):.4f} book {br(s.p_mkt,s.hit):.4f}")
print(f"Brier all rows: A {br(m.p_model_a,m.hit):.4f} B {br(m.p_model_b,m.hit):.4f}  book raw-implied {br(m.imp,m.hit):.4f}")
mm=m[m.main&m.dir.isin(['OVER','UNDER'])].drop_duplicates(['week','player','market','line'])
for c in ('a','b'):
    win=((mm[f'p_model_{c}']>0.5)==(mm.hit==1)).mean(); print(f"main side win {c.upper()}: {win:.3f} (n={len(mm)})")
for c in ('a','b'):
    x=m.copy(); x['edge']=x[f'p_model_{c}']-x.imp; x['pnl']=np.where(x.hit==1,x.dec-1,-1.0)
    g=x.groupby(['week','player','market','line','dir']); x=x.loc[g.odds.transform(lambda s:s.rank(method='first'))==g.odds.transform(lambda s:(len(s)+1)//2)]
    for th in (0.05,0.10):
        s=x[x.edge>=th]; print(f"{c.upper()} edge>={th}: bets {len(s)} ROI {100*s.pnl.mean():+.1f}%  main {100*s[s.main].pnl.mean():+.1f}% (n={s.main.sum()})")
