"""Render a SimCast video (Option D layout) for a median sim game. Set DIR to the game folder."""
import sys, os, json, math, pickle, subprocess
import numpy as np
ROOT_DIR = __import__("pathlib").Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT_DIR))
import skia

W, H, FPS = 1920, 1080, 30
TOTAL = 300.0
BAND = 257                       # top band height
FY0, FH = BAND, H - BAND         # field area
ROOT = os.environ.get("DIR", "/home/claude/simcast")
META = json.load(open(f"{ROOT}/meta.json")) if os.path.exists(f"{ROOT}/meta.json") else {}
FONTS = str(ROOT_DIR / "simcast" / "fonts")

E = pickle.load(open(os.environ.get("EVENTS", f"{ROOT}/events.pkl"), "rb"))
LU = json.load(open(f"{ROOT}/lineups.json"))
JN = json.load(open(f"{ROOT}/jerseys.json"))
HOME, AWAY = E["home"], E["away"]
NAMES, POS = E["names"], E["pos"]
EV = E["events"]
PROPS = E["props"]
_KEYS = ["pass_yds", "cmp", "pass_att", "pass_td", "rec", "rec_yds", "targets", "rec_td", "carries", "rush_yds", "rush_td", "sacks", "sack_yds"]
for _c in [E["final_cum"]] + [e["cum_pre"] for e in E["events"]]:
    for _p in _c:
        for _k in _KEYS: _c[_p].setdefault(_k, 0.0)
TEAMS = {"TEN": dict(nick="TITANS", city="TENNESSEE", c=(12, 35, 64), lt=(159, 195, 231)),
         "DET": dict(nick="LIONS", city="DETROIT", c=(0, 118, 182), lt=(215, 236, 255)),
         "SEA": dict(nick="SEAHAWKS", city="SEATTLE", c=(0, 34, 68), lt=(105, 190, 40)),
         "DAL": dict(nick="COWBOYS", city="DALLAS", c=(0, 53, 148), lt=(176, 183, 188))}
TEAM = {AWAY: dict(TEAMS[AWAY], dir=1, ez=-5), HOME: dict(TEAMS[HOME], dir=-1, ez=105)}

TF = {k: skia.Typeface.MakeFromFile(f"{FONTS}/{k}.ttf") for k in
      ["barlow-condensed-500", "barlow-condensed-600", "barlow-condensed-700", "barlow-condensed-800", "barlow-400", "barlow-500", "barlow-600"]}
_fc = {}


def font(w, size, cond=True):
    key = (w, round(size, 1), cond)
    if key not in _fc:
        f = skia.Font(TF[f"barlow-condensed-{w}" if cond else f"barlow-{w}"], size)
        f.setEdging(skia.Font.Edging.kAntiAlias); f.setSubpixel(True)
        _fc[key] = f
    return _fc[key]


def col(rgb, a=255):
    return skia.Color(int(rgb[0]), int(rgb[1]), int(rgb[2]), int(a))


def hexc(h, a=255):
    h = h.lstrip("#"); return col((int(h[0:2], 16), int(h[2:4], 16), int(h[4:6], 16)), a)


def paint(c, stroke=None, aa=True):
    p = skia.Paint(Color=c, AntiAlias=aa)
    if stroke:
        p.setStyle(skia.Paint.kStroke_Style); p.setStrokeWidth(stroke)
    return p


def text(cv, s, x, y, f, c, align="l"):
    s = str(s)
    w = f.measureText(s)
    if align == "r": x -= w
    elif align == "c": x -= w / 2
    cv.drawString(s, x, y, f, paint(c))
    return w


def rrect(cv, x, y, w, h, r, c, stroke=None):
    cv.drawRRect(skia.RRect.MakeRectXY(skia.Rect.MakeXYWH(x, y, w, h), r, r), paint(c, stroke))


def short(pid_or_name):
    n = NAMES.get(pid_or_name, pid_or_name) or ""
    return n.split(".", 1)[1] if "." in n else n


def disp(pid_or_name):
    n = NAMES.get(pid_or_name, pid_or_name) or ""
    return n.replace(".", ". ", 1) if "." in n else n


def jersey(pid, default=0):
    v = JN.get(pid)
    return v[0] if v else default


def other(t):
    return AWAY if t == HOME else HOME


def spot_name(off, yl):
    if abs(yl - 50) < 0.5: return "50"
    return f"{other(off)} {int(round(yl))}" if yl < 50 else f"{off} {int(round(100 - yl))}"


def u_of(off, yl):          # field x (0 = TEN goal line, 100 = DET goal line)
    return 100 - yl if TEAM[off]["dir"] == 1 else yl


ORD = ["", "1ST", "2ND", "3RD", "4TH"]

# ------------------------------------------------------------------ lineups
TM = pickle.load(open(f"{ROOT}/teams.pkl", "rb"))


def skill_order(team):
    tm = TM[team]
    w = np.diff(np.concatenate([[0.0], tm._t_cdf]))
    ids = [i for _, i in sorted(zip(-w, tm._t_ids))]
    wr = [i for i in ids if POS.get(i) == "WR"]
    te = [i for i in ids if POS.get(i) == "TE"]
    rw = np.diff(np.concatenate([[0.0], tm._r_cdf]))
    rbs = [i for _, i in sorted(zip(-rw, tm._r_ids)) if POS.get(i) == "RB"]
    return wr, te, rbs


SK = {t: skill_order(t) for t in (HOME, AWAY)}
POSN = {"T": "OL", "G": "OL", "C": "OL", "OL": "OL"}


def def_groups(team):
    g = {"DL": [], "LB": [], "CB": [], "S": [], "NB": []}
    for nm, ps, n in LU[team]["def"]:
        k = "DL" if ps in ("DE", "DT", "DL", "NT") else "LB" if ps in ("LB", "ILB", "OLB", "MLB") else \
            "CB" if ps == "CB" else "S" if ps in ("S", "FS", "SS") else "NB"
        g[k].append(n or 0)
    if len(g["CB"]) < 2 and g["NB"]: g["CB"].append(g["NB"].pop())
    while len(g["DL"]) < 4 and len(g["LB"]) > 2: g["DL"].append(g["LB"].pop())
    while len(g["S"]) > 2 and len(g["CB"]) + len(g["NB"]) < 3: g["NB"].append(g["S"].pop())
    return g


DEF = {t: def_groups(t) for t in (HOME, AWAY)}
OLN = {t: ["" if n is None else n for _, _, n in LU[t]["ol"]] for t in (HOME, AWAY)}
KN = {t: LU[t].get("k", 1) for t in (HOME, AWAY)}
PN = {t: LU[t].get("p", 2) for t in (HOME, AWAY)}


# ------------------------------------------------------------------ play keyframes
def smooth(s): return s * s * (3 - 2 * s)


def at(path, t, ts=(0, .35, .7, 1)):
    for i in range(3):
        if t <= ts[i + 1]:
            s = smooth((t - ts[i]) / (ts[i + 1] - ts[i]))
            a, b = path[i], path[i + 1]
            return a[0] + (b[0] - a[0]) * s, a[1] + (b[1] - a[1]) * s, i, s
    return path[3][0], path[3][1], 2, 1.0


