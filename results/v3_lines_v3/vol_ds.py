import json,numpy as np,pandas as pd
tg=pd.read_parquet('/home/claude/gridiron/data/team_games.parquet'); tg=tg[tg.season_type=='REG']
rows=[]
for f in ['data/s1a.jsonl','data/s1b.jsonl','data/h2a.jsonl','data/h2b.jsonl','data/d15a.jsonl','data/d15b.jsonl']:
    ver='new' if ('s1' in f or 'h2' in f) else 'old'
    for l in open(f):
        r=json.loads(l)
        if ver=='old' and r['season']==2026: continue
        for t,o,home in ((r['home'],r['away'],1),(r['away'],r['home'],0)):
            T=r['team'][t]
            rows.append(dict(ver=ver,season=r['season'],week=r['week'],game_id=r['game_id'],team=t,opp=o,home=home,
                sim_pa=T['pass_att'][0],sim_ra=T['rush_att'][0],sim_plays=T['plays'][0],sim_pts=T['pts'][0],
                spread=(r['spread_line'] if home else -r['spread_line']),total=r['total_line'],
                margin=(r['home_score']-r['away_score'])*(1 if home else -1)))
d=pd.DataFrame(rows)
a=tg.set_index(['game_id','team'])
d=d.join(a[['pa','ra']],on=['game_id','team'])
# pregame features from team_games of earlier weeks
def prior(season,week,team,col,opp=False):
    s=tg[(tg.season==season)&(tg.week<week)&(tg.team==team)]
    return s[col].mean() if len(s) else np.nan
feat=[]
for r in d.itertuples():
    s=tg[(tg.season==r.season)&(tg.week<r.week)&(tg.team==r.team)]
    o=tg[(tg.season==r.season)&(tg.week<r.week)&(tg.opp==r.team)] if 'opp' in tg.columns else None
    feat.append(dict(pa_avg=s.pa.mean(),ra_avg=s.ra.mean(),pa_l3=s.sort_values('week').pa.tail(3).mean(),plays_avg=(s.pa+s.ra).mean()))
d=pd.concat([d.reset_index(drop=True),pd.DataFrame(feat)],axis=1)
d.to_parquet('/home/claude/exp/vol.parquet'); print(d.shape)
