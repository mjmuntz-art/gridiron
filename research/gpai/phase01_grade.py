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
    "schedule": "schedules/games.csv",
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


# Separate archived forecast vintage; do not substitute for frozen-card probabilities.
VINTAGE = "6cf2306cc2c4ab4328e8cd68f106dfcde6a9073e"
VINTAGE_MAP = MAP | {"pass_td":"passing_tds","int":"passing_interceptions","carries":"carries","targets":"targets"}
NICK = dict(zip("ARI ATL BAL BUF CAR CHI CIN CLE DAL DEN DET GB HOU IND JAX KC LA LAC LV MIA MIN NE NO NYG NYJ PHI PIT SEA SF TB TEN WAS".split(),
    "cardinals falcons ravens bills panthers bears bengals browns cowboys broncos lions packers texans colts jaguars chiefs rams chargers raiders dolphins vikings patriots saints giants jets eagles steelers seahawks 49ers buccaneers titans commanders".split()))

def norm(v):
    return "".join(c for c in str(v).casefold() if c.isalnum())

def ip(odds):
    o=float(odds)
    if not math.isfinite(o) or abs(o)<100:
        raise ValueError("invalid American price")
    return 100/(o+100) if o>0 else -o/(-o+100)

# Postgame adjudication only; these facts must never enter forecasting features.
ADJUDICATION = {
 ("2026_14_CHI_MIA","00-0036275"): {"name":"D'Andre Swift","team":"CHI","snap_zero":True,"source":"https://fantasy-www.nfl.com/news/nfl-week-14-inactives-players-ruled-out-sunday-2026-season","reason":"official game-day inactive list"},
 ("2026_14_TB_BAL","00-0033921"): {"name":"Chris Godwin Jr.","team":"TB","snap_zero":True,"source":"https://www.buccaneers.com/news/bucs-ravens-inactives-chris-godwin-jr-sidelined-sundays-game","reason":"official team inactive announcement"},
 ("2026_14_TEN_DET","00-0039139"): {"name":"Jahmyr Gibbs","team":"DET","snap_zero":True,"source":"https://www.detroitlions.com/news/inactives-lions-vs-titans-moore-gibbs-wagner","reason":"official team inactive announcement"},
 ("2026_14_HOU_WAS","00-0035685"): {"name":"David Montgomery","team":"HOU","snap_zero":True,"source":"https://www.houstontexans.com/news/houston-texans-transactions-12-09-2026","reason":"reserve/injured transaction December 9; no offensive snaps in independent snap feed"},
 ("2026_14_KC_CIN","00-0038619"): {"name":"Andrei Iosivas","team":"CIN","offense_snaps":15,"stat":"rec","actual":0,"source":"https://static.www.nfl.com/image/upload/v1797247466/gamecenter/ac412c64-4feb-11f1-abca-2c54536568a9.pdf","reason":"gamebook pp. 3,18: 15 offensive snaps; zero official receptions"},
}
def reconcile(row, result, stat, snap, completed):
    key=(row["game_id"],row["player_id"])
    evidence=ADJUDICATION.get(key)
    if evidence is None or key[0] not in completed:
        return result,""
    if norm(row["player"])!=norm(evidence["name"]) or row["gteam"]!=evidence["team"]:
        return ("unresolved_adjudication_identity",None,None),evidence["source"]
    if evidence.get("snap_zero"):
        if snap.get(key,0)>0 or result[0] in ("win","loss","push"):
            return ("unresolved_conflicting_evidence",None,None),evidence["source"]
        return grade(row,stat,snap|{key:0},completed),evidence["source"]
    if row["stat"]!=evidence["stat"]:
        return result,""
    if key in snap and snap[key]!=evidence["offense_snaps"]:
        return ("unresolved_conflicting_evidence",None,None),evidence["source"]
    existing=stat.get(key,{}).get(MAP[row["stat"]])
    if pd.notna(existing) and existing!=evidence["actual"]:
        return ("unresolved_conflicting_evidence",None,None),evidence["source"]
    return grade(row,stat|{key:stat.get(key,{})|{MAP[row["stat"]]:evidence["actual"]}},snap|{key:evidence["offense_snaps"]},completed),evidence["source"]

def kickoff_map(schedule):
    require(schedule,["game_id","season","week","gameday","gametime","home_team","away_team"],"schedule")
    d=schedule[(schedule.season==2026)&(schedule.week==14)].copy()
    if d.game_id.duplicated().any(): raise ValueError("duplicate schedule games")
    d["kickoff"]=pd.to_datetime(d.gameday+" "+d.gametime,errors="coerce").dt.tz_localize("America/New_York",ambiguous="NaT",nonexistent="NaT").dt.tz_convert("UTC")
    return d.set_index("game_id").to_dict("index")

