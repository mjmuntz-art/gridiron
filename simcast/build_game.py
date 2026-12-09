"""Regenerate the median TEN@DET sim game (with the end-zone INT fix) and save
everything the video needs: the play log, final player stats, and the team objects."""
import sys, time, pickle, json
import numpy as np
sys.path.insert(0, "/home/claude/gridiron")
from gridiron.forecast import Context, forecast_game, summarize, replay
from gridiron.report import pick_typical

SEASON, WEEK, HOME, AWAY = int(sys.argv[2]), int(sys.argv[3]), sys.argv[4], sys.argv[5]
N = int(sys.argv[1])
OUT = sys.argv[6]

t0 = time.time()
ctx = Context()
fc = forecast_game(ctx, SEASON, WEEK, HOME, AWAY, n=N, keep_logs=0, seed=2026)
print("forecast done", round(time.time() - t0), "s", flush=True)
S, margin, total, P = summarize(fc)
i = pick_typical(fc)
stats, pstats, log = replay(fc, i)
print("median game index", i, "final", AWAY, stats[1]["pts"], HOME, stats[0]["pts"])
print("model avg", HOME, round(S.h_pts.mean(), 1), AWAY, round(S.a_pts.mean(), 1), "home win", round((margin > 0).mean() * 100, 1))
# player distributions for prop lines
dist = {pid: {k: P[pid][k].tolist() for k in ["pass_yds", "rush_yds", "rec_yds", "rec", "carries", "pass_td"]} for pid in P}
out = dict(n_sims=N, log=log, stats=stats, pstats=pstats, names=fc["names"], pos=fc["pos"],
           theta=fc["theta"], weather=fc.get("weather_note"), wind=fc.get("wind"), season=SEASON, week=WEEK, home=HOME, away=AWAY, dist=dist,
           avg=(float(S.h_pts.mean()), float(S.a_pts.mean())), home_win=float((margin > 0).mean() + 0.5 * (margin == 0).mean()),
           share_home_win=float((margin > 0).mean()))
pickle.dump(out, open(f"{OUT}/game.pkl", "wb"))
pickle.dump(fc["teams"], open(f"{OUT}/teams.pkl", "wb"))
print("saved", round(time.time() - t0), "s")
