"""E2: box count, run-gap matchups and rusher contact yards for rushing yards.

Baseline: v16 500-sim backtests (2025-26 dev, 2024 holdout): each projected player's mean rushing yards.
All features use only games BEFORE the one being forecast (each team's / rusher's previous 17 games, any season
since 2022), shrunk toward the league average of the same period.

Team features (offense O vs defense D):
  def_box   D's average box count on opponents' designed runs, minus league (FTN charting)
  off_box   average box O's designed runs face, minus league
  gap_def   D's yards per carry allowed by gap, weighted by the league gap mix (mostly in the EPA ratings already)
  gap_int   O's own gap mix x D's yards allowed by gap, minus gap_def: the interaction (does O run where D is weak?)
Rusher features (PFR):
  ybc       his yards before contact per carry, minus league (blocking + vision + scheme)
  yac       his yards after contact per carry, minus league (the part that travels with the back)
Adjustment: sim mean x exp(b . x); b from a Poisson fit with offset on one season, tested on the others.

    GRID_ROOT=/path/to/workspace python research/e2_rushing.py
"""
import json
import os
import sys
from pathlib import Path

import numpy as np
import pandas as pd

ROOT = Path(os.environ.get("GRID_ROOT", Path(__file__).resolve().parents[1]))
RAW = ROOT / "data" / "raw"
EXTRA = RAW / "extra"
RES = ROOT / "results"
WINDOW = 17
K_MIX, K_GAP, K_BOX, K_PL = 30.0, 40.0, 40.0, 80.0
GAPS = ["left end", "left tackle", "left guard", "middle", "right guard", "right tackle", "right end"]
SETS = {"box": ["def_box", "off_box"], "gap": ["gap_def", "gap_int"], "rusher": ["ybc", "yac"]}
SETS["all"] = SETS["box"] + SETS["gap"] + SETS["rusher"]


def runs_table():
    out = []
    for y in range(2022, 2027):
        p = pd.read_parquet(RAW / f"pbp_{y}.parquet", columns=["game_id", "play_id", "season", "week", "posteam", "defteam", "play_type",
                                                                 "qb_scramble", "qb_kneel", "rushing_yards", "run_location", "run_gap",
                                                                 "season_type"])
        p = p[(p.play_type == "run") & (p.qb_scramble == 0) & (p.qb_kneel == 0) & (p.season_type == "REG")].copy()
        f = pd.read_parquet(EXTRA / f"ftn_charting_{y}.parquet", columns=["nflverse_game_id", "nflverse_play_id", "n_defense_box"])
        p = p.merge(f, left_on=["game_id", "play_id"], right_on=["nflverse_game_id", "nflverse_play_id"], how="left")
        loc = p.run_location.fillna("middle")
        p["gap"] = np.where(loc == "middle", "middle", loc + " " + p.run_gap.fillna("guard"))
        out.append(p[["game_id", "season", "week", "posteam", "defteam", "rushing_yards", "gap", "n_defense_box"]])
    r = pd.concat(out)
    r["t"] = r.season * 100 + r.week
    return r


def team_game_summaries(r):
    """Per team-game: offense and defense run counts / yards by gap, box sums."""
    def summ(side):
        g = r.groupby([side, "game_id", "t", "gap"]).agg(n=("rushing_yards", "size"), yds=("rushing_yards", "sum")).unstack("gap", fill_value=0)
        g.columns = [f"{a}|{b}" for a, b in g.columns]
        box = r.dropna(subset=["n_defense_box"]).groupby([side, "game_id", "t"]).agg(box_n=("n_defense_box", "size"), box_s=("n_defense_box", "sum"))
        return g.join(box).fillna(0).reset_index().rename(columns={side: "team"})
    return summ("posteam"), summ("defteam")


def windowed(summ, team, t):
    x = summ[(summ.team == team) & (summ.t < t)].sort_values("t").tail(WINDOW)
    return x.drop(columns=["team", "game_id", "t"]).sum()


def team_features(r, keys):
    off, de = team_game_summaries(r)
    feats = {}
    for (season, week, o, d) in keys:
        t = season * 100 + week
        lg = r[(r.t < t) & (r.t >= t - 200)]                       # league over the previous two seasons' worth
        lg_n = lg.groupby("gap").size().reindex(GAPS, fill_value=0)
        lg_mix = lg_n / lg_n.sum()
        lg_ypc = (lg.groupby("gap").rushing_yards.sum().reindex(GAPS, fill_value=0) / lg_n.clip(lower=1))
        lg_box = lg.n_defense_box.mean()
        wo, wd = windowed(off, o, t), windowed(de, d, t)
        n_o = np.array([wo.get(f"n|{g}", 0.0) for g in GAPS])
        mix_o = (n_o + K_MIX * lg_mix.values) / (n_o.sum() + K_MIX)
        n_d = np.array([wd.get(f"n|{g}", 0.0) for g in GAPS])
        y_d = np.array([wd.get(f"yds|{g}", 0.0) for g in GAPS])
        dd = (y_d + K_GAP * lg_ypc.values) / (n_d + K_GAP) - lg_ypc.values
        gap_def = float(lg_mix.values @ dd)
        gap_int = float(mix_o @ dd) - gap_def
        bo_n, bo_s = wo.get("box_n", 0.0), wo.get("box_s", 0.0)
        bd_n, bd_s = wd.get("box_n", 0.0), wd.get("box_s", 0.0)
        off_box = (bo_s + K_BOX * lg_box) / (bo_n + K_BOX) - lg_box
        def_box = (bd_s + K_BOX * lg_box) / (bd_n + K_BOX) - lg_box
        feats[(season, week, o)] = dict(def_box=def_box, off_box=off_box, gap_def=gap_def, gap_int=gap_int)
    return feats


