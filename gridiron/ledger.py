"""Bet ledger: log lines when you bet, grade after the games. This is the real test of an edge.

    python -m gridiron.ledger add "J.Gibbs" rush_yds 72.5 over -115 --stake 1
    python -m gridiron.ledger add "T.Kelce" rec 4.5 under +105
    python -m gridiron.ledger grade          # fills in results for finished games
    python -m gridiron.ledger summary        # record, profit, and whether bigger edges won more

Each entry stores the model's chance at the time you logged it (from the latest report),
so the record shows how the model's numbers hold up against real lines.
"""
import argparse
import csv
import json
from datetime import datetime
from pathlib import Path
import numpy as np

from .props import p_over, american_to_prob, calibrate

ROOT = Path(__file__).resolve().parents[1]
LEDGER = ROOT / "predictions" / "ledger.csv"
FIELDS = ["logged_at", "game_id", "player", "player_id", "team", "stat", "line", "side", "odds", "stake",
          "model_median", "model_prob", "needed_prob", "edge", "actual", "result", "profit"]


def read():
    if not LEDGER.exists():
        return []
    return list(csv.DictReader(open(LEDGER)))


def write(rows):
    LEDGER.parent.mkdir(parents=True, exist_ok=True)
    with open(LEDGER, "w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=FIELDS)
        w.writeheader()
        w.writerows(rows)


def add(a):
    props = json.load(open(ROOT / "data" / "report" / "props.json"))["rows"]
    hit = [r for r in props if r["player"].lower() == a.player.lower() and r["stat"] == a.stat]
    if not hit:
        raise SystemExit("Player/stat not in the latest report.")
    r = hit[0]
    po = calibrate(p_over(r["pcts"], a.line), r)
    prob = po if a.side == "over" else 1 - po
    need = american_to_prob(a.odds)
    rows = read()
    rows.append({"logged_at": datetime.now().isoformat(timespec="minutes"), "game_id": r["game_id"],
                 "player": r["player"], "player_id": r["player_id"], "team": r["team"], "stat": a.stat,
                 "line": a.line, "side": a.side, "odds": a.odds, "stake": a.stake, "model_median": r["median"],
                 "model_prob": round(prob, 4), "needed_prob": round(need, 4), "edge": round(prob - need, 4),
                 "actual": "", "result": "", "profit": ""})
    write(rows)
    print(f"Logged {r['player']} {a.stat} {a.side} {a.line} at {a.odds}: model {100*prob:.1f}% vs {100*need:.1f}% needed")


def grade(_):
    from .forecast import Context
    from .backtest import actual_players
    ctx = Context()
    rows = read()
    n = 0
    for r in rows:
        if r["result"]:
            continue
        season = int(r["game_id"][:4])
        g = ctx.games[ctx.games.game_id == r["game_id"]]
        if g.empty or g.home_score.isna().iloc[0]:
            continue
        act = actual_players(ctx, season, r["game_id"]).get(r["player_id"], {})
        val = float(act.get(r["stat"], 0.0))
        line = float(r["line"])
        win = (val > line) if r["side"] == "over" else (val < line)
        push = val == line
        odds = float(r["odds"])
        stake = float(r["stake"] or 1)
        payout = stake * (odds / 100 if odds > 0 else 100 / -odds)
        r["actual"], r["result"] = val, ("push" if push else "win" if win else "loss")
        r["profit"] = 0.0 if push else round(payout if win else -stake, 3)
        n += 1
    write(rows)
    print(f"graded {n} bets")


def summary(_):
    rows = [r for r in read() if r["result"] in ("win", "loss")]
    if not rows:
        print("no graded bets yet")
        return
    prof = sum(float(r["profit"]) for r in rows)
    staked = sum(float(r["stake"] or 1) for r in rows)
    wins = sum(r["result"] == "win" for r in rows)
    print(f"{wins}-{len(rows) - wins}  win rate {100 * wins / len(rows):.1f}%  profit {prof:+.2f} units  ROI {100 * prof / staked:+.1f}%")
    exp = np.mean([float(r["model_prob"]) for r in rows])
    print(f"model expected win rate {100 * exp:.1f}% (if the model is honest, actual should land near this over time)")
    for lo, hi in ((0, 0.03), (0.03, 0.06), (0.06, 1)):
        sub = [r for r in rows if lo <= float(r["edge"]) < hi]
        if sub:
            w = sum(r["result"] == "win" for r in sub)
            print(f"  edge {100*lo:.0f}-{100*hi:.0f} pts: {w}-{len(sub)-w}, profit {sum(float(r['profit']) for r in sub):+.2f}")


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    sp = ap.add_subparsers(dest="cmd", required=True)
    s = sp.add_parser("add")
    s.add_argument("player"); s.add_argument("stat"); s.add_argument("line", type=float)
    s.add_argument("side", choices=["over", "under"]); s.add_argument("odds")
    s.add_argument("--stake", default="1")
    sp.add_parser("grade"); sp.add_parser("summary")
    a = ap.parse_args()
    {"add": add, "grade": grade, "summary": summary}[a.cmd](a)
