"""Build the SimCast game: the same 'Most likely' sim the website's box score shows (favourite's most common
winning score, most typical game with it), and save what the video needs.

    python simcast/build_game.py 10000 2026 14 NE MIN simcast/games/MIN_NE
"""
import json
import pickle
import sys
import time
from pathlib import Path

ROOT_DIR = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT_DIR))
from gridiron.boxscore import build as build_box
from gridiron.forecast import Context, forecast_game, replay, summarize
from gridiron.report import _full_names

N = int(sys.argv[1])
SEASON, WEEK, HOME, AWAY = int(sys.argv[2]), int(sys.argv[3]), sys.argv[4], sys.argv[5]
OUT = Path(sys.argv[6])
OUT.mkdir(parents=True, exist_ok=True)

t0 = time.time()
ctx = Context()
fc = forecast_game(ctx, SEASON, WEEK, HOME, AWAY, n=N, keep_logs=0, seed=2026)   # same seed as the website run
print("forecast done", round(time.time() - t0), "s", flush=True)
S, margin, total, P = summarize(fc)
box = build_box(ctx, fc, _full_names())
i = box["games"]["typical"]["sim"]
stats, pstats, log = replay(fc, i)
print("most likely game: sim", i + 1, "final", AWAY, stats[1]["pts"], HOME, stats[0]["pts"], flush=True)
dist = {pid: {k: P[pid][k].tolist() for k in ["pass_yds", "rush_yds", "rec_yds", "rec", "carries", "pass_td"]} for pid in P}
out = dict(n_sims=N, sim=i, log=log, stats=stats, pstats=pstats, names=fc["names"], pos=fc["pos"],
           theta=fc["theta"], weather=fc.get("weather_note"), wind=fc.get("wind"), season=SEASON, week=WEEK, home=HOME, away=AWAY,
           dist=dist, avg=(float(S.h_pts.mean()), float(S.a_pts.mean())),
           home_win=float((margin > 0).mean() + 0.5 * (margin == 0).mean()), share_home_win=float((margin > 0).mean()))
pickle.dump(out, open(OUT / "game.pkl", "wb"))
pickle.dump(fc["teams"], open(OUT / "teams.pkl", "wb"))
json.dump({"sim": i, "score": [int(stats[0]["pts"]), int(stats[1]["pts"])]}, open(OUT / "picked.json", "w"))
print("saved", round(time.time() - t0), "s")
