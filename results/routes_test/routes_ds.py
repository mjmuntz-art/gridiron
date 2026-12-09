import pandas as pd, numpy as np
RAW='/home/claude/gridiron/data/raw/'
pl=pd.read_parquet(RAW+'players.parquet',columns=['gsis_id','position']); POS=dict(zip(pl.gsis_id,pl.position))
out=[]
for y in (2024,2025):
    part=pd.read_parquet(f'/home/claude/dl_part/part{y}.parquet',columns=['nflverse_game_id','play_id','possession_team','offense_players'])
    p=pd.read_parquet(RAW+f'pbp_{y}.parquet',columns=['game_id','play_id','week','posteam','season_type','qb_dropback','play_type','qb_scramble','qb_kneel','qb_spike','rusher_player_id','receiver_player_id','pass_attempt','sack','yards_gained','complete_pass'])
    p=p[(p.season_type=='REG')]
    m=p.merge(part.rename(columns={'nflverse_game_id':'game_id'}),on=['game_id','play_id'],how='inner')
    m=m[m.offense_players.fillna('')!='']
    db=m[(m.qb_dropback==1)&(m.qb_spike!=1)]
    run=m[(m.play_type=='run')&(m.qb_scramble!=1)&(m.qb_kneel!=1)]
    def explode(df,tag):
        e=df[['game_id','week','posteam','offense_players']].copy(); e['pid']=e.offense_players.str.split(';'); e=e.explode('pid')
        e=e[e.pid.map(POS).isin(['WR','TE','RB','FB'])]
        return e.groupby(['game_id','week','posteam','pid']).size().rename(tag)
    R=explode(db,'routes'); S=explode(run,'run_snaps')
    team=m.groupby(['game_id','posteam']).agg(DB=('qb_dropback',lambda s:(s==1).sum())).join(run.groupby(['game_id','posteam']).size().rename('RUNS'))
    tg=p[(p.pass_attempt==1)&(p.sack!=1)&p.receiver_player_id.notna()]
    T=tg.groupby(['game_id','posteam','receiver_player_id']).agg(tgt=('pass_attempt','size'),rec=('complete_pass','sum'),ryd=('yards_gained',lambda s:s[tg.loc[s.index,'complete_pass']==1].sum()))
    T.index.names=['game_id','posteam','pid']
    TT=tg.groupby(['game_id','posteam']).size().rename('TT')
    ru=p[(p.play_type=='run')&(p.qb_scramble!=1)&(p.qb_kneel!=1)&p.rusher_player_id.notna()]
    C=ru.groupby(['game_id','posteam','rusher_player_id']).agg(car=('yards_gained','size'),rushyd=('yards_gained','sum')); C.index.names=['game_id','posteam','pid']
    d=pd.concat([R,S],axis=1).fillna(0).reset_index()
    d=d.merge(T.reset_index(),on=['game_id','posteam','pid'],how='left').merge(C.reset_index(),on=['game_id','posteam','pid'],how='left').fillna(0)
    d=d.merge(team.reset_index(),on=['game_id','posteam']).merge(TT.reset_index(),on=['game_id','posteam'])
    d['season']=y; d['pos']=d.pid.map(POS); out.append(d)
D=pd.concat(out,ignore_index=True)
D['RUNS']=D.RUNS.fillna(0)
D.to_parquet('/home/claude/exp/routes.parquet'); print(D.shape); print(D.groupby('pos')[['routes','run_snaps','tgt','car']].mean().round(2))