def build_kf(ev, nxt):
    """22 player paths [(team,num,kind,[4 pts])], ball path [(u,v,h)x4], carrier index, carrier time, arc segment."""
    off, kind, res = ev["off"], ev["kind"], ev["res"]
    dfn = other(off)
    d = TEAM[off]["dir"]
    L = u_of(off, ev["yl"])
    v0 = 26.67
    yds = ev["yards"] or 0.0
    actor = ev["actor"]
    wr, te, rbs = SK[off]
    qb = E["qb"][off]
    rb = rbs[0] if rbs else None
    skills = wr[:3] + te[:1]
    if actor and actor not in skills and actor != qb and actor != rb:
        p = POS.get(actor)
        if p == "RB": rb = actor
        elif p == "TE": skills[3] = actor
        elif p == "WR": skills[2] = actor
    ents = []

    def add(team, num, role, pts, pid=None):
        ents.append([team, num, role, [list(p) for p in pts], pid])
        return len(ents) - 1

    def st(p, n=4): return [p] * n
    # ---- offense formation
    ol_v = [v0 - 4.8, v0 - 2.4, v0, v0 + 2.4, v0 + 4.8]
    ol_i = []
    ol_ids = {}
    for j, n in enumerate(OLN[off]):
        pid = actor if (actor and POS.get(actor) == "OL" and jersey(actor) == n) else None
        ol_i.append(add(off, n, "OL", st((L - d * 0.8, ol_v[j])), pid))
    shot = kind not in ("kneel",) and not (kind == "run" and (ev["i"] % 3 == 0))
    qpos = (L - d * (5 if shot else 1.3), v0)
    qi = add(off, jersey(qb, 1), "QB", st(qpos), qb)
    rpos = (L - d * (6.5 if shot else 6), v0 + (2.6 if shot else 0))
    ri = add(off, jersey(rb, 20), "RB", st(rpos), rb)
    sk_v = [7.5, 46.5, 37.5, v0 - 6.2]
    sk_u = [L - d * 0.9, L - d * 0.9, L - d * 1.6, L - d * 0.9]
    sk_i = [add(off, jersey(p, 80 + j), "WR" if j < 3 else "TE", st((sk_u[j], sk_v[j])), p) for j, p in enumerate(skills)]
    # ---- defense formation
    g = DEF[dfn]
    nd = len(g["DL"])
    dl_v = [v0 + (j - (nd - 1) / 2) * 2.6 for j in range(nd)]
    dl_i = [add(dfn, n, "DL", st((L + d * 1.0, dl_v[j]))) for j, n in enumerate(g["DL"])]
    nl = len(g["LB"])
    lb_v = np.linspace(v0 - 4 * (nl - 1) / 2 * 2 / max(nl - 1, 1) * (nl - 1) / 2, v0 + 4 * (nl - 1) / 2, nl) if nl > 1 else [v0]
    lb_v = [v0 + (j - (nl - 1) / 2) * 5.5 for j in range(nl)]
    lb_i = [add(dfn, n, "LB", st((L + d * 4.5, lb_v[j]))) for j, n in enumerate(g["LB"])]
    cb_spots = [(L + d * 6.5, 8.3), (L + d * 6.5, 45.7), (L + d * 5, 36.5)]
    cb_i = [add(dfn, n, "CB", st(cb_spots[j % 3])) for j, n in enumerate(g["CB"])]
    nb_i = [add(dfn, n, "NB", st((L + d * 5, 36.5 if len(g["CB"]) < 3 else 18))) for n in g["NB"]]
    s_v = [18, 35.5, 26.67]
    s_i = [add(dfn, n, "S", st((L + d * 12, s_v[j % 3]))) for j, n in enumerate(g["S"])]
    defs = dl_i + lb_i + cb_i + nb_i + s_i

    def P(i): return ents[i][3]
    ball = [[L - d * 0.6, v0, 0.0]] * 4
    carrier, ct, arc = None, 0.35, None
    end = (L + d * yds, v0)
    lat = ((ev["i"] * 37) % 11 - 5) * 0.9

    def converge(target, lead=0.95, spread=1.6):
        dist = sorted(defs, key=lambda i: (P(i)[0][0] - target[0]) ** 2 + ((P(i)[0][1] - target[1]) * 0.6) ** 2)
        for rank, i in enumerate(dist):
            w = lead if rank < 2 else 0.75 if rank < 5 else 0.45
            ang = rank * 1.7
            tx = target[0] + math.cos(ang) * spread * (1 + rank * 0.15)
            ty = target[1] + math.sin(ang) * spread * (1 + rank * 0.15)
            s0 = P(i)[0]
            fx, fy = s0[0] + (tx - s0[0]) * w, s0[1] + (ty - s0[1]) * w
            P(i)[1] = [s0[0] + (fx - s0[0]) * 0.25, s0[1] + (fy - s0[1]) * 0.25]
            P(i)[2] = [s0[0] + (fx - s0[0]) * 0.65, s0[1] + (fy - s0[1]) * 0.65]
            P(i)[3] = [fx, fy]

    def ol_block(push=1.2):
        for i in ol_i:
            s0 = P(i)[0]
            P(i)[1:] = [[s0[0] + d * 0.4, s0[1]], [s0[0] + d * 0.9, s0[1]], [s0[0] + d * push, s0[1]]]

    def routes(skip=()):
        for k, i in enumerate(sk_i):
            if i in skip: continue
            s0 = P(i)[0]
            depth = [14, 11, 8, 6][k]
            brk = [-1, 1, 1, -1][k] * 4
            P(i)[1:] = [[s0[0] + d * depth * 0.4, s0[1]], [s0[0] + d * depth, s0[1]], [s0[0] + d * depth * 1.1, s0[1] + brk]]

    def cover():
        tg = [P(i) for i in sk_i]
        for k, i in enumerate(cb_i + nb_i + s_i):
            if k < len(tg):
                r = tg[k]
                P(i)[1:] = [[r[1][0] + d * 1.5, r[1][1] + 1], [r[2][0] + d * 1.2, r[2][1] + 0.8], [r[3][0] + d * 1, r[3][1] + 0.6]]
            else:
                s0 = P(i)[0]; P(i)[1:] = [[s0[0] + d * 2, s0[1]]] * 3
        for i in lb_i:
            s0 = P(i)[0]; P(i)[1:] = [[s0[0] + d * 2.5, s0[1]], [s0[0] + d * 5, s0[1]], [s0[0] + d * 5, s0[1]]]

    def rush(target):
        for k, i in enumerate(dl_i):
            s0 = P(i)[0]
            tx, ty = target[0] + d * 1.5, target[1] + (k - (len(dl_i) - 1) / 2) * 1.2
            P(i)[1:] = [[s0[0] - d * 0.5, s0[1]], [s0[0] + (tx - s0[0]) * 0.6, s0[1] + (ty - s0[1]) * 0.6], [tx, ty]]

    if kind in ("run",) and actor == (rb or actor) and POS.get(actor) == "RB":
        mesh = (L - d * 3.5, v0 + 1)
        P(qi)[1:] = [[mesh[0] - d * 0.5, v0], [qpos[0] - d * 1, v0 - 1], [qpos[0] - d * 1, v0 - 1]]
        P(ri)[1:] = [list(mesh), [L + d * yds * 0.4, v0 + lat * 0.4], [end[0], v0 + lat]]
        ball = [[L - d * 0.6, v0, 0], [mesh[0], mesh[1], 0.4], [L + d * yds * 0.4, v0 + lat * 0.4, 0.4], [end[0], v0 + lat, 0.4]]
        carrier, ct = ri, 0.35
        ol_block(); converge((end[0], v0 + lat))
        for k, i in enumerate(sk_i):
            s0 = P(i)[0]; P(i)[1:] = [[s0[0] + d * 3, s0[1]], [s0[0] + d * 5, s0[1]], [s0[0] + d * 5.5, s0[1]]]
    elif kind == "run" or kind == "scramble":
        ci = next((i for i in sk_i if ents[i][4] == actor), qi if kind == "scramble" or actor == qb else ri)
        s0 = P(ci)[0]
        tgt = (end[0], v0 + lat * 1.5)
        if ci == qi:
            P(qi)[1:] = [[qpos[0] - d * 2, v0], [L + d * yds * 0.3, v0 + lat], [tgt[0], tgt[1] + lat]]
            ball = [[L - d * 0.6, v0, 0], [qpos[0] - d * 2, v0, 0.5], [L + d * yds * 0.3, v0 + lat, 0.4], [tgt[0], tgt[1] + lat, 0.4]]
            carrier, ct = qi, 0.0
            rush((qpos[0] - d * 2, v0)); routes()
        else:                                     # jet sweep / end-around
            P(ci)[1:] = [[qpos[0] + d * 1, v0 - 3], [L + d * yds * 0.4, v0 - 9], [tgt[0], v0 - 12]]
            ball = [[L - d * 0.6, v0, 0], [qpos[0] + d * 1, v0 - 3, 0.4], [L + d * yds * 0.4, v0 - 9, 0.4], [tgt[0], v0 - 12, 0.4]]
            carrier, ct = ci, 0.35
        ol_block(); converge(tuple(P(ci)[3]))
    elif kind in ("complete", "incomplete"):
        drop = (L - d * 7, v0)
        P(qi)[1:] = [list(drop), list(drop), [drop[0] + d * 0.5, v0]]
        P(ri)[1:] = [[rpos[0] + d * 1, v0 + 2], [L - d * 2, v0 + 4], [L - d * 2, v0 + 4]]
        ol_block(-1.5)
        for i in ol_i:
            s0 = P(i)[0]; P(i)[1:] = [[s0[0] - d * 1.2, s0[1]], [s0[0] - d * 2.0, s0[1]], [s0[0] - d * 2.2, s0[1]]]
        routes(); cover(); rush(drop)
        throwaway = kind == "incomplete" and (actor == qb or actor is None)
        ri_t = next((i for i in sk_i + [ri] + ol_i if ents[i][4] == actor), None) if not throwaway else None
        if throwaway:
            land = (L + d * 6, -2.5)
            ball = [[L - d * 0.6, v0, 0], [drop[0], v0, 0.9], [land[0], land[1], 0.6], [land[0] + d * 1, land[1] - 1, 0]]
            arc = 1
        else:
            if ri_t is None: ri_t = sk_i[0]
            air = yds if (kind == "complete" and yds <= 5) else (yds * 0.62 if kind == "complete" else 9 + (ev["i"] % 4) * 3)
            s0 = P(ri_t)[0]
            vc = s0[1] + (v0 - s0[1]) * 0.25
            catch = (L + d * air, vc)
            fin = (L + d * yds, vc + lat * 0.6) if kind == "complete" else (catch[0] + d * 1.5, catch[1])
            P(ri_t)[1:] = [[s0[0] + (catch[0] - s0[0]) * 0.5, s0[1] + (vc - s0[1]) * 0.3], list(catch), list(fin)]
            ball = [[L - d * 0.6, v0, 0], [drop[0], v0, 0.9], [catch[0], catch[1], 0.6],
                    [fin[0], fin[1], 0.4] if kind == "complete" else [catch[0] + d * 2.5, catch[1] + 0.5, 0.0]]
            arc = 1
            if kind == "complete":
                carrier, ct = ri_t, 0.7
                converge(fin)
            else:
                k = min(defs[len(dl_i) + len(lb_i):] or defs, key=lambda i: (P(i)[2][0] - catch[0]) ** 2 + (P(i)[2][1] - catch[1]) ** 2)
                P(k)[2] = [catch[0] + d * 0.8, catch[1] + 0.7]; P(k)[3] = [catch[0] + d * 1.2, catch[1] + 0.9]
        carrier = carrier if kind == "complete" else None
    elif kind == "sack":
        spot = (L + d * yds, v0)
        P(qi)[1:] = [[L - d * 6, v0], [L - d * 6.5, v0 + 1.5], [spot[0], v0 + 1.5]]
        ball = [[L - d * 0.6, v0, 0], [L - d * 6, v0, 0.9], [L - d * 6.5, v0 + 1.5, 0.9], [spot[0], v0 + 1.5, 0.2]]
        carrier, ct = qi, 0.0
        ol_block(-1.5); routes(); cover()
        for k, i in enumerate(dl_i):
            s0 = P(i)[0]
            tx, ty = spot[0] + d * 0.6, v0 + 1.5 + (k - 1) * 1.4
            P(i)[1:] = [[s0[0] - d * 0.6, s0[1]], [s0[0] + (tx - s0[0]) * 0.55, s0[1] + (ty - s0[1]) * 0.55], [tx, ty]]
    elif kind == "kneel":
        P(qi)[1:] = [[qpos[0] - d * 0.4, v0]] * 3
        ball = [[L - d * 0.6, v0, 0], [qpos[0], v0, 0.3], [qpos[0] - d * 0.4, v0, 0.1], [qpos[0] - d * 0.4, v0, 0.1]]
        carrier, ct = qi, 0.2
    elif kind == "punt":
        ents[qi][1] = PN[off]
        P(qi)[0] = [L - d * 14, v0]; P(qi)[1:] = [[L - d * 14, v0]] * 3
        P(ri)[0] = [L - d * 5, v0]; P(ri)[1:] = [[L - d * 3, v0], [L + d * 10, v0], [L + d * 25, v0]]
        nxt_off_yl = nxt["yl"] if nxt else 80
        rec_spot = u_of(dfn, nxt_off_yl)
        net = d * (rec_spot - L)
        gross = min(55, max(36, net + 6))
        land = max(min(L + d * gross, 106), -6)
        ball = [[L - d * 0.6, v0, 0], [L - d * 14, v0, 0.9], [land, v0 + 3, 1.0], [rec_spot, v0 + 3, 0.4]]
        arc = 1
        ret = s_i[0] if s_i else defs[-1]
        P(ret)[0] = [land + d * 3, v0 + 3]; P(ret)[1] = [land + d * 2, v0 + 3]; P(ret)[2] = [land, v0 + 3]; P(ret)[3] = [rec_spot, v0 + 3]
        carrier, ct = ret, 0.7
        for i in ol_i + sk_i + [ri]:
            s0 = P(i)[0]; P(i)[1:] = [[s0[0] + d * 6, s0[1]], [s0[0] + (land - s0[0]) * 0.6, s0[1] + (v0 - s0[1]) * 0.3], [rec_spot - d * 2, s0[1] + (v0 + 3 - s0[1]) * 0.6]]
        for i in defs:
            if i == ret: continue
            s0 = P(i)[0]; P(i)[1:] = [[s0[0] + d * 3, s0[1]], [s0[0] + d * 10, s0[1]], [s0[0] + d * 14, s0[1]]]
    elif "field goal" in kind:
        ents[qi][1] = KN[off]
        hold = (L - d * 7, v0)
        P(qi)[0] = [hold[0] - d * 2, v0 - 1.5]; P(qi)[1:] = [[hold[0] - d * 0.5, v0 - 0.5], [hold[0] + d * 0.5, v0 - 0.3], [hold[0] + d * 1.5, v0]]
        P(ri)[0] = [hold[0], v0 + 0.8]; P(ri)[1:] = [[hold[0], v0 + 0.8]] * 3
        gl = 110 if d == 1 else -10
        good = res == "good"
        ball = [[L - d * 0.6, v0, 0], [hold[0], v0, 0.2], [gl - d * 6, v0 + (0 if good else 4.5), 4.5], [gl, v0 + (0 if good else 6), 5.5]]
        arc = 2
        for i in dl_i: s0 = P(i)[0]; P(i)[1:] = [[s0[0] - d * 0.5, s0[1]], [s0[0] - d * 0.8, s0[1]], [s0[0] - d * 0.8, s0[1]]]
    return dict(ents=ents, ball=ball, carrier=carrier, ct=ct, arc=arc, L=L, d=d, off=off)


