"""E4 / E4b: receiver efficiency and targeted-route profiles for receptions and receiving yards.

Baseline: v16 500-sim backtests (2025-26 dev, 2024 holdout): each receiver's mean receptions and receiving yards
(the sim already has a per-receiver efficiency tilt and a target-depth mix, so features must add beyond those).
Player features use only games before the one forecast (his previous 17 games since 2022), shrunk to the league:
  cr_oe      catch rate over expected for his target depth (league catch rate by air-yards bin)
  adot       average depth of target, minus league (/10)
  yac        yards after catch per reception, minus league (/5)
  drop       PFR drop rate per target, minus league
  catchable  FTN share of his targets charted catchable, minus league (target quality from his QBs)
Targeted-route profiles (E4b; participation data, only seasons BEFORE the forecast season, as it would be live):
  rt_xcr     league catch rate of his targeted-route mix, minus league
  rt_xypt    league yards per target of his targeted-route mix, minus league (/10)
  rt_skill   his catches minus the league rate on the routes he was targeted on, per target (shrunk)
Adjustment: sim mean x exp(b . x); Poisson fit with offset on one season, tested on the other two.

    GRID_ROOT=/path/to/workspace python research/e4_receivers.py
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
K_T, K_R, K_RT = 60.0, 40.0, 50.0
SETS = {"eff": ["cr_oe", "adot", "yac"], "chart": ["drop", "catchable"], "route": ["rt_xcr", "rt_xypt", "rt_skill"]}
SETS["all"] = SETS["eff"] + SETS["chart"] + SETS["route"]
STATS = ["rec", "rec_yds"]
BINS = [-99, 0, 5, 10, 15, 20, 30, 99]


def targets_table():
    out = []
    for y in range(2022, 2027):
        p = pd.read_parquet(RAW / f"pbp_{y}.parquet", columns=["game_id", "play_id", "season", "week", "season_type", "receiver_player_id",
                                                                 "pass_attempt", "sack", "complete_pass", "air_yards", "yards_after_catch",
                                                                 "receiving_yards"])
        p = p[(p.season_type == "REG") & (p.pass_attempt == 1) & (p.sack == 0) & p.receiver_player_id.notna()].copy()
        f = pd.read_parquet(EXTRA / f"ftn_charting_{y}.parquet", columns=["nflverse_game_id", "nflverse_play_id", "is_catchable_ball"])
        p = p.merge(f, left_on=["game_id", "play_id"], right_on=["nflverse_game_id", "nflverse_play_id"], how="left")
        out.append(p.drop(columns=["nflverse_game_id", "nflverse_play_id", "season_type", "pass_attempt", "sack"]))
    t = pd.concat(out)
    t["t"] = t.season * 100 + t.week
    t["abin"] = pd.cut(t.air_yards.fillna(0), BINS, labels=False)
    t["yac"] = t.yards_after_catch.fillna(0) * t.complete_pass
    t["catchable"] = t.is_catchable_ball.astype(float)
    return t


def player_features(t, bt):
    # expected catch by air-yards bin from the two seasons before each season (no same-season leakage)
    xcr = {}
    for y in range(2023, 2027):
        lg = t[(t.season < y) & (t.season >= y - 2)]
        xcr[y] = lg.groupby("abin").complete_pass.mean().to_dict()
    t["xc"] = [xcr.get(s, xcr[2023]).get(b, 0.6) for s, b in zip(t.season, t.abin)]
    pg = t.groupby(["receiver_player_id", "t"]).agg(tg=("complete_pass", "size"), cmp=("complete_pass", "sum"), xc=("xc", "sum"),
                                                    air=("air_yards", "sum"), yac=("yac", "sum"),
                                                    c_n=("catchable", "count"), c_s=("catchable", "sum")).reset_index()
    pg = pg.rename(columns={"receiver_player_id": "pid"}).sort_values(["pid", "t"])
    pg["t"] = pg.t.astype("int64")
    pl = pd.read_parquet(RAW / "players.parquet", columns=["gsis_id", "pfr_id"]).dropna()
    pfr2g = dict(zip(pl.pfr_id, pl.gsis_id))
    a = pd.concat([pd.read_parquet(EXTRA / f"advstats_week_rec_{y}.parquet") for y in range(2023, 2027)])
    a = a[a.game_type == "REG"]
    a = pd.DataFrame({"pid": a.pfr_player_id.map(pfr2g), "t": (a.season * 100 + a.week).astype("int64"), "drops": a.receiving_drop.fillna(0)}).dropna()
    pg = pg.merge(a.groupby(["pid", "t"]).drops.sum().reset_index(), on=["pid", "t"], how="left").fillna({"drops": 0})
    cols = ["tg", "cmp", "xc", "air", "yac", "c_n", "c_s", "drops"]
    roll = pg.groupby("pid")[cols].rolling(WINDOW, min_periods=1).sum().reset_index(level=0, drop=True)
    pg[[c + "_r" for c in cols]] = roll.values
    lgt = t.groupby("season").agg(cr=("complete_pass", "mean"), air=("air_yards", "mean"), cat=("catchable", "mean"))
    lgy = t[t.complete_pass == 1].groupby("season").yards_after_catch.mean()
    lgd = pg.groupby(pg.t // 100).apply(lambda x: x.drops.sum() / x.tg.sum())
    bt = bt.sort_values("t").copy()
    bt["t"] = bt.t.astype("int64")
    m = pd.merge_asof(bt[["t", "pid"]].reset_index(), pg.sort_values("t")[["t", "pid"] + [c + "_r" for c in cols]],
                      on="t", by="pid", allow_exact_matches=False, direction="backward").set_index("index")
    m = m.reindex(bt.index).fillna(0)
    prev = bt.season - 1
    L_air = prev.map(lgt.air).values
    L_cat = prev.map(lgt.cat).values
    L_yac = prev.map(lgy).values
    L_drop = prev.map(lgd).values
    tg, rec = m.tg_r.values, m.cmp_r.values
    F = pd.DataFrame(index=bt.index)
    F["cr_oe"] = (m.cmp_r - m.xc_r).values / (tg + K_T)
    F["adot"] = ((m.air_r.values + K_T * L_air) / (tg + K_T) - L_air) / 10
    F["yac"] = ((m.yac_r.values + K_R * L_yac) / (rec + K_R) - L_yac) / 5
    F["drop"] = (m.drops_r.values + K_T * L_drop) / (tg + K_T) - L_drop
    F["catchable"] = (m.c_s_r.values + K_T * L_cat) / (m.c_n_r.values + K_T) - L_cat
    return bt.join(F)


def route_features(bt):
    parts = []
    for y in (2023, 2024, 2025):
        q = pd.read_parquet(EXTRA / f"pbp_participation_{y}.parquet", columns=["nflverse_game_id", "play_id", "route"])
        q = q[q.route.replace("", None).notna()]
        p = pd.read_parquet(RAW / f"pbp_{y}.parquet", columns=["game_id", "play_id", "receiver_player_id", "complete_pass", "receiving_yards"])
        q = q.merge(p, left_on=["nflverse_game_id", "play_id"], right_on=["game_id", "play_id"])
        q["season"] = y
        q["yds"] = q.receiving_yards.fillna(0)
        parts.append(q[["season", "receiver_player_id", "route", "complete_pass", "yds"]])
    R = pd.concat(parts)
    F = {}
    for s in sorted(bt.season.unique()):
        src = R[R.season < s]
        lg = src.groupby("route").agg(cr=("complete_pass", "mean"), ypt=("yds", "mean"))
        lcr, lypt = src.complete_pass.mean(), src.yds.mean()
        src = src.join(lg, on="route")
        g = src.groupby("receiver_player_id").agg(n=("route", "size"), cmp=("complete_pass", "sum"), xcr=("cr", "sum"), xypt=("ypt", "sum"))
        for pid, r in g.iterrows():
            F[(s, pid)] = ((r.xcr + K_RT * lcr) / (r.n + K_RT) - lcr, ((r.xypt + K_RT * lypt) / (r.n + K_RT) - lypt) / 10,
                           (r.cmp - r.xcr) / (r.n + K_RT))
    X = [F.get((s, p), (0.0, 0.0, 0.0)) for s, p in zip(bt.season, bt.pid)]
    return bt.join(pd.DataFrame(X, columns=SETS["route"], index=bt.index))


def load_bt():
    rows = []
    for f in (RES / "backtest_v16_500" / "bt.jsonl", RES / "holdout_2024_v16_500" / "bt.jsonl"):
        for line in open(f):
            g = json.loads(line)
            for p in g["players"]:
                if p.get("is_qb") or p["targets"][0] < 1.0:
                    continue
                rows.append(dict(game_id=g["game_id"], season=g["season"], week=g["week"], t=g["season"] * 100 + g["week"], team=p["team"],
                                 pid=p["pid"], played=bool(p.get("played")), pred_tg=p["targets"][0],
                                 pred_rec=p["rec"][0], pred_rec_yds=p["rec_yds"][0], act_rec=p["actual"]["rec"], act_rec_yds=p["actual"]["rec_yds"]))
    return pd.DataFrame(rows)


def fit(df, st, feats, l2=1.0, iters=60):
    X = df[feats].values
    y = np.maximum(df[f"act_{st}"].values, 0.0)
    off = np.log(np.maximum(df[f"pred_{st}"].values, 0.1))
    b = np.zeros(len(feats))
    for _ in range(iters):
        mu = np.exp(off + X @ b)
        b = b + np.linalg.solve((X * mu[:, None]).T @ X + l2 * np.eye(len(b)), X.T @ (y - mu) - l2 * b)
    return b


def main():
    bt = load_bt()
    bt = bt[bt.played].copy()
    t = targets_table()
    bt = player_features(t, bt)
    bt = route_features(bt)
    allf = SETS["all"]
    print(f"receiver-games {len(bt)}; feature sd:", bt[allf].std().round(3).to_dict())
    rep = {}
    seasons = [2024, 2025, 2026]
    for st in STATS:
        lr = np.log((bt[f"act_{st}"].clip(lower=0) + 1) / (bt[f"pred_{st}"] + 1))
        print(f"\n##### {st}: corr with log(actual/pred):", {f: round(float(np.corrcoef(bt[f], lr)[0, 1]), 3) for f in allf})
        for name, feats in SETS.items():
            out = [f"--- {name}"]
            for fy in seasons:
                b = fit(bt[bt.season == fy], st, feats)
                res = []
                for ty in [y for y in seasons if y != fy]:
                    x = bt[bt.season == ty]
                    adj = x[f"pred_{st}"] * np.exp(x[feats].values @ b)
                    b0 = (x[f"pred_{st}"] - x[f"act_{st}"]).abs().mean()
                    b1 = (adj - x[f"act_{st}"]).abs().mean()
                    res.append(f"{ty} {(b1 / b0 - 1) * 100:+.2f}%")
                    rep[f"{st}|{name}|fit{fy}|test{ty}"] = [round(b0, 4), round(b1, 4)]
                out.append(f"  fit {fy} [" + ", ".join(f"{f} {v:+.2f}" for f, v in zip(feats, b)) + "] -> " + "; ".join(res))
            print("\n".join(out))
    json.dump(rep, open(RES / "e4_receivers.json", "w"), indent=1)
    bt.to_parquet(RES / "e4_features.parquet")
    print("\nsaved", RES / "e4_receivers.json")


if __name__ == "__main__":
    sys.exit(main())
