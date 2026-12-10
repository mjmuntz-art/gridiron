"""Team tendencies for SimCast's formations and defensive looks (presentation only; the forecasts never use these).

Sources (free nflverse files):
  - pbp_participation_<last season>: offensive personnel (RB/TE counts) and formation by situation, defensive personnel
    (DL count, DB count) and coverage shell + man/zone. The current season isn't published until it ends, so last
    season is the team prior, shrunk toward the league (roster changes).
  - ftn_charting_<this season>: QB alignment (shotgun / under center / pistol), motion, blitz rate, pass rushers and
    box count, this season to date.
Situations: normal (1st/2nd down), short (3rd/4th and 1-2), long (3rd/4th and 7+), red (inside the 10), goal (inside the 3).

    python simcast/tendencies.py 2026        -> simcast/data/tendencies_2026.json
"""
import json
import re
import sys
from pathlib import Path

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
RAW = ROOT / "data" / "raw"
EXTRA = RAW / "extra"
OUT = ROOT / "simcast" / "data"
K = 40.0          # plays of shrinkage toward the league in each cell
FIX = {"OAK": "LV", "SD": "LAC", "STL": "LA", "LAR": "LA"}


def _find(name):
    for d in (EXTRA, RAW):
        if (d / name).exists():
            return d / name
    return None


def sit(down, togo, yl):
    if yl <= 3:
        return "goal"
    if yl <= 10:
        return "red"
    if down >= 3 and togo <= 2:
        return "short"
    if down >= 3 and togo >= 7:
        return "long"
    return "normal"


def personnel(s):
    s = str(s)
    rb = sum(int(n) for n, _ in re.findall(r"(\d) (RB|FB)", s))
    te = sum(int(n) for n, _ in re.findall(r"(\d) (TE)", s))
    return f"{min(rb, 2)}{min(te, 3)}"


def dpers(s):
    s = str(s)
    n = lambda pos: sum(int(x) for x, p in re.findall(r"(\d) ([A-Z]+)", s) if p in pos)
    db = n({"CB", "FS", "SS", "DB", "S"})
    dl = n({"DE", "DT", "NT", "DL"})
    return ("base" if db <= 4 else "nickel" if db == 5 else "dime"), (3 if dl <= 3 else 4)


def shrink(counts, prior, k=K):
    tot = sum(counts.values())
    keys = set(counts) | set(prior)
    out = {c: (counts.get(c, 0) + k * prior.get(c, 0)) / (tot + k) for c in keys}
    s = sum(out.values()) or 1
    return {c: round(v / s, 4) for c, v in out.items() if v / s >= 0.005}


def dist(series):
    vc = series.value_counts(normalize=True)
    return {str(k): float(v) for k, v in vc.items()}