def before_kickoff(stamp, game):
    if not game or pd.isna(game.get("kickoff")): return False
    ts=pd.Timestamp(stamp)
    return pd.notna(ts) and ts.tzinfo is not None and ts<game["kickoff"]

def player_name_index(players):
    columns=[c for c in ("display_name","full_name","football_name") if c in players]
    if not columns: raise ValueError("no player identity names")
    index={}
    for _,r in players.iterrows():
        if pd.isna(r.gsis_id): continue
        for c in columns:
            if pd.notna(r[c]) and norm(r[c]):
                index.setdefault(norm(r[c]),set()).add(r.gsis_id)
    return index

def pair_market(row, odds, games, names=None, schedule=None):
    # Exact selected quote, then opposite side on the same event, entity, book,
    # line, capture and alternate/main designation. No closing-price substitution.
    if row["stat"]=="atd":
        return "atd_excluded",None
    if float(row["line"])%1!=.5:
        return "non_half_line_excluded",None
    if names is not None and names.get(norm(row["player"]),set())!={row["player_id"]}:
        return "canonical_identity_unverified",None
    if schedule is not None:
        sg=schedule.get(row["game_id"])
        if not before_kickoff(row["captured_at"],sg) or not before_kickoff("2026-12-09T19:30:58Z",sg):
            return "schedule_cutoff_unverified",None
        if row["gteam"] not in (sg["home_team"],sg["away_team"]):
            return "player_team_mismatch",None
    side=row["side"]
    if side not in ("OVER","UNDER"):
        return "invalid_side",None
    mask=(odds.player.map(norm)==norm(row["player"])) & (odds.stat==row["stat"]) & (odds.book==row["book"]) & (odds.side==side) & (odds.line==row["line"]) & (odds.odds==row["odds"]) & (odds.alt==row["alt"]) & (odds.capture_utc==pd.Timestamp(row["captured_at"]))
    selected=odds.loc[mask].drop_duplicates()
    if len(selected)!=1:
        return "selected_quote_missing" if selected.empty else "selected_quote_ambiguous",None
    s=selected.iloc[0]
    if pd.isna(s.event_id) or pd.isna(s.player_key) or not str(s.event_id).strip() or not str(s.player_key).strip():
        return "identity_missing",None
    game=games.get(row["game_id"])
    if not game:
        return "game_missing",None
    # Verify provider event against both team nicknames, not player name alone.
    if not NICK.get(game["home"]) or not NICK.get(game["away"]) or NICK[game["home"]] not in norm(s.home_name) or NICK[game["away"]] not in norm(s.away_name):
        return "event_team_mismatch",None
    if schedule is not None and s.kickoff_utc!=schedule[row["game_id"]]["kickoff"]:
        return "provider_schedule_mismatch",None
    if pd.isna(s.kickoff_utc) or s.capture_utc>=s.kickoff_utc:
        return "not_pregame",None
    other=odds.loc[(odds.event_id==s.event_id)&(odds.player_key==s.player_key)&(odds.stat==s.stat)&(odds.book==s.book)&(odds.line==s.line)&(odds.alt==s.alt)&(odds.capture_utc==s.capture_utc)&(odds.kickoff_utc==s.kickoff_utc)&(odds.side==("UNDER" if side=="OVER" else "OVER"))].drop_duplicates()
    if len(other)!=1:
        return "opposite_quote_missing" if other.empty else "opposite_quote_ambiguous",None
    p,q=ip(s.odds),ip(other.iloc[0].odds)
    return "matched",p/(p+q)

def binary_scores(y,p):
    q=p.clip(1e-12,1-1e-12)
    return {"brier":float(((p-y)**2).mean()),"log_loss":float((-y*q.map(math.log)-(1-y)*(1-q).map(math.log)).mean())}

