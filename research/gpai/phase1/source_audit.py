"""Retrospective identity and source coverage audit. No forecasts, no scoring, no historical availability inference."""
import argparse
import hashlib
import io
import json
from datetime import datetime, timezone
from pathlib import Path
import subprocess
import urllib.request
import pandas as pd
from identity import normalize

BASE = "https://github.com/nflverse/nflverse-data/releases/download/"
REF = "62518820b87d40e5f84dfda37dd15faf71db95ae"
ODDS_REF = "6cf2306cc2c4ab4328e8cd68f106dfcde6a9073e"
EXCLUDED = {
    "2026_14|Anthony Richardson Sr.|rush_yds|UNDER|44.5",
    "2026_14|Anthony Richardson Sr.|cmp|OVER|15.5",
    "2026_14|DeVonta Smith|rec|OVER|5.5",
    "2026_14|Anthony Richardson Sr.|pass_yds|OVER|163.5",
    "2026_14|DeVonta Smith|rec_yds|OVER|65.5",
    "2026_14|Travis Etienne Jr.|rush_yds|UNDER|51.5",
    "2026_14|Josh Allen|rush_yds|UNDER|30.5",
    "2026_14|Anthony Richardson Sr.|pass_att|OVER|27.5",
    "2026_14|Mike Washington|rush_yds|OVER|49.5",
    "2026_14|Aaron Jones Sr.|rec|UNDER|1.5",
    "2026_14|James Cook III|rush_yds|UNDER|92.5",
}
NAME_COLS = ("display_name","full_name","football_name","player_name","first_name","last_name")
NICK = dict(zip("ARI ATL BAL BUF CAR CHI CIN CLE DAL DEN DET GB HOU IND JAX KC LA LAC LV MIA MIN NE NO NYG NYJ PHI PIT SEA SF TB TEN WAS".split(),
    "cardinals falcons ravens bills panthers bears bengals browns cowboys broncos lions packers texans colts jaguars chiefs rams chargers raiders dolphins vikings patriots saints giants jets eagles steelers seahawks 49ers buccaneers titans commanders".split()))
def now():
    return datetime.now(timezone.utc).isoformat()
def digest(data):
    return hashlib.sha256(data).hexdigest()
def fetch(path, rawdir, manifest):
    url = BASE+path
    dst=rawdir/path.split("/")[-1]
    h=hashlib.sha256()
    size=0
    with urllib.request.urlopen(url,timeout=60) as src, dst.open("xb") as out:
        while chunk:=src.read(1024*1024):
            size+=len(chunk)
            if size>220_000_000: raise ValueError("source exceeds byte budget")
            h.update(chunk)
            out.write(chunk)
    manifest[path]={"url":url,"sha256":h.hexdigest(),"bytes":size,"retrieved_at":now(),
                    "availability_at":None,"availability_evidence":None,
                    "usage":"retrospective_only","schema_version":"observed_columns_v1","transform_version":"source_audit_v1"}
    return dst
def frozen(repo,ref,path,manifest):
    raw=subprocess.check_output(["git","-C",str(repo),"show",ref+":"+path])
    manifest[ref+":"+path]={"git_commit":ref,"path":path,"sha256":digest(raw),"bytes":len(raw),"retrieved_at":now(),"usage":"frozen_archive","availability_at":None}
    return raw
def require(df,cols):
    missing=set(cols)-set(df.columns)
    if missing: raise ValueError("missing columns: "+str(sorted(missing)))
def labels(row):
    values={str(row[c]) for c in NAME_COLS[:4] if c in row and pd.notna(row[c]) and str(row[c]).strip()}
    if all(c in row and pd.notna(row[c]) for c in ("first_name","last_name")):
        values.add(str(row["first_name"])+" "+str(row["last_name"]))
    return sorted(values)
def name_index(players):
    index={}
    for r in players.to_dict("records"):
        if pd.isna(r["gsis_id"]): continue
        for label in labels(r):
            index.setdefault(normalize(label),set()).add(str(r["gsis_id"]))
    return index
