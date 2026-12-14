#!/usr/bin/env python3
"""Independent Phase 0.1 grading. Never runs forecasts or writes the production ledger."""
import argparse, hashlib, io, json, math, subprocess, urllib.request
from datetime import datetime, timezone
from pathlib import Path
import pandas as pd

REF = "62518820b87d40e5f84dfda37dd15faf71db95ae"
BASE = "https://github.com/nflverse/nflverse-data/releases/download/"
SOURCES = {
    "stats": "stats_player/stats_player_week_2026.parquet",
    "snaps": "snap_counts/snap_counts_2026.parquet",
    "players": "players/players.parquet",
}
MAP = {"pass_yds":"passing_yards","pass_att":"attempts","cmp":"completions","rush_yds":"rushing_yards","rec":"receptions","rec_yds":"receiving_yards"}

def sha(path):
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda:f.read(1048576),b""):
            h.update(chunk)
    return h.hexdigest()

def frozen(repo, path):
    return subprocess.check_output(["git","-C",str(repo),"show",f"{REF}:{path}"])

def require(df, cols, label):
    missing = set(cols) - set(df.columns)
    if missing:
        raise ValueError(f"{label}: missing columns {sorted(missing)}")

def grade(row, stat, snaps, completed):
    key = (row["game_id"],row["player_id"])
    if key[0] not in completed:
        return "pending_game",None,None
    n = snaps.get(key)
    if n is None or pd.isna(n):
        return "unresolved_participation",None,None
    actual = stat.get(key)
    if n == 0:
        if actual is not None and any(pd.notna(actual.get(k)) and actual[k]!=0 for k in [*MAP.values(),"rushing_tds","receiving_tds"]):
            return "unresolved_conflicting_evidence",None,None
        return "void",None,0.
    if actual is None:
        return "unresolved_stats",None,None
    field, side = MAP.get(row["stat"]),row["side"]
    if row["stat"] == "atd":
        if side not in ("YES","NO") or any(pd.isna(actual.get(k)) for k in ["rushing_tds","receiving_tds"]):
            return "unresolved_stats",None,None
        val = float(actual["rushing_tds"]+actual["receiving_tds"]>0)
        win = (val==1) if side=="YES" else (val==0)
    else:
        if field is None or side not in ("OVER","UNDER") or pd.isna(actual.get(field)):
            return "unresolved_stats",None,None
        val,line = float(actual[field]),float(row["line"])
        if val==line:
            return "push",val,0.
        win = (val>line) if side=="OVER" else (val<line)
    odds,stake = float(row["odds"]),float(row["stake"])
    if not math.isfinite(odds) or not math.isfinite(stake) or odds==0 or stake<=0:
        raise ValueError("invalid frozen odds or stake")
    return ("win" if win else "loss"),val,round(stake*(odds/100 if odds>0 else -100/odds) if win else -stake,3)

def metrics(df):
    settled = df[df.audit_result.isin(["win","loss"])].copy()
    out = {"rows":len(df),"counts":{str(k):int(v) for k,v in df.audit_result.value_counts().items()}}
    if len(settled):
        y=(settled.audit_result=="win").astype(float)
        p=settled.gridiron_p.astype(float)
        if not p.between(0,1).all():
            raise ValueError("invalid model probability")
        q=p.clip(1e-12,1-1e-12)
        out.update(hit_rate=float(y.mean()),brier=float(((p-y)**2).mean()),binary_log_loss=float((-y*q.map(math.log)-(1-y)*(1-q).map(math.log)).mean()))
        priced=df[df.audit_result.isin(["win","loss","push"])]
        out["hypothetical_roi_excluding_voids"]=float(priced.audit_profit.sum()/priced.stake.sum())
        # Never combine yards and counts in a single MAE. Include pushes in point-error analysis.
        if priced.stat.nunique()==1 and priced.stat.iloc[0]!="atd":
            errors=(priced.gridiron_median-priced.audit_actual).abs().dropna()
            out["median_mae"]=float(errors.mean()) if len(errors) else None
            out["median_mae_n"]=len(errors)
    return out

def self_test():
    row=dict(game_id="g",player_id="p",stat="rec",side="OVER",line=4,odds=-110,stake=1)
    cases=[(5,1,True,"win"),(3,1,True,"loss"),(4,1,True,"push"),(0,0,True,"void"),(5,0,True,"unresolved_conflicting_evidence"),(5,None,True,"unresolved_participation"),(None,1,True,"unresolved_stats"),(5,1,False,"pending_game")]
    for v,n,done,expected in cases:
        actual={} if v is None else {("g","p"):{"receptions":v}}
        snaps={} if n is None else {("g","p"):n}
        assert grade(row,actual,snaps,{"g"} if done else set())[0]==expected
    print("8 synthetic grading checks passed",flush=True)

