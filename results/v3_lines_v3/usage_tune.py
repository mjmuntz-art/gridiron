import sys; sys.path.insert(0,'/home/claude/gridiron')
import pandas as pd, numpy as np, gridiron.forecast as F
D=pd.read_parquet('/home/claude/exp/usage.parquet')
season=int(sys.argv[1]); ctx=F.Context(); g=ctx.games
G=g[(g.season==season)&g.week.between(5,13)&(g.game_type=='REG')]
QB={(r.week,t):ctx.expected_qb(season,r.week,t) for r in G.itertuples() for t in (r.home_team,r.away_team)}
for hl,k in [(4,1),(10,1),(6,0.5),(6,2),(20,1)]:
    F.SWP_HL,F.SWP_K=hl,k; err=[]
    for r in G.itertuples():
        for t in (r.home_team,r.away_team):
            _,targ,_,_=ctx.usage(season,r.week,t,QB[(r.week,t)]); sh={pid:v for pid,v,_ in targ}
            a=D[(D.game_id==r.game_id)&(D.posteam==t)]
            err+= [abs(sh.get(x.pid,0)-x.tsh)*x.TT for x in a.itertuples()]
    print(season,hl,k,round(np.mean(err),3),flush=True)