def build_kickoff(kick_team, recv_team, start_yl):
    d = TEAM[kick_team]["dir"]
    kl = 35 if d == 1 else 65
    rec_spot = u_of(recv_team, start_yl)
    land = (97 if d == 1 else 3)
    ents = []
    kv = np.linspace(4, 49, 10)
    for j, v in enumerate(kv):
        n = (OLN[kick_team] + [jersey(p, 0) for p in SK[kick_team][0][:3] + SK[kick_team][1][:2]])[j]
        s0 = (kl - d * 1, v)
        ents.append([kick_team, n, "KC", [list(s0), [kl + d * 12, v], [kl + d * 35, v + (26.67 - v) * 0.3], [rec_spot - d * 2, v + (26.67 - v) * 0.7]], None])
    ents.append([kick_team, KN[kick_team], "K", [[kl - d * 6, 26.67], [kl, 26.67], [kl + d * 15, 26.67], [kl + d * 25, 26.67]], None])
    g = DEF[recv_team]
    rnums = g["DL"] + g["LB"] + g["CB"] + g["NB"] + g["S"]
    for j, n in enumerate(rnums[:10]):
        v = 6 + (j % 5) * 10.4
        s0 = (kl + d * (12 if j < 5 else 25), v)
        ents.append([recv_team, n, "KR", [list(s0), [s0[0] - d * 2, v], [s0[0] - d * 8, v + (26.67 - v) * 0.2], [rec_spot + d * 3, v + (26.67 - v) * 0.5]], None])
    ret = [recv_team, rnums[10] if len(rnums) > 10 else 0, "R", [[land, 26.67], [land, 26.67], [land, 26.67], [rec_spot, 26.67]], None]
    ents.append(ret)
    ball = [[kl, 26.67, 0], [kl + d * 30, 26.67, 6], [land, 26.67, 1.0], [rec_spot, 26.67, 0.4]]
    return dict(ents=ents, ball=ball, carrier=len(ents) - 1, ct=0.7, arc=None, kick_arc=True, L=None, d=d, off=kick_team)


# ------------------------------------------------------------------ timeline
def desc(ev, nxt):
    k, r, a, y = ev["kind"], ev["res"], ev["actor"], ev["yards"]
    q = short(E["qb"][ev["off"]])
    yi = int(round(y or 0))
    if k == "complete": s = f"{q} pass complete to {short(a)} for {yi} yard{'s' if abs(yi) != 1 else ''}"
    elif k == "incomplete": s = f"{q} pass thrown away" if (a == E["qb"][ev["off"]] or not a) else f"{q} pass incomplete, intended for {short(a)}"
    elif k == "run": s = f"{short(a)} run for {yi} yard{'s' if abs(yi) != 1 else ''}"
    elif k == "scramble": s = f"{q} scrambles for {yi} yards"
    elif k == "sack": s = f"{q} sacked for a loss of {abs(yi)}"
    elif k == "kneel": s = f"{q} kneels"
    elif k == "punt":
        if nxt:
            net = int(round(ev["yl"] - (100 - nxt["yl"])))
            s = f"{TEAM[ev['off']]['nick'].title()} punt, net {net} yards" if net >= 25 else \
                f"{TEAM[ev['off']]['nick'].title()} punt, returned to the {spot_name(nxt['off'], nxt['yl'])}"
        else: s = "Punt"
    elif "field goal" in k: s = f"{k.replace('-yd', '-yard')} is {'GOOD' if r == 'good' else 'NO GOOD'}"
    else: s = k
    if r == "TD":
        pts = (ev["post"][0] - ev["pre"][0]) + (ev["post"][1] - ev["pre"][1])
        s += ", TOUCHDOWN" + (" (kick good)" if pts == 7 else " (2-pt good)" if pts == 8 else " (kick missed)")
    if r == "FUMBLE": s += ", FUMBLE, recovered by " + other(ev["off"])
    if r == "SAFETY": s += ", SAFETY"
    if r == "DOWNS": s += ", turnover on downs"
    return s


def penalty(ev, nxt):
    if not nxt or nxt["off"] != ev["off"] or ev["res"] or ev["kind"] in ("punt", "kneel") or "field goal" in ev["kind"]:
        return None
    exp = ev["yl"] - (ev["yards"] or 0)
    diff = exp - nxt["yl"]
    if abs(diff) > 0.6 and nxt["q"] == ev["q"] or (abs(diff) > 0.6 and nxt["q"] != 2.5):
        if abs(diff) > 0.6:
            return int(round(diff))
    return None


SEG = []
INTRO, SCORE_T, BOX_T = 6.0, 13.0, 16.0
prev_q = 1
SEG.append(dict(type="kick", kick=other(EV[0]["off"]), recv=EV[0]["off"], yl=EV[0]["yl"], dur=2.4, after=0, q=1, clock=3600.0))
for j, ev in enumerate(EV):
    nxt = EV[j + 1] if j + 1 < len(EV) else None
    if ev["q"] == 3 and prev_q == 2:
        SEG.append(dict(type="half", dur=3.2, after=j - 1))
        SEG.append(dict(type="kick", kick=other(ev["off"]), recv=ev["off"], yl=ev["yl"], dur=2.4, after=j - 1, q=3, clock=1800.0))
    prev_q = ev["q"]
    k = ev["kind"]
    act = {"run": 1.05, "scramble": 1.15, "complete": 1.3, "incomplete": 1.2, "sack": 1.15, "kneel": 0.55, "punt": 1.7}.get(k, 1.6)
    post = 0.55
    big = ev["res"] in ("TD", "FUMBLE", "SAFETY", "DOWNS") or ("field goal" in k)
    if big: post += 1.7
    pen = penalty(ev, nxt)
    if pen: post += 0.5
    if k == "kneel" and ev["clock"] <= 1800 and ev["q"] == 2: post = 0.3
    SEG.append(dict(type="play", j=j, pre=0.32, act=act, post=post, dur=0.32 + act + post, pen=pen, desc=desc(ev, nxt), nxt=nxt))
    scored = ev["post"] != ev["pre"]
    if scored and nxt and ev["kind"] != "kneel":
        scorer = HOME if ev["post"][0] > ev["pre"][0] else AWAY
        kick = scorer if ev["res"] != "SAFETY" else other(scorer)
        SEG.append(dict(type="kick", kick=kick, recv=nxt["off"], yl=nxt["yl"], dur=2.2, after=j, q=nxt["q"], clock=nxt["clock"],
                        free=ev["res"] == "SAFETY"))
