"""Turn the median game's play log into video events with live win % and prop % (sims from each snap)."""
import sys, pickle, json, numpy as np
from pathlib import Path
from collections import defaultdict
ROOT_DIR = __import__("pathlib").Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT_DIR))
from gridiron.forecast import Context, THETA_SD
from gridiron.sim import simulate_game

NS = int(sys.argv[1])   # sims from each snap for live win / prop chances (1000 recommended)
DIR = sys.argv[2]
G = pickle.load(open(f"{DIR}/game.pkl", "rb"))
TM = pickle.load(open(f"{DIR}/teams.pkl", "rb"))
HOME, AWAY = G["home"], G["away"]
H, A = TM[HOME], TM[AWAY]
QB = {HOME: H.qb, AWAY: A.qb}
th = G["theta"]
T = Context().tables(G.get("season", 2026))
names = G["names"]

# prop chips: line = pregame sim median rounded down to the nearest .5
# prop chips: away QB pass yds, top receiver and top rusher by sim median; line = median rounded to .5 below
pid_of = {v: k for k, v in names.items()}
med = lambda pid, k: float(np.median(G["dist"][pid][k])) if pid in G["dist"] else 0.0
cands = [p for p in G["dist"] if G["pos"].get(p) in ("WR", "TE", "RB")]
top_rec = max(cands, key=lambda p: med(p, "rec_yds"))
top_rush = max(cands, key=lambda p: med(p, "rush_yds"))
picks = [(QB[AWAY], "pass_yds"), (top_rec, "rec_yds"), (top_rush, "rush_yds")]
props = []
_pj = Path(sys.argv[2]) / "props.json" if len(sys.argv) > 2 else None
if _pj is not None and _pj.exists():            # real sportsbook lines (scripts/simcast_week.py writes them)
    props = [dict(name=r.get("name", names.get(r["pid"], r["pid"])), pid=r["pid"], stat=r["stat"], line=float(r["line"]))
             for r in json.load(open(_pj)) if r["pid"] in G["dist"]]
if not props:
    for pid, k in picks:
        m = med(pid, k)
        props.append(dict(name=names[pid], pid=pid, stat=k, line=np.floor(m) + 0.5 if m % 1 < 0.5 else np.floor(m) + 0.5))
log = G["log"]
first_team = log[0][2]
first_recv = 0 if first_team == HOME else 1


def apply(cum, e):
    k, tm, a = e[6], e[2], e[8]
    y = float(e[11]) if len(e) > 11 else 0.0
    q = QB[tm]
    if k == "complete":
        for f, v in (("pass_yds", y), ("cmp", 1), ("pass_att", 1)): cum[q][f] += v
        for f, v in (("rec", 1), ("rec_yds", y), ("targets", 1)): cum[a][f] += v
        if e[7] == "TD": cum[q]["pass_td"] += 1; cum[a]["rec_td"] += 1
    elif k == "incomplete":
        cum[q]["pass_att"] += 1
        if a != q: cum[a]["targets"] += 1
    elif k in ("run", "scramble"):
        cum[a]["carries"] += 1; cum[a]["rush_yds"] += y
        if e[7] == "TD": cum[a]["rush_td"] += 1
    elif k == "sack":
        cum[q]["sacks"] += 1; cum[q]["sack_yds"] += -y


def from_here(state, cum):
    rng = np.random.default_rng(7)
    hw = 0.0
    hits = np.zeros(len(props))
    for _ in range(NS):
        dh, da = rng.normal(0, THETA_SD, 2)
        s, p, _ = simulate_game(T, H, A, th[0] + dh, th[1] + da, rng, start=state)
        hw += 1.0 if s[0]["pts"] > s[1]["pts"] else 0.5 if s[0]["pts"] == s[1]["pts"] else 0.0
        for j, pr in enumerate(props):
            tot = cum[pr["pid"]][pr["stat"]] + p.get(pr["pid"], {}).get(pr["stat"], 0)
            hits[j] += tot > pr["line"]
    return hw / NS, (hits / NS).tolist()


# pass 1: game state before every snap (cheap); pass 2: the sims from each snap, spread over all CPU cores
cum = defaultdict(lambda: defaultdict(float))
score = [0, 0]  # home, away
plan = []
for i, e in enumerate(log):
    q, clk, tm, down, togo, yl, kind, res = e[0], float(e[1]), e[2], int(e[3]), float(e[4]), float(e[5]), e[6], e[7]
    pre_cum = {p: dict(d) for p, d in cum.items()}
    st = dict(clock=clk, off=0 if tm == HOME else 1, yl=yl, down=down, togo=togo, pts=tuple(score), first_recv=first_recv)
    plan.append((i, e, st, pre_cum, kind == "kneel" and i > 0))
    apply(cum, e)
    post = [int(e[9]), int(e[10])]
    if "field goal" in kind and res == "good":   # sim logs the kick before adding the 3 points
        post[0 if tm == HOME else 1] += 3
    score = post


def _job(k):
    i, e, st, pre_cum, skip = plan[k]
    if skip:
        return None
    c = defaultdict(lambda: defaultdict(float))
    for p, d in pre_cum.items():
        c[p].update(d)
    return from_here(st, c)


import multiprocessing as mp
with mp.get_context("fork").Pool(mp.cpu_count()) as pool:
    res_all = pool.map(_job, range(len(plan)), chunksize=4)

score = [0, 0]
events = []
for (i, e, st, pre_cum, skip), r in zip(plan, res_all):
    q, clk, tm, down, togo, yl, kind, res = e[0], float(e[1]), e[2], int(e[3]), float(e[4]), float(e[5]), e[6], e[7]
    kneeler_leads = (score[0] > score[1]) if tm == HOME else (score[1] > score[0])
    if r is None and int(q) >= 4 and kneeler_leads:   # victory formation: the leader runs out the clock
        wp, pp = (1.0 if tm == HOME else 0.0), events[-1]["pp_pre"]
    elif r is None:
        wp, pp = events[-1]["wp_pre"], events[-1]["pp_pre"]
    else:
        wp, pp = r
    post = [int(e[9]), int(e[10])]
    if "field goal" in kind and res == "good":
        post[0 if tm == HOME else 1] += 3
    ev = dict(i=i, q=int(q), clock=clk, off=tm, down=down, togo=togo, yl=yl, kind=kind, res=res,
              actor=e[8] if isinstance(e[8], str) else None, actor_name=names.get(e[8], "") if isinstance(e[8], str) else "",
              yards=None if len(e) < 12 else float(e[11]), pre=list(score), post=post,
              wp_pre=wp, pp_pre=pp, cum_pre=pre_cum)
    if events:
        events[-1]["wp_post"] = wp; events[-1]["pp_post"] = pp
    events.append(ev)
    score = post
print("events", len(events), flush=True)
fin = score
events[-1]["wp_post"] = 1.0 if fin[0] > fin[1] else 0.0
events[-1]["pp_post"] = [float(cum[p["pid"]][p["stat"]] > p["line"]) for p in props]
out = dict(events=events, final=fin, final_cum={p: dict(d) for p, d in cum.items()}, props=props,
           names=names, pos=G["pos"], qb=QB, home=HOME, away=AWAY, avg=G["avg"], home_win=G["home_win"],
           share_home_win=G["share_home_win"], stats=G["stats"], pstats=G["pstats"], season=G.get("season"), week=G.get("week"), weather=G.get("weather"), n_sims=G.get("n_sims", 3000))
pickle.dump(out, open(f"{DIR}/events.pkl", "wb"))
print("done", fin, props)
