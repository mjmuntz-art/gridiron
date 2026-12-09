"""Build the league-wide tables the play simulator samples from.

Everything here is league-level (thousands of plays per bin), built only from
seasons before the one being simulated. Team strength enters later as a tilt.
"""
from pathlib import Path
import pickle
import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
RAW = ROOT / "data" / "raw"
TEAM_FIX = {"OAK": "LV", "SD": "LAC", "STL": "LA"}

DIST_EDGES = [0, 1, 3, 6, 10, 99]          # 1, 2-3, 4-6, 7-10, 11+
ZONE_EDGES = [0, 5, 10, 20, 40, 70, 100]   # goal line .. own territory
SCORE_EDGES = [-99, -17, -9, -4, -1, 0, 3, 8, 16, 99]
NS = len(SCORE_EDGES) - 1   # score bins: <=-17, -16..-9, -8..-4, -3..-1, 0, 1..3, 4..8, 9..16, 17+
# Fine field-position bands for drawing plays. Wide bands cut off long gains and touchdowns
# (an 11-yard TD from the 11 copied to the 18 becomes an 11-yard gain), so near the goal line
# the bands are one or two yards wide.
TZONE_EDGES = [0, 1, 2, 3, 4, 5, 7, 9, 11, 13, 15, 17, 20, 25, 30, 35, 40, 50, 60, 70, 80, 90, 100]


def dist_bin(d):
    return np.searchsorted(DIST_EDGES, d, side="left").clip(1, 5) - 1


def zone_bin(y):
    return np.searchsorted(ZONE_EDGES, y, side="left").clip(1, 6) - 1


def tzone_bin(y):
    return np.searchsorted(TZONE_EDGES, y, side="left").clip(1, len(TZONE_EDGES) - 1) - 1


def score_bin(s):
    return np.searchsorted(SCORE_EDGES, s, side="left").clip(1, NS) - 1


NT = 6


def time_bin(qtr, half_sec, game_sec):
    """0: 1st half, 1: last 2 min of the 1st half, 2: 3rd qtr and 4th with >10 min left,
    3: 4th 10-5 min, 4: 4th 5-2 min, 5: 4th last 2 min (OT counts by its own clock)."""
    qtr, half_sec, game_sec = np.asarray(qtr), np.asarray(half_sec), np.asarray(game_sec)
    h1 = qtr <= 2
    return np.where(h1 & (half_sec <= 120), 1, np.where(h1, 0, np.where(game_sec > 600, 2,
                    np.where(game_sec > 300, 3, np.where(game_sec > 120, 4, 5)))))


def load(seasons):
    cols = ["game_id", "season", "week", "season_type", "play_id", "qtr", "down", "ydstogo",
            "yardline_100", "game_seconds_remaining", "half_seconds_remaining",
            "score_differential", "play_type", "yards_gained", "complete_pass",
            "incomplete_pass", "interception", "fumble_lost", "sack", "qb_scramble",
            "touchdown", "return_touchdown", "epa", "receiver_player_id", "rusher_player_id",
            "passer_player_id", "posteam", "defteam", "field_goal_result", "kick_distance",
            "extra_point_result", "two_point_conv_result", "two_point_attempt", "penalty",
            "penalty_team", "penalty_yards", "first_down_penalty", "end_yard_line",
            "kickoff_attempt", "punt_attempt", "punt_blocked", "touchback", "return_yards",
            "air_yards", "pass_location", "td_team", "qb_kneel", "qb_spike", "drive", "fixed_drive"]
    fr = []
    for y in seasons:
        p = pd.read_parquet(RAW / f"pbp_{y}.parquet", columns=cols)
        fr.append(p[p.season_type == "REG"])
    p = pd.concat(fr, ignore_index=True)
    for c in ("posteam", "defteam", "penalty_team", "td_team"):
        p[c] = p[c].replace(TEAM_FIX)
    p = p.sort_values(["game_id", "play_id"])
    nxt = p.groupby("game_id").game_seconds_remaining.shift(-1)
    p["elapsed"] = (p.game_seconds_remaining - nxt).clip(lower=0, upper=60)
    same_half = p.groupby("game_id").qtr.shift(-1)
    p.loc[(same_half != p.qtr) & p.qtr.isin([2, 4]), "elapsed"] = np.nan
    return p


def positions(seasons):
    fr = [pd.read_parquet(RAW / f"roster_weekly_{y}.parquet", columns=["gsis_id", "position"])
          for y in seasons if (RAW / f"roster_weekly_{y}.parquet").exists()]
    r = pd.concat(fr).dropna().drop_duplicates("gsis_id", keep="last")
    return dict(zip(r.gsis_id, r.position))


