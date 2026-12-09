import json,numpy as np,pandas as pd,sys
sys.path.insert(0,'/home/claude/gridiron'); from gridiron.score_backtest import positions
pos=positions(); rows=[]; rng=np.random.default_rng(0)
CNT=('rec','targets','carries','cmp','pass_att')
for f in sys.argv[1:]:
    for l in open(f):
        r=json.loads(l)
        for p in r['players']:
            if 'dist' not in p or not p['played']: continue
            g='QB' if p['is_qb'] else {'RB':'RB','FB':'RB','WR':'WR','TE':'TE'}.get(pos.get(p['pid']))
            if g is None: continue
            for st,vc in p['dist'].items():
                vc=np.array(vc); n=vc[:,1].sum(); cdf=np.cumsum(vc[:,1])/n
                med=vc[np.searchsorted(cdf,.5),0]
                if med<(2 if st in CNT else 15): continue
                if g!='QB' and st in ('pass_yds','cmp','pass_att'): continue
                if g=='QB' and st in ('rec','targets','rec_yds'): continue
                a=p['actual'][st]
                lo=vc[vc[:,0]<a,1].sum()/n; hi=vc[vc[:,0]<=a,1].sum()/n
                rows.append(dict(g=g,st=st,pit=rng.uniform(lo,hi)))
x=pd.DataFrame(rows)
t=x.groupby(['g','st']).pit.agg(n='size',lo5=lambda s:(s<.05).mean(),lo20=lambda s:(s<.2).mean(),mid=lambda s:((s>.25)&(s<.75)).mean(),hi20=lambda s:(s>.8).mean(),hi5=lambda s:(s>.95).mean())
print(t.round(3).to_string()); print('ideal lo5 .05 lo20 .20 mid .50 hi20 .20 hi5 .05')
