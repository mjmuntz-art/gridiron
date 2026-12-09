"""Walk-forward backtest of full simulations (team + player projections)."""
import sys, json, time
from pathlib import Path
import numpy as np
import pandas as pd
from .forecast import Context, forecast_game, summarize

ROOT = Path(__file__).resolve().parents[1]
KEYS = ["pass_att", "cmp", "pass_yds", "pass_td", "int", "carries", "rush_yds", "rush_td",
        "targets", "rec", "rec_yds", "rec_td"]


_ACT = {}


def actual_players(ctx, season, game_id):
    if game_id in _ACT:
        return _ACT[game_id]
    if not hasattr(ctx, "_bygame"):
        ctx._bygame = {}
    if season not in ctx._bygame:
        ctx._bygame[season] = dict(tuple(ctx.pbp(season).groupby("game_id")))
    p = ctx._bygame[season].get(game_id, ctx.pbp(season).iloc[:0])
    out = _actual(p)
    _ACT[game_id] = out
    return out


def _actual(p):
    out = {}
    def g(pid):
        return out.setdefault(pid, {k: 0 for k in KEYS} | {"team": None})
    for r in p.itertuples():
        if r.play_type == "pass" and r.sack != 1 and r.pass_attempt == 1 and pd.notna(r.passer_player_id):
            q = g(r.passer_player_id); q["team"] = r.posteam
            q["pass_att"] += 1
            if r.complete_pass == 1:
                q["cmp"] += 1; q["pass_yds"] += r.yards_gained
            if r.interception == 1: q["int"] += 1
            if pd.notna(r.receiver_player_id):
                w = g(r.receiver_player_id); w["team"] = r.posteam
                w["targets"] += 1
                if r.complete_pass == 1:
                    w["rec"] += 1; w["rec_yds"] += r.yards_gained
                if r.touchdown == 1 and r.td_player_id == r.receiver_player_id:
                    w["rec_td"] += 1; q["pass_td"] += 1
        elif r.play_type == "qb_kneel" and pd.notna(r.rusher_player_id):
            # official stats (what sportsbooks settle on) count a kneel as a QB rush
            w = g(r.rusher_player_id); w["team"] = r.posteam
            w["carries"] += 1; w["rush_yds"] += r.yards_gained
        elif r.play_type == "qb_spike" and pd.notna(r.passer_player_id):
            q = g(r.passer_player_id); q["team"] = r.posteam
            q["pass_att"] += 1                  # a spike is an incomplete pass in official stats
        elif r.play_type == "run" and r.qb_kneel != 1 and pd.notna(r.rusher_player_id):
            w = g(r.rusher_player_id); w["team"] = r.posteam
            w["carries"] += 1; w["rush_yds"] += r.yards_gained
            if r.touchdown == 1 and r.td_player_id == r.rusher_player_id:
                w["rush_td"] += 1
    return out


def baseline_players(ctx, season, week, team, half_life=4.0, max_games=8):
    """Each player's recent per-game average (games he appeared in), decayed."""
    p = ctx.pbp(season)
    games = sorted(p[(p.posteam == team) & (p.week < week)].game_id.unique(), key=lambda x: x)
    games = games[-max_games:]
    rows = []
    for i, gid in enumerate(games):
        age = len(games) - 1 - i
        for pid, st in actual_players(ctx, season, gid).items():
            if st["team"] == team:
                rows.append({"pid": pid, "w": 0.5 ** (age / half_life), **{k: st[k] for k in KEYS}})
    if not rows:
        return {}
    d = pd.DataFrame(rows)
    out = {}
    for pid, gdf in d.groupby("pid"):
        out[pid] = {k: float(np.average(gdf[k], weights=gdf.w)) for k in KEYS}
    return out


