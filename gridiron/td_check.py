"""Are the touchdown probabilities honest? Compare predicted chances with what happened."""
import json
import sys
import numpy as np
import pandas as pd

from .score_backtest import positions


def main(paths):
    pos = positions()
    rows = []
    for p_ in paths:
        for line in open(p_):
            r = json.loads(line)
            if "error" in r:
                continue
            for p in r["players"]:
                if "p_anytime_td" not in p:
                    continue
                a = p["actual"]
                grp = "QB" if p["is_qb"] else {"RB": "RB", "FB": "RB", "WR": "WR", "TE": "TE"}.get(pos.get(p["pid"]), "other")
                b = p["baseline"]
                base_td = None if b is None else 1 - np.exp(-(b["rush_td"] + b["rec_td"]))
                base_2p = None if b is None else 1 - np.exp(-b["pass_td"]) * (1 + b["pass_td"])
                rows.append({"grp": grp, "p": p["p_anytime_td"], "y": float(a["rush_td"] + a["rec_td"] >= 1),
                             "base": base_td, "qb": p["is_qb"], "p2": p["p_2plus_pass_td"],
                             "y2": float(a["pass_td"] >= 2), "base2": base_2p})
    d = pd.DataFrame(rows)
    skill = d[d.grp.isin(["RB", "WR", "TE"])]
    print(f"Anytime TD, {len(skill):,} skill-player games")
    bins = [0, .05, .10, .20, .30, .40, .50, .60, 1.0]
    skill = skill.assign(bin=pd.cut(skill.p, bins, include_lowest=True))
    cal = skill.groupby("bin", observed=True).agg(n=("y", "size"), predicted=("p", "mean"), actual=("y", "mean"))
    print((cal.assign(predicted=lambda x: (100 * x.predicted).round(1), actual=lambda x: (100 * x.actual).round(1))).to_string())
    s2 = skill.dropna(subset=["base"])
    print(f"Brier (lower is better): sim {np.mean((s2.p - s2.y) ** 2):.4f} | recent TD rate {np.mean((s2.base - s2.y) ** 2):.4f} | n={len(s2):,}")
    for g in ("RB", "WR", "TE"):
        x = skill[skill.grp == g]
        print(f"  {g}: predicted {100 * x.p.mean():.1f}% vs actual {100 * x.y.mean():.1f}%")
    q = d[d.qb]
    q2 = q.assign(bin=pd.cut(q.p2, [0, .2, .35, .5, .65, 1], include_lowest=True))
    print(f"\nQB 2+ passing TDs, {len(q):,} QB games")
    c2 = q2.groupby("bin", observed=True).agg(n=("y2", "size"), predicted=("p2", "mean"), actual=("y2", "mean"))
    print((c2.assign(predicted=lambda x: (100 * x.predicted).round(1), actual=lambda x: (100 * x.actual).round(1))).to_string())
    q3 = q.dropna(subset=["base2"])
    print(f"Brier: sim {np.mean((q3.p2 - q3.y2) ** 2):.4f} | recent TD rate {np.mean((q3.base2 - q3.y2) ** 2):.4f}")
    return cal, c2


if __name__ == "__main__":
    main(sys.argv[1:])
