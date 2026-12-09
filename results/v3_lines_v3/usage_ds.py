import pandas as pd, numpy as np
RAW='/home/claude/gridiron/data/raw/'
pl=pd.read_parquet(RAW+'players.parquet',columns=['gsis_id','pfr_id']); p2g=dict(zip(pl.pfr_id,pl.gsis_id))
out=[]
for y in (2022,2023,2024,2025,2026):
    p=pd.read_parquet(RAW+f'pbp_{y}.parquet',columns=['game_id','week','posteam','pass_attempt','sack','receiver_player_id','air_yards','yards_gained','complete_pass','season_type'])
    p=p[(p.season_type=='REG')&(p.pass_attempt==1)&(p.sack!=1)&p.receiver_player_id.notna()]
    g=p.groupby(['game_id','week','posteam','receiver_player_id']).agg(tg=('pass_attempt','size'),ay=('air_yards',lambda s:s.clip(lower=0).sum()),rec=('complete_pass','sum'),ryd=('yards_gained',lambda s:s[p.loc[s.index,'complete_pass']==1].sum())).reset_index()
    team=p.groupby(['game_id','posteam']).agg(TT=('pass_attempt','size'),AY=('air_yards',lambda s:s.clip(lower=0).sum())).reset_index()
    s=pd.read_parquet(RAW+f'snap_counts_{y}.parquet'); s=s[(s.game_type=='REG')&s.position.isin(['WR','TE','RB','FB'])]
    s['pid']=s.pfr_player_id.map(p2g); s=s.dropna(subset=['pid'])
    s=s[['game_id','week','team','pid','position','offense_snaps','offense_pct']].rename(columns={'team':'posteam'})
    d=s.merge(g.rename(columns={'receiver_player_id':'pid'}),on=['game_id','week','posteam','pid'],how='left').fillna({'tg':0,'ay':0,'rec':0,'ryd':0})
    d=d.merge(team,on=['game_id','posteam'],how='left'); d['season']=y
    d=d[d.offense_snaps>0]
    out.append(d)
D=pd.concat(out,ignore_index=True); D['tsh']=D.tg/D.TT; D['aysh']=D.ay/D.AY.clip(lower=1); D['tps']=D.tg/D.offense_snaps
D=D.sort_values(['season','posteam','pid','week']).reset_index(drop=True)
feats=[]
for (y,t,pid),gp in D.groupby(['season','posteam','pid']):
    w=gp.week.values
    for i in range(len(gp)):
        prev=gp.iloc[:i]; prev=prev[prev.week>=w[i]-10].tail(8)
        if len(prev)<2: continue
        age=w[i]-prev.week.values
        r=dict(idx=gp.index[i])
        for hl in (1.5,3,6):
            ww=0.5**(age/hl)
            r[f'tsh{hl}']=np.average(prev.tsh,weights=ww); r[f'ay{hl}']=np.average(prev.aysh,weights=ww)
            r[f'snap{hl}']=np.average(prev.offense_pct,weights=ww); r[f'tps{hl}']=np.average(prev.tps,weights=ww)
            r[f'ypt{hl}']=np.average(prev.ryd,weights=ww)/max(np.average(prev.tg,weights=ww),.1)
        r['snap_last']=prev.offense_pct.iloc[-1]; r['n']=len(prev)
        feats.append(r)
F=pd.DataFrame(feats).set_index('idx')
D=D.reset_index(drop=True) if False else D
D=D.join(F,how='inner')
D.to_parquet('/home/claude/exp/usage.parquet'); print(D.shape)
