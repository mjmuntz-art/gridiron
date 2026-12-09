import pandas as pd, numpy as np, json, subprocess, re
F='/mnt/user-data/uploads/NFLPropSignal_V3_DEV_-_FROZEN_WEEK.csv'
for v in ('on','off'):
    subprocess.run(['python3','/home/claude/gridiron/results/v3_lines_v2/line_grade.py',F,f'/tmp/lg7_{v}',f'/tmp/e7_{v}.jsonl'],capture_output=True,cwd='/home/claude/gridiron')
i=pd.read_parquet('/home/claude/gridiron/data/raw/injuries_2026.parquet'); i=i[(i.report_status=='Questionable')&i.position.isin(['RB','WR','TE','FB'])]
qkeys=set(zip(i.week,i.gsis_id)); qteam=set(zip(i.week,i.team))
# map rows to pid via bt files
def pidmap(f):
    m={}
    for l in open(f):
        g=json.loads(l)
        if 'players' not in g: continue
        for p in g['players']: m[(g['week'],p['team'],p['name'])]=p['pid']
    return m
k=['week','player','market','line','book','dir']
a=pd.read_parquet('/tmp/lg7_off_rows.parquet'); b=pd.read_parquet('/tmp/lg7_on_rows.parquet')
m=a.merge(b[k+['p_model']],on=k,suffixes=('_off','_on'))
# identify Q players by name match through injuries full_name normalized
def norm(s):
    s=str(s).lower().replace('.','').replace("'",'').replace('-',' '); s=re.sub(r'\b(jr|sr|ii|iii|iv|v)\b','',s); return re.sub(r'\s+',' ',s).strip()
qn=set(zip(i.week,i.full_name.map(norm)))
m['is_q']=[(w,norm(p)) in qn for w,p in zip(m.week,m.player)]
m['q_team']=[(w,t) in qteam for w,t in zip(m.week,m.team)]
m=m[m.played & m.market.isin(['Receptions','Receiving Yards','Rushing Yards','Anytime TD'])]
def rep(x,lab):
    x=x.copy(); x['d']=(x.p_model_on-x.hit)**2-(x.p_model_off-x.hit)**2
    if len(x)==0: print(lab,'none'); return
    grp=x.groupby(['week','team']).d.sum(); bs=np.array([grp.sample(len(grp),replace=True,random_state=i).sum()/len(x) for i in range(2000)])
    mm=x[x.main]
    print(f"{lab:28s} n {len(x):6d} Brier {((x.p_model_off-x.hit)**2).mean():.5f} -> {((x.p_model_on-x.hit)**2).mean():.5f} | better in {100*(bs<0).mean():5.1f}% | main side {100*((mm.p_model_off>0.5)==(mm.hit==1)).mean():.2f} -> {100*((mm.p_model_on>0.5)==(mm.hit==1)).mean():.2f} (n {len(mm)})")
rep(m[m.is_q],'Questionable players (own)')
rep(m[~m.is_q & m.q_team],'their teammates')
rep(m[m.q_team],'all on those teams')
for mk in ['Receptions','Receiving Yards','Rushing Yards','Anytime TD']:
    rep(m[m.q_team&(m.market==mk)],'  '+mk)