def diagnose(label, gsis, index, canonical):
    ids=index.get(normalize(label),set())
    if gsis not in canonical: return "canonical_id_absent"
    if not ids: return "label_absent"
    if gsis not in ids: return "label_maps_to_other_id"
    if len(ids)>1: return "name_collision"
    return "unique_name_match"
def roster_coverage(roster,year,canonical):
    require(roster,["season","week","team","gsis_id"])
    r=roster[roster.season.eq(year)].copy()
    ids=r.gsis_id.dropna().astype(str)
    teams=r.dropna(subset=["gsis_id","team"]).groupby(["week","gsis_id"]).team.nunique()
    return {"season":year,"rows":len(r),"weeks":sorted(int(x) for x in r.week.dropna().unique()),
            "missing_gsis_rows":int(r.gsis_id.isna().sum()),
            "unique_gsis":int(ids.nunique()),"gsis_rows_in_canonical":int(ids.isin(canonical).sum()),
            "multi_team_week_ids":int((teams>1).sum()),"columns":list(r.columns),
            "pregame_qualified_rows":0}
def event_check(q,schedule,quotes):
    s=schedule[schedule.game_id.eq(q["game_id"])]
    if len(s)!=1: return {"event_status":"schedule_missing_or_ambiguous"}
    game=s.iloc[0]
    kickoff=pd.to_datetime(str(game.gameday)+" "+str(game.gametime),errors="coerce")
    if pd.isna(kickoff): return {"event_status":"schedule_time_missing"}
    kickoff=kickoff.tz_localize("America/New_York",ambiguous="NaT",nonexistent="NaT").tz_convert("UTC")
    if pd.isna(kickoff): return {"event_status":"schedule_time_missing"}
    mask=(quotes.player.map(normalize)==normalize(q["player"]))&(quotes.stat==q["stat"])&(quotes.book==q["book"])&(quotes.side==q["side"])&(quotes.line==q["line"])&(quotes.odds==q["odds"])&(quotes.alt==q["alt"])&(pd.to_datetime(quotes.captured_at,utc=True,errors="coerce")==pd.Timestamp(q["captured_at"]))
    z=quotes.loc[mask].drop_duplicates()
    if len(z)!=1: return {"event_status":"selected_quote_missing_or_ambiguous","selected_quotes":len(z)}
    o=z.iloc[0]
    home=NICK.get(game.home_team); away=NICK.get(game.away_team)
    good=bool(home and away and home in normalize(str(o.home_name)) and away in normalize(str(o.away_name)))
    provider_kick=pd.to_datetime(o.commence,utc=True,errors="coerce")
    capture=pd.to_datetime(o.captured_at,utc=True,errors="coerce")
    if not good: status="team_mismatch"
    elif pd.isna(provider_kick) or kickoff!=provider_kick: status="kickoff_mismatch"
    elif pd.isna(capture) or capture>=kickoff: status="not_pregame"
    elif pd.isna(o.event_id) or pd.isna(o.player_key) or not str(o.event_id).strip() or not str(o.player_key).strip(): status="provider_id_missing"
    else: status="retrospective_event_match"
    return {"event_status":status,"event_id":str(o.event_id),"player_key":str(o.player_key),"provider_label":str(o.player),
            "schedule_kickoff":kickoff.isoformat(),"provider_kickoff":str(provider_kick),"capture":str(capture),
            "schedule_teams":[str(game.away_team),str(game.home_team)]}