def build(test_season, n_seasons=4):
    seasons = list(range(test_season - n_seasons, test_season))
    p = load(seasons)
    pos = positions(seasons + [test_season])
    sc = p[p.play_type.isin(["pass", "run"]) & p.down.notna() & p.epa.notna()
           & (p.two_point_attempt.fillna(0) == 0)].copy()
    sc["db"] = (sc.play_type == "pass").astype(int)  # scrambles are play_type pass? not always
    sc.loc[sc.qb_scramble == 1, "db"] = 1
    sc["d"] = sc.down.astype(int) - 1
    sc["dist"] = dist_bin(sc.ydstogo.values)
    sc["zone"] = zone_bin(sc.yardline_100.values)
    sc["tz"] = tzone_bin(sc.yardline_100.values)
    sc["sb"] = score_bin(sc.score_differential.values)
    sc["tb"] = time_bin(sc.qtr.values, sc.half_seconds_remaining.values, sc.game_seconds_remaining.values)
    sc["rpos"] = sc.receiver_player_id.map(pos)
    sc["grp"] = np.select([sc.rpos.isin(["WR"]), sc.rpos.isin(["TE"]), sc.rpos.isin(["RB", "FB"])],
                          [0, 1, 2], 3)
    sc["qbrun"] = ((sc.db == 0) & (sc.rusher_player_id.map(pos) == "QB")).astype(int)
    accepted = (sc.penalty.fillna(0) == 1) & sc.penalty_yards.notna()
    sgn = np.where(sc.penalty_team == sc.posteam, -1.0, 1.0)
    sc["pen_yds"] = np.where(accepted, sgn * sc.penalty_yards.fillna(0), 0.0)
    sc["pen_fd"] = np.where(accepted & (sgn > 0), sc.first_down_penalty.fillna(0), 0.0)
    sc["turnover"] = ((sc.interception == 1) | (sc.fumble_lost == 1)).astype(int)
    sc["def_td"] = ((sc.touchdown == 1) & (sc.td_team == sc.defteam)).astype(int)

    # ---- play-call model: pass rate by situation (smoothed) ----
    call = sc[sc.down <= 3]
    # Hierarchy so sparse late-game cells borrow from the same score/time situation, not the all-game rate:
    # (down, score, time) -> + distance effect -> (down, dist, score, time) -> (down, dist, zone, score, time)
    lg = lambda p: np.log(np.clip(p, 1e-3, 1 - 1e-3) / (1 - np.clip(p, 1e-3, 1 - 1e-3)))
    ex = lambda x: 1 / (1 + np.exp(-x))
    g1 = call.groupby(["d", "dist", "zone", "sb", "tb"]).db.agg(["sum", "count"])
    gst = call.groupby(["d", "dist", "sb", "tb"]).db.agg(["sum", "count"])
    gt = call.groupby(["d", "sb", "tb"]).db.agg(["sum", "count"])
    g0 = call.groupby(["d", "dist"]).db.mean()
    gd = call.groupby("d").db.mean()
    pass_rate = np.zeros((3, 5, 6, NS, NT))
    for d in range(3):
        for s in range(NS):
            for t in range(NT):
                k3, n3 = gt.loc[(d, s, t)] if (d, s, t) in gt.index else (0, 0)
                lvl1 = (k3 + 10 * gd.get(d, 0.55)) / (n3 + 10)
                for di in range(5):
                    prior2 = ex(lg(lvl1) + lg(g0.get((d, di), gd.get(d, 0.55))) - lg(gd.get(d, 0.55)))
                    sm2, n2 = gst.loc[(d, di, s, t)] if (d, di, s, t) in gst.index else (0, 0)
                    prior = (sm2 + 15 * prior2) / (n2 + 15)
                    for z in range(6):
                        sm, n = g1.loc[(d, di, z, s, t)] if (d, di, z, s, t) in g1.index else (0, 0)
                        pass_rate[d, di, z, s, t] = (sm + 30 * prior) / (n + 30)

    # ---- outcome templates by (kind, down, dist, zone) ----
    keep = ["yards_gained", "complete_pass", "interception", "fumble_lost", "sack", "qb_scramble",
            "touchdown", "def_td", "epa", "elapsed", "grp", "air_yards", "return_yards", "pen_yds", "pen_fd"]
    sc["elapsed"] = sc.elapsed.fillna(sc.elapsed.median())
    templates = {}
    runs = sc[sc.db == 0]
    for kind, sub in (("pass", sc[sc.db == 1]), ("run", runs[runs.qbrun == 0]), ("qbrun", runs[runs.qbrun == 1])):
        for (d, di, z), grp in sub.groupby(["d", "dist", "tz"]):
            templates[(kind, d, di, z)] = grp[keep].to_numpy(dtype=float, na_value=0)
    # middle fallback: same down and distance in the wider field-position bands
    coarse = {}
    for kind, sub in (("pass", sc[sc.db == 1]), ("run", runs[runs.qbrun == 0]), ("qbrun", runs[runs.qbrun == 1])):
        for (d, di, z), grp in sub.groupby(["d", "dist", "zone"]):
            coarse[(kind, d, di, z)] = grp[keep].to_numpy(dtype=float, na_value=0)
    # last fallback by (kind, zone) for sparse bins
    fallback = {}
    for kind, sub in (("pass", sc[sc.db == 1]), ("run", runs[runs.qbrun == 0]), ("qbrun", runs[runs.qbrun == 1])):
        for z, grp in sub.groupby("tz"):
            fallback[(kind, z)] = grp[keep].to_numpy(dtype=float, na_value=0)

    # elapsed time by clock situation (hurry-up when trailing late, milking when leading)
    late4 = (sc.qtr >= 4) & (sc.game_seconds_remaining <= 300)
    sc["clock_cls"] = np.select(
        [(sc.tb == 1) | (late4 & (sc.score_differential < 0)),
         late4 & (sc.score_differential > 0)], [1, 2], 0)
    sc["ptype"] = np.select([sc.complete_pass == 1, (sc.db == 1) & (sc.complete_pass != 1) & (sc.sack != 1) & (sc.qb_scramble != 1)], [0, 1], 2)
    elapsed = {k: g.elapsed.values for k, g in sc.groupby(["clock_cls", "ptype"])}

    # ---- fourth down decisions (go / fg / punt) ----
    f4 = p[(p.down == 4) & p.play_type.isin(["pass", "run", "punt", "field_goal"])].copy()
    f4["dist"] = dist_bin(f4.ydstogo.values)
    f4["zone"] = zone_bin(f4.yardline_100.values)
    f4["sb"] = score_bin(f4.score_differential.values)
    f4["tb"] = time_bin(f4.qtr.values, f4.half_seconds_remaining.values, f4.game_seconds_remaining.values)
    f4["choice"] = f4.play_type.map({"pass": 0, "run": 0, "punt": 1, "field_goal": 2})
    yl = np.clip(f4.yardline_100.values // 5, 0, 19).astype(int)
    f4["yl5"] = yl
    fourth = {}
    # sparse cells borrow from normal game situations (not late-game desperation, which the sim's own rules handle)
    norm = f4[f4.tb.isin([0, 2]) & (f4.score_differential.abs() <= 8)]
    base = norm.groupby(["dist", "yl5"]).choice.value_counts().unstack(fill_value=0)
    full = f4.groupby(["dist", "yl5", "sb", "tb"]).choice.value_counts().unstack(fill_value=0)
    for di in range(5):
        for y5 in range(20):
            b = base.loc[(di, y5)].reindex([0, 1, 2], fill_value=0).values if (di, y5) in base.index else np.array([1, 1, 1])
            bp = (b + 0.5) / (b + 0.5).sum()
            for s in range(NS):
                for t in range(NT):
                    c = full.loc[(di, y5, s, t)].reindex([0, 1, 2], fill_value=0).values if (di, y5, s, t) in full.index else np.zeros(3)
                    fourth[(di, y5, s, t)] = (c + 8 * bp) / (c.sum() + 8)

    # ---- field goals: make probability by distance ----
    fg = p[p.play_type == "field_goal"].dropna(subset=["kick_distance"])
    fgd = fg.groupby(fg.kick_distance.clip(18, 66).astype(int)).field_goal_result.apply(lambda s: ((s == "made").sum() + 1) / (len(s) + 2))
    fg_make = np.interp(np.arange(0, 80), fgd.index.values, np.maximum.accumulate(fgd.values[::-1])[::-1] if False else fgd.rolling(5, center=True, min_periods=1).mean().values)

    # ---- punts: receiving team's resulting yardline_100 (from their perspective) by punt spot ----
    pu = p[(p.play_type == "punt")].copy()
    nx = p.groupby("game_id").yardline_100.shift(-1)
    pu["next_yl"] = nx.loc[pu.index]
    pu = pu[pu.next_yl.notna() & (pu.return_touchdown != 1)]
    pu["yl5"] = np.clip(pu.yardline_100 // 5, 0, 19).astype(int)
    punts = {k: g.next_yl.values for k, g in pu.groupby("yl5")}

    # ---- kickoffs: receiving team start (use the latest season: kickoff rules changed in 2024) ----
    ko = p[(p.play_type == "kickoff") & (p.season == max(seasons))].copy()
    ko["next_yl"] = p.groupby("game_id").yardline_100.shift(-1).loc[ko.index]
    kick_start = ko.next_yl.dropna().clip(1, 99).values

    # ---- penalties that replace the play (no_play) ----
    npl = p[(p.play_type == "no_play") & (p.penalty == 1) & p.down.notna() & p.penalty_yards.notna()].copy()
    sgn = np.where(npl.penalty_team == npl.posteam, -1, 1)
    pen = np.column_stack([sgn * npl.penalty_yards.values, npl.first_down_penalty.fillna(0).values])
    n_snaps = len(sc) + len(npl)
    pen_rate = len(npl) / n_snaps

    xp = p[p.play_type == "extra_point"].extra_point_result
    xp_make = float((xp == "good").mean())
    tp = p[p.two_point_attempt == 1]
    two_pt = float((tp.two_point_conv_result == "success").mean())

    mids = [(TZONE_EDGES[i] + TZONE_EDGES[i + 1]) / 2 for i in range(len(TZONE_EDGES) - 1)]
    fine_to_coarse = [int(zone_bin(np.array([m]))[0]) for m in mids]
    out = dict(seasons=seasons, pass_rate=pass_rate, templates=templates, fallback=fallback,
               coarse=coarse, fine_to_coarse=fine_to_coarse,
               elapsed=elapsed, fourth=fourth, fg_make=fg_make, punts=punts,
               kick_start=kick_start, pen=pen, pen_rate=pen_rate, xp_make=xp_make,
               two_pt=two_pt, go2=two_point_table(seasons), cols={k: i for i, k in enumerate(keep)})
    with open(ROOT / "data" / f"simtables_{test_season}.pkl", "wb") as f:
        pickle.dump(out, f)
    return out


def get(test_season):
    path = ROOT / "data" / f"simtables_{test_season}.pkl"
    if path.exists():
        with open(path, "rb") as f:
            return pickle.load(f)
    return build(test_season)



def two_point_table(seasons, m=6.0):
    """Share of touchdowns followed by a 2-point try, by game-time bucket and score margin after the TD.
    Buckets: 0 first half, 1 third quarter, 2 Q4 >10 min, 3 Q4 5-10 min, 4 Q4 <5 min or OT.
    Margins clipped to -17..17; each cell shrunk toward its bucket's average with m pseudo-tries."""
    cols = ["qtr", "game_seconds_remaining", "extra_point_attempt", "two_point_attempt", "score_differential"]
    t = pd.concat([pd.read_parquet(RAW / f"pbp_{y}.parquet", columns=cols) for y in seasons if (RAW / f"pbp_{y}.parquet").exists()])
    t = t[(t.extra_point_attempt == 1) | (t.two_point_attempt == 1)].dropna(subset=["score_differential"])
    t["tb"] = np.select([t.qtr <= 2, t.qtr == 3, (t.qtr == 4) & (t.game_seconds_remaining > 600),
                         (t.qtr == 4) & (t.game_seconds_remaining > 300)], [0, 1, 2, 3], 4)
    t["d"] = t.score_differential.clip(-17, 17).astype(int)
    out = {}
    for tb, g in t.groupby("tb"):
        base = g.two_point_attempt.mean()
        cell = g.groupby("d").two_point_attempt.agg(["sum", "size"])
        for d in range(-17, 18):
            k, n = (cell.loc[d, "sum"], cell.loc[d, "size"]) if d in cell.index else (0.0, 0)
            out[(int(tb), d)] = float((k + m * base) / (n + m))
    return out


def add_two_point(test_season, n_seasons=4):
    """Add the 2-point decision table to an existing simtables pickle without rebuilding the rest."""
    path = ROOT / "data" / f"simtables_{test_season}.pkl"
    T = pickle.load(open(path, "rb"))
    T["go2"] = two_point_table(list(range(test_season - n_seasons, test_season)))
    pickle.dump(T, open(path, "wb"))
    return T["go2"]

if __name__ == "__main__":
    import sys
    t = build(int(sys.argv[1]) if len(sys.argv) > 1 else 2026)
    print(len(t["templates"]), "template bins; penalty rate", round(t["pen_rate"], 3),
          "xp", round(t["xp_make"], 3), "2pt", round(t["two_pt"], 3))
    print("kick start median", np.median(t["kick_start"]), "FG make 30/45/55",
          t["fg_make"][30].round(3), t["fg_make"][45].round(3), t["fg_make"][55].round(3))
