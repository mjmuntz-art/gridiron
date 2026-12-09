"""E5: kicker skill, wind and cold for field goals and extra points.

Baseline = what the sim does now: a league make-rate curve by distance (built from prior seasons only).
Candidates, each added on the logit scale:
  skill  the kicker's makes over the league curve on his previous 60 attempts (FG + XP), shrunk (K = 40)
  wind   game wind (mph above 5, 0 in domes / closed roofs) x distance / 40
  cold   degrees below 40 F (0 in domes)
Fit on one season, test on each of the others (2022-2026), log loss per kick.

    GRID_ROOT=/path/to/workspace python research/e5_kicking.py
"""
import json
import os
import sys
from pathlib import Path

import numpy as np
import pandas as pd

ROOT = Path(os.environ.get("GRID_ROOT", Path(__file__).resolve().parents[1]))
RAW = ROOT / "data" / "raw"
RES = ROOT / "results"
K, WIN = 40.0, 60
SETS = {"skill": ["skill"], "weather": ["wind", "cold"], "all": ["skill", "wind", "cold"]}


def kicks():
    g = pd.read_csv(RAW / "games.csv", usecols=["game_id", "roof", "wind", "temp"])
    out = []
    for y in range(2016, 2027):
        p = pd.read_parquet(RAW / f"pbp_{y}.parquet", columns=["game_id", "season", "week", "season_type", "kicker_player_id", "kick_distance",
                                                                 "field_goal_attempt", "field_goal_result", "extra_point_attempt",
                                                                 "extra_point_result", "game_seconds_remaining"])
        fg = p[(p.field_goal_attempt == 1) & p.kick_distance.notna()].assign(kind="fg", made=lambda d: (d.field_goal_result == "made").astype(float))
        xp = p[(p.extra_point_attempt == 1)].assign(kind="xp", made=lambda d: (d.extra_point_result == "good").astype(float), kick_distance=33.0)
        out.append(pd.concat([fg, xp])[["game_id", "season", "week", "kicker_player_id", "kick_distance", "kind", "made", "game_seconds_remaining"]])
    k = pd.concat(out).merge(g, on="game_id", how="left")
    indoor = k.roof.isin(["dome", "closed"])
    k["wind_mph"] = np.where(indoor, 0.0, k.wind.fillna(k.wind.median()))
    k["temp_f"] = np.where(indoor, 70.0, k.temp.fillna(60))
    k = k.sort_values(["season", "week", "game_id", "game_seconds_remaining"], ascending=[True, True, True, False]).reset_index(drop=True)
    return k


def curves(k):
    """League make rate by kind/distance from the three seasons before each season."""
    C = {}
    for y in range(2019, 2027):
        lg = k[(k.season < y) & (k.season >= y - 3)]
        fg = lg[lg.kind == "fg"]
        d = fg.groupby(fg.kick_distance.clip(18, 66).astype(int)).made.agg(["sum", "size"])
        rate = ((d["sum"] + 1) / (d["size"] + 2)).rolling(5, center=True, min_periods=1).mean()
        C[(y, "fg")] = np.interp(np.arange(0, 80), rate.index.values, rate.values)
        C[(y, "xp")] = lg[lg.kind == "xp"].made.mean()
    return C


def build(k):
    C = curves(k)
    k = k[k.season >= 2019].copy()
    k["p0"] = [C[(s, "xp")] if kd == "xp" else C[(s, "fg")][int(min(79, d))] for s, kd, d in zip(k.season, k.kind, k.kick_distance)]
    k["p0"] = k.p0.clip(0.02, 0.995)
    # skill: residual over the curve on his previous WIN kicks (strictly earlier games)
    k["res"] = k.made - k.p0
    sk = []
    for pid, grp in k.groupby("kicker_player_id", sort=False):
        r = grp.res.values
        gid = grp.game_id.values
        cs = np.concatenate([[0.0], np.cumsum(r)])
        first_in_game = {}
        for i, gg in enumerate(gid):
            first_in_game.setdefault(gg, i)
        for i in range(len(r)):
            j = first_in_game[gid[i]]               # only kicks before this game
            lo = max(0, j - WIN)
            n = j - lo
            sk.append((grp.index[i], (cs[j] - cs[lo]) / (n + K)))
    s = dict(sk)
    k["skill"] = k.index.map(s) * 10
    k["wind"] = np.maximum(k.wind_mph - 5, 0) * k.kick_distance / 40 / 10
    k["cold"] = np.maximum(40 - k.temp_f, 0) / 10
    return k


def fit(df, feats, l2=0.5):
    X = df[feats].values
    o = np.log(df.p0 / (1 - df.p0)).values
    y = df.made.values
    b = np.zeros(len(feats))
    for _ in range(50):
        p = 1 / (1 + np.exp(-(o + X @ b)))
        W = p * (1 - p)
        b = b + np.linalg.solve((X * W[:, None]).T @ X + l2 * np.eye(len(b)), X.T @ (y - p) - l2 * b)
    return b


def ll(df, feats, b):
    p = 1 / (1 + np.exp(-(np.log(df.p0 / (1 - df.p0)).values + (df[feats].values @ b if feats else 0))))
    p = np.clip(p, 1e-4, 1 - 1e-4)
    return float(-(df.made * np.log(p) + (1 - df.made) * np.log(1 - p)).mean())


def main():
    k = build(kicks())
    seasons = [2022, 2023, 2024, 2025, 2026]
    print("kicks:", k[k.season.isin(seasons)].groupby(["season", "kind"]).size().unstack().to_dict())
    rep = {}
    for kind in ("fg", "xp", "both"):
        d = k if kind == "both" else k[k.kind == kind]
        print(f"\n##### {kind}")
        for name, feats in SETS.items():
            wins, lines = 0, []
            for fy in seasons:
                b = fit(d[d.season == fy], feats)
                res = []
                for ty in [y for y in seasons if y != fy]:
                    t = d[d.season == ty]
                    l0, l1 = ll(t, [], None), ll(t, feats, b)
                    wins += l1 < l0
                    res.append(f"{ty} {l0:.4f}->{l1:.4f}")
                    rep[f"{kind}|{name}|fit{fy}|test{ty}"] = [round(l0, 5), round(l1, 5)]
                lines.append(f"  fit {fy} [" + ", ".join(f"{f} {v:+.3f}" for f, v in zip(feats, b)) + "]  " + "; ".join(res))
            print(f"--- {name}: better in {wins}/20 tests")
            print("\n".join(lines))
    json.dump(rep, open(RES / "e5_kicking.json", "w"), indent=1)
    print("\nsaved", RES / "e5_kicking.json")


if __name__ == "__main__":
    sys.exit(main())
