import pandas as pd, numpy as np
D=pd.read_parquet('/home/claude/exp/routes.parquet')
D=D[(D.routes+D.run_snaps)>0].sort_values(['season','posteam','pid','week']).reset_index(drop=True)
D['tsh']=D.tgt/D.TT.clip(lower=1); D['rsh']=D.routes/D.DB.clip(lower=1); D['csh']=D.car/D.RUNS.clip(lower=1); D['ssh']=D.run_snaps/D.RUNS.clip(lower=1)
pos_tprr=(D.groupby('pos').tgt.sum()/D.groupby('pos').routes.sum()).to_dict()
pos_cprs=(D.groupby('pos').car.sum()/D.groupby('pos').run_snaps.sum()).to_dict()
rows=[]
for (y,t,pid),g in D.groupby(['season','posteam','pid']):
    for i in range(2,len(g)):
        prev=g.iloc[max(0,i-8):i]; cur=g.iloc[i]
        w=0.5**((cur.week-prev.week.values)/8); wl=0.5**((cur.week-prev.week.values)/2)
        r=dict(season=y,pos=cur.pos,week=cur.week,tgt=cur.tgt,car=cur.car,TT=cur.TT,DB=cur.DB,RUNS=cur.RUNS,ryd=cur.ryd,rushyd=cur.rushyd,
            tsh8=np.average(prev.tsh,weights=w), rsh8=np.average(prev.rsh,weights=w), rsh2=np.average(prev.rsh,weights=wl), rsh_last=prev.rsh.iloc[-1],
            csh8=np.average(prev.csh,weights=w), ssh8=np.average(prev.ssh,weights=w), ssh2=np.average(prev.ssh,weights=wl), ssh_last=prev.ssh.iloc[-1])
        for K in (40,):
            r['tprr']=(prev.tgt.sum()+K*pos_tprr[cur.pos])/(prev.routes.sum()+K)
            r['cprs']=(prev.car.sum()+K*pos_cprs[cur.pos])/(prev.run_snaps.sum()+K)
            r['yprr']=(prev.ryd.sum()+K*1.6)/(prev.routes.sum()+K)
        rows.append(r)
X=pd.DataFrame(rows)
# Targets
X['A']=X.tsh8*X.TT; X['B']=X.rsh8*X.tprr*X.DB; X['B2']=X.rsh2*X.tprr*X.DB
X['Al']=X.tsh8*X.TT; 
def mae(a,b): return np.mean(np.abs(a-b))
for s in (2024,2025):
    t=X[X.season==s]
    print(s,'TARGETS n',len(t),' share-when-playing',round(mae(t.A,t.tgt),3),' routes x TPRR',round(mae(t.B,t.tgt),3),' recent routes x TPRR',round(mae(t.B2,t.tgt),3))
# blend fit on one season, test other
F=['A','B','B2']
for tr,te in ((2024,2025),(2025,2024)):
    a=X[X.season==tr]; t=X[X.season==te]
    b=np.linalg.lstsq(np.c_[a[F].values],a.tgt.values,rcond=None)[0]
    print(f'targets blend fit {tr} w={b.round(2)} test {te}: {mae(t[F].values@b,t.tgt):.3f} vs current {mae(t.A,t.tgt):.3f}  ({100*(1-mae(t[F].values@b,t.tgt)/mae(t.A,t.tgt)):.1f}% better)')
# by position
for s in (2024,2025):
    a=X[X.season!=s]; t=X[X.season==s]; b=np.linalg.lstsq(a[F].values,a.tgt.values,rcond=None)[0]
    for p in ('WR','TE','RB'):
        u=t[t.pos==p]; print(f'  {s} {p}: current {mae(u.A,u.tgt):.3f} -> blend {mae(u[F].values@b,u.tgt):.3f}')
# Receiving yards: current-style (tsh*TT*ypt) vs routes x YPRR
# Carries
X['CA']=X.csh8*X.RUNS; X['CB']=X.ssh8*X.cprs*X.RUNS; X['CB2']=X.ssh2*X.cprs*X.RUNS
G=['CA','CB','CB2']
r=X[X.pos=='RB']
for tr,te in ((2024,2025),(2025,2024)):
    a=r[r.season==tr]; t=r[r.season==te]
    b=np.linalg.lstsq(a[G].values,a.car.values,rcond=None)[0]
    print(f'RB carries fit {tr} w={b.round(2)} test {te}: share-when-playing {mae(t.CA,t.car):.3f}  run-snaps x rate {mae(t.CB,t.car):.3f}  blend {mae(t[G].values@b,t.car):.3f} ({100*(1-mae(t[G].values@b,t.car)/mae(t.CA,t.car)):.1f}% better)')
X.to_parquet('/home/claude/exp/routes_X.parquet')
