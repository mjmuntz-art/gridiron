import sys, numpy as np, pandas as pd
d=pd.read_parquet(sys.argv[1]); d=d[d.played].copy()
L=lambda s:'\n'.join(s)
print("=== 1. MAIN LINE: which side does the median pick? ===")
m=d[d.main & d.dir.isin(['OVER','UNDER'])].copy()
m['p_over']=np.where(m.dir=='OVER',m.p_model,1-m.p_model)
m['v3_over']=np.where(m.dir=='OVER',m.p_v3,1-m.p_v3)
m['over_hit']=np.where(m.dir=='OVER',m.hit,1-m.hit)
u=m.drop_duplicates(['week','player','market','line'])
u=u.assign(g_pick=u.p_over>0.5, v_pick=u.v3_over>0.5)
u['g_win']=(u.g_pick==(u.over_hit==1)); u['v_win']=(u.v_pick==(u.over_hit==1))
t=u.groupby('market').agg(n=('g_win','size'),gridiron=('g_win','mean'),v3=('v3_over',lambda s: np.nan),over_rate=('over_hit','mean'))
t['v3']=u.dropna(subset=['v3_over']).groupby('market').v_win.mean()
t.loc['ALL']=[len(u),u.g_win.mean(),u.dropna(subset=['v3_over']).v_win.mean(),u.over_hit.mean()]
print(t.round(3).to_string()); print("(breakeven at -110 is 52.4%)")
# confident side picks
for c in (0.55,0.60):
    s=u[(u.p_over>c)|(u.p_over<1-c)]; print(f"  Gridiron side picks with >= {int(c*100)}% confidence: n={len(s)} win {s.g_win.mean():.3f}")
print("\n=== 2. CALIBRATION + BRIER (every line, both directions, inside the sim's range) ===")
a=d[d.in_range | (d.market=='Anytime TD')].copy()
print(f"rows {len(a)} (dropped {len(d)-len(a)} far-alt rows outside Gridiron's 5-95% range)")
a['bin']=pd.cut(a.p_model,[0,.1,.2,.3,.4,.5,.6,.7,.8,.9,1])
print(a.groupby('bin',observed=True).agg(n=('hit','size'),gridiron=('p_model','mean'),actual=('hit','mean'),book_implied=('imp','mean')).round(3).to_string())
nv=a[a.novig & a.p_v3.notna()]
br=lambda p,y: np.mean((p-y)**2)
print(f"\nBrier on {len(nv)} lines where both sides were posted (lower = better):")
print(f"  Gridiron {br(nv.p_model,nv.hit):.4f} | V3 {br(nv.p_v3,nv.hit):.4f} | Book no-vig {br(nv.p_mkt,nv.hit):.4f}")
for mk,s in nv.groupby('market'):
    print(f"   {mk:20s} n={len(s):5d} G {br(s.p_model,s.hit):.4f}  V3 {br(s.p_v3,s.hit):.4f}  Book {br(s.p_mkt,s.hit):.4f}")
print("\n=== 3. PAPER BETTING at captured odds (1 unit, one price per selection = median book) ===")
b=a.copy(); b['edge']=b.p_model-b.imp
b=b.sort_values('odds').groupby(['week','player','market','line','dir'],as_index=False).nth(lambda x: len(x)//2) if False else b
g=b.groupby(['week','player','market','line','dir'])
b=b.loc[g.odds.transform(lambda s: s.rank(method='first'))==g.odds.transform(lambda s: (len(s)+1)//2)]
b['pnl']=np.where(b.hit==1,b.dec-1,-1.0)
def roi(s): return pd.Series(dict(bets=len(s),win=s.hit.mean(),avg_odds=s.odds.median(),units=s.pnl.sum(),roi=s.pnl.mean()))
for th in (0.0,0.03,0.05,0.08,0.12):
    s=b[b.edge>=th]; r=roi(s); print(f"edge >= {int(th*100):2d}%: bets {int(r.bets):6d} win {r.win:.3f} median odds {r.avg_odds:+.0f} units {r.units:+8.1f} ROI {100*r.roi:+.1f}%")
s=b[b.edge>=0.05]
print("\nedge >= 5% by market and line type:")
print(s.groupby(['market','main']).apply(roi).round(3).to_string())
print("\nedge >= 5% by direction:"); print(s.groupby('dir').apply(roi).round(3).to_string())
print("\nedge >= 5% by week:"); print(s.groupby('week').apply(roi)[['bets','units','roi']].round(3).to_string())
print("\nV3's own probability, same rule (edge >= 5% vs captured price):")
v=b.dropna(subset=['p_v3']); v=v[v.p_v3-v.imp>=0.05]; print(roi(v).round(3).to_string())
both=b[(b.edge>=0.05)&(b.p_v3-b.imp>=0.05)]; print("\nBoth Gridiron AND V3 >= 5% edge:"); print(roi(both).round(3).to_string())
