"""E3: pass-pressure matchups for QB play and sacks.

Baseline: v16 500-sim backtests (2025-26 dev, 2024 holdout) for QB passing yards / completions / attempts / INTs.
Sacks: the backtests don't store simulated sacks, so the sack test compares two plain models on real sacks:
  base   = offense's own prior sack rate and the defense's prior sack rate (what the sim already uses in spirit)
  +press = base + pressure features
Features (each team's previous 17 games since 2022, shrunk toward the league, PFR charting + FTN):
  off_press   pressure rate the offense allowed per dropback, minus league
  def_press   pressure rate the defense generated per dropback, minus league
  matchup     off_press x def_press (does a leaky line meet a strong rush?)
  def_blitz   defense blitz rate (FTN: blitzers > 0 on dropbacks), minus league

    GRID_ROOT=/path/to/workspace python research/e3_pressure.py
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
WINDOW, K_DB = 17, 150.0
FEATS = ["off_press", "def_press", "matchup", "def_blitz"]
STATS = ["pass_yds", "cmp", "pass_att", "int"]


def team_games():
    rows = []
    for y in range(2022, 2027):
        p = pd.read_parquet(RAW / f"pbp_{y}.parquet", columns=["game_id", "play_id", "season", "week", "posteam", "defteam", "qb_dropback",
                                                                 "sack", "season_type"])
        p = p[(p.season_type == "REG") & (p.qb_dropback == 1)]
        f = pd.read_parquet(EXTRA / f"ftn_charting_{y}.parquet", columns=["nflverse_game_id", "nflverse_play_id", "n_blitzers"])
        p = p.merge(f, left_on=["game_id", "play_id"], right_on=["nflverse_game_id", "nflverse_play_id"], how="left")
        p["blitz"] = (p.n_blitzers > 0).astype(float).where(p.n_blitzers.notna())
        g = p.groupby(["game_id", "season", "week", "posteam", "defteam"]).agg(db=("qb_dropback", "sum"), sacks=("sack", "sum"),
                                                                               bl_n=("blitz", "count"), bl_s=("blitz", "sum")).reset_index()
        a = pd.read_parquet(EXTRA / f"advstats_week_pass_{y}.parquet", columns=["game_id", "team", "times_pressured"])
        a = a.groupby(["game_id", "team"]).times_pressured.sum().rename("press").reset_index()
        g = g.merge(a, left_on=["game_id", "posteam"], right_on=["game_id", "team"], how="left").drop(columns="team")
        rows.append(g)
    g = pd.concat(rows)
    g["t"] = g.season * 100 + g.week
    return g


def features(g, keys):
    F = {}
    for (season, week, off, de) in keys:
        t = season * 100 + week
        lg = g[(g.t < t) & (g.t >= t - 200) & g.press.notna()]
        l_pr = lg.press.sum() / lg.db.sum()
        l_sk = lg.sacks.sum() / lg.db.sum()
        l_bl = lg.bl_s.sum() / max(1, lg.bl_n.sum())
        o = g[(g.posteam == off) & (g.t < t)].sort_values("t").tail(WINDOW)
        d = g[(g.defteam == de) & (g.t < t)].sort_values("t").tail(WINDOW)
        o_pr = (o.press.fillna(0).sum() + K_DB * l_pr) / (o.db.sum() + K_DB) - l_pr
        d_pr = (d.press.fillna(0).sum() + K_DB * l_pr) / (d.db.sum() + K_DB) - l_pr
        o_sk = (o.sacks.sum() + K_DB * l_sk) / (o.db.sum() + K_DB)
        d_sk = (d.sacks.sum() + K_DB * l_sk) / (d.db.sum() + K_DB)
        d_bl = (d.bl_s.sum() + K_DB * l_bl) / (d.bl_n.sum() + K_DB) - l_bl
        F[(season, week, off)] = dict(off_press=o_pr * 10, def_press=d_pr * 10, matchup=(o_pr * 10) * (d_pr * 10), def_blitz=d_bl * 10,
                                      o_sk=o_sk, d_sk=d_sk, l_sk=l_sk)
    return F


def load_bt():
    rows = []
    for f in (RES / "backtest_v16_500" / "bt.jsonl", RES / "holdout_2024_v16_500" / "bt.jsonl"):
        for line in open(f):
            g = json.loads(line)
            for p in g["players"]:
                if not p.get("is_qb") or p["pass_att"][0] < 10:
                    continue
                opp = g["away"] if p["team"] == g["home"] else g["home"]
                r = dict(game_id=g["game_id"], season=g["season"], week=g["week"], team=p["team"], opp=opp, pid=p["pid"],
                         played=bool(p.get("played")))
                for s in STATS:
                    r[f"pred_{s}"] = p[s][0]
                    r[f"act_{s}"] = p["actual"][s]
                rows.append(r)
    return pd.DataFrame(rows)


def fit_mult(df, stat, feats, l2=1.0, iters=60):
    X = df[feats].values
    y = np.maximum(df[f"act_{stat}"].values, 0.0)
    off = np.log(np.maximum(df[f"pred_{stat}"].values, 0.05))
    b = np.zeros(len(feats))
    for _ in range(iters):
        mu = np.exp(off + X @ b)
        H = (X * mu[:, None]).T @ X + l2 * np.eye(len(b))
        b = b + np.linalg.solve(H, X.T @ (y - mu) - l2 * b)
    return b


def main():
    g = team_games()
    print("pressure coverage of dropback team-games:", round(g.press.notna().mean(), 3))
    bt = load_bt()
    bt = bt[bt.played].copy()
    keys = set(zip(bt.season, bt.week, bt.team, bt.opp))
    # sack test uses every team-game in those weeks
    sk = g[g.season.isin([2024, 2025, 2026]) & (g.week >= 5)].copy()
    keys |= set(zip(sk.season, sk.week, sk.posteam, sk.defteam))
    F = features(g, keys)
    bt = bt.join(pd.DataFrame([F[(s, w, t)] for s, w, t in zip(bt.season, bt.week, bt.team)], index=bt.index))
    print(f"QB games: {len(bt)}; feature sd:", bt[FEATS].std().round(3).to_dict())
    seasons = [2024, 2025, 2026]
    rep = {}
    for st in STATS:
        lr = np.log((bt[f"act_{st}"].clip(lower=0) + 1) / (bt[f"pred_{st}"] + 1))
        print(f"\n=== {st} === corr with log(actual/pred):", {f: round(float(np.corrcoef(bt[f], lr)[0, 1]), 3) for f in FEATS})
        for fy in seasons:
            b = fit_mult(bt[bt.season == fy], st, FEATS)
            out = [f"fit {fy}: " + ", ".join(f"{f} {v:+.3f}" for f, v in zip(FEATS, b))]
            for ty in [y for y in seasons if y != fy]:
                t = bt[bt.season == ty]
                adj = t[f"pred_{st}"] * np.exp(t[FEATS].values @ b)
                b0 = (t[f"pred_{st}"] - t[f"act_{st}"]).abs().mean()
                b1 = (adj - t[f"act_{st}"]).abs().mean()
                out.append(f"   test {ty} MAE {b0:.3f} -> {b1:.3f} ({(b1 / b0 - 1) * 100:+.2f}%)")
                rep[f"{st}|fit{fy}|test{ty}"] = [round(b0, 4), round(b1, 4)]
            print("\n".join(out))
    # sacks: Poisson on dropbacks with base rates vs + pressure
    sk = sk.join(pd.DataFrame([F[(s, w, t)] for s, w, t in zip(sk.season, sk.week, sk.posteam)], index=sk.index))
    sk["base"] = np.log(sk.o_sk * sk.d_sk / sk.l_sk * sk.db)          # odds-ratio style combination of the two rates
    print("\n=== sacks (team-games, real dropbacks) ===")
    for fy in seasons:
        tr = sk[sk.season == fy]
        X = tr[FEATS].values
        b = np.zeros(len(FEATS))
        for _ in range(60):
            mu = np.exp(tr.base.values + X @ b)
            b = b + np.linalg.solve((X * mu[:, None]).T @ X + np.eye(len(b)), X.T @ (tr.sacks.values - mu) - b)
        out = [f"fit {fy}: " + ", ".join(f"{f} {v:+.3f}" for f, v in zip(FEATS, b))]
        for ty in [y for y in seasons if y != fy]:
            t = sk[sk.season == ty]
            m0, m1 = np.exp(t.base), np.exp(t.base + t[FEATS].values @ b)
            e0, e1 = (m0 - t.sacks).abs().mean(), (m1 - t.sacks).abs().mean()
            ll0 = (t.sacks * np.log(m0) - m0).mean()
            ll1 = (t.sacks * np.log(m1) - m1).mean()
            out.append(f"   test {ty} MAE {e0:.4f} -> {e1:.4f} ({(e1 / e0 - 1) * 100:+.2f}%), Poisson loglik {ll0:.4f} -> {ll1:.4f}")
            rep[f"sacks|fit{fy}|test{ty}"] = [round(e0, 4), round(e1, 4), round(ll0, 4), round(ll1, 4)]
        print("\n".join(out))
    json.dump(rep, open(RES / "e3_pressure.json", "w"), indent=1)
    bt.to_parquet(RES / "e3_features.parquet")
    print("\nsaved", RES / "e3_pressure.json")


if __name__ == "__main__":
    sys.exit(main())
