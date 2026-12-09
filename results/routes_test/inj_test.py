import json, numpy as np, pandas as pd
RAW='/home/claude/gridiron/data/raw/'
pl=pd.read_parquet(RAW+'players.parquet',columns=['gsis_id','pfr_id']); p2g=dict(zip(pl.pfr_id,pl.gsis_id))
GRP={'CB':'CB','DB':'CB','S':'S','FS':'S','SS':'S','LB':'LB','ILB':'LB','MLB':'LB','OLB':'EDGE','DE':'EDGE','DT':'DL','NT':'DL','DL':'DL','T':'OL','G':'OL','C':'OL','OL':'OL','OT':'OL','OG':'OL'}
feat={}
for y in (2024,2025,2026):
    sn=pd.read_parquet(RAW+f'snap_counts_{y}.parquet'); sn=sn[sn.game_type=='REG']
    sn['pid']=sn.pfr_player_id.map(p2g); sn['grp']=sn.position.map(GRP); sn=sn.dropna(subset=['pid','grp'])
    sn['pct']=np.where(sn.grp=='OL',sn.offense_pct,sn.defense_pct)
    inj=pd.read_parquet(RAW+f'injuries_{y}.parquet'); inj=inj[inj.report_status.isin(['Out','Doubtful'])]
    for (team,week),iw in inj.groupby(['team','week']):
        prev=sn[(sn.team==team)&(sn.week<week)&(sn.week>=week-4)]
        if prev.empty: continue
        avg=prev.groupby(['pid','grp']).pct.mean().reset_index()   # share over games he played in last 4
        n_g=prev.week.nunique()
        cnt=prev.groupby('pid').week.nunique()
        avg['avail']=avg.pid.map(cnt)/n_g
        avg['w']=avg.pct*avg.avail      # expected snap share contribution
        out=avg[avg.pid.isin(set(iw.gsis_id))]
        feat[(y,week,team)]=out.groupby('grp').w.sum().to_dict()
recs=[]
files={'v16':['/home/claude/gridiron/results/backtest_v16_500/bt.jsonl','/home/claude/gridiron/results/holdout_2024_v16_500/bt.jsonl']}
from collections import defaultdict
for f in files['v16']:
    for l in open(f):
        r=json.loads(l)
        for t,o in ((r['home'],r['away']),(r['away'],r['home'])):
            agg=defaultdict(float)
            for p in r['players']:
                if p['team']!=t: continue
                for k in ('pass_yds','rec_yds','rush_yds','rec','pass_att'):
                    agg['a_'+k]+=p['actual'][k]; agg['s_'+k]+=p[k][0]
            pts_a=r['home_score'] if t==r['home'] else r['away_score']
            fo=feat.get((r['season'],r['week'],o),{}); fs=feat.get((r['season'],r['week'],t),{})
            recs.append(dict(season=r['season'],res_pass=agg['a_pass_yds']-agg['s_pass_yds'],res_rec=agg['a_rec_yds']-agg['s_rec_yds'],
                res_rush=agg['a_rush_yds']-agg['s_rush_yds'],res_pts=pts_a-r['team'][t]['pts'][0],
                oCB=fo.get('CB',0),oS=fo.get('S',0),oLB=fo.get('LB',0),oEDGE=fo.get('EDGE',0),oDL=fo.get('DL',0),ownOL=fs.get('OL',0)))
X=pd.DataFrame(recs)
print(len(X)); print(X[['oCB','oS','oLB','oEDGE','oDL','ownOL']].describe().loc[['mean','max']].round(2))
print('share of team-games with a missing defensive starter (>=0.5 snap share):',((X[['oCB','oS','oLB','oEDGE','oDL']]>=0.5).any(axis=1)).mean().round(3))
F=['oCB','oS','oLB','oEDGE','oDL','ownOL']
for tgt in ('res_pass','res_rec','res_rush','res_pts'):
    A=np.c_[np.ones(len(X)),X[F].values]; b,res,_,_=np.linalg.lstsq(A,X[tgt].values,rcond=None)
    # standard errors
    e=X[tgt].values-A@b; s2=e.var()*len(X)/(len(X)-A.shape[1]); se=np.sqrt(np.diag(s2*np.linalg.inv(A.T@A)))
    print(tgt, ' '.join(f"{n} {b[i+1]:+.1f}({se[i+1]:.1f})" for i,n in enumerate(F)))
    for s in (2024,2025,2026):
        x=X[X.season==s]; A=np.c_[np.ones(len(x)),x[F].values]; bb=np.linalg.lstsq(A,x[tgt].values,rcond=None)[0]
        print('   ',s,' '.join(f"{n} {bb[i+1]:+.1f}" for i,n in enumerate(F)))
X.to_parquet('/home/claude/exp/inj_X.parquet')