def market_audit(repo,out,p,g,names,schedule):
    raw=subprocess.check_output(["git","-C",str(repo),"show",f"{VINTAGE}:data/odds/2026_wk14_early.parquet"])
    odds=pd.read_parquet(io.BytesIO(raw))
    require(odds,["player","stat","book","side","line","odds","alt","captured_at","commence","event_id","player_key","home_name","away_name"],"early odds")
    odds["capture_utc"]=pd.to_datetime(odds.captured_at,utc=True,errors="coerce")
    odds["kickoff_utc"]=pd.to_datetime(odds.commence,utc=True,errors="coerce")
    games=g.set_index("game_id").to_dict("index")
    pairs=[pair_market(r,odds,games,names,schedule) for r in p.to_dict("records")]
    m=p.copy()
    m[["market_status","no_vig_p"]]=pd.DataFrame(pairs,index=p.index)
    def score(x):
        z=x[(x.market_status=="matched") & x.audit_result.isin(["win","loss"])]
        result={"rows":len(x),"match_status":{str(k):int(v) for k,v in x.market_status.value_counts().items()},"resolved_matched":len(z)}
        if len(z):
            y=(z.audit_result=="win").astype(float)
            result.update(model=binary_scores(y,z.gridiron_p.astype(float)),market=binary_scores(y,z.no_vig_p.astype(float)))
        return result
    m.to_csv(out/"market_matched.csv",index=False)
    result={"archive_commit":VINTAGE,"odds_sha256":hashlib.sha256(raw).hexdigest(),"all":score(m),"by_card":{str(k):score(v) for k,v in m.groupby("card")},"by_card_stat":{f"{k[0]}:{k[1]}":score(v) for k,v in m.groupby(["card","stat"])},"limitations":"Selected frozen half-point non-ATD rows only. Exact paired prices; missing or ambiguous matches are excluded. Binary scores on identical resolved rows."}
    (out/"market_summary.json").write_text(json.dumps(result,indent=2,allow_nan=False)+"\n")
    print("MARKET AUDIT",json.dumps(result,allow_nan=False),flush=True)

def vintage_audit(repo,out,stat,snap,completed,schedule):
    raw=subprocess.check_output(["git","-C",str(repo),"show",f"{VINTAGE}:data/report/props.json"])
    report=json.loads(raw)
    metadata={x["label"]:x["value"] for x in report["meta"]}
    if metadata["Generated"]!="2026-12-09T19:16:30+00:00":
        raise ValueError("unexpected vintage timestamp")
    entries=[]
    for row in report["rows"]:
        k=(row["game_id"],row["player_id"])
        field=VINTAGE_MAP.get(row["stat"])
        status="eligible"
        if field is None: status="unsupported_stat"
        elif not before_kickoff(metadata["Generated"],schedule.get(k[0])) or not before_kickoff("2026-12-09T19:30:58Z",schedule.get(k[0])): status="schedule_cutoff_unverified"
        elif k[0] not in completed: status="pending_game"
        elif k not in snap or pd.isna(snap[k]): status="unresolved_participation"
        elif snap[k]==0: status="zero_offensive_snaps"
        elif k not in stat or pd.isna(stat[k].get(field)): status="unresolved_stats"
        base={x:row[x] for x in ("game_id","player_id","player","stat","pos")}
        if status!="eligible":
            entries.append(base|{"status":status})
            continue
        q=row["pcts"]
        if len(q)!=49 or not all(math.isfinite(x) for x in q) or any(b<a for a,b in zip(q,q[1:])):
            raise ValueError("invalid quantile grid")
        actual=float(stat[k][field])
        entries.append(base|{"status":status,"actual":actual,"p10":q[4],"p20":q[9],"p25_interpolated":(q[11]+q[12])/2,"p50":q[24]})
    v=pd.DataFrame(entries)
    v.to_csv(out/"vintage_percentiles.csv",index=False)
    def summarize(x):
        z=x[x.status=="eligible"]
        a={"rows":len(x),"statuses":{str(k):int(n) for k,n in x.status.value_counts().items()}}
        if len(z):
            for k in ("p10","p20","p25_interpolated","p50"):
                below=z.actual<z[k];equal=z.actual==z[k]
                nz=z[z[k]!=0]
                a[k]={"n":len(z),"below":float(below.mean()),"equal":float(equal.mean()),"above":float((z.actual>z[k]).mean()),"at_least":float((z.actual>=z[k]).mean()),"zero_thresholds":int((z[k]==0).sum()),"nonzero_n":len(nz),"nonzero_at_least":float((nz.actual>=nz[k]).mean()) if len(nz) else None}
            a["median_mae"]=float((z.actual-z.p50).abs().mean())
        return a
    result={"archive_commit":VINTAGE,"generated_utc":metadata["Generated"],"report_sha256":hashlib.sha256(raw).hexdigest(),"by_stat":{str(k):summarize(x) for k,x in v.groupby("stat")},"limitations":"Separate later pregame vintage, not original card. P25 linearly interpolated from P24/P26. Conditional on verified offensive participation, exported candidate pool only; tackles excluded; missing records are not zeros."}
    (out/"vintage_summary.json").write_text(json.dumps(result,indent=2,allow_nan=False)+"\n")
    print("VINTAGE AUDIT",json.dumps(result,allow_nan=False),flush=True)

