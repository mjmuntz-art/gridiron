"""Automatic weekly runner (used by the GitHub Actions workflow, works on a Mac too).

    python scripts/auto_run.py plan auto          # prints what is due right now (job=..., week=...)
    python scripts/auto_run.py run final-sun 14   # runs one job
    python scripts/auto_run.py run auto           # plan + run whatever is due

Jobs (Central time; the workflow checks every 15 minutes):
    early      Wed from 8 am    full projections, early odds snapshot, early card frozen (skipped if already in the ledger)
    daily      Thu/Fri/Sat/Sun 8-10 am   fresh injuries/rosters -> rerun only games whose lineups changed -> rebuild site
    update     any hour 7 am-10 pm, Wed-Mon: injury report, roster moves (signings, releases, trades, IR, call-ups,
               depth chart) or data/overrides.json changed since the last run -> same as daily
               (at most every 2 hours, never inside 95 min of a kickoff, where the closing run takes over)
    final-window  20-85 min before each independent kickoff group: closing run + closing odds
    grade      Tue/Wed from 9 am     grade last week's card (skipped if already graded)
    site       just rebuild the website
"""
import json
import subprocess
import sys
import tempfile
import urllib.request
from datetime import datetime, timedelta, timezone
from pathlib import Path
from zoneinfo import ZoneInfo

import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
RAW = ROOT / "data" / "raw"
STATE = ROOT / "data" / "auto_state.json"
LEDGER = ROOT / "predictions" / "ledger"
CT, ET = ZoneInfo("America/Chicago"), ZoneInfo("America/New_York")
SEASON = 2026
SIMS = 10000
DAYS = ["mon", "tue", "wed", "thu", "fri", "sat", "sun"]
sys.path.insert(0, str(ROOT))
from scripts.kickoff_windows import windows, window_id, state_key, due_window, active_group, record_attempt


def state():
    return json.loads(STATE.read_text()) if STATE.exists() else {}


def save_state(s):
    STATE.write_text(json.dumps(s, indent=1, sort_keys=True))


def schedule(refresh=False):
    f = RAW / "games.csv"
    if refresh or not f.exists():
        RAW.mkdir(parents=True, exist_ok=True)
        tmp = f.with_suffix(".download")
        with urllib.request.urlopen("https://github.com/nflverse/nflverse-data/releases/download/schedules/games.csv", timeout=45) as response:
            tmp.write_bytes(response.read())
        tmp.replace(f)
    g = pd.read_csv(f)
    g = g[(g.season == SEASON) & g.game_type.isin(("REG", "WC", "DIV", "CON", "SB"))].copy()   # regular season + playoffs (weeks 19-22)
    t = pd.to_datetime(g.gameday + " " + g.gametime, errors="coerce")
    g["kick"] = t.dt.tz_localize(ET, ambiguous="NaT", nonexistent="NaT").dt.tz_convert(CT)
    return g.dropna(subset=["kick"])


def news_hash(week):
    """Fingerprint of everything in the free feeds that can change a lineup this week:
    the official injury report (practice status, game status), the weekly roster (signings, releases, trades,
    IR / suspensions, practice-squad call-ups, depth-chart position), the daily depth charts (RB/WR/TE listed and
    starting) and your own data/overrides.json."""
    import hashlib
    RAW.mkdir(parents=True, exist_ok=True)
    base = "https://github.com/nflverse/nflverse-data/releases/download"
    parts = []
    try:
        f = RAW / f"injuries_{SEASON}.parquet"
        urllib.request.urlretrieve(f"{base}/injuries/injuries_{SEASON}.parquet", f)
        i = pd.read_parquet(f)
        i = i[i.week == week]
        c = [x for x in ("gsis_id", "report_status", "practice_status", "report_primary_injury") if x in i.columns]
        parts.append(i[c].astype(str).sort_values(c).to_csv(index=False))
        f = RAW / f"roster_weekly_{SEASON}.parquet"
        urllib.request.urlretrieve(f"{base}/weekly_rosters/roster_weekly_{SEASON}.parquet", f)
        r = pd.read_parquet(f)
        r = r[r.week == min(week, r.week.max())]
        c = [x for x in ("gsis_id", "team", "status", "position", "depth_chart_position") if x in r.columns]
        parts.append(r[c].astype(str).sort_values(c).to_csv(index=False))
        # depth charts (E1): who is listed at RB/WR/TE and who starts, from each team's latest daily chart;
        # backup-order shuffles are ignored so the hash only moves on role changes the model uses
        f = RAW / f"depth_charts_{SEASON}.parquet"
        urllib.request.urlretrieve(f"{base}/depth_charts/depth_charts_{SEASON}.parquet", f)
        d = pd.read_parquet(f, columns=["dt", "team", "gsis_id", "pos_abb", "pos_rank"])
        d = d[d.pos_abb.isin(["RB", "WR", "TE"]) & d.gsis_id.notna()]
        d = d[d.dt == d.groupby("team").dt.transform("max")].copy()
        d["st"] = d.pos_rank <= d.pos_abb.map({"WR": 3}).fillna(1)
        parts.append(d[["team", "gsis_id", "st"]].drop_duplicates().astype(str).sort_values(["team", "gsis_id", "st"]).to_csv(index=False))
    except Exception as ex:
        print("news check failed:", ex)
        return None
    ov = ROOT / "data" / "overrides.json"
    parts.append(ov.read_text() if ov.exists() else "")
    return hashlib.md5("\n".join(parts).encode()).hexdigest()


