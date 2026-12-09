import sys; sys.path.insert(0,'/home/claude/gridiron')
import pandas as pd, numpy as np, gridiron.forecast as F
D=pd.read_parquet('/home/claude/exp/usage.parquet')
season=int(sys.argv[1]); ctx=F.Context(); g=ctx.games
G=g[(g.season==season)&g.week.between(5,13)&(g.game_type=='REG')]
res={}
for flag in (False,True):
    F.USE_SWP=flag; err=[]
    for r in G.itertuples():
        for t in (r.home_team,r.away_team):
            qb=ctx.expected_qb(season,r.week,t)
            _,targ,_,_=ctx.usage(season,r.week,t,qb)
            sh={pid:v for pid,v,_ in targ}
            a=D[(D.game_id==r.game_id)&(D.posteam==t)]
            for x in a.itertuples(): err.append(abs(sh.get(x.pid,0)-x.tsh)*x.TT)
    res[flag]=np.mean(err)
print(season,'targets MAE  old:',round(res[False],3),' share-when-playing:',round(res[True],3), 'n',len(err))