play_total = sum(s["dur"] for s in SEG)
scale = (TOTAL - INTRO - SCORE_T - BOX_T) / play_total
for s in SEG:
    s["dur"] *= scale
    for k in ("pre", "act", "post"):
        if k in s: s[k] *= scale
t = INTRO
for s in SEG:
    s["t0"] = t; t += s["dur"]
OUT0 = t
print(f"segments {len(SEG)}, play time scale {scale:.3f}, outro at {OUT0:.1f}s", file=sys.stderr)
for s in SEG:
    if s["type"] == "play": s["kf"] = build_kf(EV[s["j"]], s["nxt"])
    elif s["type"] == "kick": s["kf"] = build_kickoff(s["kick"], s["recv"], s["yl"])


# ------------------------------------------------------------------ camera / projection
def solve(src, dst):
    A, b = [], []
    for (x, y), (u, v) in zip(src, dst):
        A.append([x, y, 1, 0, 0, 0, -u * x, -u * y]); b.append(u)
        A.append([0, 0, 0, x, y, 1, -v * x, -v * y]); b.append(v)
    return np.linalg.solve(np.array(A, float), np.array(b, float))


class Cam:
    def __init__(self, cu, half):
        x0, x1 = cu - half, cu + half
        self.M = solve([(x0, 0), (x1, 0), (x1, 53.33), (x0, 53.33)],
                       [(W * 0.2, FY0 + FH * 0.02), (W * 0.8, FY0 + FH * 0.02), (W * 1.04, FY0 + FH * 0.9), (W * -0.04, FY0 + FH * 0.9)])
        self.cu, self.half = cu, half

    def P(self, u, v):
        a, b, c, d, e, f, g, h = self.M
        den = g * u + h * v + 1
        return (a * u + b * v + c) / den, (d * u + e * v + f) / den

    def S(self, u, v):
        p, q = self.P(u, v), self.P(u + 1, v)
        return math.hypot(p[0] - q[0], p[1] - q[1])


def cam_target(s):
    if s["type"] in ("kick", "half"): return (50.0, 58.0)
    if s["type"] != "play": return (50.0, 58.0)
    kf = s["kf"]; ev = EV[s["j"]]
    if ev["kind"] == "punt" or "field goal" in ev["kind"]:
        us = [kf["L"], kf["ball"][3][0], kf["ball"][2][0]]
        lo, hi = min(us) - 12, max(us) + 12
        half = max(40, (hi - lo) / 2); cu = (lo + hi) / 2
    else:
        us = []
        for e_ in kf["ents"]:
            us += [e_[3][0][0], e_[3][3][0]]
        us = sorted(us)
        core = [kf["L"], kf["ball"][3][0], kf["ball"][2][0]]
        lo, hi = min(core) - 9, max(core) + 9
        half = min(55, max(24, (hi - lo) / 2)); cu = (lo + hi) / 2
    cu = max(-10 + half * 0.6, min(110 - half * 0.6, cu))
    return (cu, half)


for s in SEG:
    s["cam"] = cam_target(s)


def cam_at(tg):
    i = seg_index(tg)
    s = SEG[i]
    prev = SEG[i - 1]["cam"] if i > 0 else (50.0, 58.0)
    e = min(1.0, (tg - s["t0"]) / max(0.45, min(0.8, s["dur"] * 0.35)))
    e = smooth(e)
    return Cam(prev[0] + (s["cam"][0] - prev[0]) * e, prev[1] + (s["cam"][1] - prev[1]) * e)


def seg_index(tg):
    lo, hi = 0, len(SEG) - 1
    if tg < SEG[0]["t0"]: return 0
    while lo < hi:
        mid = (lo + hi + 1) // 2
        if SEG[mid]["t0"] <= tg: lo = mid
        else: hi = mid - 1
    return lo


# ------------------------------------------------------------------ drawing: field
GREEN_A, GREEN_B = col((43, 100, 49)), col((49, 114, 57))
SIDE = col((30, 70, 36))


def poly(cv, cam, pts, c):
    path = skia.Path()
    for k, (u, v) in enumerate(pts):
        x, y = cam.P(u, v)
        path.moveTo(x, y) if k == 0 else path.lineTo(x, y)
    path.close()
    cv.drawPath(path, paint(c))


def seg_line(cv, cam, u0, v0, u1, v1, c, w):
    a, b = cam.P(u0, v0), cam.P(u1, v1)
    cv.drawLine(a[0], a[1], b[0], b[1], paint(c, w))


