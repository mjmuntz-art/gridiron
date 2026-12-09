"""Calibrate touchdown probabilities: map raw sim chances to honest ones by position group.

logit(p_true) = a + b * logit(p_sim), fit per group (RB, WR, TE, QB-rush, QB 2+ pass TD)
on backtest games. Saved to data/td_calibration.json and applied in reports.
"""
import json
import sys
from pathlib import Path
import numpy as np
import pandas as pd
from scipy.optimize import minimize

from .score_backtest import positions

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "data" / "td_calibration.json"


def logit(p):
    p = np.clip(p, 1e-3, 1 - 1e-3)
    return np.log(p / (1 - p))


def fit(p, y):
    x = logit(p)
    def nll(ab):
        q = 1 / (1 + np.exp(-(ab[0] + ab[1] * x)))
        q = np.clip(q, 1e-6, 1 - 1e-6)
        return -np.mean(y * np.log(q) + (1 - y) * np.log(1 - q))
    return minimize(nll, [0.0, 1.0], method="Nelder-Mead").x


def apply(ab, p):
    return 1 / (1 + np.exp(-(ab[0] + ab[1] * logit(np.asarray(p)))))


def load(paths):
    pos = positions()
    rows = []
    for p_ in paths:
        for line in open(p_):
            r = json.loads(line)
            if "error" in r:
                continue
            for p in r["players"]:
                a = p["actual"]
                grp = "QB" if p["is_qb"] else {"RB": "RB", "FB": "RB", "WR": "WR", "TE": "TE"}.get(pos.get(p["pid"]))
                if grp is None:
                    continue
                rows.append({"season": r["season"], "grp": grp, "p": p["p_anytime_td"],
                             "y": float(a["rush_td"] + a["rec_td"] >= 1),
                             "p2": p["p_2plus_pass_td"], "y2": float(a["pass_td"] >= 2)})
    return pd.DataFrame(rows)


def main(paths):
    d = load(paths)
    tasks = {"RB": ("p", "y"), "WR": ("p", "y"), "TE": ("p", "y"), "QB": ("p", "y"), "QB_2plus_pass": ("p2", "y2")}
    print("Honest check: fit on 2025, test on 2026 (Brier, lower is better)")
    for name, (pc, yc) in tasks.items():
        g = d[d.grp == ("QB" if name.startswith("QB") else name)]
        tr, te = g[g.season == 2025], g[g.season == 2026]
        ab = fit(tr[pc].values, tr[yc].values)
        raw = np.mean((te[pc] - te[yc]) ** 2)
        cal = np.mean((apply(ab, te[pc]) - te[yc]) ** 2)
        print(f"  {name:14s} n={len(te):5d}  raw {raw:.4f}  calibrated {cal:.4f}  "
              f"(avg predicted {100*te[pc].mean():.1f}% -> {100*apply(ab, te[pc]).mean():.1f}%, actual {100*te[yc].mean():.1f}%)")
    # final mapping uses all backtest games
    final = {}
    for name, (pc, yc) in tasks.items():
        g = d[d.grp == ("QB" if name.startswith("QB") else name)]
        final[name] = [float(v) for v in fit(g[pc].values, g[yc].values)]
    OUT.write_text(json.dumps(final, indent=1))
    print("saved", OUT, final)


if __name__ == "__main__":
    main(sys.argv[1:])
