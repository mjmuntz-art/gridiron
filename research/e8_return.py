"""E8: first game back from a multi-week absence.

Returner = an RB/WR/TE who played (any offensive snap) in some game this season or last, then took no offensive
snaps in each of his team's last k >= 2 games before this one (k from snap counts, team games only). Everything is
known before kickoff. For the v16 backtests (2024 holdout, 2025-26 dev) compare actual vs projected targets, carries
and yards for returners (played games, as props settle) vs everyone else, then fit a multiplier by absence length on
one season and test on the others.

    GRID_ROOT=/path/to/workspace python research/e8_return.py
"""
import json, os, sys
from pathlib import Path
import numpy as np, pandas as pd

ROOT = Path(os.environ.get("GRID_ROOT", Path(__file__).resolve().parents[1]))
RAW, RES = ROOT / "data" / "raw", ROOT / "results"
STATS = ["targets", "carries", "rec", "rec_yds", "rush_yds"]


def absences():
    pl = pd.read_parquet(RAW / "players.parquet", columns=["gsis_id", "pfr_id"]).dropna()
    p2g = dict(zip(pl.pfr_id, pl.gsis_id))
    s = pd.concat([pd.read_parquet(RAW / f"snap_counts_{y}.parquet", columns=["season", "week", "game_type", "team", "pfr_player_id", "offense_snaps", "offense_pct"])
                   for y in range(2023, 2027)])
    s = s[s.game_type == "REG"].assign(pid=lambda d: d.pfr_player_id.map(p2g), t=lambda d: d.season * 100 + d.week)
    s = s[s.offense_snaps > 0]
    team_games = s.groupby("team").t.apply(lambda x: sorted(set(x))).to_dict()
    played = s.groupby("pid").t.apply(set).to_dict()
    pct = s.set_index(["pid", "t"]).offense_pct.to_dict()
    return team_games, played, pct


def k_missed(team_games, played, pct, team, pid, t):
    """Consecutive team games missed right before t, and his snap share in his last 4 games before that."""
    tg = [x for x in team_games.get(team, []) if x < t]
    mine = played.get(pid, set())
    k = 0
    for x in reversed(tg):
        if x in mine:
            break
        k += 1
    if not mine or not any(x < t for x in mine):
        return k, np.nan, False
    before = sorted(x for x in mine if x < t)[-4:]
    return k, float(np.mean([pct[(pid, x)] for x in before])), True


def main():
    rows = []
    for f in (RES / "backtest_v16_500" / "bt.jsonl", RES / "holdout_2024_v16_500" / "bt.jsonl"):
        for line in open(f):
            g = json.loads(line)
            for p in g["players"]:
                if p.get("is_qb"):
                    continue
                r = dict(season=g["season"], week=g["week"], t=g["season"] * 100 + g["week"], team=p["team"], pid=p["pid"], played=bool(p.get("played")))
                for s in STATS:
                    r["pred_" + s], r["act_" + s] = p[s][0], p["actual"][s]
                rows.append(r)
    bt = pd.DataFrame(rows)
    team_games, played, pct = absences()
    K = [k_missed(team_games, played, pct, a, b, c) for a, b, c in zip(bt.team, bt.pid, bt.t)]
    bt["k"], bt["prior_pct"], bt["has_hist"] = zip(*K)
    bt["ret"] = (bt.k >= 2) & bt.has_hist & (bt.prior_pct >= 0.3)
    bt["bucket"] = np.where(~bt.ret, "normal", np.where(bt.k >= 4, "back after 4+", "back after 2-3"))
    pl = bt[bt.played & ((bt.pred_targets + bt.pred_carries) >= 1)]
    print("played player-games by bucket:", pl.bucket.value_counts().to_dict())
    print("\nactual / projected (sum ratio), played games:")
    for b, g in pl.groupby("bucket"):
        print(f"  {b:15s} n {len(g):5d}  " + "  ".join(f"{s} {g['act_' + s].sum() / g['pred_' + s].sum():.3f}" for s in STATS))
    print("\nby season (returners, all buckets):")
    for y, g in pl[pl.ret].groupby("season"):
        print(f"  {y} n {len(g):4d}  " + "  ".join(f"{s} {g['act_' + s].sum() / g['pred_' + s].sum():.3f}" for s in STATS))
    # multiplier per bucket fit on one season, MAE on the others (returners only + effect on all)
    rep = {}
    print("\nfit one season -> test others (returner MAE):")
    for s in STATS:
        out = []
        for fy in (2024, 2025, 2026):
            tr = pl[(pl.season == fy) & pl.ret]
            m = {b: g["act_" + s].sum() / max(g["pred_" + s].sum(), 1e-9) for b, g in tr.groupby("bucket")}
            res = []
            for ty in [y for y in (2024, 2025, 2026) if y != fy]:
                te = pl[(pl.season == ty) & pl.ret]
                adj = te["pred_" + s] * te.bucket.map(m).fillna(1.0)
                e0, e1 = (te["pred_" + s] - te["act_" + s]).abs().mean(), (adj - te["act_" + s]).abs().mean()
                res.append(f"{ty} {(e1 / e0 - 1) * 100:+.1f}%")
                rep[f"{s}|fit{fy}|test{ty}"] = [round(e0, 3), round(e1, 3)]
            out.append(f"fit {fy} {{" + ", ".join(f"{b[8:]}: {v:.2f}" for b, v in m.items()) + "} -> " + "; ".join(res))
        print(f" {s}: " + " | ".join(out))
    bt.to_parquet(RES / "e8_features.parquet")
    json.dump(rep, open(RES / "e8_return.json", "w"), indent=1)


if __name__ == "__main__":
    sys.exit(main())
