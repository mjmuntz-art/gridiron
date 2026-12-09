import pandas as pd, numpy as np, json
RAW='/home/claude/gridiron/data/raw/'
U=pd.read_parquet('/home/claude/exp/usage.parquet')
U=U[U.position.isin(['RB','FB'])]
C=[]
for y in (2024,2025,2026):
    p=pd.read_parquet(RAW+f'pbp_{y}.parquet',columns=['game_id','posteam','play_type','qb_kneel','qb_scramble','rusher_player_id','yards_gained','season_type'])
    r=p[(p.season_type=='REG')&(p.play_type=='run')&(p.qb_kneel!=1)&(p.qb_scramble!=1)&p.rusher_player_id.notna()]
    g=r.groupby(['game_id','posteam','rusher_player_id']).agg(car=('yards_gained','size'),rushyd=('yards_gained','sum')).reset_index()
    tot=r.groupby(['game_id','posteam']).size().rename('R').reset_index()
    C.append(g.merge(tot,on=['game_id','posteam']))
C=pd.concat(C).rename(columns={'rusher_player_id':'pid'})
U=U.merge(C,on=['game_id','posteam','pid'],how='left').fillna({'car':0,'rushyd':0})
U=U.sort_values(['season','posteam','pid','week']).reset_index(drop=True)
U['R']=U.groupby('game_id').R.transform('max')
U['csh']=U.car/U.R
f=[]
for (y,t,pid),gp in U.groupby(['season','posteam','pid']):
    for i in range(len(gp)):
        prev=gp.iloc[:i].tail(8); r={'idx':gp.index[i]}
        if len(prev)>=2:
            age=gp.week.values[i]-prev.week.values; ww=0.5**(age/8)
            r['csh8']=np.average(prev.csh,weights=ww); r['csh_last']=prev.csh.iloc[-1]
            r['snap8']=np.average(prev.offense_pct,weights=ww)
            r['ypc8']=prev.rushyd.sum()/max(prev.car.sum(),1); r['car_tot']=prev.car.sum()
        f.append(r)
F=pd.DataFrame(f).set_index('idx'); U=U.join(F)
# sim projections
S={}
for fn in ['s1a','s1b','h2a','h2b']:
    for l in open(f'/home/claude/gridiron/data/{fn}.jsonl'):
        r=json.loads(l)
        for p in r['players']:
            S[(r['game_id'],p['pid'])]=(p['carries'][0],p['rush_yds'][0], p['carries'][2])
U['sim_car']=[S.get((g,p),(np.nan,))[0] for g,p in zip(U.game_id,U.pid)]
U['sim_ryd']=[S.get((g,p),(np.nan,np.nan))[1] for g,p in zip(U.game_id,U.pid)]
U.to_parquet('/home/claude/exp/rush.parquet'); print(U.shape, U.sim_car.notna().sum())
