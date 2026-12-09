"""Check a sportsbook line against the simulator.

    python -m gridiron.props "J.Gibbs" rush_yds 72.5 --over -115 --under -105
    python -m gridiron.props "T.Kelce" rec 4.5

Reads the latest report (data/report/props.json). Stats: pass_yds pass_att cmp pass_td int
rush_yds carries rec rec_yds targets.
"""
import argparse
import json
from pathlib import Path
import numpy as np

ROOT = Path(__file__).resolve().parents[1]


def american_to_prob(odds):
    odds = float(odds)
    return 100 / (odds + 100) if odds > 0 else -odds / (-odds + 100)


def calibrate(p, row):
    """Pull the raw simulated chance toward its true rate (backtest-fit; see results)."""
    a, b = row.get("cal_a", 0.0), row.get("cal_b", 1.0)
    p = min(max(p, 0.01), 0.99)
    return float(1 / (1 + np.exp(-(a + b * np.log(p / (1 - p))))))


def p_over(pcts, line):
    """Share of the simulated distribution above the line (from 2nd..98th percentiles)."""
    q = np.asarray(pcts, dtype=float)
    grid = np.arange(0.02, 0.99, 0.02)
    below = np.interp(line, q, grid, left=0.0, right=1.0) if q[-1] > q[0] else float(line >= q[0])
    # discrete stats: count percentiles strictly above the line
    if np.allclose(q, np.round(q)):
        below = (q <= line).mean()
    return float(1 - below)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("player")
    ap.add_argument("stat")
    ap.add_argument("line", type=float)
    ap.add_argument("--over", default="-110")
    ap.add_argument("--under", default="-110")
    a = ap.parse_args()
    rows = json.load(open(ROOT / "data" / "report" / "props.json"))["rows"]
    hit = [r for r in rows if r["player"].lower() == a.player.lower() and r["stat"] == a.stat]
    if not hit:
        raise SystemExit("Player/stat not in the latest report. Use the play-by-play spelling, e.g. 'J.Gibbs'.")
    r = hit[0]
    raw = p_over(r["pcts"], a.line)
    po = calibrate(raw, r)
    be_o, be_u = american_to_prob(a.over), american_to_prob(a.under)
    print(f"{r['player']} ({r['team']}) {a.stat}: median {r['median']}, line {a.line}  (raw sim over {100*raw:.1f}%, calibrated below)")
    print(f"  Over  {100*po:5.1f}%  vs {100*be_o:4.1f}% needed at {a.over}  -> edge {100*(po-be_o):+.1f} pts")
    print(f"  Under {100*(1-po):5.1f}%  vs {100*be_u:4.1f}% needed at {a.under}  -> edge {100*((1-po)-be_u):+.1f} pts")
    print("  Edges under ~3 points are within the model's error; treat them as no bet.")


if __name__ == "__main__":
    main()
