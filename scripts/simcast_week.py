"""Render SimCast videos for a week's featured games (or the games you name).

    python scripts/simcast_week.py 2026 14                 # featured: Thursday, Friday/Saturday, Sunday night, Monday games
    python scripts/simcast_week.py 2026 14 --games MIN_NE  # just these (AWAY_HOME, like the site's game ids)

Each game: the website's 'Most likely' sim -> lineups -> live win/prop chances from every snap -> 5-minute video,
rendered in parallel parts and joined. Output: simcast/out/<season>_<week>_<AWAY>_<HOME>.mp4
"""
import argparse
import json
import multiprocessing as mp
import os
import subprocess
import sys
from pathlib import Path

import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
SC = ROOT / "simcast"
OUT = SC / "out"
N_SIMS = int(os.environ.get("SIMCAST_N", 10000))
N_SNAP = int(os.environ.get("SIMCAST_SNAP_SIMS", 1000))
NICK = {"ARI": "Cardinals", "ATL": "Falcons", "BAL": "Ravens", "BUF": "Bills", "CAR": "Panthers", "CHI": "Bears",
        "CIN": "Bengals", "CLE": "Browns", "DAL": "Cowboys", "DEN": "Broncos", "DET": "Lions", "GB": "Packers",
        "HOU": "Texans", "IND": "Colts", "JAX": "Jaguars", "KC": "Chiefs", "LV": "Raiders", "LAC": "Chargers",
        "LA": "Rams", "MIA": "Dolphins", "MIN": "Vikings", "NE": "Patriots", "NO": "Saints", "NYG": "Giants",
        "NYJ": "Jets", "PHI": "Eagles", "PIT": "Steelers", "SF": "49ers", "SEA": "Seahawks", "TB": "Buccaneers",
        "TEN": "Titans", "WAS": "Commanders"}
SLOT = {"Thursday": "Thursday Night", "Friday": "Friday", "Saturday": "Saturday", "Monday": "Monday Night"}


def schedule(season, week):
    g = pd.read_csv(ROOT / "data" / "raw" / "games.csv")
    g = g[(g.season == season) & (g.week == week)].copy()
    g["kick"] = pd.to_datetime(g.gameday + " " + g.gametime.fillna("13:00"))
    g["day"] = g.kick.dt.day_name()
    return g.sort_values("kick")


def featured(g):
    """Every game not in the Sunday afternoon windows: Thu/Fri/Sat/Mon games plus the last Sunday kickoff (Sunday night)."""
    sun = g[g.day == "Sunday"]
    pick = g[g.day != "Sunday"]
    if len(sun):
        pick = pd.concat([pick, sun[sun.kick == sun.kick.max()]])
    return pick.sort_values("kick")


def meta(r):
    day = r.day
    slot = SLOT.get(day, "Sunday Night" if r.kick.hour >= 20 else "Sunday")
    fav, line = (r.home_team, r.spread_line) if (r.spread_line or 0) >= 0 else (r.away_team, -r.spread_line)
    vegas = f"Vegas: {NICK.get(fav, fav)} −{abs(line):g}, total {r.total_line:g}" if pd.notna(r.spread_line) else "Vegas: no line yet"
    stadium = r.stadium if isinstance(r.stadium, str) else ""
    sub = f"Week {r.week} · {slot} · {r.kick.strftime('%b. %-d')}" + (f" · {stadium}" if stadium else "")
    return {"stadium": stadium, "sub": sub, "vegas": vegas}


def run(*args, env=None):
    print("$", " ".join(map(str, args)), flush=True)
    subprocess.run([sys.executable, *map(str, args)], cwd=ROOT, check=True, env=env)