def build(season):
    prev = season - 1
    pp = _find(f"pbp_participation_{prev}.parquet")
    pb = pd.read_parquet(RAW / f"pbp_{prev}.parquet", columns=["game_id", "play_id", "posteam", "defteam", "down", "ydstogo",
                                                                "yardline_100", "play_type", "season_type"])
    pa = pd.read_parquet(pp).merge(pb, left_on=["nflverse_game_id", "play_id"], right_on=["game_id", "play_id"])
    pa = pa[(pa.season_type == "REG") & pa.play_type.isin(["run", "pass"]) & pa.down.notna()]
    pa["posteam"], pa["defteam"] = pa.posteam.replace(FIX), pa.defteam.replace(FIX)
    pa["sit"] = [sit(d, t, y) for d, t, y in zip(pa.down, pa.ydstogo, pa.yardline_100)]
    pa["pers"] = pa.offense_personnel.map(personnel)
    dp = pa.defense_personnel.map(dpers)
    pa["dpkg"], pa["front"] = [x[0] for x in dp], [x[1] for x in dp]
    cov = pa[pa.defense_coverage_type.replace("", None).notna() & (pa.play_type == "pass")]

    # this season's charting
    fp = _find(f"ftn_charting_{season}.parquet")
    cur = pd.read_parquet(RAW / f"pbp_{season}.parquet", columns=["game_id", "play_id", "posteam", "defteam", "play_type", "season_type"])
    f = pd.read_parquet(fp).merge(cur, left_on=["nflverse_game_id", "nflverse_play_id"], right_on=["game_id", "play_id"])
    f = f[(f.season_type == "REG") & f.play_type.isin(["run", "pass"])]
    f["posteam"], f["defteam"] = f.posteam.replace(FIX), f.defteam.replace(FIX)
    f["qb"] = f.qb_location.map({"S": "shotgun", "U": "under", "P": "pistol"})

    league = {
        "pers": {s_: dist(g.pers) for s_, g in pa.groupby("sit")},
        "dpkg_vs": {p: dist(g.dpkg) for p, g in pa.groupby("pers")},
        "front": float((pa.front == 3).mean()),
        "coverage": {s_: dist(g.defense_coverage_type) for s_, g in cov.groupby("sit")},
        "man": float((cov.defense_man_zone_type == "MAN_COVERAGE").mean()),
        "qb": {pt: dist(g.qb.dropna()) for pt, g in f.groupby("play_type")},
        "motion": float(f.is_motion.mean()),
        "blitz": float((f[f.play_type == "pass"].n_blitzers > 0).mean()),
        "rushers": float(f[(f.play_type == "pass") & (f.n_pass_rushers > 0)].n_pass_rushers.mean()),
        "box": float(f[f.n_defense_box > 0].n_defense_box.mean()),
    }
    teams = sorted(set(f.posteam.dropna()) | set(pa.posteam.dropna()))
    T = {}
    for t in teams:
        o, d = pa[pa.posteam == t], pa[pa.defteam == t]
        oc, dc = cov[cov.defteam == t], f[f.posteam == t]
        df_ = f[f.defteam == t]
        pas = df_[df_.play_type == "pass"]
        T[t] = {
            "pers": {s_: shrink(o[o.sit == s_].pers.value_counts().to_dict(), league["pers"].get(s_, {})) for s_ in league["pers"]},
            "qb": {pt: shrink(dc[dc.play_type == pt].qb.dropna().value_counts().to_dict(), league["qb"].get(pt, {}), 30)
                   for pt in ("run", "pass")},
            "motion": round((dc.is_motion.sum() + 30 * league["motion"]) / (len(dc) + 30), 3),
            "dpkg_shift": {k: round(float(((d.dpkg == k).sum() + K * (pa.dpkg == k).mean()) / (len(d) + K) / max((pa.dpkg == k).mean(), 1e-3)), 3)
                           for k in ("base", "nickel", "dime")},
            "front3": round(float(((d.front == 3).sum() + K * league["front"]) / (len(d) + K)), 3),
            "coverage": {s_: shrink(oc[oc.sit == s_].defense_coverage_type.value_counts().to_dict(), league["coverage"].get(s_, {}))
                         for s_ in league["coverage"]},
            "man": round(float(((oc.defense_man_zone_type == "MAN_COVERAGE").sum() + K * league["man"]) / (len(oc) + K)), 3),
            "blitz": round(float(((pas.n_blitzers > 0).sum() + 30 * league["blitz"]) / (len(pas) + 30)), 3),
            "rushers": round(float((pas[pas.n_pass_rushers > 0].n_pass_rushers.sum() + 30 * league["rushers"]) / ((pas.n_pass_rushers > 0).sum() + 30)), 2),
            "box": round(float((df_[df_.n_defense_box > 0].n_defense_box.sum() + 30 * league["box"]) / ((df_.n_defense_box > 0).sum() + 30)), 2),
        }
    OUT.mkdir(parents=True, exist_ok=True)
    out = {"season": season, "sources": {"participation": prev, "ftn": season}, "league": league, "teams": T}
    fp_out = OUT / f"tendencies_{season}.json"
    json.dump(out, open(fp_out, "w"), indent=1)
    return out, fp_out


if __name__ == "__main__":
    s = int(sys.argv[1]) if len(sys.argv) > 1 else 2026
    out, fp = build(s)
    for t in ("MIN", "NE"):
        x = out["teams"][t]
        print(t, "normal pers", dict(sorted(x["pers"]["normal"].items(), key=lambda kv: -kv[1])[:4]), "| qb pass", x["qb"]["pass"],
              "| blitz", x["blitz"], "man", x["man"], "| cov normal", dict(sorted(x["coverage"]["normal"].items(), key=lambda kv: -kv[1])[:3]))
    print("saved", fp)