def draw_field(cv, cam, ev_state):
    cv.save()
    cv.clipRect(skia.Rect.MakeXYWH(0, FY0, W, FH))
    cv.drawRect(skia.Rect.MakeXYWH(0, FY0, W, FH), paint(col((13, 15, 19))))
    lo, hi = cam.cu - cam.half - 30, cam.cu + cam.half + 30
    poly(cv, cam, [(max(-30, lo), -14), (min(130, hi), -14), (min(130, hi), 70), (max(-30, lo), 70)], SIDE)
    for u in range(-10, 110, 5):
        if u + 5 < lo or u > hi: continue
        c = col(TEAM[AWAY]["c"]) if u < 0 else col(TEAM[HOME]["c"]) if u >= 100 else (GREEN_A if (u // 5) % 2 else GREEN_B)
        poly(cv, cam, [(u, 0), (u + 5, 0), (u + 5, 53.33), (u, 53.33)], c)
    for u in range(0, 101, 5):
        if u < lo or u > hi: continue
        seg_line(cv, cam, u, 0, u, 53.33, col((240, 244, 240), 230), 3.2 if u % 10 == 0 else 2.0)
    for u in range(1, 100):
        if u % 5 == 0 or u < lo or u > hi: continue
        for v in (0.8, 23.6, 29.7, 52.5):
            seg_line(cv, cam, u, v - 0.4, u, v + 0.4, col((230, 236, 230), 200), 1.6)
    seg_line(cv, cam, -10, 0, 110, 0, col((242, 245, 242)), 4)
    seg_line(cv, cam, -10, 53.33, 110, 53.33, col((242, 245, 242)), 4)
    seg_line(cv, cam, -10, 0, -10, 53.33, col((242, 245, 242)), 4)
    seg_line(cv, cam, 110, 0, 110, 53.33, col((242, 245, 242)), 4)
    for u in range(10, 100, 10):
        if u < lo or u > hi: continue
        lab = str(u if u <= 50 else 100 - u)
        for v in (9, 44.5):
            x, y = cam.P(u, v); s = cam.S(u, v)
            f = font(800, max(12, s * 2.2))
            text(cv, lab, x, y + s * 0.75, f, col((242, 246, 242), 225), "c")
    for tm in (AWAY, HOME):
        u = TEAM[tm]["ez"]
        if u < lo - 10 or u > hi + 10: continue
        x, y = cam.P(u, 26.67); a, b = cam.P(u, 6), cam.P(u, 47); s = cam.S(u, 26.67)
        cv.save(); cv.translate(x, y)
        cv.rotate(math.degrees(math.atan2(b[1] - a[1], b[0] - a[0])) + (180 if u < 0 else 0))
        text(cv, TEAM[tm]["nick"], 0, s * 1.8, font(800, max(14, s * 5.0)), col((255, 255, 255), 215), "c")
        cv.restore()
    # goalposts
    for gl in (-10, 110):
        if gl < lo or gl > hi: continue
        a = cam.P(gl, 26.67 - 3.08); b = cam.P(gl, 26.67 + 3.08); m = cam.P(gl, 26.67)
        s = cam.S(gl, 26.67)
        hgt = s * 3.4; up = s * 6.5
        yel = col((255, 214, 10))
        cv.drawLine(m[0], m[1], m[0], m[1] - hgt, paint(yel, max(2, s * 0.22)))
        cv.drawLine(a[0], a[1] - hgt, b[0], b[1] - hgt, paint(yel, max(2, s * 0.2)))
        cv.drawLine(a[0], a[1] - hgt, a[0], a[1] - hgt - up, paint(yel, max(2, s * 0.18)))
        cv.drawLine(b[0], b[1] - hgt, b[0], b[1] - hgt - up, paint(yel, max(2, s * 0.18)))
    if ev_state is not None:
        L, fd, d, off = ev_state
        poly(cv, cam, [(L, 22.6), (fd, 22.6), (fd, 30.7), (L, 30.7)], col(TEAM[off]["c"], 95))
        seg_line(cv, cam, L, 0, L, 53.33, col((60, 140, 255)), 4.5)
        if 0 < fd < 100: seg_line(cv, cam, fd, 0, fd, 53.33, col((255, 214, 10)), 4.5)
    cv.restore()


def draw_players(cv, cam, kf, t, show_ring=True):
    items = []
    for i, e_ in enumerate(kf["ents"]):
        u, v, _, _ = at(e_[3], t)
        x, y = cam.P(u, v)
        items.append((y, i, x, u, v, e_))
    items.sort()
    cv.save(); cv.clipRect(skia.Rect.MakeXYWH(0, FY0, W, FH))
    for y, i, x, u, v, e_ in items:
        s = cam.S(u, v)
        r = max(7, min(27, s * 0.7))
        team = e_[0]
        is_off = team == kf["off"]
        c = col(TEAM[team]["c"])
        cy = y - r * 0.6
        cv.drawOval(skia.Rect.MakeXYWH(x - r * 0.9, y - r * 0.2, r * 1.8, r * 0.7), paint(col((0, 0, 0), 75)))
        if is_off:
            cv.drawCircle(x, cy, r, paint(c)); cv.drawCircle(x, cy, r, paint(col((255, 255, 255)), 2.2))
            ink = col((255, 255, 255))
        else:
            cv.drawCircle(x, cy, r, paint(col((250, 250, 250)))); cv.drawCircle(x, cy, r - max(1, r * 0.1), paint(c, max(2.2, r * 0.2)))
            ink = c
        if show_ring and kf["carrier"] == i and t >= kf["ct"]:
            cv.drawCircle(x, cy, r + 4.5, paint(col((255, 184, 28)), 3.2))
        if r >= 8:
            f = font(800, r * 1.08)
            text(cv, e_[1], x, cy + r * 0.38, f, ink, "c")
    cv.restore()


def draw_ball(cv, cam, kf, t):
    B = kf["ball"]
    u, v, sg, s = at([(b[0], b[1]) for b in B], t)
    h = B[sg][2] + (B[sg + 1][2] - B[sg][2]) * s
    px = cam.S(u, v)
    lift = h * px * 0.9
    if kf.get("arc") is not None and sg == kf["arc"]:
        lift += 4 * s * (1 - s) * px * 3.2
    if kf.get("kick_arc") and sg in (0, 1):
        lift += 4 * ((sg + s) / 2) * (1 - (sg + s) / 2) * px * 14
    x, y = cam.P(u, v)
    cv.save(); cv.clipRect(skia.Rect.MakeXYWH(0, FY0, W, FH))
    cv.drawOval(skia.Rect.MakeXYWH(x - px * 0.45, y - px * 0.15, px * 0.9, px * 0.32), paint(col((0, 0, 0), 90)))
    rx, ry = max(6, px * 0.5), max(4, px * 0.33)
    cv.drawOval(skia.Rect.MakeXYWH(x - rx, y - lift - ry - 6, rx * 2, ry * 2), paint(col((135, 67, 31))))
    cv.drawOval(skia.Rect.MakeXYWH(x - rx, y - lift - ry - 6, rx * 2, ry * 2), paint(col((255, 255, 255)), 1.6))
    cv.restore()
    return x, y


def draw_x(cv, cam, kf):
    b = kf["ball"][3]
    x, y = cam.P(b[0], b[1]); s = max(10, cam.S(b[0], b[1]) * 0.9)
    p = paint(col((255, 70, 70)), 5)
    cv.drawLine(x - s, y - s * 0.7, x + s, y + s * 0.7, p); cv.drawLine(x - s, y + s * 0.7, x + s, y - s * 0.7, p)


# ------------------------------------------------------------------ drawing: overlays
DARK, PANEL, EDGE, INK, MUT, GOLD = col((13, 15, 19)), col((24, 28, 35)), col((44, 50, 60)), col((238, 240, 243)), col((154, 161, 171)), col((255, 184, 28))


def box_panel(cv, x, y, w, h, team, cum, score_final=False):
    rrect(cv, x, y, w, h, 9, PANEL); rrect(cv, x + 0.5, y + 0.5, w - 1, h - 1, 9, EDGE, 1)
    cv.save(); cv.clipRRect(skia.RRect.MakeRectXY(skia.Rect.MakeXYWH(x, y, w, h), 9, 9))
    cv.drawRect(skia.Rect.MakeXYWH(x, y, w, 30), paint(col(TEAM[team]["c"])))
    cv.restore()
    text(cv, TEAM[team]["nick"], x + 14, y + 22, font(700, 18), INK)
    text(cv, "BOX SCORE", x + w - 14, y + 22, font(700, 16), col(TEAM[team]["lt"]), "r")
    cols = [x + w - 196, x + w - 130, x + w - 70, x + w - 20]
    rh = 20.5
    yy = y + 52
    f, fb, fh = font(500, 18), font(700, 18), font(700, 16)
    qb = E["qb"][team]
    q = cum.get(qb, {})

    def hdr(label, heads):
        nonlocal yy
        text(cv, label, x + 14, yy, fh, MUT)
        for cx, hh in zip(cols, heads): text(cv, hh, cx, yy, fh, MUT, "r")
        yy += rh

    def row(name, vals, boldi=1):
        nonlocal yy
        text(cv, name, x + 14, yy, f, INK)
        for k, (cx, vv) in enumerate(zip(cols, vals)): text(cv, vv, cx, yy, fb if k == boldi else f, INK, "r")
        yy += rh
    hdr("PASSING", ["C/ATT", "YDS", "TD", "INT"])
    row(f"{jersey(qb)} {disp(qb)}", [f"{int(q.get('cmp', 0))}/{int(q.get('pass_att', 0))}", int(q.get("pass_yds", 0)), int(q.get("pass_td", 0)), 0])
    hdr("RUSHING", ["CAR", "YDS", "TD", ""])
    rush = sorted([p for p, dd in cum.items() if dd.get("carries", 0) and JN.get(p, [0, 0, 0, ""])[3] == team],
                  key=lambda p: -cum[p]["rush_yds"])[:2]
    for p in rush: row(f"{jersey(p)} {disp(p)}", [int(cum[p]["carries"]), int(cum[p]["rush_yds"]), int(cum[p].get("rush_td", 0)), ""])
    for _ in range(2 - len(rush)): yy += rh
    hdr("RECEIVING", ["REC", "YDS", "TD", ""])
    rec = sorted([p for p, dd in cum.items() if dd.get("rec", 0) and JN.get(p, [0, 0, 0, ""])[3] == team],
                 key=lambda p: (-cum[p]["rec_yds"], -cum[p]["rec"]))[:3]
    for p in rec: row(f"{jersey(p)} {disp(p)}", [int(cum[p]["rec"]), int(cum[p]["rec_yds"]), int(cum[p].get("rec_td", 0)), ""])


def scorebug(cv, x, y, w, h, score, q, clock_s, dd, poss):
    cv.save(); cv.clipRRect(skia.RRect.MakeRectXY(skia.Rect.MakeXYWH(x, y, w, h), 9, 9))
    mid = 180
    side = (w - mid) / 2
    cv.drawRect(skia.Rect.MakeXYWH(x, y, side, h), paint(col(TEAM[AWAY]["c"])))
    cv.drawRect(skia.Rect.MakeXYWH(x + side, y, mid, h), paint(col((16, 19, 24))))
    cv.drawRect(skia.Rect.MakeXYWH(x + side + mid, y, side, h), paint(col(TEAM[HOME]["c"])))
    cv.restore()
    rrect(cv, x + 0.5, y + 0.5, w - 1, h - 1, 9, EDGE, 1)
    text(cv, TEAM[AWAY]["nick"], x + 22, y + 48, font(800, 41), INK)
    text(cv, TEAM[AWAY]["city"], x + 22, y + 72, font(600, 15, False), col(TEAM[AWAY]["lt"]))
    text(cv, score[1], x + side - 40, y + 66, font(800, 66), INK, "r")
    text(cv, score[0], x + side + mid + 40, y + 66, font(800, 66), INK)
    text(cv, TEAM[HOME]["nick"], x + w - 22, y + 48, font(800, 41), INK, "r")
    text(cv, TEAM[HOME]["city"], x + w - 22, y + 72, font(600, 15, False), col(TEAM[HOME]["lt"]), "r")
    if poss == AWAY:
        px, py = x + side - 28, y + 46
        p = skia.Path(); p.moveTo(px, py - 10); p.lineTo(px + 14, py); p.lineTo(px, py + 10); p.close(); cv.drawPath(p, paint(GOLD))
    elif poss == HOME:
        px, py = x + side + mid + 28, y + 46
        p = skia.Path(); p.moveTo(px, py - 10); p.lineTo(px - 14, py); p.lineTo(px, py + 10); p.close(); cv.drawPath(p, paint(GOLD))
    cx = x + side + mid / 2
    text(cv, dd, cx, y + 26, font(700, 18), GOLD, "c")
    text(cv, clock_s, cx, y + 62, font(800, 42), INK, "c")
    text(cv, q, cx, y + 84, font(700, 16), MUT, "c")


def wp_bar(cv, x, y, w, h, wp_home):
    rrect(cv, x, y, w, h, 9, PANEL); rrect(cv, x + 0.5, y + 0.5, w - 1, h - 1, 9, EDGE, 1)
    a = 1 - wp_home
    f = font(700, 16)
    text(cv, f"{TEAM[AWAY]['nick']} {a * 100:.1f}%", x + 14, y + 22, f, col((159, 195, 231)))
    text(cv, "WIN PROBABILITY FROM HERE · 400 SIMS EACH SNAP", x + w / 2, y + 22, f, MUT, "c")
    lead = HOME if wp_home >= 0.5 else AWAY
    text(cv, f"{TEAM[HOME]['nick']} {wp_home * 100:.1f}%", x + w - 14, y + 22, f, GOLD if lead == HOME else col((215, 236, 255)), "r")
    bx, by, bw, bh = x + 14, y + 32, w - 28, 12
    cv.save(); cv.clipRRect(skia.RRect.MakeRectXY(skia.Rect.MakeXYWH(bx, by, bw, bh), 6, 6))
    cv.drawRect(skia.Rect.MakeXYWH(bx, by, bw * a, bh), paint(col((79, 125, 217))))
    cv.drawRect(skia.Rect.MakeXYWH(bx + bw * a, by, bw * (1 - a), bh), paint(col(TEAM[HOME]["c"])))
    cv.drawRect(skia.Rect.MakeXYWH(bx + bw * a - 1.5, by, 3, bh), paint(DARK))
    cv.restore()


def situation(cv, x, y, w, h, team, head, line, right):
    rrect(cv, x, y, w, h, 9, PANEL); rrect(cv, x + 0.5, y + 0.5, w - 1, h - 1, 9, EDGE, 1)
    cv.save(); cv.clipRRect(skia.RRect.MakeRectXY(skia.Rect.MakeXYWH(x, y, w, h), 9, 9))
    cv.drawRect(skia.Rect.MakeXYWH(x, y, 7, h), paint(col(TEAM[team]["c"]) if team else MUT))
    cv.restore()
    text(cv, head, x + 22, y + 22, font(700, 16), MUT)
    f = font(700, 25)
    s = line
    while f.measureText(s) > w - 60 - font(500, 15, False).measureText(right) and len(s) > 10:
        s = s[:-2]
    if s != line: s = s.rstrip() + "…"
    text(cv, s, x + 22, y + 50, f, INK)
    text(cv, right, x + w - 16, y + 22, font(500, 15, False), MUT, "r")


def chips(cv, cum, pp, final):
    labels = {"pass_yds": "PASS YDS", "rush_yds": "RUSH YDS", "rec_yds": "REC YDS"}
    cw, chh, gap = 344, 66, 12
    lw = 86
    total = lw + gap + 3 * cw + 2 * gap
    x = (W - total) / 2; y = H - chh - 22
    rrect(cv, x, y, lw, chh, 7, col((13, 15, 19), 235)); rrect(cv, x + .5, y + .5, lw - 1, chh - 1, 7, EDGE, 1)
    text(cv, "PLAYER", x + lw / 2, y + 30, font(800, 18), MUT, "c"); text(cv, "PROPS", x + lw / 2, y + 50, font(800, 18), MUT, "c")
    x += lw + gap
    for j, pr in enumerate(PROPS):
        v = cum.get(pr["pid"], {}).get(pr["stat"], 0)
        hit = v > pr["line"]
        miss = final and not hit
        border = col((46, 204, 113)) if hit else col((255, 82, 82)) if miss else EDGE
        rrect(cv, x, y, cw, chh, 7, col((13, 15, 19), 238)); rrect(cv, x + 1, y + 1, cw - 2, chh - 2, 7, border, 2.5)
        nm = short(pr["name"]).upper()
        text(cv, f"{nm} OVER {pr['line']:.1f} {labels[pr['stat']]}", x + 16, y + 29, font(800, 22), INK)
        pct = f"{pp[j] * 100:.0f}%" if not (hit or miss) else ("HIT" if hit else "MISSED")
        w1 = text(cv, pct, x + 16, y + 52, font(700, 17), GOLD if not (hit or miss) else (col((46, 204, 113)) if hit else col((255, 82, 82))))
        text(cv, ("  OF SIMS · " if not (hit or miss) else "  · ") + f"{int(v)} {'SO FAR' if not final else 'FINAL'}", x + 16 + w1, y + 52, font(600, 17), MUT)
        cxm, cym = x + cw - 30, y + chh / 2
        if hit:
            cv.drawCircle(cxm, cym, 15, paint(col((46, 204, 113))))
            p = skia.Path(); p.moveTo(cxm - 7, cym + 0.5); p.lineTo(cxm - 2, cym + 5); p.lineTo(cxm + 7, cym - 5)
            pt = paint(DARK, 3.2); pt.setStrokeCap(skia.Paint.kRound_Cap); cv.drawPath(p, pt)
        elif miss:
            cv.drawCircle(cxm, cym, 15, paint(col((255, 82, 82))))
            pt = paint(DARK, 3.2); cv.drawLine(cxm - 5, cym - 5, cxm + 5, cym + 5, pt); cv.drawLine(cxm - 5, cym + 5, cxm + 5, cym - 5, pt)
        else:
            cv.drawCircle(cxm, cym, 14, paint(MUT, 2))
        x += cw + gap


def badge(cv, x, y, s, align="l", size=21):
    f = font(800, size)
    w = f.measureText(s) + 28
    if align == "r": x -= w
    rrect(cv, x, y, w, 38, 7, col((13, 15, 19), 220)); rrect(cv, x + .5, y + .5, w - 1, 37, 7, EDGE, 1)
    text(cv, s, x + 14, y + 27, f, INK)


def pill(cv, title, sub, bg, ink=None):
    if not title: return
    ink = ink or INK
    f1, f2 = font(800, 30), font(700, 21)
    w = f1.measureText(title) + (f2.measureText(sub) + 18 if sub else 0) + 32
    x, y = 20, FY0 + 66
    rrect(cv, x, y, w, 46, 8, bg); rrect(cv, x + 1, y + 1, w - 2, 44, 8, col((255, 255, 255)), 2)
    w1 = text(cv, title, x + 16, y + 34, f1, ink)
    if sub: text(cv, sub, x + 16 + w1 + 18, y + 32, f2, ink)


def banner(cv, title, sub, bg):
    y = FY0 + FH * 0.36
    cv.drawRect(skia.Rect.MakeXYWH(0, y, W, 120), paint(bg))
    cv.drawRect(skia.Rect.MakeXYWH(0, y, W, 5), paint(GOLD)); cv.drawRect(skia.Rect.MakeXYWH(0, y + 115, W, 5), paint(GOLD))
    text(cv, title, W / 2, y + 70, font(800, 66), INK, "c")
    text(cv, sub, W / 2, y + 104, font(600, 24, False), INK, "c")


def clock_str(sec):
    if sec >= 3600: return "15:00"
    qs = sec - (3 - min(3, int((3600 - sec - 1e-6) // 900))) * 900 if sec > 0 else 0
    qs = max(0, sec - 900 * (3 - min(3, int((3600 - sec) // 900)))) if sec < 3600 else 900
    m, s = divmod(int(round(qs)), 60)
    return f"{m}:{s:02d}"


def qlabel(q): return ["", "1ST QUARTER", "2ND QUARTER", "3RD QUARTER", "4TH QUARTER"][min(q, 4)]


# ------------------------------------------------------------------ state at time
def state_at(tg):
    """Everything the overlays need for global time tg."""
    if tg < INTRO:
        return dict(score=[0, 0], q=1, clock=3600.0, dd="KICKOFF", poss=None, wp=E["home_win"], cum={}, pp=EV[0]["pp_pre"],
                    head=f"WEEK {E.get('week', '')} · {TEAM[AWAY]['nick']} AT {TEAM[HOME]['nick']} · {META.get('stadium', '').upper()}", line="Opening kickoff",
                    team=None, right="", final=False)
    i = seg_index(tg)
    s = SEG[i]
    lt = tg - s["t0"]
    if s["type"] == "play":
        ev = EV[s["j"]]; nxt = s["nxt"]
        post = lt >= s["pre"] + s["act"]
        score = ev["post"] if post else ev["pre"]
        cum = (nxt["cum_pre"] if nxt else E["final_cum"]) if post else ev["cum_pre"]
        wp = ev["wp_post"] if post else ev["wp_pre"]
        pp = ev["pp_post"] if post else ev["pp_pre"]
        clock = nxt["clock"] if (post and nxt and nxt["q"] == ev["q"]) else ev["clock"]
        if post and not nxt: clock = 0
        ddtxt = f"{ORD[ev['down']]} & {'GOAL' if ev['togo'] >= ev['yl'] else int(round(ev['togo']))} · {spot_name(ev['off'], ev['yl'])}" if ev["kind"] not in ("kneel",) else "KNEEL"
        head = f"{TEAM[ev['off']]['nick']} · {ddtxt}"
        line = s["desc"] if post else f"{TEAM[ev['off']]['nick'].title()} ball at the {spot_name(ev['off'], ev['yl'])}"
        if post and s["pen"]:
            line += f"  · FLAG, {abs(s['pen'])} yds"
        return dict(score=score, q=ev["q"], clock=clock, dd=ddtxt, poss=ev["off"], wp=wp, cum=cum, pp=pp, head=head, line=line,
                    team=ev["off"], right=f"Play {ev['i'] + 1} of {len(EV)}", final=(post and not nxt))
    if s["type"] == "kick":
        j = s["after"]
        ev = EV[j] if s["after"] is not None and s["q"] != 1 else None
        nx_i = next((k for k in range(len(EV)) if EV[k]["off"] == s["recv"] and (ev is None or k > j)), 0)
        nx = EV[nx_i]
        score = nx["pre"]
        return dict(score=score, q=s["q"], clock=s["clock"], dd="FREE KICK" if s.get("free") else "KICKOFF", poss=s["recv"],
                    wp=nx["wp_pre"], cum=nx["cum_pre"], pp=nx["pp_pre"],
                    head=f"{TEAM[s['kick']]['nick']} {'FREE KICK' if s.get('free') else 'KICKOFF'}",
                    line=f"{TEAM[s['recv']]['nick'].title()} take over at the {spot_name(s['recv'], s['yl'])}" if lt > s["dur"] * 0.7 else f"{TEAM[s['kick']]['nick'].title()} kick off",
                    team=s["kick"], right="", final=False)
    if s["type"] == "half":
        ev = EV[s["after"]]
        nx = EV[s["after"] + 1]
        return dict(score=ev["post"], q=2, clock=0, dd="HALFTIME", poss=None, wp=nx["wp_pre"], cum=nx["cum_pre"], pp=nx["pp_pre"],
                    head="HALFTIME", line=f"{TEAM[HOME]['nick'].title()} {ev['post'][0]}, {TEAM[AWAY]['nick'].title()} {ev['post'][1]}",
                    team=None, right="", final=False)


def draw_top(cv, st):
    cv.drawRect(skia.Rect.MakeXYWH(0, 0, W, BAND), paint(DARK))
    box_panel(cv, 19, 17, 456, 223, AWAY, st["cum"])
    box_panel(cv, W - 19 - 456, 17, 456, 223, HOME, st["cum"])
    x, w = 494, W - 2 * 494
    scorebug(cv, x, 17, w, 92, st["score"], qlabel(st["q"]) if st["dd"] != "HALFTIME" else "HALFTIME",
             clock_str(st["clock"]) if st["dd"] != "HALFTIME" else "0:00", st["dd"], st["poss"])
    wp_bar(cv, x, 118, w, 54, st["wp"])
    situation(cv, x, 181, w, 59, st["team"], st["head"], st["line"], st["right"])


def frame(tg):
    surf = skia.Surface(W, H)
    cv = surf.getCanvas()
    cv.clear(DARK)
    if tg >= OUT0:
        draw_outro(cv, tg - OUT0)
        return surf
    st = state_at(tg)
    if tg < INTRO:
        cam = Cam(50, 58)
        draw_field(cv, cam, None)
        draw_top(cv, st)
        draw_intro(cv, tg)
        chips(cv, {}, EV[0]["pp_pre"], False)
        return surf
    i = seg_index(tg); s = SEG[i]; lt = tg - s["t0"]
    cam = cam_at(tg)
    if s["type"] == "play":
        ev = EV[s["j"]]
        kf = s["kf"]
        t = 0 if lt < s["pre"] else min(1, (lt - s["pre"]) / s["act"])
        post = lt >= s["pre"] + s["act"]
        L = kf["L"]; fd = L + kf["d"] * ev["togo"]
        show_lines = ev["kind"] not in ("punt", "kneel") and "field goal" not in ev["kind"]
        draw_field(cv, cam, (L, fd, kf["d"], ev["off"]) if show_lines else (L, L, kf["d"], ev["off"]))
        draw_players(cv, cam, kf, t)
        draw_ball(cv, cam, kf, t)
        if post and ev["kind"] == "incomplete": draw_x(cv, cam, kf)
        draw_top(cv, st)
        badge(cv, 20, FY0 + 16, "GRIDIRON SIMCAST")
        badge(cv, W - 20, FY0 + 16, f"MEDIAN GAME OF {E.get('n_sims', 3000):,} SIMS · {AWAY}–{HOME}", "r", 19)
        play_pill(cv, ev, s, lt, t, post)
        if post and lt - s["pre"] - s["act"] > 0.15 * s["post"]:
            big_banner(cv, ev)
        chips(cv, st["cum"], st["pp"], st["final"])
    elif s["type"] == "kick":
        kf = s["kf"]; t = min(1, lt / (s["dur"] * 0.85))
        draw_field(cv, cam, None)
        draw_players(cv, cam, kf, t)
        draw_ball(cv, cam, kf, t)
        draw_top(cv, st)
        badge(cv, 20, FY0 + 16, "GRIDIRON SIMCAST")
        pill(cv, "FREE KICK" if s.get("free") else "KICKOFF", TEAM[s["kick"]]["nick"], col(TEAM[s["kick"]]["c"]))
        chips(cv, st["cum"], st["pp"], False)
    elif s["type"] == "half":
        draw_field(cv, cam, None)
        draw_top(cv, st)
        badge(cv, 20, FY0 + 16, "GRIDIRON SIMCAST")
        banner(cv, "HALFTIME", st["line"], col((30, 34, 42), 235))
        chips(cv, st["cum"], st["pp"], False)
    return surf


def play_pill(cv, ev, s, lt, t, post):
    k, r = ev["kind"], ev["res"]
    tc = col(TEAM[ev["off"]]["c"])
    y = int(round(ev["yards"] or 0))
    sg = f"{'+' if y >= 0 else ''}{y} YDS"
    fdn = s["nxt"] is not None and s["nxt"]["off"] == ev["off"] and s["nxt"]["down"] == 1 and ev["down"] != 1 or \
        (s["nxt"] is not None and s["nxt"]["off"] == ev["off"] and s["nxt"]["down"] == 1 and ev["down"] == 1 and (ev["yards"] or 0) >= ev["togo"])
    extra = " · TOUCHDOWN" if r == "TD" else (" · FIRST DOWN" if fdn and not r else "")
    if lt < s["pre"]: return
    if not post:
        q = short(E["qb"][ev["off"]])
        if k in ("complete", "incomplete"):
            return pill(cv, "PASS", f"{q} to {short(ev['actor'])}" if ev["actor"] and ev["actor"] != E["qb"][ev["off"]] else f"{q} drops back", tc)
        if k == "sack": return pill(cv, "PASS", f"{q} drops back", tc)
        if k == "run": return pill(cv, "RUN", short(ev["actor"]), tc)
        if k == "scramble": return pill(cv, "PASS", f"{q} drops back", tc)
        if k == "punt": return pill(cv, "PUNT", TEAM[ev["off"]]["nick"], tc)
        if "field goal" in k: return pill(cv, "FIELD GOAL TRY", k.split("-")[0] + " YARDS", tc)
        if k == "kneel": return pill(cv, "KNEEL", q, tc)
        return
    if s["pen"]:
        return pill(cv, "FLAG", f"PENALTY · {abs(s['pen'])} YDS", col((255, 214, 10)), col((20, 20, 20)))
    if k == "complete": return pill(cv, "COMPLETE", sg + extra, tc)
    if k == "incomplete": return pill(cv, "INCOMPLETE", "THROWN AWAY" if ev["actor"] == E["qb"][ev["off"]] else "", col((70, 74, 82)))
    if k == "run": return pill(cv, "RUN", sg + extra, tc)
    if k == "scramble": return pill(cv, "SCRAMBLE", sg + extra, tc)
    if k == "sack": return pill(cv, "SACK", f"{y} YDS" + (" · SAFETY" if r == "SAFETY" else ""), col((200, 30, 40)))
    if k == "punt":
        nx = s["nxt"]; net = int(round(ev["yl"] - (100 - nx["yl"]))) if nx else 0
        return pill(cv, "PUNT", f"NET {net} YDS" if net >= 25 else f"BIG RETURN · {nx['off']} BALL AT {spot_name(nx['off'], nx['yl'])}", tc)
    if "field goal" in k: return pill(cv, "FIELD GOAL", ("GOOD FROM " if r == "good" else "NO GOOD FROM ") + k.split("-")[0], tc if r == "good" else col((70, 74, 82)))


def big_banner(cv, ev):
    r, k = ev["res"], ev["kind"]
    if r == "TD":
        sc = HOME if ev["post"][0] > ev["pre"][0] else AWAY
        return banner(cv, f"TOUCHDOWN {TEAM[sc]['nick']}", desc(ev, None).split(", TOUCHDOWN")[0] + f"  ·  {AWAY} {ev['post'][1]}  {HOME} {ev['post'][0]}",
                      col(TEAM[sc]["c"], 235))
    if "field goal" in k:
        if r == "good":
            return banner(cv, "FIELD GOAL", f"{k.replace('-yd', '-yard')} is good  ·  {AWAY} {ev['post'][1]}  {HOME} {ev['post'][0]}", col(TEAM[ev["off"]]["c"], 235))
        return banner(cv, "NO GOOD", f"{k.replace('-yd', '-yard')} try misses", col((30, 34, 42), 235))
    if r == "FUMBLE":
        return banner(cv, "FUMBLE", f"{other(ev['off'])} recovers", col(TEAM[other(ev["off"])]["c"], 235))
    if r == "SAFETY":
        return banner(cv, "SAFETY", f"Two points for the {TEAM[other(ev['off'])]['nick'].title()}  ·  {AWAY} {ev['post'][1]}  {HOME} {ev['post'][0]}", col(TEAM[other(ev["off"])]["c"], 235))
    if r == "DOWNS":
        return banner(cv, "TURNOVER ON DOWNS", f"{other(ev['off'])} takes over", col(TEAM[other(ev["off"])]["c"], 235))


def draw_intro(cv, tg):
    a = 1.0 if tg < INTRO - 0.6 else max(0, (INTRO - tg) / 0.6)
    y0 = FY0 + 90
    rrect(cv, 360, y0, 1200, 470, 14, col((13, 15, 19), int(232 * a)))
    rrect(cv, 361, y0 + 1, 1198, 468, 14, col((255, 184, 28), int(255 * a)), 2)
    A = lambda c: col(c, int(255 * a))
    text(cv, "GRIDIRON SIMCAST", W / 2, y0 + 62, font(800, 34), A((255, 184, 28)), "c")
    text(cv, f"{TEAM[AWAY]['nick']} AT {TEAM[HOME]['nick']}", W / 2, y0 + 140, font(800, 78), A((238, 240, 243)), "c")
    text(cv, META.get("sub", ""), W / 2, y0 + 184, font(500, 26, False), A((154, 161, 171)), "c")
    text(cv, f"THE MEDIAN GAME OF {E.get('n_sims', 3000):,} SIMULATIONS", W / 2, y0 + 250, font(800, 34), A((238, 240, 243)), "c")
    hs, as_ = E["avg"]
    text(cv, f"Sim average: {TEAM[HOME]['nick'].title()} {hs:.1f}, {TEAM[AWAY]['nick'].title()} {as_:.1f}  ·  {TEAM[HOME]['nick'].title()} win {E['share_home_win'] * 100:.1f}% of sims", W / 2, y0 + 300, font(500, 25, False), A((238, 240, 243)), "c")
    text(cv, META.get("vegas", ""), W / 2, y0 + 340, font(500, 25, False), A((154, 161, 171)), "c")
    text(cv, "Every play, score and stat comes from the simulation. Player positions are drawn to match each result.", W / 2, y0 + 420,
         font(400, 20, False), A((154, 161, 171)), "c")


def scoring_rows():
    rows = []
    for j, ev in enumerate(EV):
        if ev["post"] != ev["pre"]:
            sc = HOME if ev["post"][0] > ev["pre"][0] else AWAY
            d = desc(ev, None)
            if ev["res"] == "SAFETY": d = f"Safety: {short(E['qb'][ev['off']])} sacked in the end zone" if ev["kind"] == "sack" else "Safety"
            rows.append(dict(q=ev["q"], clock=clock_str(ev["clock"]), team=sc, d=d, a=ev["post"][1], h=ev["post"][0]))
    return rows


SCR = scoring_rows()


def draw_outro(cv, lt):
    cam = Cam(50, 58)
    draw_field(cv, cam, None)
    cv.drawRect(skia.Rect.MakeXYWH(0, 0, W, H), paint(col((13, 15, 19), 225)))
    fin = E["final"]
    # header
    hx, hw = 360, 1200
    cv.save(); cv.clipRRect(skia.RRect.MakeRectXY(skia.Rect.MakeXYWH(hx, 24, hw, 96), 10, 10))
    cv.drawRect(skia.Rect.MakeXYWH(hx, 24, hw / 2 - 70, 96), paint(col(TEAM[AWAY]["c"])))
    cv.drawRect(skia.Rect.MakeXYWH(hx + hw / 2 - 70, 24, 140, 96), paint(col((16, 19, 24))))
    cv.drawRect(skia.Rect.MakeXYWH(hx + hw / 2 + 70, 24, hw / 2 - 70, 96), paint(col(TEAM[HOME]["c"])))
    cv.restore()
    text(cv, TEAM[AWAY]["nick"], hx + 28, 88, font(800, 48), INK)
    text(cv, str(fin[1]), hx + hw / 2 - 100, 98, font(800, 76), INK, "r")
    text(cv, "FINAL", W / 2, 82, font(800, 32), GOLD, "c")
    text(cv, str(fin[0]), hx + hw / 2 + 100, 98, font(800, 76), INK)
    text(cv, TEAM[HOME]["nick"], hx + hw - 28, 88, font(800, 48), INK, "r")
    if lt < SCORE_T:
        draw_scoring(cv, min(1, lt / 0.5))
    else:
        draw_box(cv, min(1, (lt - SCORE_T) / 0.5))


def draw_scoring(cv, a):
    x, y, w = 260, 150, 1400
    text(cv, "SCORING SUMMARY", x, y + 34, font(800, 34), col((255, 184, 28), int(255 * a)))
    text(cv, AWAY, x + w - 110, y + 34, font(700, 22), col((154, 161, 171), int(255 * a)), "c")
    text(cv, HOME, x + w - 40, y + 34, font(700, 22), col((154, 161, 171), int(255 * a)), "c")
    rh = min(66, 760 / max(1, len(SCR)))
    yy = y + 60
    for k, r in enumerate(SCR):
        rrect(cv, x, yy, w, rh - 8, 8, col((24, 28, 35), int(240 * a)))
        cv.drawRect(skia.Rect.MakeXYWH(x, yy, 8, rh - 8), paint(col(TEAM[r["team"]]["lt"] if sum(TEAM[r["team"]]["c"]) < 160 else TEAM[r["team"]]["c"], int(255 * a))))
        text(cv, f"Q{r['q']}  {r['clock']}", x + 26, yy + rh / 2 + 4, font(700, 24), col((154, 161, 171), int(255 * a)))
        text(cv, r["team"], x + 160, yy + rh / 2 + 4, font(800, 24), col(TEAM[r["team"]]["lt"], int(255 * a)))
        text(cv, r["d"], x + 230, yy + rh / 2 + 4, font(500, 22, False), col((238, 240, 243), int(255 * a)))
        text(cv, r["a"], x + w - 110, yy + rh / 2 + 5, font(800, 28), col((238, 240, 243), int(255 * a)), "c")
        text(cv, r["h"], x + w - 40, yy + rh / 2 + 5, font(800, 28), col((238, 240, 243), int(255 * a)), "c")
        yy += rh
    props_footer(cv, a, yy + 14)


def props_footer(cv, a, y):
    fc = E["final_cum"]
    labels = {"pass_yds": "pass yds", "rush_yds": "rush yds", "rec_yds": "rec yds"}
    parts = []
    for pr in PROPS:
        v = fc.get(pr["pid"], {}).get(pr["stat"], 0)
        parts.append((f"{short(pr['name'])} over {pr['line']:.1f} {labels[pr['stat']]}: {int(v)}", v > pr["line"]))
    x = W / 2 - (sum(font(600, 22, False).measureText(p + ("  HIT" if ok else "  MISSED")) + 88 for p, ok in parts) - 60) / 2
    for p, ok in parts:
        c = (46, 204, 113) if ok else (255, 82, 82)
        cv.drawCircle(x + 10, y + 12, 9, paint(col(c, int(255 * a))))
        w_ = text(cv, p + ("  HIT" if ok else "  MISSED"), x + 28, y + 20, font(600, 22, False), col((238, 240, 243), int(255 * a)))
        x += w_ + 60


def draw_box(cv, a):
    fc = E["final_cum"]
    ts = E["stats"]
    A = lambda c: col(c, int(255 * a))
    def nrows(team):
        nr = len([p for p, dd in fc.items() if dd.get("carries", 0) and JN.get(p, [0, 0, 0, ""])[3] == team])
        nc = len([p for p, dd in fc.items() if dd.get("targets", 0) and JN.get(p, [0, 0, 0, ""])[3] == team])
        return 122 + 3 * 50 + (1 + nr + nc) * 31 + 4
    PH = max(nrows(AWAY), nrows(HOME))
    for side, team, idx in ((0, AWAY, 1), (1, HOME, 0)):
        x = 60 + side * 920; w = 880; y = 150
        rrect(cv, x, y, w, PH, 12, col((24, 28, 35), int(240 * a)))
        cv.save(); cv.clipRRect(skia.RRect.MakeRectXY(skia.Rect.MakeXYWH(x, y, w, PH), 12, 12))
        cv.drawRect(skia.Rect.MakeXYWH(x, y, w, 46), paint(col(TEAM[team]["c"], int(255 * a))))
        cv.restore()
        text(cv, f"{TEAM[team]['nick']} BOX SCORE", x + 20, y + 33, font(800, 28), A((238, 240, 243)))
        t = ts[idx]
        tot = int(t["pass_yds"] + t["rush_yds"])
        text(cv, f"{tot} total yds  ·  {int(t['pass_yds'])} pass  ·  {int(t['rush_yds'])} rush  ·  {t['first_downs']} first downs  ·  {t['turnovers']} TO  ·  {t['sacks']} sack{'s' if t['sacks'] != 1 else ''} taken",
             x + 20, y + 80, font(500, 20, False), A((154, 161, 171)))
        yy = y + 122
        f, fb, fh = font(500, 23), font(700, 23), font(700, 19)

        def table(title, heads, rows):
            nonlocal yy
            cols = [x + w - 330, x + w - 240, x + w - 150, x + w - 40][-len(heads):]
            text(cv, title, x + 20, yy, fh, A((255, 184, 28)))
            for cx, hh in zip(cols, heads): text(cv, hh, cx, yy, fh, A((154, 161, 171)), "r")
            yy += 8
            cv.drawLine(x + 20, yy, x + w - 20, yy, paint(col((44, 50, 60), int(255 * a)), 1))
            yy += 28
            for rr in rows:
                text(cv, rr[0], x + 20, yy, f, A((238, 240, 243)))
                for k, (cx, vv) in enumerate(zip(cols, rr[1:])): text(cv, vv, cx, yy, fb if k == 1 else f, A((238, 240, 243)), "r")
                yy += 31
            yy += 14
        qb = E["qb"][team]; q = fc.get(qb, {})
        table("PASSING", ["C/ATT", "YDS", "TD", "SK"], [[f"{jersey(qb)} {disp(qb)}", f"{int(q.get('cmp', 0))}/{int(q.get('pass_att', 0))}",
                                                       int(q.get("pass_yds", 0)), int(q.get("pass_td", 0)), int(q.get("sacks", 0))]])
        rush = sorted([p for p, dd in fc.items() if dd.get("carries", 0) and JN.get(p, [0, 0, 0, ""])[3] == team], key=lambda p: -fc[p]["rush_yds"])
        table("RUSHING", ["CAR", "YDS", "AVG", "TD"], [[f"{jersey(p)} {disp(p)}", int(fc[p]["carries"]), int(fc[p]["rush_yds"]),
                                                       f"{fc[p]['rush_yds'] / fc[p]['carries']:.1f}", int(fc[p].get("rush_td", 0))] for p in rush])
        rec = sorted([p for p, dd in fc.items() if dd.get("targets", 0) and JN.get(p, [0, 0, 0, ""])[3] == team], key=lambda p: (-fc[p]["rec_yds"], -fc[p]["rec"]))
        table("RECEIVING", ["REC", "YDS", "TGT", "TD"], [[f"{jersey(p)} {disp(p)}", int(fc[p]["rec"]), int(fc[p]["rec_yds"]),
                                                        int(fc[p]["targets"]), int(fc[p].get("rec_td", 0))] for p in rec])


def render(path, t0=0.0, t1=TOTAL):
    n0, n1 = int(round(t0 * FPS)), int(round(t1 * FPS))
    p = subprocess.Popen(["ffmpeg", "-v", "error", "-y", "-f", "rawvideo", "-pix_fmt", "bgra", "-s", f"{W}x{H}", "-r", str(FPS), "-i", "-",
                          "-c:v", "libx264", "-preset", "veryfast", "-crf", "20", "-pix_fmt", "yuv420p", path], stdin=subprocess.PIPE)
    for n in range(n0, n1):
        surf = frame(n / FPS)
        img = surf.makeImageSnapshot()
        p.stdin.write(img.tobytes())
        if n % 300 == 0: print("frame", n, file=sys.stderr, flush=True)
    p.stdin.close(); p.wait()


if __name__ == "__main__":
    if sys.argv[1] == "still":
        for ts in sys.argv[2:]:
            surf = frame(float(ts))
            surf.makeImageSnapshot().save(f"{ROOT}/still_{ts}.png", skia.kPNG)
    elif sys.argv[1] == "part":
        render(sys.argv[2], float(sys.argv[3]), float(sys.argv[4]))
    elif sys.argv[1] == "segs":
        for s in SEG:
            print(round(s["t0"], 1), s["type"], s.get("desc", ""), file=sys.stderr)
