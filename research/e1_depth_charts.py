"""E1: do depth charts improve target / carry forecasts beyond the current usage model?

Baseline: the v16 500-sim backtests (2025-26 dev seasons, 2024 holdout), which store every projected player's
mean targets/carries and what actually happened.
Depth chart snapshot for a game: the latest one taken BEFORE the game date (2025/26 files are timestamped daily;
the 2024 file is weekly, the chart issued for that game week).

Features (RB / WR / TE only; QBs are handled by expected-QB logic):
  starter   - RB1, TE1, or WR1-3 on the chart
  backup    - listed, not a starter
  unlisted  - not on the chart at his position at all
  promoted  - starter now, not a starter on the chart a week earlier
  demoted   - starter a week earlier, not now
Adjustment: pred_i * exp(x_i . b), renormalized so each team's total stays the sim's total (team/player consistency).
b is fit by Poisson regression with offset log(pred) on one season and tested on the others.
Also counted: actual targets/carries that went to players the model projected ~zero, the ceiling of what
any re-weighting of projected players can't reach.

    GRID_ROOT=/path/to/workspace python research/e1_depth_charts.py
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
FEATS = ["starter", "backup", "unlisted", "promoted", "demoted"]
STATS = ["targets", "carries"]


def load_bt():
    rows = []
    for f, tag in ((RES / "backtest_v16_500" / "bt.jsonl", "dev"), (RES / "holdout_2024_v16_500" / "bt.jsonl", "holdout")):
        for line in open(f):
            g = json.loads(line)
            for p in g["players"]:
                if p.get("is_qb"):
                    continue
                rows.append(dict(game_id=g["game_id"], season=g["season"], week=g["week"], team=p["team"], pid=p["pid"],
                                 name=p["name"], played=bool(p.get("played")),
                                 pred_targets=p["targets"][0], pred_carries=p["carries"][0],
                                 act_targets=p["actual"]["targets"], act_carries=p["actual"]["carries"]))
    return pd.DataFrame(rows)


def actual_all(seasons):
    """Every non-QB player's real targets/carries per game (to find usage the model never projected)."""
    out = []
    for y in seasons:
        p = pd.read_parquet(RAW / f"pbp_{y}.parquet", columns=["game_id", "posteam", "receiver_player_id", "rusher_player_id",
                                                                 "play_type", "pass_attempt", "sack", "qb_scramble"])
        t = p[(p.pass_attempt == 1) & (p.sack == 0) & p.receiver_player_id.notna()].groupby(["game_id", "posteam", "receiver_player_id"]).size()
        c = p[(p.play_type == "run") & p.rusher_player_id.notna()].groupby(["game_id", "posteam", "rusher_player_id"]).size()
        t.index.names = c.index.names = ["game_id", "team", "pid"]
        out.append(pd.concat([t.rename("targets"), c.rename("carries")], axis=1).fillna(0).reset_index())
    return pd.concat(out)


def depth_tables():
    """{season: function(team, game_date, week) -> {pid: (pos, rank)}}"""
    tabs = {}
    for y in (2025, 2026):
        d = pd.read_parquet(EXTRA / f"depth_charts_{y}.parquet", columns=["dt", "team", "gsis_id", "pos_abb", "pos_rank"])
        d = d[d.pos_abb.isin(["RB", "WR", "TE"]) & d.gsis_id.notna()].copy()
        d["dt"] = pd.to_datetime(d.dt).dt.tz_convert(None)
        tabs[y] = d
    d = pd.read_parquet(EXTRA / "depth_charts_2024.parquet")
    d = d[(d.formation == "Offense") & d.gsis_id.notna()].copy()
    d["pos_abb"] = d.depth_position.replace({"HB": "RB", "FB": "RB"})
    d = d[d.pos_abb.isin(["RB", "WR", "TE"])]
    # weekly chart: WRs come as LWR/RWR/SWR-style slots folded into WR with depth_team 1-3; rank within the
    # position by depth_team, so the top three WRs (all depth_team 1 in 3-WR sets) count as starters
    d["pos_rank"] = d.depth_team.astype(int)
    tabs[2024] = d.rename(columns={"club_code": "team"})
    return tabs


def chart(tabs, season, team, when, week):
    d = tabs[season]
    if season == 2024:
        x = d[(d.team == team) & (d.week == week)]
        out = {}
        for pos, grp in x.groupby("pos_abb"):
            grp = grp.sort_values("pos_rank")
            nstart = 3 if pos == "WR" else 1
            starters = set(grp[grp.pos_rank == 1].gsis_id.head(nstart))
            for pid in grp.gsis_id:
                out[pid] = (pos, pid in starters)
        return out
    x = d[(d.team == team) & (d.dt < when)]
    if x.empty:
        return None
    x = x[x.dt == x.dt.max()]
    out = {}
    for pid, pos, rk in zip(x.gsis_id, x.pos_abb, x.pos_rank):
        st = rk <= (3 if pos == "WR" else 1)
        if pid not in out or st:
            out[pid] = (pos, st)
    return out


