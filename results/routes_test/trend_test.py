import sys; sys.path.insert(0,'/home/claude/gridiron')
import pandas as pd, numpy as np, gridiron.forecast as F
D=pd.read_parquet('/home/claude/exp/usage.parquet')
season=int(sys.argv[1]); ctx=F.Context(); g=ctx.games
G=g[(g.season==season)&g.week.between(5,13)&(g.game_type=='REG')]
p=ctx.pbp(season); runs=p[(p.play_type=='run')&(p.qb_kneel!=1)&(p.qb_scramble!=1)&p.rusher_player_id.notna()]
R=runs.groupby(['game_id','posteam']).size(); C=runs.groupby(['game_id','posteam','rusher_player_id']).size()
QB={(r.week,t):ctx.expected_qb(season,r.week,t) for r in G.itertuples() for t in (r.home_team,r.away_team)}
for flag in (False,True):
    F.USE_SNAP_TREND=flag; et=[]; ec=[]
    for r in G.itertuples():
        for t in (r.home_team,r.away_team):
            rush,targ,_,_=ctx.usage(season,r.week,t,QB[(r.week,t)]); sh={pid:v for pid,v,_ in targ}; rs=dict(rush)
            a=D[(D.game_id==r.game_id)&(D.posteam==t)]
            et+=[abs(sh.get(x.pid,0)-x.tsh)*x.TT for x in a.itertuples()]
            tot=R.get((r.game_id,t),0)
            for (gid,tm,pid),c in C[C.index.get_level_values(0)==r.game_id].items():
                if tm==t and c>=3: ec.append(abs(rs.get(pid,0)*tot-c))
    print(season,'snap trend',flag,'targets MAE',round(np.mean(et),3),'carries MAE',round(np.mean(ec),3),flush=True)