def main():
    ap=argparse.ArgumentParser()
    ap.add_argument("--repo",type=Path,required=True);ap.add_argument("--output",type=Path,required=True)
    a=ap.parse_args()
    repo=a.repo.resolve();out=a.output.resolve()
    if repo==out or repo in out.parents: raise ValueError("output must be outside repo")
    out.mkdir(parents=True,exist_ok=False)
    rawdir=out/"raw";rawdir.mkdir()
    manifest={}
    # Release assets are current revisions, not historical as-of snapshots.
    players=pd.read_parquet(fetch("players/players.parquet",rawdir,manifest))
    require(players,["gsis_id","pfr_id"])
    canon=set(players.gsis_id.dropna().astype(str))
    index=name_index(players)
    pfr=players[["pfr_id","gsis_id"]].dropna().drop_duplicates()
    pfr_conflicts=int((pfr.groupby("pfr_id").gsis_id.nunique()>1).sum())
    roster_reports=[]
    for year in range(2018,2027):
        roster=pd.read_parquet(fetch(f"weekly_rosters/roster_weekly_{year}.parquet",rawdir,manifest))
        roster_reports.append(roster_coverage(roster,year,canon))
        if year==2026: r26=roster
    schedule=pd.read_csv(fetch("schedules/games.csv",rawdir,manifest))
    require(schedule,["game_id","season","week","gameday","gametime","home_team","away_team"])
    p=pd.read_csv(io.BytesIO(frozen(repo,REF,"predictions/ledger/picks.csv",manifest)),dtype={"player_id":str})
    p=p[p.pick_id.isin(EXCLUDED)]
    if len(p)!=11 or set(p.pick_id)!=EXCLUDED or p.pick_id.duplicated().any(): raise ValueError("frozen exclusion inventory mismatch")
    odds=pd.read_parquet(io.BytesIO(frozen(repo,ODDS_REF,"data/odds/2026_wk14_early.parquet",manifest)))
    require(odds,["player","stat","book","side","line","odds","alt","captured_at","commence","event_id","player_key","home_name","away_name"])
    s26=schedule[schedule.season.eq(2026)&schedule.week.eq(14)]
    roster=r26[r26.season.eq(2026)&r26.week.eq(14)]
    findings=[]
    for q in p.to_dict("records"):
        ident=q["player_id"]
        cp=players[players.gsis_id.eq(ident)]
        cr=roster[roster.gsis_id.eq(ident)]
        names=sorted({x for r in cp.to_dict("records") for x in labels(r)})
        rnames=sorted({x for r in cr.to_dict("records") for x in labels(r)})
        candidate_ids=sorted(index.get(normalize(q["player"]),set()))
        teams=sorted(str(x) for x in cr.team.dropna().unique())
        findings.append({"pick_id":q["pick_id"],"frozen_label":q["player"],"gsis_id":ident,
                         "game_id":q["game_id"],"ledger_team":q["gteam"],
                         "canonical_labels":names,"canonical_pfr_ids":sorted(str(x) for x in cp.pfr_id.dropna().unique()),
                         "normalized_label_candidate_ids":candidate_ids,
                         "identity_diagnostic":diagnose(q["player"],ident,index,canon),
                         "week14_roster_labels":rnames,"week14_roster_teams":teams,
                         "roster_team_status":"match" if teams==[q["gteam"]] else "ambiguous_or_mismatch" if teams else "missing",
                         "pregame_qualified":False,"eligibility_reason":"no verified archived alias/roster publication vintage",
                         **event_check(q,s26,odds)})
    report={"scope":"retrospective identity audit only; frozen Phase 0.1 metrics unchanged",
            "player_catalog":{"rows":len(players),"unique_gsis":len(canon),"missing_gsis":int(players.gsis_id.isna().sum()),
                              "pfr_conflicts":pfr_conflicts,"normalized_name_collisions":sum(len(v)>1 for v in index.values()),
                              "columns":list(players.columns)},
            "roster_coverage":roster_reports,"excluded_rows":findings,
            "pregame_qualified_aliases":0,"limitations":["Current release files are not historical snapshots.","Provider event and player key are not independent proof of identity.","No historical aliases approved or model features emitted."]}
    (out/"manifest.json").write_text(json.dumps(manifest,indent=2)+"\n")
    (out/"source_audit.json").write_text(json.dumps(report,indent=2)+"\n")
    print("SOURCE AUDIT "+json.dumps(report,separators=(",",":")),flush=True)
    print("SOURCE MANIFEST "+json.dumps(manifest,separators=(",",":")),flush=True)
if __name__=="__main__": main()
