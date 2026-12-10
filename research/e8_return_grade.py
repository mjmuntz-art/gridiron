import pandas as pd, numpy as np, json, subprocess, re
F='/mnt/user-data/uploads/NFLPropSignal_V3_DEV_-_FROZEN_WEEK.csv'
for v in ('on','off'):
    subprocess.run(['python3','/home/claude/gridiron/results/v3_lines_v2/line_grade.py',F,f'/tmp/lg8_{v}',f'/tmp/e8_{v}.jsonl'],capture_output=True,cwd='/home/claude/gridiron')
bt=pd.read_parquet('/home/claude/gridiron/results/e8_features.parquet')
r=bt[bt.ret&(bt.season==2026)]
pl=pd.read_parquet('/home/claude/gridiron/data/raw/players.parquet'); nmcol='display_name' if 'display_name' in pl else 'full_name'
NM=dict(zip(pl.gsis_id,pl[nmcol]))
def norm(s):
    s=str(s).lower().replace('.','').replace("'",'').replace('-',' '); s=re.sub(r'\b(jr|sr|ii|iii|iv|v)\b','',s); return re.sub(r'\s+',' ',s).strip()
rk=set(zip(r.week,r.pid.map(NM).map(norm))); rt=set(zip(r.week,r.team))
k=['week','player','market','line','book','dir']
a=pd.read_parquet('/tmp/lg8_off_rows.parquet'); b=pd.read_parquet('/tmp/lg8_on_rows.parquet')
m=a.merge(b[k+['p_model']],on=k,suffixes=('_off','_on'))
m['is_r']=[(w,norm(p)) in rk for w,p in zip(m.week,m.player)]; m['r_team']=[(w,t) in rt for w,t in zip(m.week,m.team)]
m=m[m.played&m.market.isin(['Receptions','Receiving Yards','Rushing Yards','Anytime TD'])]
def rep(x,lab):
    x=x.copy(); x['d']=(x.p_model_on-x.hit)**2-(x.p_model_off-x.hit)**2
    if len(x)==0: print(lab,'none'); return
    grp=x.groupby(['week','team']).d.sum(); bs=np.array([grp.sample(len(grp),replace=True,random_state=i).sum()/len(x) for i in range(2000)])
    mm=x[x.main]
    print(f"{lab:26s} n {len(x):6d} Brier {((x.p_model_off-x.hit)**2).mean():.5f} -> {((x.p_model_on-x.hit)**2).mean():.5f} | better in {100*(bs<0).mean():5.1f}% | main side {100*((mm.p_model_off>0.5)==(mm.hit==1)).mean():.2f} -> {100*((mm.p_model_on>0.5)==(mm.hit==1)).mean():.2f} (n {len(mm)})")
rep(m[m.is_r],'returners (own)'); rep(m[~m.is_r&m.r_team],'teammates'); rep(m[m.r_team],'all on those teams')
# projection vs actual for returners (means)
def means(f):
    out=[]
    for l in open(f):
        g=json.loads(l)
        for p in g['players']:
            if (g['week'],p['pid']) in set(zip(r.week,r.pid)) and p['played']:
                out.append((p['targets'][0],p['actual']['targets'],p['carries'][0],p['actual']['carries'],p['rec_yds'][0],p['actual']['rec_yds'],p['rush_yds'][0],p['actual']['rush_yds']))
    return np.array(out)
for v in ('off','on'):
    x=means(f'/tmp/e8_{v}.jsonl')
    print(v,'returners played',len(x),'actual/proj: targets %.3f carries %.3f rec_yds %.3f rush_yds %.3f'%(x[:,1].sum()/x[:,0].sum(),x[:,3].sum()/x[:,2].sum(),x[:,5].sum()/x[:,4].sum(),x[:,7].sum()/x[:,6].sum()),
          '| MAE targets %.3f carries %.3f'%(np.abs(x[:,0]-x[:,1]).mean(),np.abs(x[:,2]-x[:,3]).mean()))