def run_games(game_ids, out_path, n=500):
    ctx = Context()
    g = ctx.games.set_index("game_id")
    done = set()
    if Path(out_path).exists():
        for line in open(out_path):
            try:
                done.add(json.loads(line)["game_id"])
            except Exception:
                pass
    with open(out_path, "a") as f:
        for gid in game_ids:
            if gid in done:
                continue
            r = g.loc[gid]
            t0 = time.time()
            try:
                fc = forecast_game(ctx, int(r.season), int(r.week), r.home_team, r.away_team, n=n, keep_logs=0)
            except Exception as e:
                f.write(json.dumps({"game_id": gid, "error": repr(e)}) + "\n"); f.flush()
                continue
            S, margin, total, P = summarize(fc)
            act = actual_players(ctx, int(r.season), gid)
            rec = {"game_id": gid, "season": int(r.season), "week": int(r.week), "home": r.home_team,
                   "away": r.away_team, "exp_home": fc["exp_home"], "exp_away": fc["exp_away"],
                   "home_score": float(r.home_score), "away_score": float(r.away_score),
                   "spread_line": None if pd.isna(r.spread_line) else float(r.spread_line),
                   "total_line": None if pd.isna(r.total_line) else float(r.total_line),
                   "team": {}, "players": []}
            q = [0.1, 0.5, 0.9]
            for side, code in (("h", r.home_team), ("a", r.away_team)):
                tm = {}
                for k in ["pts", "pass_att", "rush_att", "targets", "pass_yds", "rush_yds", "plays"]:
                    v = S[f"{side}_{k}"]
                    tm[k] = [float(v.mean())] + [float(x) for x in v.quantile(q)]
                rec["team"][code] = tm
            rec["margin_q"] = [float(margin.mean())] + [float(x) for x in margin.quantile(q)]
            rec["total_q"] = [float(total.mean())] + [float(x) for x in total.quantile(q)]
            rec["home_win"] = float((margin > 0).mean() + 0.5 * (margin == 0).mean())
            pos = fc["pos"]
            for code in (r.home_team, r.away_team):
                base = baseline_players(ctx, int(r.season), int(r.week), code)
                tm = fc["teams"][code]
                pool = set(tm._r_ids) | set(tm._t_ids) | {tm.qb}
                for pid in pool:
                    if pid not in P:
                        continue
                    a = P[pid]
                    pr = {"pid": pid, "team": code, "name": fc["names"].get(pid, pid),
                          "is_qb": pid == tm.qb}
                    for k in KEYS:
                        v = a[k]
                        pr[k] = [float(v.mean()), float(v.quantile(0.1)), float(v.quantile(0.5)), float(v.quantile(0.9))]
                    td = a["rush_td"] + a["rec_td"]
                    pr["p_anytime_td"] = float((td >= 1).mean())
                    # full distribution (5th..95th percentiles) for over/under testing at any line
                    pr["qs"] = {k: [float(x) for x in a[k].quantile(np.arange(0.05, 0.96, 0.05))]
                                for k in ("pass_yds", "cmp", "pass_att", "rush_yds", "carries", "rec", "rec_yds", "targets")}
                    # exact sim distribution (value, count) for grading against any line
                    pr["dist"] = {k: [[float(v), int(c)] for v, c in zip(*np.unique(a[k].values, return_counts=True))]
                                  for k in ("pass_yds", "cmp", "pass_att", "rush_yds", "carries", "rec", "rec_yds", "targets")}
                    pr["p_2plus_pass_td"] = float((a["pass_td"] >= 2).mean())
                    pr["actual"] = {k: float(act.get(pid, {}).get(k, 0)) for k in KEYS}
                    pr["played"] = pid in act
                    pr["baseline"] = base.get(pid)
                    rec["players"].append(pr)
            rec["secs"] = round(time.time() - t0, 1)
            f.write(json.dumps(rec) + "\n"); f.flush()


if __name__ == "__main__":
    import os
    import gridiron.forecast as F
    import gridiron.sim as SIM
    n = int(os.environ.get("GRID_N", 500))
    F.CAL_FINAL = int(os.environ.get("GRID_CAL_FINAL", 400))
    F.EXPECTED_QB = os.environ.get("GRID_ACTUAL_QB") is None   # default: the expected starter, not the actual one   # backtests keep the old calibration size (comparable, 3x faster)
    if os.environ.get("GRID_FAST"):
        n, F.CAL_N, F.CAL_ITERS, F.CAL_FINAL = 250, 250, 3, 250
    if os.environ.get("GRID_ROLE_K"):
        SIM.ROLE_K = float(os.environ["GRID_ROLE_K"])
    for flag in os.environ.get("GRID_OFF", "").split(","):
        if flag:
            setattr(SIM if hasattr(SIM, flag) else F, flag, False)
    ids = sys.argv[2].split(",")
    run_games(ids, sys.argv[1], n=n)
