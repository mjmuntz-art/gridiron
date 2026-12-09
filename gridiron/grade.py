"""Grade a saved week of predictions once the games are final.

    python -m gridiron.grade predictions/2026_wk14_20261207_0100
"""
import json
import sys
from pathlib import Path
import numpy as np
import pandas as pd

from .forecast import Context
from .backtest import actual_players


def main(folder):
    folder = Path(folder)
    slate = json.load(open(folder / "slate.json"))["rows"]
    players = json.load(open(folder / "players.json"))["rows"]
    ctx = Context()
    g = ctx.games.set_index("game_id")
    out = []
    for s in slate:
        r = g.loc[s["game_id"]]
        if pd.isna(r.home_score):
            print("not final yet:", s["game_id"])
            continue
        m, t = r.home_score - r.away_score, r.home_score + r.away_score
        out.append({"game": s["matchup"], "proj": f'{s["away_pts"]}-{s["home_pts"]}',
                    "final": f"{int(r.away_score)}-{int(r.home_score)}",
                    "margin_err": abs(s["proj_margin"] - m), "total_err": abs(s["proj_total"] - t),
                    "picked_winner": np.sign(s["proj_margin"]) == np.sign(m),
                    "total_in_80": s["total_lo"] <= t <= s["total_hi"]})
    G = pd.DataFrame(out)
    print(G.to_string(index=False))
    if len(G):
        print(f"\nmargin MAE {G.margin_err.mean():.2f} | total MAE {G.total_err.mean():.2f} | "
              f"winners {G.picked_winner.mean():.0%} | totals inside 80% range {G.total_in_80.mean():.0%}")
    rows = []
    acts = {}
    for p in players:
        gid = p["game_id"]
        if gid not in acts:
            acts[gid] = actual_players(ctx, int(gid[:4]), gid)
        a = acts[gid].get(p["player_id"], {})
        for k in ("pass_yds", "rush_yds", "rec_yds", "rec", "carries", "targets"):
            if k in p and p[k] is not None:
                rows.append({"stat": k, "proj": p[k], "actual": a.get(k, 0),
                             "inside": p[k + "_lo"] <= a.get(k, 0) <= p[k + "_hi"]})
    if rows:
        R = pd.DataFrame(rows)
        R["err"] = (R.proj - R.actual).abs()
        print("\nplayer stats:\n", R.groupby("stat").agg(n=("err", "size"), mae=("err", "mean"),
                                                      inside_80=("inside", "mean")).round(2).to_string())


if __name__ == "__main__":
    main(sys.argv[1])