def make_props(season, week, d):
    """Real sportsbook lines for the video's prop bars: each team's QB passing yards, top two receivers' receiving
    yards and top rusher's rushing yards, main lines from the week's early snapshot (median-priced book)."""
    import pickle
    sys.path.insert(0, str(ROOT))
    from gridiron import odds
    snapf = odds.snap_path(season, week, "early")
    if not Path(snapf).exists():
        return 0
    s = pd.read_parquet(snapf)
    s = s[(~s.alt.astype(bool)) & s.stat.isin(["pass_yds", "rush_yds", "rec_yds"]) & (s.side == "OVER")]
    G = pickle.load(open(d / "game.pkl", "rb"))
    TM = pickle.load(open(d / "teams.pkl", "rb"))
    pl = pd.read_parquet(ROOT / "data" / "raw" / "players.parquet")
    col = "display_name" if "display_name" in pl.columns else "full_name"
    full = dict(zip(pl.gsis_id, pl[col]))
    med = lambda pid, k: float(pd.Series(G["dist"][pid][k]).median()) if pid in G["dist"] else 0.0
    rows = []
    for team, T in TM.items():
        sk = [p for p in dict.fromkeys(list(T._r_ids) + list(T._t_ids)) if p in G["dist"] and G["pos"].get(p) != "QB"]
        want = [(T.qb, "pass_yds")]
        want += [(p, "rec_yds") for p in sorted(sk, key=lambda p: -med(p, "rec_yds"))[:6]]
        want += [(p, "rush_yds") for p in sorted(sk, key=lambda p: -med(p, "rush_yds"))[:3]]
        for pid, stat in want:
            nm = odds.norm(full.get(pid, G["names"].get(pid, pid)))
            x = s[(s.player.map(odds.norm) == nm) & (s.stat == stat)]
            if x.empty:
                continue
            rows.append({"pid": pid, "stat": stat, "line": float(x.line.median()), "name": G["names"].get(pid, pid)})
    seen, out = set(), []
    for r in rows:
        if (r["pid"], r["stat"]) not in seen:
            seen.add((r["pid"], r["stat"])); out.append(r)
    (d / "props.json").write_text(json.dumps(out, indent=1))
    return len(out)


def render_parallel(d, out):
    env = dict(os.environ, DIR=str(d))
    total = float(subprocess.run([sys.executable, str(SC / "gamecast.py"), "length"], cwd=ROOT, env=env,
                                 capture_output=True, text=True, check=True).stdout.strip().splitlines()[-1])
    n = max(1, mp.cpu_count())
    cuts = [round(total * k / n, 3) for k in range(n + 1)]
    procs, parts = [], []
    for k in range(n):
        part = d / f"part{k}.mp4"
        parts.append(part)
        procs.append(subprocess.Popen([sys.executable, str(SC / "gamecast.py"), "part", str(part), str(cuts[k]), str(cuts[k + 1])], cwd=ROOT, env=env))
    for p in procs:
        if p.wait() != 0:
            raise SystemExit("render failed")
    lst = d / "parts.txt"
    lst.write_text("".join(f"file '{p.name}'\n" for p in parts))
    subprocess.run(["ffmpeg", "-v", "error", "-y", "-f", "concat", "-safe", "0", "-i", str(lst), "-c", "copy", str(out)], cwd=d, check=True)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("season", type=int)
    ap.add_argument("week", type=int)
    ap.add_argument("--games", help="AWAY_HOME list, e.g. MIN_NE,DAL_SEA (default: featured games)")
    a = ap.parse_args()
    g = schedule(a.season, a.week)
    if a.games:
        want = {x.strip().upper() for x in a.games.split(",")}
        todo = g[[f"{r.away_team}_{r.home_team}" in want for r in g.itertuples()]]
    else:
        todo = featured(g)
    OUT.mkdir(parents=True, exist_ok=True)
    made = []
    for r in todo.itertuples():
        gid = f"{a.season}_{a.week:02d}_{r.away_team}_{r.home_team}"
        d = SC / "games" / gid
        d.mkdir(parents=True, exist_ok=True)
        print(f"\n=== SimCast {gid} ===", flush=True)
        run(SC / "build_game.py", N_SIMS, a.season, a.week, r.home_team, r.away_team, d)
        run(SC / "prep_lineups.py", a.season, r.home_team, r.away_team, d)
        (d / "meta.json").write_text(json.dumps(meta(r)))
        print("real prop lines:", make_props(a.season, a.week, d), flush=True)
        run(SC / "build_events.py", N_SNAP, d)
        out = OUT / f"{gid}.mp4"
        render_parallel(d, out)
        print("video:", out, round(out.stat().st_size / 1e6, 1), "MB", flush=True)
        made.append({"game_id": gid, "file": str(out.relative_to(ROOT)), "title": f"{NICK.get(r.away_team, r.away_team)} at {NICK.get(r.home_team, r.home_team)} · Week {a.week} SimCast",
                     "sub": meta(r)["sub"]})
    (OUT / "made.json").write_text(json.dumps(made, indent=1))
    print(f"\n{len(made)} SimCast video(s) in {OUT}")


if __name__ == "__main__":
    main()
