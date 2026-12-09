import pandas as pd, numpy as np
D=pd.read_parquet('/home/claude/exp/manzone.parquet').sort_values(['season','posteam','pid','week']).reset_index(drop=True)
D['rt']=D.rt_man+D.rt_zone; D['tg']=D.tg_man+D.tg_zone; D['yd']=D.yd_man+D.yd_zone
# opponent man rate (prior weeks, as defense)
dm=D.drop_duplicates(['game_id','posteam'])[['season','week','defteam','T_man','T_zone']]
def opp_rate(s,w,t,K=150):
    x=dm[(dm.season==s)&(dm.defteam==t)&(dm.week<w)]
    lg=dm[(dm.season==s)&(dm.week<w)]; L=lg.T_man.sum()/max((lg.T_man+lg.T_zone).sum(),1)
    return (x.T_man.sum()+K*L)/((x.T_man+x.T_zone).sum()+K), L
cache={}
rows=[]
for K in (60,):
  for (y,t,pid),g in D.groupby(['season','posteam','pid']):
    for i in range(2,len(g)):
        prev=g.iloc[max(0,i-8):i]; c=g.iloc[i]
        if c.rt<5: continue
        R=prev.rt.sum(); 
        if R<30: continue
        tpr=prev.tg.sum()/R; ypr=prev.yd.sum()/R
        tm=(prev.tg_man.sum()+K*tpr)/(prev.rt_man.sum()+K); tz=(prev.tg_zone.sum()+K*tpr)/(prev.rt_zone.sum()+K)
        ym=(prev.yd_man.sum()+K*ypr)/(prev.rt_man.sum()+K); yz=(prev.yd_zone.sum()+K*ypr)/(prev.rt_zone.sum()+K)
        key=(y,c.week,c.defteam)
        if key not in cache: cache[key]=opp_rate(*key)
        om,L=cache[key]
        # baseline mix = this player's own usual exposure to man (team-level league-ish); predicted mix shifts by opponent
        mix_usual=prev.rt_man.sum()/R
        mix_pred=float(np.clip(mix_usual+(om-L),0,1))
        mix_act=c.rt_man/c.rt
        rows.append(dict(season=y,pos=c.pos,tg=c.tg,yd=c.yd,rt=c.rt,
            A=tpr*c.rt, B_act=c.rt*(mix_act*tm+(1-mix_act)*tz), C=c.rt*(mix_pred*tm+(1-mix_pred)*tz),
            Ay=ypr*c.rt, By_act=c.rt*(mix_act*ym+(1-mix_act)*yz), Cy=c.rt*(mix_pred*ym+(1-mix_pred)*yz)))
X=pd.DataFrame(rows); mae=lambda a,b: np.mean(np.abs(a-b))
for s in (2024,2025):
    t=X[X.season==s]
    print(s,'n',len(t),'| TARGETS usual rate',round(mae(t.A,t.tg),4),' man/zone w/ ACTUAL game coverage (hindsight)',round(mae(t.B_act,t.tg),4),' man/zone w/ PREDICTED coverage',round(mae(t.C,t.tg),4))
    print('      | REC YDS usual',round(mae(t.Ay,t.yd),3),' hindsight',round(mae(t.By_act,t.yd),3),' predicted',round(mae(t.Cy,t.yd),3))
    for p in ('WR','TE'):
        u=t[t.pos==p]; print(f'      {p}: tgt {mae(u.A,u.tg):.4f} -> {mae(u.C,u.tg):.4f}  yds {mae(u.Ay,u.yd):.3f} -> {mae(u.Cy,u.yd):.3f}')