def in_ledger(week):
    f = LEDGER / "games.csv"
    if not f.exists():
        return False
    G = pd.read_csv(f)
    return bool(((G.season == SEASON) & (G.week == week)).any())


def graded(week):
    f = LEDGER / "picks.csv"
    if not f.exists():
        return True                      # nothing to grade
    P = pd.read_csv(f)
    w = P[(P.season == SEASON) & (P.week == week)]
    return w.empty or w.result.notna().all()


def pending_game_results(g, week, now):
    path = LEDGER / "games.csv"
    if not path.exists():
        return {}
    ledger = pd.read_csv(path)
    ledger = ledger[(ledger.season == SEASON) & (ledger.week == week)]
    if ledger.empty:
        return {}
    # nflverse schedule supplies completed scores, not live play-by-play. A four-hour
    # buffer avoids treating an ongoing game as complete if the feed changes behavior.
    actual = g[(g.week == week) & (g.kick + timedelta(hours=4) <= now)
               & g.home_score.notna() & g.away_score.notna()]
    known = ledger.set_index("game_id")
    return {r.game_id: (r.home_score, r.away_score) for r in actual.itertuples()
            if r.game_id in known.index and (pd.isna(known.loc[r.game_id, "home_score"])
            or pd.isna(known.loc[r.game_id, "away_score"])
            or known.loc[r.game_id, "home_score"] != r.home_score
            or known.loc[r.game_id, "away_score"] != r.away_score)}


def grade_games(week):
    updates = pending_game_results(schedule(refresh=True), week, datetime.now(CT))
    if updates:
        path = LEDGER / "games.csv"
        ledger = pd.read_csv(path)
        for gid, (home, away) in updates.items():
            mask = ledger.game_id == gid
            ledger.loc[mask, ["home_score", "away_score"]] = [home, away]
        ledger.to_csv(path, index=False)
        print(f"Updated {len(updates)} completed game scores", flush=True)
    # Rebuild the currently published forecast week, not a previous week's report.
    report = ROOT / "data" / "report" / "slate.json"
    if report.exists():
        rows = json.loads(report.read_text()).get("rows", [])
        current = [int(r["game_id"].split("_")[1]) for r in rows
                   if r.get("game_id", "").startswith(f"{SEASON}_")]
        if current:
            sh(ROOT / "scripts" / "build_site.py", SEASON, max(current))


def plan(job="auto", week=None, now=None):
    now = now or datetime.now(CT)
    g = schedule(refresh=True)
    if g.empty:
        raise RuntimeError('No scheduled NFL games available')
    last_kick = g.groupby("week").kick.max()
    upcoming = int(min([w for w, k in last_kick.items() if k + timedelta(hours=4) > now], default=int(g.week.max())))
    wk = int(week) if week else upcoming
    if job != "auto":
        if job == "grade" and not week:
            wk = upcoming - 1
        return job, wk
    if not (LEDGER / "RULES.json").exists():
        print("ledger not in the repo yet (predictions/ledger/RULES.json) -> waiting, nothing runs automatically")
        return "none", upcoming
    s = state()
    day, hr = DAYS[now.weekday()], now.hour
    # 1) Each kickoff window has independent completion and retry state.
    gw = g[g.week == upcoming]
    group = due_window(windows(gw.itertuples()), now, SEASON, upcoming, s.get("final_windows", {}))
    if group:
        return "final-window-" + window_id(group), upcoming
    # 1b) Update completed game scores without re-running forecasts or grading live props.
    for candidate in sorted(set(g.week), reverse=True):
        if candidate > upcoming or candidate < upcoming - 1:
            continue
        if pending_game_results(g, int(candidate), now):
            return "grade-games", int(candidate)
    # 2) grade last week (Tue/Wed morning)
    if day in ("tue", "wed") and hr >= 9 and upcoming > 1 and in_ledger(upcoming - 1) and not graded(upcoming - 1):
        return "grade", upcoming - 1
    # 3) early card (Wed/Thu from 8 am), only if this week is not frozen yet and kickoff is not close
    if day in ("wed", "thu") and hr >= 8 and not in_ledger(upcoming) and gw.kick.min() - now > timedelta(hours=3):
        return "early", upcoming
    # 4) daily injury pass (Thu/Fri/Sat morning, even if nothing changed: rosters and usage refresh too)
    today = now.strftime("%Y-%m-%d")
    if day in ("thu", "fri", "sat", "sun") and 8 <= hr <= 10 and today not in s.get("daily", {}) and in_ledger(upcoming):
        return "daily", upcoming
    # 5) any time between the early card and the last kickoff: injuries, roster moves or overrides changed -> rerun
    if in_ledger(upcoming) and 7 <= hr <= 22 and gw.kick.max() > now:
        nxt = gw.kick[gw.kick > now].min()
        last = s.get("last_update")
        lt = datetime.fromisoformat(last) if last else None
        if lt is not None and lt.tzinfo is None:
            lt = lt.replace(tzinfo=CT)
        recent = lt is not None and now - lt < timedelta(hours=2)
        if (nxt - now) > timedelta(minutes=95) and not recent:
            h = news_hash(upcoming)
            if h and h != s.get("inj_hash", {}).get(str(upcoming)):
                return "update", upcoming
    return "none", upcoming


