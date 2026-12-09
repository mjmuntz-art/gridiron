# Grade Gridiron backtest projections against V3 frozen sportsbook lines.
# usage: line_grade.py frozen.csv out_prefix bt1.jsonl bt2.jsonl ...
import sys, json, re, numpy as np, pandas as pd
sys.path.insert(0,'/home/claude/gridiron')
RAW='/home/claude/gridiron/data/raw/'
import os
USE_FIX=os.environ.get('NOFIX') is None
fz=pd.read_csv(sys.argv[1],low_memory=False); out=sys.argv[2]; files=sys.argv[3:]
fix={k:v for k,v in json.load(open('/home/claude/gridiron/data/median_fix.json')).items() if k!='note'}
pl=pd.read_parquet(RAW+'players.parquet')
namecol='display_name' if 'display_name' in pl.columns else 'full_name'
NM=dict(zip(pl.gsis_id,pl[namecol]))
def norm(s):
    s=str(s).lower().replace('.','').replace("'",'').replace('-',' ')
    s=re.sub(r'\b(jr|sr|ii|iii|iv|v)\b','',s); return re.sub(r'\s+',' ',s).strip()
MK={'Receiving Yards':'rec_yds','Rushing Yards':'rush_yds','Receptions':'rec','Passing Yards':'pass_yds',
    'Passing Attempts':'pass_att','Passing Completions':'cmp','Anytime TD':'atd'}
grid=np.arange(0.05,0.96,0.05)
# Gridiron player rows keyed by (season, week, team, normalized name)
G={}; GL={}
for f in files:
    for l in open(f):
        r=json.loads(l)
        if r['season']!=2026: continue
        for p in r['players']:
            nm=norm(NM.get(p['pid'],p['name'])); key=(r['week'],p['team'])
            G[key+(nm,)]=p
            GL.setdefault(key+(nm.split(' ')[-1],),[]).append(p)
weeks=sorted({k[0] for k in G})
fz=fz[(fz.Season==2026)&fz.Week.isin(weeks)&fz.Market.isin(MK)].copy()
fz['nm']=fz.Player.map(norm)
def find(r):
    p=G.get((r.Week,r.Team,r.nm))
    if p is None:
        c=GL.get((r.Week,r.Team,r.nm.split(' ')[-1]),[])
        if len(c)==1: p=c[0]
    return p
def pover(p,stat,L):
    if stat=='atd': return p.get('p_anytime_td')
    if 'dist' in p and stat in p['dist']:
        vc=np.array(p['dist'][stat]); n=vc[:,1].sum()
        fx=fix.get(('QB|' if p['is_qb'] else 'RB|')+stat,1.0) if (p['is_qb'] or p['carries'][0]>=3) else 1.0
        if not USE_FIX: fx=1.0
        po=vc[vc[:,0]*fx>L,1].sum()/n
        return float(np.clip(po,0.5/n,1-0.5/n)), bool(0.05<po<0.95)
    if 'qs' not in p or stat not in p['qs']: return None
    g='QB' if p['is_qb'] else None
    q=np.array(p['qs'][stat])
    if g: q=q*fix.get(f"QB|{stat}",1.0)
    # (non-QB fixes by position need position; apply RB fixes when listed and player has carries)
    elif p['carries'][0]>=3: q=q*fix.get(f"RB|{stat}",1.0)
    return float(1-np.interp(L,q,grid,left=0.0,right=1.0)), bool(q[0]<L<q[-1])
rows=[]; miss=0
for r in fz.itertuples():
    p=find(r)
    if p is None: miss+=1; continue
    st=MK[r.Market]
    act=(p['actual']['rush_td']+p['actual']['rec_td']>0)*1.0 if st=='atd' else p['actual'][st]
    if st=='atd': po=p.get('p_anytime_td'); inr=True
    else:
        res=pover(p,st,r.Line)
        if res is None: continue
        po,inr=res
    side_over=r.Direction in ('OVER','YES')
    pm=po if side_over else 1-po
    if st=='atd': hit = act>0 if side_over else act==0
    else:
        if act==r.Line: continue   # push
        hit = (act>r.Line) if side_over else (act<r.Line)
    o=float(r.Odds); dec=1+(o/100 if o>0 else 100/abs(o))
    v3=r.V3EstimatedHitP
    v3=float(str(v3).rstrip('%'))/(100 if '%' in str(v3) else 1) if pd.notna(v3) and str(v3)!='' else np.nan
    rows.append(dict(week=r.Week,player=r.Player,team=r.Team,pos=r.Pos,market=r.Market,dir=r.Direction,line=r.Line,
        main=r.LineType=='MAIN',mainline=r.MainLine,book=r.Book,odds=o,dec=dec,p_model=pm,in_range=inr,p_v3=v3,
        played=bool(p['played']),act=act,hit=float(hit)))
d=pd.DataFrame(rows)
print(f"V3 lines in Gridiron weeks {weeks[0]}-{weeks[-1]}: {len(fz)}; matched {len(d)+0}; unmatched {miss}")
# market fair probability: no-vig where both sides of the same book/line exist, else raw implied
d['imp']=1/d.dec
k=['week','player','market','line','book']
both=d.groupby(k).dir.transform('nunique')==2
s=d.groupby(k).imp.transform('sum')
d['p_mkt']=np.where(both,d.imp/s,d.imp); d['novig']=both
d.to_parquet(out+'_rows.parquet')