def comparison_self_test():
    ts=pd.Timestamp("2026-12-09T14:26:01Z")
    row=dict(game_id="g",player="Player",stat="rec",book="book",side="OVER",line=4.5,odds=-120,alt=False,captured_at=ts)
    common=dict(player="Player",stat="rec",book="book",line=4.5,alt=False,capture_utc=ts,kickoff_utc=pd.Timestamp("2026-12-13T18:00Z"),event_id="e",player_key="p",home_name="Buffalo Bills",away_name="Green Bay Packers")
    o=pd.DataFrame([common|{"side":"OVER","odds":-120},common|{"side":"UNDER","odds":100}])
    games={"g":{"home":"BUF","away":"GB"}}
    status,p=pair_market(row,o,games)
    assert status=="matched" and abs(p-12/23)<1e-9
    assert pair_market(row,o.iloc[:1],games)[0]=="opposite_quote_missing"
    assert pair_market(row,o,{"g":{"home":"NE","away":"GB"}})[0]=="event_team_mismatch"
    assert pair_market(row|{"line":4},o,games)[0]=="non_half_line_excluded"
    assert pair_market(row,pd.concat([o,o.iloc[[1]].assign(odds=110)]),games)[0]=="opposite_quote_ambiguous"
    assert pair_market(row|{"player_id":"wrong"},o,games,{"player":{"right"}})[0]=="canonical_identity_unverified"
    assert before_kickoff(ts,{"kickoff":common["kickoff_utc"]})
    assert not before_kickoff(common["kickoff_utc"],{"kickoff":common["kickoff_utc"]})
    assert not before_kickoff(ts,None)
    assert not before_kickoff("2026-12-09",{"kickoff":common["kickoff_utc"]})
    assert pair_market(row|{"player_id":"p","gteam":"BUF"},o,games,{"player":{"p"}},{"g":{"kickoff":ts,"home_team":"BUF","away_team":"GB"}})[0]=="schedule_cutoff_unverified"
    print("11 market and chronology checks passed",flush=True)
    sample=dict(game_id="2026_14_KC_CIN",player_id="00-0038619",player="Andrei Iosivas",gteam="CIN",stat="rec",side="OVER",line=1.5,odds=-110,stake=1)
    key=(sample["game_id"],sample["player_id"])
    result=grade(sample,{}, {key:15},{key[0]})
    assert reconcile(sample,result,{}, {key:15},{key[0]})[0]==("loss",0.,-1.)
    assert reconcile(sample,result,{}, {key:14},{key[0]})[0][0]=="unresolved_conflicting_evidence"
    print("2 adjudication checks passed",flush=True)


def main():
    ap=argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--repo",type=Path,default=Path.cwd())
    ap.add_argument("--output",type=Path)
    ap.add_argument("--self-test",action="store_true")
    a=ap.parse_args()
    self_test()
    comparison_self_test()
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
        dst=out/(f"{name}.csv" if name=="schedule" else f"{name}.parquet")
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
    names=player_name_index(ids)
    schedule=kickoff_map(pd.read_csv(out/"schedule.csv"))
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
    p[["original_audit_result","original_audit_actual","original_audit_profit"]]=pd.DataFrame(rows,index=p.index)
    reconciled=[reconcile(r,res,stat,snap,completed) for r,res in zip(p.to_dict("records"),rows)]
    p[["audit_result","audit_actual","audit_profit"]]=pd.DataFrame([x[0] for x in reconciled],index=p.index)
    p["adjudication_source"]=[x[1] for x in reconciled]
    p[p.adjudication_source!=""].to_csv(out/"adjudicated_picks.csv",index=False)
    print("ADJUDICATION",p.loc[p.adjudication_source!="",["game_id","player","stat","original_audit_result","audit_result","audit_actual"]].to_string(index=False),flush=True)
    summary={"baseline_commit":REF,"completed_game_count":len(completed),"frozen_ledger_sha256":hashlib.sha256(praw).hexdigest(),"frozen_games_sha256":hashlib.sha256(graw).hexdigest(),"inputs":inputs,"ambiguous_pfr_ids":len(ambiguous),"unmapped_snap_rows":unmapped,"all":metrics(p),"by_card":{str(k):metrics(v) for k,v in p.groupby("card")},"by_card_stat":{f"{k[0]}:{k[1]}":metrics(v) for k,v in p.groupby(["card","stat"])},"limitations":["Selected-side binary scores exclude pushes and voids; matched market comparison is separate.","ATD follows frozen rushing/receiving-TD definition, not necessarily actual book settlement rules.","Reconcile unresolved rows against official gamebooks; never assume missing stats mean zero.","Median MAE is selected-card only; not whole player universe."]}
    (out/"frozen_picks.csv").write_bytes(praw)
    (out/"frozen_games.csv").write_bytes(graw)
    p.to_csv(out/"graded_picks.csv",index=False)
    (out/"summary.json").write_text(json.dumps(summary,indent=2,allow_nan=False)+"\n")
    print(json.dumps(summary,indent=2,allow_nan=False))
    market_audit(repo,out,p,g,names,schedule)
    vintage_audit(repo,out,stat,snap,completed,schedule)

if __name__=="__main__":
    main()