def rusher_features(bt):
    pl = pd.read_parquet(RAW / "players.parquet", columns=["gsis_id", "pfr_id"]).dropna()
    pfr2g = dict(zip(pl.pfr_id, pl.gsis_id))
    a = pd.concat([pd.read_parquet(EXTRA / f"advstats_week_rush_{y}.parquet") for y in range(2023, 2027)])
    a = a[a.game_type == "REG"].copy()
    a["pid"] = a.pfr_player_id.map(pfr2g)
    a["t"] = a.season * 100 + a.week
    a["ybc"] = a.rushing_yards_before_contact.fillna(0)
    a["yac"] = a.rushing_yards_after_contact.fillna(0)
    a = a[a.carries > 0]
    by = {pid: g.sort_values("t") for pid, g in a.groupby("pid")}
    F = []
    for r in bt.itertuples():
        t = r.season * 100 + r.week
        lg = a[(a.t < t) & (a.t >= t - 200)]
        lyb, lya = lg.ybc.sum() / lg.carries.sum(), lg.yac.sum() / lg.carries.sum()
        g = by.get(r.pid)
        if g is None:
            F.append((0.0, 0.0))
            continue
        g = g[g.t < t].tail(WINDOW)
        c = g.carries.sum()
        F.append(((g.ybc.sum() + K_PL * lyb) / (c + K_PL) - lyb, (g.yac.sum() + K_PL * lya) / (c + K_PL) - lya))
    return pd.DataFrame(F, columns=["ybc", "yac"], index=bt.index)


def load_bt():
    rows = []
    for f in (RES / "backtest_v16_500" / "bt.jsonl", RES / "holdout_2024_v16_500" / "bt.jsonl"):
        for line in open(f):
            g = json.loads(line)
            for p in g["players"]:
                if p.get("is_qb") or p["carries"][0] < 0.5:
                    continue
                opp = g["away"] if p["team"] == g["home"] else g["home"]
                rows.append(dict(game_id=g["game_id"], season=g["season"], week=g["week"], team=p["team"], opp=opp, pid=p["pid"],
                                 played=bool(p.get("played")), pred=p["rush_yds"][0], pred_car=p["carries"][0],
                                 act=p["actual"]["rush_yds"]))
    return pd.DataFrame(rows)


def fit(df, feats, l2=1.0, iters=60):
    X = df[feats].values
    y = np.maximum(df.act.values, 0.0)
    off = np.log(np.maximum(df.pred.values, 0.5))
    b = np.zeros(len(feats))
    for _ in range(iters):
        mu = np.exp(off + X @ b)
        H = (X * mu[:, None]).T @ X + l2 * np.eye(len(b))
        b = b + np.linalg.solve(H, X.T @ (y - mu) - l2 * b)
    return b


def main():
    bt = load_bt()
    print(f"rusher-games: {len(bt)} (played {bt.played.sum()})")
    r = runs_table()
    keys = set(zip(bt.season, bt.week, bt.team, bt.opp))
    tf = team_features(r, keys)
    T = pd.DataFrame([tf[(s, w, t)] for s, w, t in zip(bt.season, bt.week, bt.team)], index=bt.index)
    bt = bt.join(T).join(rusher_features(bt))
    allf = SETS["all"]
    print("feature sd:", bt[allf].std().round(3).to_dict())
    print("corr with log(actual/pred), played RBs (3+ projected carries):")
    m = bt[bt.played & (bt.pred_car >= 3)]
    lr = np.log((m.act.clip(lower=0) + 5) / (m.pred + 5))
    print("  ", {f: round(float(np.corrcoef(m[f], lr)[0, 1]), 3) for f in allf})
    seasons = [2024, 2025, 2026]
    rep = {}
    for name, feats in SETS.items():
        print(f"\n=== {name}: {feats} ===")
        for fy in seasons:
            b = fit(bt[(bt.season == fy) & bt.played], feats)
            out = [f"fit {fy}: " + ", ".join(f"{f} {v:+.3f}" for f, v in zip(feats, b))]
            for ty in [y for y in seasons if y != fy]:
                t = bt[(bt.season == ty) & bt.played]
                adj = t.pred * np.exp(t[feats].values @ b)
                for lab, msk in (("all", np.ones(len(t), bool)), ("RB3+", (t.pred_car >= 3).values)):
                    b0 = (t.pred - t.act).abs()[msk].mean()
                    b1 = (adj - t.act).abs()[msk].mean()
                    out.append(f"   test {ty} {lab:5s} MAE {b0:.3f} -> {b1:.3f} ({(b1 / b0 - 1) * 100:+.2f}%)")
                    rep[f"{name}|fit{fy}|test{ty}|{lab}"] = [round(b0, 3), round(b1, 3)]
            print("\n".join(out))
    json.dump(rep, open(RES / "e2_rushing.json", "w"), indent=1)
    bt.to_parquet(RES / "e2_features.parquet")
    print("\nsaved", RES / "e2_rushing.json")


if __name__ == "__main__":
    sys.exit(main())