def features(bt, tabs):
    g = pd.read_csv(RAW / "games.csv", usecols=["game_id", "gameday"])
    day = dict(zip(g.game_id, pd.to_datetime(g.gameday)))
    cache, F = {}, []
    for r in bt.itertuples():
        key = (r.season, r.team, r.game_id)
        if key not in cache:
            when = day[r.game_id]
            now = chart(tabs, r.season, r.team, when, r.week)
            prev = chart(tabs, r.season, r.team, when - pd.Timedelta(days=7), r.week - 1)
            cache[key] = (now, prev)
        now, prev = cache[key]
        if now is None:
            F.append((np.nan,) * 5)
            continue
        cur = now.get(r.pid)
        was = prev.get(r.pid) if prev else None
        st = bool(cur and cur[1])
        F.append((float(st), float(bool(cur) and not st), float(cur is None),
                  float(st and not (was and was[1])) if prev else 0.0, float(bool(was and was[1]) and not st) if prev else 0.0))
    return pd.DataFrame(F, columns=FEATS, index=bt.index)


def fit_poisson(df, stat, l2=1.0, iters=50):
    """Poisson GLM with offset log(pred) and a small ridge penalty (Newton steps)."""
    X = df[FEATS].values
    y = df[f"act_{stat}"].values
    off = np.log(np.maximum(df[f"pred_{stat}"].values, 1e-3))
    b = np.zeros(X.shape[1])
    for _ in range(iters):
        mu = np.exp(off + X @ b)
        g = X.T @ (y - mu) - l2 * b
        H = (X * mu[:, None]).T @ X + l2 * np.eye(len(b))
        b = b + np.linalg.solve(H, g)
    return b


def apply(df, stat, b):
    adj = df[f"pred_{stat}"] * np.exp(df[FEATS].values @ b)
    tot0 = df.groupby(["game_id", "team"])[f"pred_{stat}"].transform("sum")
    tot1 = adj.groupby([df.game_id, df.team]).transform("sum")
    return adj * tot0 / tot1.replace(0, np.nan)


def main():
    bt = load_bt()
    tabs = depth_tables()
    bt = bt.join(features(bt, tabs))
    have = bt[FEATS[0]].notna()
    print(f"player-games {len(bt)}, with a depth chart {have.sum()} ({have.mean():.1%})")
    bt = bt[have].copy()
    # usage the model never projected (pred < 0.25 but real touches)
    act = actual_all([2024, 2025, 2026])
    games = set(bt.game_id)
    act = act[act.game_id.isin(games)]
    m = act.merge(bt[["game_id", "pid", "pred_targets", "pred_carries"]], on=["game_id", "pid"], how="left").fillna(0)
    for s in STATS:
        miss = m.loc[m[f"pred_{s}"] < 0.25, s].sum() / m[s].sum()
        print(f"{s}: {miss:.1%} of real {s} went to players projected under 0.25 (out of reach for re-weighting)")
    print("\nfeature rates:", bt[FEATS].mean().round(3).to_dict())
    seasons = [2024, 2025, 2026]
    report = {}
    for s in STATS:
        print(f"\n=== {s} ===")
        for fit_y in seasons:
            b = fit_poisson(bt[bt.season == fit_y], s)
            line = [f"fit {fit_y}: b=" + ", ".join(f"{f} {v:+.2f}" for f, v in zip(FEATS, b))]
            for test_y in [y for y in seasons if y != fit_y]:
                t = bt[bt.season == test_y]
                adj = apply(t, s, b)
                for lab, msk in (("all", slice(None)), ("played", t.played.values)):
                    base = (t[f"pred_{s}"] - t[f"act_{s}"]).abs()[msk].mean()
                    new = (adj - t[f"act_{s}"]).abs()[msk].mean()
                    line.append(f"   test {test_y} {lab:6s} MAE {base:.4f} -> {new:.4f} ({(new / base - 1) * 100:+.2f}%)")
                    report[f"{s}|fit{fit_y}|test{test_y}|{lab}"] = [round(base, 4), round(new, 4)]
            print("\n".join(line))
    out = ROOT / "results" / "e1_depth_charts.json"
    json.dump(report, open(out, "w"), indent=1)
    print("\nsaved", out)


if __name__ == "__main__":
    sys.exit(main())