def sh(*cmd):
    print("$", " ".join(map(str, cmd)), flush=True)
    subprocess.run([sys.executable, *map(str, cmd)], cwd=ROOT, check=True)


def ensure_data():
    """First run (or empty cache): download history and build the sim tables."""
    if not (ROOT / "data" / f"simtables_{SEASON}.pkl").exists() or not (RAW / f"pbp_{SEASON - 1}.parquet").exists():
        sh(ROOT / "scripts" / "fetch_data.py")
        sh("-m", "gridiron.sim_data", SEASON)
    if not (ROOT / "data" / "team_games.parquet").exists():   # the site-only job needs it too (normally built by run_week)
        sh("-m", "gridiron.prep")


def run(job, week):
    week = int(week)
    if job == "none":
        print("nothing due"); return
    ensure_data()
    s = state()
    L = ROOT / "scripts" / "ledger_week.py"
    if job == "early":
        sh(L, "early", SEASON, week, "--sims", SIMS)
    elif job == "full":                          # rerun every game (after model / box-score changes)
        sh(ROOT / "scripts" / "run_week.py", SEASON, week, "--sims", SIMS)
        sh(ROOT / "scripts" / "build_site.py", SEASON, week)
    elif job in ("daily", "update"):
        sh(ROOT / "scripts" / "run_week.py", SEASON, week, "--sims", SIMS, "--changed")
        sh(ROOT / "scripts" / "build_site.py", SEASON, week)
        if job == "daily":
            s.setdefault("daily", {})[datetime.now(CT).strftime("%Y-%m-%d")] = datetime.now(CT).isoformat(timespec="minutes")
    elif job.startswith("final-"):
        now = datetime.now(CT)
        gw = schedule(refresh=True)
        groups = windows(gw[gw.week == week].itertuples())
        if job.startswith("final-window-"):
            ident = job.removeprefix("final-window-")
            selected = active_group(groups, ident, now)
            target_groups = [g for g in groups if window_id(g) == ident]
        else:
            slate = job.split("-", 1)[1]
            # Manual day jobs target the next eligible window, not the whole day.
            target_groups = [g for g in groups if any(r.kick > now and DAYS[r.kick.weekday()] == slate for r in g)][:1]
            selected = [r for g in target_groups for r in g if r.kick > now]
        if not selected:
            print("No remaining games in requested window", flush=True)
            return
        slate = DAYS[selected[0].kick.weekday()]
        game_ids = ",".join(r.game_id.split("_", 2)[2] for r in selected)
        kicks = ",".join(r.kick.astimezone(timezone.utc).isoformat() for r in selected)
        try:
            sh("-m", "gridiron.inactives", SEASON, week)
        except Exception as ex:
            print("::warning::Inactives fetch failed; continuing with available data")
        with tempfile.TemporaryDirectory() as td:
            status_path = Path(td) / "final.json"
            sh(L, "final", SEASON, week, "--sims", SIMS, "--slate", slate,
               "--games", game_ids, "--kickoffs", kicks, "--status-file", status_path)
            result = json.loads(status_path.read_text())
        for group in target_groups:
            record_attempt(s.setdefault("final_windows", {}), state_key(SEASON, week, group),
                           datetime.now(CT), result["odds_ok"])
        if not result["odds_ok"]:
            print("::warning::Closing odds incomplete; eligible window can retry once")
    elif job == "grade-games":
        grade_games(week)
    elif job == "grade":
        sh(L, "grade", SEASON, week)
    elif job == "site":
        sh(ROOT / "scripts" / "build_site.py", SEASON, week)
    else:
        raise SystemExit(f"unknown job {job}")
    if job in ("early", "daily", "update", "full") or job.startswith("final-"):
        s["last_update"] = datetime.now(CT).isoformat(timespec="minutes")
        h = news_hash(week)                      # remember the news this run used
        if h:
            s.setdefault("inj_hash", {})[str(week)] = h
    save_state(s)


if __name__ == "__main__":
    a = sys.argv[1:]
    if not a or a[0] not in ("plan", "run"):
        raise SystemExit(__doc__)
    job = a[1] if len(a) > 1 else "auto"
    week = a[2] if len(a) > 2 and a[2] else None
    if a[0] == "plan":
        j, w = plan(job, week)
        print(f"job={j}\nweek={w}\ncache_key={SEASON}_{w:02d}")
    else:
        j, w = plan(job, week) if job == "auto" else (job, week or plan(job)[1])
        run(j, w)
