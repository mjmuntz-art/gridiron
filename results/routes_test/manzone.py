import pandas as pd, numpy as np
RAW='/home/claude/gridiron/data/raw/'
pl=pd.read_parquet(RAW+'players.parquet',columns=['gsis_id','position']); POS=dict(zip(pl.gsis_id,pl.position))
rows=[]
for y in (2024,2025):
    part=pd.read_parquet(f'/home/claude/dl_part/part{y}.parquet',columns=['nflverse_game_id','play_id','offense_players','defense_man_zone_type'])
    p=pd.read_parquet(RAW+f'pbp_{y}.parquet',columns=['game_id','play_id','week','posteam','defteam','season_type','qb_dropback','qb_spike','pass_attempt','sack','receiver_player_id','complete_pass','yards_gained'])
    m=p[(p.season_type=='REG')&(p.qb_dropback==1)&(p.qb_spike!=1)].merge(part.rename(columns={'nflverse_game_id':'game_id'}),on=['game_id','play_id'])
    m['cv']=m.defense_man_zone_type.map({'MAN_COVERAGE':'man','ZONE_COVERAGE':'zone'})
    print(y, m.defense_man_zone_type.value_counts(dropna=False).head().to_dict())
    m=m[m.cv.notna()]
    m['tgt']=((m.pass_attempt==1)&(m.sack!=1)&m.receiver_player_id.notna()).astype(int)
    m['ryd']=np.where(m.complete_pass==1,m.yards_gained,0)
    e=m[['game_id','week','posteam','defteam','cv','offense_players','receiver_player_id','tgt','ryd']].copy()
    e['pid']=e.offense_players.str.split(';'); e=e.explode('pid'); e=e[e.pid.map(POS).isin(['WR','TE','RB'])]
    e['t']=((e.receiver_player_id==e.pid)&(e.tgt==1)).astype(int); e['y']=np.where(e.t==1,e.ryd,0)
    g=e.groupby(['game_id','week','posteam','defteam','pid','cv']).agg(rt=('t','size'),tg=('t','sum'),yd=('y','sum')).unstack('cv',fill_value=0)
    g.columns=[f'{a}_{b}' for a,b in g.columns]; g=g.reset_index()
    team=m.groupby(['game_id','posteam','cv']).size().unstack(fill_value=0).add_prefix('T_').reset_index()
    g=g.merge(team,on=['game_id','posteam']); g['season']=y; g['pos']=g.pid.map(POS); rows.append(g)
D=pd.concat(rows,ignore_index=True)
D.to_parquet('/home/claude/exp/manzone.parquet'); print(D.shape); print(D.filter(like='T_').mean().round(1).to_dict())