def main():
    ap=argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--repo",type=Path,default=Path.cwd())
    ap.add_argument("--output",type=Path)
    ap.add_argument("--self-test",action="store_true")
    a=ap.parse_args()
    self_test()
    if a.self_test:
        return
    if a.output is None:
        ap.error("--output required")
    repo,out=a.repo.resolve(),a.output.resolve()
    if out==repo or repo in out.parents:
        raise SystemExit("Output must be outside repository")
    if out.exists():
        raise SystemExit("Output directory already exists")
    graw=frozen(repo,"predictions/ledger/games.csv")
    praw=frozen(repo,"predictions/ledger/picks.csv")
    g=pd.read_csv(io.BytesIO(graw))
    p=pd.read_csv(io.BytesIO(praw),dtype={"player_id":str})
    p=p[(p.season==2026)&(p.week==14)].copy()
    g=g[(g.season==2026)&(g.week==14)]
    completed=set(g.loc[g.home_score.notna()&g.away_score.notna(),"game_id"])
    out.mkdir(parents=True)
    inputs={}
    for name,path in SOURCES.items():
        dst=out/f"{name}.parquet"
        url=BASE+path
        print(f"Fetching {name} from nflverse",flush=True)
        urllib.request.urlretrieve(url,dst)
        inputs[name]={"source":url,"sha256":sha(dst),"retrieved_utc":datetime.now(timezone.utc).isoformat()}
    s=pd.read_parquet(out/"stats.parquet")
    require(s,["season","week","season_type","game_id","player_id",*MAP.values(),"rushing_tds","receiving_tds"],"player stats")
    s=s[(s.season==2026)&(s.week==14)&(s.season_type=="REG")&s.game_id.isin(completed)]
    if s.duplicated(["game_id","player_id"]).any():
        raise ValueError("duplicate player-stat keys")
    stat=s.set_index(["game_id","player_id"]).to_dict("index")
    ids=pd.read_parquet(out/"players.parquet")
    require(ids,["gsis_id","pfr_id"],"player identity")
    ids=ids[["gsis_id","pfr_id"]].dropna().drop_duplicates()
    ambiguous=ids[ids.pfr_id.duplicated(keep=False)].pfr_id.unique()
    ids=ids[~ids.pfr_id.isin(ambiguous)]
    n=pd.read_parquet(out/"snaps.parquet")
    require(n,["game_id","pfr_player_id","offense_snaps"],"snap counts")
    n=n[n.game_id.isin(completed)].merge(ids,left_on="pfr_player_id",right_on="pfr_id",how="left",validate="many_to_one")
    unmapped=int(n.gsis_id.isna().sum())
    n=n.dropna(subset=["gsis_id"])
    if n.duplicated(["game_id","gsis_id"]).any():
        raise ValueError("duplicate mapped snap-count keys")
    snap=n.set_index(["game_id","gsis_id"]).offense_snaps.to_dict()
    rows=[grade(r,stat,snap,completed) for r in p.to_dict("records")]
    p[["audit_result","audit_actual","audit_profit"]]=pd.DataFrame(rows,index=p.index)
    summary={"baseline_commit":REF,"completed_game_count":len(completed),"frozen_ledger_sha256":hashlib.sha256(praw).hexdigest(),"frozen_games_sha256":hashlib.sha256(graw).hexdigest(),"inputs":inputs,"ambiguous_pfr_ids":len(ambiguous),"unmapped_snap_rows":unmapped,"all":metrics(p),"by_card":{str(k):metrics(v) for k,v in p.groupby("card")},"by_card_stat":{f"{k[0]}:{k[1]}":metrics(v) for k,v in p.groupby(["card","stat"])},"limitations":["Selected-side binary scores exclude pushes and voids; no-vig comparison not yet implemented.","ATD follows frozen rushing/receiving-TD definition, not necessarily actual book settlement rules.","Reconcile unresolved rows against official gamebooks; never assume missing stats mean zero.","Median MAE is selected-card only; not whole player universe."]}
    (out/"frozen_picks.csv").write_bytes(praw)
    (out/"frozen_games.csv").write_bytes(graw)
    p.to_csv(out/"graded_picks.csv",index=False)
    (out/"summary.json").write_text(json.dumps(summary,indent=2,allow_nan=False)+"\n")
    print(json.dumps(summary,indent=2,allow_nan=False))

if __name__=="__main__":
    main()
