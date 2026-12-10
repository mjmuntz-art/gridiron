"""SimCast GameCast renderer: 3D end-zone camera, team-branded scorebug and box scores, every play animated.

    DIR=simcast/games/2026_14_MIN_NE python simcast/gamecast.py still 12.5          # one frame -> DIR/still_12.5.png
    DIR=... python simcast/gamecast.py part out.mp4 0 60                             # seconds 0-60 of the video
    DIR=... python simcast/gamecast.py length                                       # total seconds

Needs DIR/events.pkl (build_events.py), DIR/jerseys.json + lineups.json (prep_lineups.py), DIR/meta.json,
optional DIR/props.json (real sportsbook lines: [{"pid","stat","line","name"}]) and team logos in site/assets/logos.
The sim decides every result (who, how far, where); formations and routes are drawn to match each result.
"""
import json
import math
import os
import pickle
import subprocess
import sys
from pathlib import Path

import numpy as np
import skia

ROOT_DIR = Path(__file__).resolve().parents[1]
GDIR = Path(os.environ.get("DIR", "."))
W, H, FPS = 1920, 1080, 30
FONT_DIR = ROOT_DIR / "simcast" / "fonts"
LOGO_DIR = ROOT_DIR / "site" / "assets" / "logos"
USE_LOGOS = os.environ.get("SIMCAST_LOGOS", "1") != "0"

# ------------------------------------------------------------------ data
E = pickle.load(open(GDIR / "events.pkl", "rb"))
JER = json.load(open(GDIR / "jerseys.json"))
LU = json.load(open(GDIR / "lineups.json"))
META = json.load(open(GDIR / "meta.json")) if (GDIR / "meta.json").exists() else {}
PICK = json.load(open(GDIR / "picked.json")) if (GDIR / "picked.json").exists() else {}
HOME, AWAY = E["home"], E["away"]
EV = E["events"]
QB = E["qb"]
PROPS = json.load(open(GDIR / "props.json")) if (GDIR / "props.json").exists() else [
    {"pid": p["pid"], "stat": p["stat"], "line": float(p["line"])} for p in E["props"]]

TEAMS = {
    "ARI": ("Arizona", "Cardinals", "#97233F", "#FFB612", "#5A1426"), "ATL": ("Atlanta", "Falcons", "#A71930", "#D0D3D4", "#5E0E1B"),
    "BAL": ("Baltimore", "Ravens", "#241773", "#9E7C0C", "#150D45"), "BUF": ("Buffalo", "Bills", "#00338D", "#C60C30", "#001E54"),
    "CAR": ("Carolina", "Panthers", "#0085CA", "#BFC0BF", "#004E78"), "CHI": ("Chicago", "Bears", "#0B162A", "#C83803", "#05080F"),
    "CIN": ("Cincinnati", "Bengals", "#FB4F14", "#000000", "#8F2A08"), "CLE": ("Cleveland", "Browns", "#311D00", "#FF3C00", "#1A0F00"),
    "DAL": ("Dallas", "Cowboys", "#003594", "#869397", "#001E54"), "DEN": ("Denver", "Broncos", "#FB4F14", "#002244", "#8F2A08"),
    "DET": ("Detroit", "Lions", "#0076B6", "#B0B7BC", "#004166"), "GB": ("Green Bay", "Packers", "#203731", "#FFB612", "#0F1A17"),
    "HOU": ("Houston", "Texans", "#03202F", "#A71930", "#01111A"), "IND": ("Indianapolis", "Colts", "#002C5F", "#A2AAAD", "#001833"),
    "JAX": ("Jacksonville", "Jaguars", "#006778", "#D7A22A", "#003A44"), "KC": ("Kansas City", "Chiefs", "#E31837", "#FFB81C", "#80091C"),
    "LV": ("Las Vegas", "Raiders", "#000000", "#A5ACAF", "#000000"), "LAC": ("Los Angeles", "Chargers", "#0080C6", "#FFC20E", "#004A73"),
    "LA": ("Los Angeles", "Rams", "#003594", "#FFA300", "#001E54"), "MIA": ("Miami", "Dolphins", "#008E97", "#FC4C02", "#005257"),
    "MIN": ("Minnesota", "Vikings", "#4F2683", "#FFC62F", "#2A1250"), "NE": ("New England", "Patriots", "#002244", "#C60C30", "#00142B"),
    "NO": ("New Orleans", "Saints", "#D3BC8D", "#101820", "#6E6248"), "NYG": ("New York", "Giants", "#0B2265", "#A71930", "#06133A"),
    "NYJ": ("New York", "Jets", "#125740", "#FFFFFF", "#0A3125"), "PHI": ("Philadelphia", "Eagles", "#004C54", "#A5ACAF", "#002A2F"),
    "PIT": ("Pittsburgh", "Steelers", "#101820", "#FFB612", "#06090C"), "SF": ("San Francisco", "49ers", "#AA0000", "#B3995D", "#5E0000"),
    "SEA": ("Seattle", "Seahawks", "#002244", "#69BE28", "#00142B"), "TB": ("Tampa Bay", "Buccaneers", "#D50A0A", "#34302B", "#760505"),
    "TEN": ("Tennessee", "Titans", "#0C2340", "#4B92DB", "#061325"), "WAS": ("Washington", "Commanders", "#5A1414", "#FFB612", "#320B0B"),
}


def col(h, a=255):
    h = h.lstrip("#")
    return skia.Color(int(h[0:2], 16), int(h[2:4], 16), int(h[4:6], 16), a)


def lighten(h, k=0.35):
    h = h.lstrip("#")
    r, g, b = (int(h[i:i + 2], 16) for i in (0, 2, 4))
    return "#%02X%02X%02X" % tuple(int(c + (255 - c) * k) for c in (r, g, b))


TC = {t: dict(city=v[0], nick=v[1].upper(), p=v[2], s=v[3], d=v[4], lite=lighten(v[2], 0.45) if t != "NE" else "#E0354F") for t, v in TEAMS.items()}
for t in (HOME, AWAY):          # make sure a dark primary still shows on navy
    if sum(int(TC[t]["p"].lstrip("#")[i:i + 2], 16) for i in (0, 2, 4)) < 120:
        TC[t]["lite"] = lighten(TC[t]["s"], 0.1)
NAVY, PANEL, TILE, LINE, AMB, TXT, SOFT, MUT, GREEN = "#0B1020", "#0E1525", "#0E1525", "#2A3756", "#FFB547", "#ECEFF6", "#C7CFE0", "#9AA6C2", "#7BE495"

# ------------------------------------------------------------------ fonts / images
def tf(name):
    p = FONT_DIR / name
    return skia.Typeface.MakeFromFile(str(p)) if p.exists() else skia.Typeface.MakeDefault()


F = {"bc6": tf("barlow-condensed-600.ttf"), "bc7": tf("barlow-condensed-700.ttf"), "bc8": tf("barlow-condensed-800.ttf"),
     "b5": tf("barlow-500.ttf"), "b6": tf("barlow-600.ttf"), "vt": tf("VT323-Regular.ttf")}


def font(k, size):
    f = skia.Font(F[k], size)
    f.setEdging(skia.Font.Edging.kAntiAlias)
    f.setSubpixel(True)
    return f


LOGO = {}
for t in (HOME, AWAY):
    p = LOGO_DIR / f"{t}.png"
    LOGO[t] = skia.Image.open(str(p)) if (USE_LOGOS and p.exists()) else None


def paint(c, a=255, stroke=None, aa=True):
    p = skia.Paint(AntiAlias=aa, Color=col(c, a) if isinstance(c, str) else c)
    if stroke:
        p.setStyle(skia.Paint.kStroke_Style)
        p.setStrokeWidth(stroke)
        p.setStrokeCap(skia.Paint.kRound_Cap)
    return p


def text(cv, s, x, y, fk, size, c=TXT, align="l", a=255, spacing=0):
    f = font(fk, size)
    s = str(s)
    if spacing:
        wsum = sum(f.measureText(ch) for ch in s) + spacing * (len(s) - 1)
        x0 = x if align == "l" else x - wsum if align == "r" else x - wsum / 2
        p = paint(c, a)
        for ch in s:
            cv.drawString(ch, x0, y, f, p)
            x0 += f.measureText(ch) + spacing
        return wsum
    w = f.measureText(s)
    x0 = x if align == "l" else x - w if align == "r" else x - w / 2
    cv.drawString(s, x0, y, f, paint(c, a))
    return w


def tw(s, fk, size, spacing=0):
    f = font(fk, size)
    return f.measureText(str(s)) + spacing * max(0, len(str(s)) - 1)


def rrect(cv, x, y, w, h, r, c, a=255):
    cv.drawRRect(skia.RRect.MakeRectXY(skia.Rect.MakeXYWH(x, y, w, h), r, r), paint(c, a))


def hgrad(cv, x, y, w, h, c0, c1, r=0):
    p = skia.Paint(AntiAlias=True)
    p.setShader(skia.GradientShader.MakeLinear([(x, y), (x + w, y)], [col(c0), col(c1)]))
    if r:
        cv.drawRRect(skia.RRect.MakeRectXY(skia.Rect.MakeXYWH(x, y, w, h), r, r), p)
    else:
        cv.drawRect(skia.Rect.MakeXYWH(x, y, w, h), p)


def draw_logo(cv, t, x, y, s, a=255):
    img = LOGO.get(t)
    if img is None:
        cv.drawCircle(x + s / 2, y + s / 2, s / 2 - 3, paint(TC[t]["p"], a))
        cv.drawCircle(x + s / 2, y + s / 2, s / 2 - 3, paint(TC[t]["s"], a, stroke=3))
        text(cv, t, x + s / 2, y + s / 2 + s * 0.14, "bc8", s * 0.38, "#FFFFFF", "c", a)
        return
    sc = min(s / img.width(), s / img.height())
    w, h = img.width() * sc, img.height() * sc
    p = skia.Paint(AntiAlias=True)
    p.setAlphaf(a / 255)
    cv.drawImageRect(img, skia.Rect.MakeXYWH(x + (s - w) / 2, y + (s - h) / 2, w, h), skia.SamplingOptions(skia.FilterMode.kLinear), p)


def gridiron_mark(cv, x, y, s, a=255):
    """The Gridiron logo (goalposts over a sim curve), drawn natively."""
    k = s / 212.0
    hs = [18, 34, 58, 90, 124, 150, 124, 90, 58, 34, 18]
    for i, h in enumerate(hs):
        rrect(cv, x + (58 + i * 17 - 44) * k, y + (232 - h - 46) * k, 13 * k, h * k, 2 * k, AMB, int(a * (0.55 + 0.45 * h / 150)))
    p = paint(TXT, a, stroke=9 * k)
    for (x1, y1, x2, y2) in ((150, 252, 150, 214), (84, 214, 216, 214), (84, 214, 84, 58), (216, 214, 216, 58)):
        cv.drawLine(x + (x1 - 44) * k, y + (y1 - 46) * k, x + (x2 - 44) * k, y + (y2 - 46) * k, p)


# ------------------------------------------------------------------ names / text
def pname(pid):
    if not isinstance(pid, str):
        return ""
    if pid.endswith("_QB2"):
        return "Backup QB"
    j = JER.get(pid)
    return j[1] if j else E["names"].get(pid, pid)


def pnum(pid, fallback=""):
    j = JER.get(pid) if isinstance(pid, str) else None
    return str(j[0]) if j else fallback


def ordinal(n):
    return {1: "1ST", 2: "2ND", 3: "3RD", 4: "4TH"}.get(int(n), f"{int(n)}TH")


def spot(off, yl):
    opp = HOME if off == AWAY else AWAY
    yl = int(round(yl))
    return "50" if yl == 50 else (f"{off} {100 - yl}" if yl > 50 else f"{opp} {yl}")


def describe(e):
    k, r, a, y = e["kind"], e["res"], e["actor"], e["yards"] or 0
    qb = pname(QB[e["off"]])
    who = pname(a)
    yy = int(round(y))
    if k == "complete":
        s = f"{qb} pass to {who} for {yy} yards"
    elif k == "incomplete" and r == "INT":
        s = f"{qb} pass intercepted" + (f" (intended for {who})" if who and who != qb else "")
    elif k == "incomplete":
        s = f"{qb} pass incomplete" + (f", intended for {who}" if who and who != qb else " (thrown away)")
    elif k == "run":
        s = f"{who} runs for {yy} yards" if yy >= 0 else f"{who} loses {-yy} yards"
    elif k == "scramble":
        s = f"{qb} scrambles for {yy} yards"
    elif k == "sack":
        s = f"{qb} sacked for a loss of {abs(yy)}"
    elif k == "punt":
        s = "Punt"
    elif "field goal" in k:
        d = k.split("-")[0]
        s = f"{d}-yard field goal is {'GOOD' if r == 'good' else 'NO GOOD'}"
    elif k == "kneel":
        s = f"{qb} takes a knee"
    elif k == "spike":
        s = f"{qb} spikes the ball"
    else:
        s = k
    if r == "TD":
        s += " — TOUCHDOWN"
    elif r in ("FUMBLE", "FUM"):
        s += " — FUMBLE, lost"
    elif r == "DOWNS":
        s += " — turnover on downs"
    elif r == "SAFETY":
        s += " — SAFETY"
    return s


# ------------------------------------------------------------------ timeline
INTRO, OUTRO = 5.0, 26.0
OUT_SCORE, OUT_BOX = 2.0, 12.0          # outro: FINAL banner, then scoring summary (from 2 s), then full box score (from 12 s)
LINEUP = 0.8                       # players walk to their new spots, down & distance marker shows


PRESNAP = 0.65                     # players set, lines + down & distance marker visible before the snap


def play_len(e):
    k = e["kind"]
    if k in ("kneel", "spike"):
        return 1.5
    base = 2.6 if k in ("complete", "incomplete", "sack", "scramble") else 2.3
    if k == "punt" or "field goal" in k:
        base = 2.8
    if e["res"] == "TD" or e["post"] != e["pre"]:
        base += 2.0
    if e["res"] in ("INT", "FUMBLE", "FUM", "DOWNS"):
        base += 1.0
    return base


SEG = []
t = INTRO
for i, e in enumerate(EV):
    if i and EV[i - 1]["q"] != e["q"]:
        SEG.append(dict(type="break", t0=t, t1=t + 2.2, q=e["q"], i=i))
        t += 2.2
    d = play_len(e) + LINEUP + PRESNAP
    SEG.append(dict(type="play", t0=t, t1=t + d, i=i))
    t += d
TOTAL = t + OUTRO

# cumulative stats after each play
def stats_after(i):
    return EV[i + 1]["cum_pre"] if i + 1 < len(EV) else E["final_cum"]


# drives: index of the first play of each drive
DRIVE_START = []
start = 0
for i, e in enumerate(EV):
    if i == 0 or e["off"] != EV[i - 1]["off"]:
        start = i
    DRIVE_START.append(start)


def drive_info(i, done):
    s = DRIVE_START[i]
    plays = (i - s) + (1 if done else 0)
    e0 = EV[s]
    last = EV[i]
    gained = (e0["yl"] - (last["yl"] - (last["yards"] or 0 if done else 0)))
    secs = e0["clock"] - (EV[i + 1]["clock"] if (done and i + 1 < len(EV)) else last["clock"])
    return plays, int(round(gained)), f"{int(max(0, secs) // 60)}:{int(max(0, secs) % 60):02d}"


def game_clock(e):
    q = int(e["q"])
    c = float(e["clock"])
    qs = c - (4 - min(q, 4)) * 900 if q <= 4 else c
    qs = max(0.0, min(900.0, qs))
    return f"{int(qs // 60)}:{int(qs % 60):02d}", q


# ------------------------------------------------------------------ the 3D field (homography)
YD = 10.0                         # field units per yard
FIELD_W = 53.3

def cam_matrix(a_center, off):
    """Perspective matrix mapping absolute field coords (A*YD, v*YD) to the screen, camera behind the offense."""
    near, far = 18.0, 46.0
    d = 1 if off == AWAY else -1          # away drives toward A=100
    a_near, a_far = a_center - d * near, a_center + d * far
    if d > 0:                              # order chosen so the picture is never mirrored (text reads correctly)
        src = [skia.Point(FIELD_W * YD, a_near * YD), skia.Point(0, a_near * YD), skia.Point(0, a_far * YD), skia.Point(FIELD_W * YD, a_far * YD)]
    else:
        src = [skia.Point(0, a_near * YD), skia.Point(FIELD_W * YD, a_near * YD), skia.Point(FIELD_W * YD, a_far * YD), skia.Point(0, a_far * YD)]
    dst = [skia.Point(W / 2 - 860, H + 40), skia.Point(W / 2 + 860, H + 40), skia.Point(W / 2 + 255, 235), skia.Point(W / 2 - 255, 235)]
    m = skia.Matrix()
    m.setPolyToPoly(src, dst)
    return m


def draw_field(cv, m, d=1):
    cv.save()
    cv.concat(m)
    L, R = 0, FIELD_W * YD
    cv.drawRect(skia.Rect.MakeLTRB(-60, -12 * YD, R + 60, 112 * YD), paint("#174527"))
    cv.drawRect(skia.Rect.MakeLTRB(L, -10 * YD, R, 110 * YD), paint("#1E5631"))
    for a in range(0, 100, 10):
        cv.drawRect(skia.Rect.MakeLTRB(L, a * YD, R, (a + 5) * YD), paint("#1B4F2D"))
    for t, a0 in ((AWAY, -10), (HOME, 100)):
        cv.drawRect(skia.Rect.MakeLTRB(L, a0 * YD, R, (a0 + 10) * YD), paint(TC[t]["p"]))
        cv.save()
        cy = (a0 + 5) * YD
        cv.translate(R / 2, cy)
        cv.rotate(180 if d > 0 else 0)            # always readable from the camera
        text(cv, TC[t]["nick"], 0, 28, "bc8", 74, "#FFFFFF", "c", spacing=16)
        cv.restore()
    wl = paint("#FFFFFF", 225, stroke=0.0)
    for a in range(0, 101, 5):
        cv.drawRect(skia.Rect.MakeLTRB(L, a * YD - 1.6, R, a * YD + 1.6), paint("#FFFFFF", 235 if a % 10 == 0 else 150))
    for a in range(1, 100):
        if a % 5:
            for v in (1.0, 22.2, 31.1 - 1.0, FIELD_W - 2.0):
                cv.drawRect(skia.Rect.MakeXYWH(v * YD, a * YD - 0.8, 1.0 * YD, 1.6), paint("#FFFFFF", 150))
    cv.drawRect(skia.Rect.MakeLTRB(L, -10 * YD, R, 110 * YD), paint("#FFFFFF", 255, stroke=3))
    for a in range(10, 100, 10):
        n = str(min(a, 100 - a))
        for v, rot in ((9.0, -90 if d > 0 else 90), (FIELD_W - 9.0, 90 if d > 0 else -90)):
            cv.save()
            cv.translate(v * YD, a * YD)
            cv.rotate(rot)
            text(cv, n, 0, 18, "bc7", 54, "#FFFFFF", "c", 190)
            cv.restore()
    cv.save()
    cv.translate(R / 2, 50 * YD)
    cv.rotate(180 if d > 0 else 0)
    gridiron_mark(cv, -50, -50, 100, 150)
    cv.restore()
    cv.restore()


def project(m, a, v):
    p = m.mapXY(v * YD, a * YD)
    return p.x(), p.y()


def yard_px(m, a, v):
    x0, y0 = project(m, a, v)
    x1, y1 = project(m, a, v + 1)
    return math.hypot(x1 - x0, y1 - y0)


# ------------------------------------------------------------------ formations and animation
def lerp(a, b, t):
    return a + (b - a) * t


def ease(t):
    t = max(0.0, min(1.0, t))
    return t * t * t * (t * (6 * t - 15) + 10)      # smootherstep: no jerk at the start or end


def bez(p0, p1, p2, t):
    return (1 - t) ** 2 * p0 + 2 * (1 - t) * t * p1 + t * t * p2


def _skill_depth():
    """Each team's usual skill group from the sim: top RB by carries, top TE and top 3 WRs by targets."""
    from collections import Counter
    use = {HOME: Counter(), AWAY: Counter()}
    for _e in EV:
        a = _e.get("actor")
        if isinstance(a, str) and a in JER and _e["kind"] in ("run", "complete", "incomplete"):
            use[_e["off"]][a] += 1
    out = {}
    for t, c in use.items():
        by = {"RB": [], "TE": [], "WR": []}
        for pid, _n in c.most_common():
            p = JER[pid][2]
            p = "RB" if p == "FB" else p
            if p in by:
                by[p].append(pid)
        out[t] = by
    return out


DEPTH = _skill_depth()


def short_name(pid):
    n = pname(pid)
    if not n or n == "Backup QB":
        return n.upper()
    parts = n.split()
    if len(parts) < 2:
        return n.upper()
    sfx = {"Jr.", "Jr", "Sr.", "II", "III", "IV", "V"}
    last = " ".join(x for x in parts[1:] if x not in sfx) or parts[-1]
    first = parts[0] if "." in parts[0] else parts[0][0] + "."      # keep "T.J.", "D.K." as they are
    return f"{first} {last}".upper()


def _h(*xs):
    """Stable per-play hash (Python's own hash() changes between processes, so parallel render parts would disagree)."""
    import zlib
    return zlib.crc32("|".join(map(str, xs)).encode())


def _u(*xs):
    return (_h(*xs) % 1000003) / 1000003.0


def _draw(dist_, u):
    """Pick a key from {key: prob} with uniform u."""
    items = sorted(dist_.items())
    tot = sum(v for _, v in items) or 1.0
    acc = 0.0
    for k, v in items:
        acc += v / tot
        if u < acc:
            return k
    return items[-1][0] if items else None


# ---- team tendencies (simcast/tendencies.py): personnel, QB alignment, motion, defensive package, front, shell, blitz
try:
    _season = int(GDIR.name.split("_")[0])
except Exception:
    _season = 2026
_tfp = Path(__file__).resolve().parent / "data" / f"tendencies_{_season}.json"
TEN = json.load(open(_tfp)) if _tfp.exists() else None


def _sit(e):
    d, tg, yl = int(e["down"] or 1), float(e["togo"] or 10), float(e["yl"] or 50)
    if yl <= 3:
        return "goal"
    if yl <= 10:
        return "red"
    if d >= 3 and tg <= 2:
        return "short"
    if d >= 3 and tg >= 7:
        return "long"
    return "normal"


SHELL = {"COVER_0": (0, True), "COVER_1": (1, True), "COVER_2": (2, False), "2_MAN": (2, True), "COVER_3": (1, False),
         "COVER_4": (2, False), "COVER_6": (2, False), "COVER_9": (1, False), "COMBO": (2, False)}
COV_LABEL = {"COVER_0": "COVER 0", "COVER_1": "COVER 1", "COVER_2": "COVER 2", "2_MAN": "2-MAN", "COVER_3": "COVER 3",
             "COVER_4": "QUARTERS", "COVER_6": "COVER 6", "COVER_9": "COVER 9", "COMBO": "COMBO"}


def offense_look(e):
    """(personnel 'RT', QB alignment, motion?) for this snap from the offense's tendencies, consistent with the actor."""
    off, k = e["off"], e["kind"]
    if k in ("kneel", "spike"):
        return ("11" if k == "spike" else "22"), ("shotgun" if k == "spike" else "under"), False
    sit = _sit(e)
    T = (TEN or {}).get("teams", {}).get(off) or {}
    L = (TEN or {}).get("league", {})
    pers = dict(T.get("pers", {}).get(sit) or L.get("pers", {}).get(sit) or {"11": 0.6, "12": 0.25, "21": 0.15})
    pos = JER.get(e["actor"], [None, None, None])[2] if isinstance(e["actor"], str) else None
    def ok(pc):
        r_, t_ = int(pc[0]), int(pc[1])
        w_ = 5 - r_ - t_
        if k in ("complete", "incomplete") and pos == "TE":
            return t_ >= 1
        if k in ("complete", "incomplete") and pos == "WR":
            return w_ >= 1
        if k == "run" and pos in ("RB", "FB"):
            return r_ >= 1
        return w_ >= 0
    pers = {c: v for c, v in pers.items() if ok(c)} or {"11": 1.0}
    pc = _draw(pers, _u("pers", e["i"], off))
    play = "run" if k == "run" else "pass"
    qd = dict(T.get("qb", {}).get(play) or L.get("qb", {}).get(play) or {"shotgun": 0.6, "under": 0.37, "pistol": 0.03})
    if int(pc[0]) + int(pc[1]) >= 3:                 # heavy sets go under center more often
        qd["under"] = qd.get("under", 0) * 1.8
    if int(pc[0]) == 0:                              # empty backfield: always shotgun
        qd = {"shotgun": 1.0}
    if int(pc[0]) == 2:                              # two backs: I-formation or split backs
        qd.pop("pistol", None)
    qb = _draw(qd, _u("qb", e["i"], off))
    mot = _u("mot", e["i"], off) < float(T.get("motion", L.get("motion", 0.55))) and sit not in ("goal",)
    return pc, qb, mot


_FCACHE = {}


def formation(e):
    """Offense and defense in offense-local coords (du forward from the ball, v across), with jersey numbers.
    Built from the two teams' real tendencies: offensive personnel and QB alignment by situation, defensive package
    against that personnel, three- or four-man front, coverage shell, blitz."""
    import copy
    key = e["i"]
    if key in _FCACHE:
        return copy.deepcopy(_FCACHE[key])
    off = e["off"]
    de = HOME if off == AWAY else AWAY
    vb = 26.65
    yl = float(e["yl"] or 50)
    ol = [x[2] for x in LU.get(off, {}).get("ol", [])] + [None] * 5
    qb = QB[off]
    pc, qbal, mot = offense_look(e)
    R_, TE_ = int(pc[0]), int(pc[1])
    W_ = max(0, 5 - R_ - TE_)
    side = 1 if (_h("side", e["i"], off) >> 3) % 2 else -1        # strong (TE) side
    O = [dict(id=f"ol{i}", du=-0.6, v=vb + dv, n=ol[i] or "", role="ol") for i, dv in enumerate((-5.0, -2.5, 0, 2.5, 5.0))]
    qdu = {"under": -1.7, "shotgun": -5.0, "pistol": -3.8}[qbal]
    sk = [("qb", "qb", qdu, 0.0)]
    if R_ == 1:
        sk += [("rb", "rb", -5.3, -2.6 * side)] if qbal == "shotgun" else [("rb", "rb", -6.8 if qbal == "pistol" else -7.0, 0.0)]
    elif R_ == 2:
        if qbal == "under":
            sk += [("fb", "rb", -4.3, 0.0), ("rb", "rb", -7.3, 0.0)]
        else:
            sk += [("rb", "rb", -5.3, -2.6), ("fb", "rb", -5.3, 2.6)]
    te_spots = [(-1.2, 7.6 * side), (-1.2, -7.6 * side), (-2.2, 9.4 * side)]
    if TE_ >= 2 and _u("wing", e["i"]) < 0.5:
        te_spots[1] = (-2.2, 9.4 * side)
        te_spots[2] = (-1.2, -7.6 * side)
    for j in range(TE_):
        sk.append((("te", "te2", "te3")[j], "te", te_spots[j][0], te_spots[j][1]))
    trips = W_ == 3 and _u("trips", e["i"]) < 0.3
    if W_ == 1:
        wr = [(-1.0, -18.0 * side)]
    elif W_ == 2:
        wr = [(-1.0, -18.5 * side), (-1.0, 18.5 * side)]
    elif W_ == 3:
        wr = [(-1.0, 19.6 * side), (-1.5, 11.0 * side), (-1.5, 15.3 * side)] if trips else [(-1.0, -19.6 * side), (-1.5, 12.0 * side), (-1.0, 19.6 * side)]
    elif W_ >= 4:
        wr = [(-1.0, -19.6 * side), (-1.5, 12.0 * side), (-1.0, 19.6 * side), (-1.5, -12.5 * side)]
    else:
        wr = []
    for j, (du, dv) in enumerate(wr):
        sk.append((f"wr{j + 1}", "wr", du, dv))
    if R_ == 0:   # empty: the lone back flexes out as a receiver
        pass
    for sid, role, du, dv in sk:
        O.append(dict(id=sid, du=du, v=min(FIELD_W - 2.0, max(2.0, vb + dv)), n="", role=role))
    # ---- who is where: usual skill group, the real ball-carrier / target in his spot
    a = e["actor"]
    pos = JER.get(a, [None, None, None])[2] if isinstance(a, str) else None
    dep = DEPTH.get(off, {})
    rbs, tes, wrs = (dep.get("RB", []) + [None] * 2), (dep.get("TE", []) + [None] * 3), (dep.get("WR", []) + [None] * 4)
    ids = [p["id"] for p in O]
    fill = {"qb": qb, "rb": rbs[0], "fb": rbs[1], "te": tes[0], "te2": tes[1], "te3": tes[2], "wr1": wrs[0], "wr2": wrs[1], "wr3": wrs[2], "wr4": wrs[3]}
    fill = {k_: v_ for k_, v_ in fill.items() if k_ in ids}
    # spots the sim's usage group doesn't cover (a 3rd tight end, a 4th receiver): real players from this team's roster
    used = {v_ for v_ in fill.values() if v_}
    want = {"rb": "RB", "fb": "RB", "te": "TE", "te2": "TE", "te3": "TE", "wr1": "WR", "wr2": "WR", "wr3": "WR", "wr4": "WR"}
    for k_ in sorted(fill):
        if fill[k_] is None and k_ in want:
            pool = sorted((pid_ for pid_, j_ in JER.items() if len(j_) > 3 and j_[3] == off and j_[2] in (want[k_], "FB" if want[k_] == "RB" else "")
                           and pid_ not in used), key=lambda x: str(JER[x][0]))
            if pool:
                fill[k_] = pool[_h("fill", e["i"], k_) % len(pool)] if False else pool[0]
                used.add(fill[k_])
    slot = None
    if isinstance(a, str) and a != qb and e["kind"] in ("run", "complete", "incomplete"):
        cand = [k_ for k_, v_ in fill.items() if v_ == a]
        if cand:
            slot = cand[0]
        else:
            grp = {"RB": ["rb", "fb"], "FB": ["fb", "rb"], "TE": ["te", "te2", "te3"]}.get(pos, ["wr1", "wr2", "wr3", "wr4"])
            grp = [g for g in grp if g in fill] or (["rb"] if e["kind"] == "run" and "rb" in fill else [g for g in fill if g != "qb"])
            slot = grp[_h("s", e["i"]) % len(grp)] if grp else None
            if slot:
                fill[slot] = a
    for p in O:
        pid = fill.get(p["id"])
        if p["role"] != "ol":
            dflt = {"te": "87", "te2": "85", "te3": "84", "rb": "33", "fb": "44", "wr1": "11", "wr2": "15", "wr3": "18", "wr4": "17"}.get(p["id"], "")
            p["n"] = pnum(pid, dflt) if pid and p["id"] != "qb" else (pnum(qb, "QB") if p["id"] == "qb" else dflt)
            if pid:
                p["name"] = "BACKUP QB" if str(pid).endswith("_QB2") else short_name(pid)
    # pre-snap motion: a slot receiver or TE starts wider and comes in (shown in the set phase)
    mover = None
    if mot:
        cands = [p for p in O if p["role"] in ("wr", "te") and p["id"] != slot] or [p for p in O if p["role"] in ("wr", "te")]
        if cands:
            mover = cands[_h("mv", e["i"]) % len(cands)]
            dirn = 1 if mover["v"] > vb else -1
            mover["m0"] = min(FIELD_W - 2.0, max(2.0, mover["v"] + dirn * 6.0))
    # ---- defense: package vs this personnel, front, shell, blitz
    T = (TEN or {}).get("teams", {}).get(de) or {}
    L = (TEN or {}).get("league", {})
    pk = dict(L.get("dpkg_vs", {}).get(pc) or {"base": 0.3, "nickel": 0.6, "dime": 0.1})
    for k_, m_ in (T.get("dpkg_shift") or {}).items():
        if k_ in pk:
            pk[k_] *= m_
    pkg = _draw(pk, _u("pkg", e["i"], de))
    if yl <= 3:
        pkg = "goal"
    n_db = {"base": 4, "nickel": 5, "dime": 6, "goal": 3}[pkg]
    front = 3 if _u("front", e["i"], de) < float(T.get("front3", L.get("front", 0.3))) else 4
    if pkg == "goal":
        front = 5 if _u("gl", e["i"]) < 0.5 else 4
    n_dl = front
    n_lb = 11 - n_dl - n_db
    sit = _sit(e)
    cv = dict(T.get("coverage", {}).get(sit) or L.get("coverage", {}).get(sit) or {"COVER_3": 0.4, "COVER_1": 0.3, "COVER_2": 0.3})
    shell = _draw(cv, _u("cov", e["i"], de))
    deep, man = SHELL.get(shell, (1, False))
    if goal_ := (yl <= 8):
        deep = min(deep, 1)
    blitz = e["kind"] not in ("run", "punt", "kneel", "spike") and "field goal" not in e["kind"] and \
        (_u("blz", e["i"], de) < float(T.get("blitz", L.get("blitz", 0.32))) or shell == "COVER_0")
    te_side = side
    dlv = {3: (-4.4, 0.0, 4.4), 4: (-6.3, -2.2, 2.2, 6.3), 5: (-7.0, -3.5, 0.0, 3.5, 7.0)}[n_dl]
    D = [dict(id=f"dl{i}", du=1.0, v=vb + dv + 0.6 * te_side, role="dl") for i, dv in enumerate(dlv)]
    recv = [p for p in O if p["role"] in ("wr", "te")] + [p for p in O if p["role"] == "rb" and R_ == 0]
    left = sorted([p for p in recv if p["v"] < vb - 9.0], key=lambda p: p["v"])
    right = sorted([p for p in recv if p["v"] > vb + 9.0], key=lambda p: -p["v"])
    press = man and _u("press", e["i"]) < 0.6
    goal = yl <= 8
    cdu = 1.5 if press or goal else (7.5 if shell == "COVER_4" else 6.0)
    dbs = []
    for grp_, sgn in ((left, -1), (right, 1)):
        if grp_:
            dbs.append(dict(id=f"cb{len(dbs)}", du=cdu, v=grp_[0]["v"] - 0.8 * sgn, role="cb", man=grp_[0]["id"]))
        else:
            dbs.append(dict(id=f"cb{len(dbs)}", du=6.0, v=vb + 12.0 * sgn, role="cb", man=None))
    slots = left[1:] + right[1:]
    for j in range(n_db - 2 - (2 if n_db >= 4 else 0)):          # nickel / dime backs over the slots
        if j < len(slots):
            sp = slots[j]
            dbs.append(dict(id=f"nb{j}", du=4.5 if not goal else 1.5, v=sp["v"] + (0.8 if sp["v"] < vb else -0.8), role="cb", man=sp["id"]))
        else:
            dbs.append(dict(id=f"nb{j}", du=9.0, v=vb + (6 if j % 2 else -6), role="cb", man=None))
    sdu = min(12.5, yl + 8) if not goal else max(3.0, min(6, yl + 2))
    n_s = 2 if n_db >= 4 else max(0, n_db - 2)
    rob = (slots[len(dbs) - 2:] or [p for p in O if p["role"] == "te"] or [None])[0]
    saf = []
    if n_s >= 2:
        if deep == 2:
            saf = [dict(id="s0", du=sdu, v=vb - 9.5, role="s", man=None), dict(id="s1", du=sdu, v=vb + 9.5, role="s", man=None)]
        elif deep == 1:
            saf = [dict(id="s0", du=sdu + 1.5, v=vb + (_h("fs", e["i"]) % 5 - 2), role="s", man=None),
                   dict(id="s1", du=min(7.0, sdu), v=(rob["v"] - (1.0 if rob["v"] > vb else -1.0)) if rob else vb + 6 * te_side,
                        role="s", man=(rob["id"] if (rob and man) else None))]
        else:   # cover 0: both safeties come down
            saf = [dict(id="s0", du=5.0, v=vb - 5.5, role="s", man=None), dict(id="s1", du=5.0, v=vb + 5.5, role="s", man=None)]
    lbv = {0: [], 1: [0.0], 2: [-3.8, 3.8], 3: [-5.0, 0.0, 5.0], 4: [-6.0, -2.0, 2.0, 6.0]}.get(n_lb, [-3.8, 3.8])
    lbs = [dict(id=f"lb{i}", du=4.6 if not goal else 2.5, v=vb + dv + 1.2 * te_side, role="lb", man=None) for i, dv in enumerate(lbv)]
    if n_dl == 3 and len(lbs) >= 3:                     # 3-4 looks: the outside linebackers stand up on the edges
        lbs[0].update(du=1.3, v=vb - 8.6 + 0.6 * te_side, edge=True)
        lbs[-1].update(du=1.3, v=vb + 8.6 + 0.6 * te_side, edge=True)
    D += dbs + saf + lbs
    # backs and unassigned tight ends belong to the linebackers / safeties in man
    taken = {d.get("man") for d in D}
    free = [p for p in O if p["role"] in ("te", "rb") and p["id"] not in taken]
    for d_, p in zip([d for d in D if d["role"] == "lb"], free):
        d_["man"] = p["id"]
    if not man:                                          # zone: nobody trails a receiver all the way
        for d_ in D:
            if d_["role"] in ("lb", "s"):
                d_["zone"] = True
    if blitz:                                            # one extra rusher: a linebacker (or the nickel / box safety)
        bl = [d for d in D if d["role"] == "lb"] or [d for d in D if d["role"] == "s"]
        if bl:
            b_ = bl[_h("bl", e["i"]) % len(bl)]
            b_["blitz"] = True
            b_["man"] = None
    # numbers: real defenders by role where the lineup file has them
    real = {}
    for nm, ps, num in LU.get(de, {}).get("def", []):
        real.setdefault({"CB": "cb", "S": "s", "LB": "lb"}.get(ps, "dl"), []).append(num)
    nums = ["91", "95", "99", "93", "97", "54", "52", "50", "24", "21", "26", "23", "31", "33"]
    for k_, p in enumerate(D):
        pool = real.get(p["role"], [])
        p["n"] = str(pool.pop(0)) if pool else nums[k_ % len(nums)]
    for p in D:
        if p["du"] > yl + 9.5:
            p["du"] = yl + 9.5
    look = {"pers": pc, "qb": qbal, "pkg": pkg, "front": n_dl, "shell": shell, "blitz": blitz, "motion": mover["id"] if mover else None}
    _FCACHE[key] = (O, D, slot, look)
    return copy.deepcopy(_FCACHE[key])


# route tree: waypoints (du forward, dv toward the middle of the field) from the receiver's alignment
ROUTES = {
    "go": [(0, 0), (7, 0), (24, -1.0)], "post": [(0, 0), (11, 0), (22, 7)], "corner": [(0, 0), (11, 0), (19, -6)],
    "slant": [(0, 0), (2, 0), (10, 7)], "out": [(0, 0), (8, 0), (8.5, -6)], "dig": [(0, 0), (12, 0), (12.5, 10)],
    "curl": [(0, 0), (11, 0), (9, 1.5)], "comeback": [(0, 0), (14, 0), (12, -3)], "seam": [(0, 0), (20, 1)],
    "flat": [(0, 0), (1.5, -3), (3, -9)], "drag": [(0, 0), (3, 2), (5, 16)], "check": [(0, 0), (-0.5, -2), (2.5, -7)],
}
ROUTE_SETS = {"wr": ["go", "post", "corner", "slant", "out", "dig", "curl", "comeback"], "te": ["seam", "flat", "out", "curl", "dig", "drag"],
              "rb": ["check", "flat", "block", "block"]}


def route_at(p0, name, u, vb=26.65):
    """Receiver position at route progress u (0..1, keeps going a little past 1)."""
    pts = ROUTES[name]
    inside = 1.0 if p0[1] < vb else -1.0
    segs = [math.hypot(pts[j + 1][0] - pts[j][0], pts[j + 1][1] - pts[j][1]) for j in range(len(pts) - 1)]
    L = sum(segs) or 1.0
    dist = u * L
    for j, sl in enumerate(segs):
        if dist <= sl or j == len(segs) - 1:
            f = dist / sl if sl else 0
            du = pts[j][0] + (pts[j + 1][0] - pts[j][0]) * f
            dv = pts[j][1] + (pts[j + 1][1] - pts[j][1]) * f
            return p0[0] + du, min(FIELD_W - 1.5, max(1.5, p0[1] + dv * inside))
        dist -= sl


def play_positions(e, t, pre=1.0):
    """Return (offense, defense, ball (du, v, height), ball_visible) at play progress t in [0,1].
    pre: pre-snap motion progress (0 = motion man at his starting spot, 1 = set)."""
    O, D, slot, look = formation(e)
    for p in O:
        if "m0" in p:
            p["v"] = lerp(p["m0"], p["v"], ease(max(0.0, min(1.0, pre))))
    k, r, y = e["kind"], e["res"], float(e["yards"] or 0)
    vb = 26.65
    ball = [0.0, vb, 0.0]
    snap = 0.12
    tt = max(0.0, (t - snap) / (1 - snap))
    def mv(p, du, v, a=0.0, b=1.0):
        s = ease((tt - a) / max(1e-6, b - a))
        p["du"], p["v"] = lerp(p["du"], du, s), lerp(p["v"], v, s)
    byid = {p["id"]: p for p in O + D}
    qb = byid["qb"]
    for p in O:
        p["hi"] = False
    if t < snap:
        return O, D, ball, True
    for d_ in D:                                        # the blitzer heads for the quarterback
        if d_.get("blitz") and k not in ("run", "kneel", "spike"):
            mv(d_, -5.5, vb + (1.5 if d_["v"] > vb else -1.5), 0.0, 0.45)
            d_["_set"] = True
    if slot in byid and (k == "run" and tt > 0.12 or k in ("complete", "incomplete") and tt > 0.62):
        byid[slot]["hi"] = True
    for p in O:
        if p["role"] == "ol":
            mv(p, p["du"] + (1.2 if k == "run" else -1.2), p["v"], 0, 0.5)
    for p in D:
        if p["role"] == "dl":
            mv(p, p["du"] - (0.5 if k == "run" else 2.5), p["v"], 0, 0.5)
    end_v = vb
    if k in ("run", "scramble", "kneel", "spike"):
        car = qb if (k != "run" or e["actor"] == QB[e["off"]]) else byid[slot or "rb"]
        if k == "run":
            mv(qb, -5.5, vb + 1.0, 0, 0.25)
        if k in ("kneel", "spike"):
            mv(qb, -1.0, vb, 0, 0.3)
            ball = [qb["du"], qb["v"], 0.6]
            return O, D, ball, True
        lane = vb + (3.5 if (int(e["i"]) % 2) else -3.5) + (0 if k == "run" else 4)
        u = ease(tt)
        du0, v0 = car["du"], car["v"]
        car["du"] = bez(du0, 0.8, y, u)
        car["v"] = bez(v0, lane, lane + (2.5 if y > 8 else 0.8), u)
        ball = [car["du"], car["v"], 1.0]
        pursue(O, D, car, ball, tt, 0.15)
        return O, D, ball, True
    if k == "sack":
        mv(qb, -7.0, vb, 0, 0.35)
        if tt > 0.35:
            s = ease((tt - 0.35) / 0.4)
            qb["du"] = lerp(-7.0, y, s)
        rusher = byid["dl1"]
        mv(rusher, y + 0.4, vb + 0.6, 0.1, 0.75)
        ball = [qb["du"], qb["v"], 1.0]
        return O, D, ball, True
    if k in ("complete", "incomplete"):
        rec = byid[slot] if slot in byid else byid["wr1"]
        mv(qb, -7.0, vb, 0, 0.3)
        catch_du = max(1.0, y * 0.75) if k == "complete" else max(6.0, abs(y) or 12.0)
        catch_v = lerp(rec["v"], vb + (rec["v"] - vb) * 0.55, 0.5)
        throw, arrive = 0.30, 0.70
        s_route = ease(tt / arrive)
        r0du, r0v = rec["du"], rec["v"]
        rec["du"], rec["v"] = bez(r0du, catch_du * 0.75, catch_du, s_route), bez(r0v, r0v, catch_v, s_route)
        # every other eligible runs his own route (or a back stays in to block) so the target isn't given away
        ur = min(1.15, tt / 0.78)
        routes = {}
        for p in O:
            if p is rec or p["role"] not in ("wr", "te", "rb"):
                continue
            opts = ROUTE_SETS[p["role"]]
            rn = opts[_h("r", e["i"], p["id"]) % len(opts)]
            if rn == "block":
                mv(p, p["du"] - 1.5, p["v"] + (1.5 if p["v"] < vb else -1.5), 0, 0.3)
                continue
            p0 = (p["du"], p["v"])
            routes[p["id"]] = (p0, rn)
            p["_route"] = True
            p["du"], p["v"] = route_at(p0, rn, ease(min(1.0, ur)) if ur < 1 else 1 + (ur - 1) * 0.3)
        # man coverage: each defender trails his receiver; safeties sink and drift to the deepest route
        for d_ in D:
            m_ = byid.get(d_.get("man") or "")
            if m_ is None or m_ is rec:
                continue
            cs = ease(min(1.0, tt / 0.35))
            d_["du"] = lerp(d_["du"], m_["du"] + (1.3 if not d_.get("zone") and look.get("shell") not in ("COVER_2", "COVER_3", "COVER_4", "COVER_6", "COVER_9") else 3.2), cs)
            d_["v"] = lerp(d_["v"], m_["v"] + (0.9 if m_["v"] < vb else -0.9), cs)
            d_["_set"] = True
        deep = max([p for p in O if p["role"] in ("wr", "te")] or [rec], key=lambda p: p["du"])
        for d_ in D:
            if d_["role"] == "s" and not d_.get("_set"):
                d_["du"] = lerp(d_["du"], max(d_["du"] + 3, deep["du"] + 4), ease(min(1, tt / 0.7)) * 0.8)
                d_["v"] = lerp(d_["v"], (d_["v"] + deep["v"]) / 2, ease(min(1, tt / 0.7)) * 0.6)
            if d_["role"] == "lb" and not d_.get("_set"):
                mv(d_, d_["du"] + 3.5, d_["v"] + (2 if d_["v"] < vb else -2), 0, 0.5)
        mine = next((d_ for d_ in D if d_.get("man") == rec["id"]), None)
        cover = mine or min((p for p in D if p["role"] in ("cb", "s", "lb")), key=lambda p: abs(p["v"] - rec["v"]) + abs(p["du"] - catch_du))
        cover["_set"] = False
        cover["du"], cover["v"] = lerp(cover["du"], catch_du + 1.2, s_route), lerp(cover["v"], catch_v + 1.0, s_route)
        if tt < throw:
            ball = [qb["du"], qb["v"], 1.8]
        elif tt < arrive:
            s = (tt - throw) / (arrive - throw)
            dist = math.hypot(catch_du - (-7.0), catch_v - vb)
            ball = [lerp(-7.0, catch_du, s), lerp(vb, catch_v, s), 1.8 + math.sin(math.pi * s) * max(3.0, dist * 0.22)]
        else:
            s = ease((tt - arrive) / (1 - arrive))
            if k == "complete" and r != "INT":
                rec["du"] = lerp(catch_du, y, s)
                rec["v"] = lerp(catch_v, catch_v + (1.5 if y > catch_du + 3 else 0), s)
                ball = [rec["du"], rec["v"], 1.0]
                cover["du"], cover["v"] = lerp(cover["du"], y + 0.6, s), lerp(cover["v"], rec["v"] + 0.8, s)
            elif r == "INT":
                cover["du"] = lerp(catch_du + 1.2, catch_du - 6, s)
                ball = [cover["du"], cover["v"], 1.0]
            else:
                ball = [lerp(catch_du, catch_du + 3, s), catch_v + 0.8, max(0.0, 1.5 * (1 - s))]
        cover["_set"] = True
        if k == "complete" and r != "INT":
            pursue(O, D, rec, ball, tt, 0.45)
        else:
            pass
        return O, D, ball, True
    if k == "punt":
        mv(qb, -14.0, vb, 0, 0.2)
        dist = 42.0
        if tt < 0.25:
            ball = [lerp(0, -14, tt / 0.25), vb, 1.0]
        else:
            s = (tt - 0.25) / 0.75
            ball = [lerp(-14, -14 + dist, s), vb, 1.5 + math.sin(math.pi * min(1, s)) * 18]
        for p in D:
            mv(p, p["du"] + 25, p["v"], 0.2, 1)
        return O, D, ball, True
    if "field goal" in k:
        mv(qb, -7.0, vb, 0, 0.15)
        goal = float(e["yl"]) + 10.0
        if tt < 0.25:
            ball = [-7.0, vb, 0.3]
        else:
            s = (tt - 0.25) / 0.75
            miss = 0 if r == "good" else 4.5
            ball = [lerp(-7.0, goal + 2, s), lerp(vb, vb + miss, s), 0.3 + math.sin(math.pi * min(1, s) * 0.8) * 14 + s * 4]
        return O, D, ball, True
    return O, D, ball, True


def pursue(O, D, carrier, ball, tt, start=0.35):
    """Defenders flow to the ball carrier, other offensive players keep running/blocking downfield."""
    if carrier is None:
        return
    s = ease((tt - start) / (1 - start)) if tt > start else 0.0
    if s <= 0:
        return
    for k, p in enumerate(D):
        if p is carrier or (p.get("_set") and p.get("man") is None):
            continue
        lag = {"dl": 2.5, "lb": 1.6, "cb": 1.2, "nb": 1.2, "s": 1.0}.get(p["role"], 1.5)
        side = ((k % 5) - 2) * 1.6
        tdu = ball[0] + (lag if p["du"] > ball[0] else -lag * 0.6)
        tv = ball[1] + side
        reach = min(1.0, 9.0 / max(1.0, math.hypot(tdu - p["du"], tv - p["v"])))   # ~9 yards of travel at most
        p["du"], p["v"] = lerp(p["du"], tdu, s * 0.85 * reach), lerp(p["v"], tv, s * 0.7 * reach)
    for p in O:
        if p is carrier or p["role"] in ("qb",) or p.get("_route"):
            continue
        fwd = 7.0 if p["role"] in ("wr", "te") else 2.0
        p["du"] = p["du"] + fwd * s


def snap_ball(ball, tt, vb=26.65):
    if tt < 0.12:
        s = ease(tt / 0.12)
        return [lerp(0.0, ball[0], s), lerp(vb, ball[1], s), lerp(0.3, ball[2], s)]
    return ball


def to_abs(e, du, v):
    """Offense-local (du from the ball, v) -> absolute field A (yards from AWAY goal line), v."""
    a_ball = (100 - e["yl"]) if e["off"] == AWAY else e["yl"]
    d = 1 if e["off"] == AWAY else -1
    vv = v if d > 0 else FIELD_W - v
    return a_ball + d * du, vv


def abs_players(e, O, D):
    de = HOME if e["off"] == AWAY else AWAY
    out = []
    for p in O:
        a, v = to_abs(e, p["du"], p["v"])
        out.append(dict(id="o_" + p["id"], a=a, v=v, team=e["off"], n=p["n"], hi=p.get("hi"), name=p.get("name"), pk=id(e)))
    for p in D:
        a, v = to_abs(e, p["du"], p["v"])
        out.append(dict(id="d_" + p["id"], a=a, v=v, team=de, n=p["n"], hi=False))
    return out


TAG_SIDE = {}


def draw_players(cv, m, plist, ball):
    pts = []
    for q in plist:
        x, y = project(m, q["a"], q["v"])
        pts.append((y, x, yard_px(m, q["a"], q["v"]), q))
    pts.sort(key=lambda z: z[0])
    for y, x, s, q in pts:
        t = q["team"]
        r = max(12.0, s * 1.05)
        cv.drawOval(skia.Rect.MakeXYWH(x - r, y + r * 0.35, 2 * r, r * 0.7), paint("#000000", 80))
        cv.drawCircle(x, y, r, paint(TC[t]["p"]))
        cv.drawCircle(x, y, r, paint(AMB if q.get("hi") else TC[t]["s"], 255, stroke=max(2.5, r * 0.16)))
        if q["n"]:
            text(cv, q["n"], x, y + r * 0.36, "bc8", r * 1.02, "#FFFFFF", "c")
    # name tags for the offense's skill players (QB, RB, TE, WRs), drawn last so nothing covers them
    placed = []
    for y, x, s, q in pts:
        nm = q.get("name")
        if not nm:
            continue
        r = max(12.0, s * 1.05)
        fs = max(15.0, min(24.0, r * 0.78))
        f = font("bc7", fs)
        tw = f.measureText(nm) + fs * 0.9
        th = fs * 1.25 + 4
        above, below = y - r - fs * 0.55 - 6, y + r + fs * 0.75 + 6
        ty = above
        key = (q.get("pk"), q["id"])
        cands = (above, below, above - th, below + th, above - 2 * th)
        if key in TAG_SIDE:                       # keep a tag on the same side for the whole play (no flicker)
            cands = (cands[TAG_SIDE[key]],)
        for ci, cand in enumerate(cands):
            box = (x - tw / 2 - 3, cand - fs * 0.62, x + tw / 2 + 3, cand - fs * 0.62 + th)
            if not any(box[0] < b[2] and box[2] > b[0] and box[1] < b[3] and box[3] > b[1] for b in placed):
                ty = cand
                TAG_SIDE.setdefault(key, ci)
                break
        else:
            TAG_SIDE.setdefault(key, 0)
            ty = cands[0]
        placed.append((x - tw / 2 - 3, ty - fs * 0.62, x + tw / 2 + 3, ty - fs * 0.62 + th))
        c = TC[q["team"]]
        rrect(cv, x - tw / 2, ty - fs * 0.62, tw, fs * 1.25, fs * 0.3, NAVY, 215)
        cv.drawRect(skia.Rect.MakeXYWH(x - tw / 2, ty + fs * 0.55, tw, 3), paint(AMB if q.get("hi") else (c["s"] if c["s"] != "#000000" else SOFT)))
        text(cv, nm, x, ty + fs * 0.36, "bc7", fs, AMB if q.get("hi") else "#FFFFFF", "c", spacing=0.5)
    a, v, hgt = ball
    x, y = project(m, a, v)
    s = yard_px(m, a, v)
    h = hgt * s * 0.9
    cv.drawOval(skia.Rect.MakeXYWH(x - s * 0.5, y - s * 0.12, s, s * 0.24), paint("#000000", 90))
    bw = max(16.0, s * 1.0)
    cv.save()
    cv.translate(x, y - h)
    cv.rotate(-20)
    cv.drawOval(skia.Rect.MakeXYWH(-bw / 2, -bw * 0.3, bw, bw * 0.6), paint("#8B4A2B"))
    cv.drawOval(skia.Rect.MakeXYWH(-bw / 2, -bw * 0.3, bw, bw * 0.6), paint("#FFFFFF", 230, stroke=2))
    cv.drawLine(-bw * 0.18, 0, bw * 0.18, 0, paint("#FFFFFF", 255, stroke=2))
    cv.restore()


def trail_points(e, prog, n=36):
    """Ball path (ground point + height) and the target receiver's route, sampled from the snap to `prog`."""
    if prog <= 0.13:
        return [], []
    O, D, slot, _lk = formation(e)
    ball, route = [], []
    for k in range(n + 1):
        p = 0.13 + (prog - 0.13) * k / n
        O2, D2, b, _ = play_positions(e, p, 1.0)
        tt = max(0.0, (p - 0.12) / 0.88)
        if e["kind"] not in ("punt",) and "field goal" not in e["kind"]:
            b = snap_ball(b, tt)
        a, v = to_abs(e, b[0], b[1])
        ball.append((a, v, b[2]))
        if slot and e["kind"] in ("complete", "incomplete") and slot in {q["id"] for q in O2}:
            rp = next(q for q in O2 if q["id"] == slot)
            ra, rv = to_abs(e, rp["du"], rp["v"])
            route.append((ra, rv, tt))
    return ball, route


def draw_trails(cv, m, e, prog, alpha):
    if alpha <= 0 or e["kind"] in ("kneel", "spike"):
        return
    ball, route = trail_points(e, prog)
    if len(ball) < 2:
        return
    a = int(255 * alpha)
    c = TC[e["off"]]
    ground = c["s"] if c["s"] not in ("#000000", "#101820", "#34302B") else AMB
    air_kind = e["kind"] in ("complete", "incomplete", "punt") or "field goal" in e["kind"]
    # receiver route (before the catch): thin white dashes on the grass
    if route and route[-1][2] >= 0.70:
        pts = [project(m, ra, rv) for ra, rv, tt in route if tt <= 0.70]
        if len(pts) > 1:
            p = paint("#FFFFFF", int(a * 0.75), stroke=3)
            p.setPathEffect(skia.DashPathEffect.Make([10, 9], 0))
            path = skia.Path()
            path.moveTo(*pts[0])
            for q in pts[1:]:
                path.lineTo(*q)
            cv.drawPath(path, p)
    # ball path: amber dashed while in the air (lifted by its height), solid team color on the ground
    seg_air, seg_gnd = skia.Path(), skia.Path()
    prev = None
    for (ba, bv, h) in ball:
        x, y = project(m, ba, bv)
        s_ = yard_px(m, ba, bv)
        in_air = air_kind and h > 1.25
        pt = (x, y - h * s_ * 0.9) if in_air else (x, y)
        if prev is not None:
            path = seg_air if (in_air or prev[2]) else seg_gnd
            path.moveTo(prev[0], prev[1])
            path.lineTo(*pt)
        prev = (pt[0], pt[1], in_air)
    glow = paint("#000000", int(a * 0.35), stroke=10)
    cv.drawPath(seg_gnd, glow)
    cv.drawPath(seg_gnd, paint(ground, a, stroke=6))
    pa = paint(AMB, a, stroke=5)
    pa.setPathEffect(skia.DashPathEffect.Make([16, 10], 0))
    cv.drawPath(seg_air, paint("#000000", int(a * 0.3), stroke=9))
    cv.drawPath(seg_air, pa)


def draw_down_marker(cv, m, e, a_los, alpha, dock=0.0):
    if alpha <= 0 or e["kind"] in ("kneel",):
        return
    dd = "1ST & GOAL" if e["togo"] >= e["yl"] - 0.5 and e["yl"] <= 10 else f"{ordinal(e['down'])} & {int(round(e['togo']))}"
    if e["kind"] == "punt":
        dd = "PUNT"
    elif "field goal" in e["kind"]:
        dd = f"{e['kind'].split('-')[0]}-YD FG TRY"
    d = 1 if e["off"] == AWAY else -1
    x, y = project(m, a_los - d * 9.5, FIELD_W / 2)        # just behind the backfield, below the play
    a = int(255 * alpha)
    c = TC[e["off"]]
    w = tw(dd, "bc8", 44, 3) + 56
    yy = min(y + 30, H - 190)
    k = ease(dock)                                   # at the snap it glides up under the scorebug
    x, yy = lerp(x, W / 2, k), lerp(yy, 228, k)
    sc_ = lerp(1.0, 0.72, k)
    cv.save()
    cv.translate(x, yy)
    cv.scale(sc_, sc_)
    rrect(cv, -w / 2, -44, w, 62, 12, NAVY, int(a * 0.92))
    cv.drawRect(skia.Rect.MakeXYWH(-w / 2, 12, w, 6), paint(c["s"] if c["s"] not in ("#000000",) else AMB, a))
    text(cv, dd, 0, 3, "bc8", 44, "#FFFFFF", "c", a, spacing=3)
    if k < 0.5:
        text(cv, spot(e["off"], e["yl"]), 0, 42, "bc7", 20, SOFT, "c", int(a * (1 - 2 * k)), spacing=2)
    # the matchup look, from the teams' tendencies: offense personnel + alignment vs the defensive package and front
    if e["kind"] not in ("punt", "kneel", "spike") and "field goal" not in e["kind"]:
        look = formation(e)[3]
        de = HOME if e["off"] == AWAY else AWAY
        qbn = {"shotgun": "SHOTGUN", "under": "UNDER CENTER", "pistol": "PISTOL"}[look["qb"]]
        pk = {"base": "BASE", "nickel": "NICKEL", "dime": "DIME", "goal": "GOAL LINE"}[look["pkg"]]
        lt = f"{e['off']} {look['pers']} PERS · {qbn}{' · MOTION' if look['motion'] else ''}"
        rt = f"{de} {pk}" + (" 3-4" if look["pkg"] == "base" and look["front"] == 3 else " 4-3" if look["pkg"] == "base" else "")
        la = int(a * max(0.0, 1 - 2 * k))
        if la > 0:
            wl, wr_ = tw(lt, "bc7", 18, 1.5) + 24, tw(rt, "bc7", 18, 1.5) + 24
            y0 = -86                                   # above the down-and-distance box (never under the play card)
            rrect(cv, -wl - 6, y0, wl, 30, 8, "#0E1525", int(la * 0.9))
            text(cv, lt, -wl / 2 - 6, y0 + 21, "bc7", 18, TC[e["off"]]["lite"] if TC[e["off"]].get("lite") else SOFT, "c", la, spacing=1.5)
            rrect(cv, 6, y0, wr_, 30, 8, "#0E1525", int(la * 0.9))
            text(cv, rt, 6 + wr_ / 2, y0 + 21, "bc7", 18, TC[de]["lite"] if TC[de].get("lite") else SOFT, "c", la, spacing=1.5)
        if look["blitz"] and k > 0.3:                  # after the snap: the blitz call shows next to the docked marker
            ba = int(a * min(1.0, (k - 0.3) / 0.4))
            text_w = tw("BLITZ", "bc8", 30, 3) + 28
            rrect(cv, w / 2 + 12, -38, text_w, 50, 10, AMB, ba)
            text(cv, "BLITZ", w / 2 + 12 + text_w / 2, -4, "bc8", 30, NAVY, "c", ba, spacing=3)
    cv.restore()


def draw_lines(cv, m, e, a_los, alpha=1.0):
    for a, c, wdt in ((a_los, "#4DA3FF", 0.55),):
        cv.save(); cv.concat(m)
        cv.drawRect(skia.Rect.MakeLTRB(0, a * YD - wdt * YD / 2, FIELD_W * YD, a * YD + wdt * YD / 2), paint(c, int(235 * alpha)))
        cv.restore()
    if e["kind"] not in ("punt",) and "field goal" not in e["kind"] and e["togo"] < e["yl"] - 0.5:
        d = 1 if e["off"] == AWAY else -1
        a = a_los + d * e["togo"]
        cv.save(); cv.concat(m)
        cv.drawRect(skia.Rect.MakeLTRB(0, a * YD - 3, FIELD_W * YD, a * YD + 3), paint(AMB, int(240 * alpha)))
        cv.restore()


def draw_goalposts(cv, m, e):
    d = 1 if e["off"] == AWAY else -1
    a_end = 110 if d > 0 else -10
    for v in (FIELD_W / 2 - 3.1, FIELD_W / 2 + 3.1):
        x, y = project(m, a_end, v)
        s = yard_px(m, a_end, v)
        cv.drawLine(x, y - 10 * s * 0.9, x, y - 30 * s * 0.9, paint("#FFE066", 255, stroke=max(3, s * 0.25)))
    xl, yl_ = project(m, a_end, FIELD_W / 2 - 3.1)
    xr, yr = project(m, a_end, FIELD_W / 2 + 3.1)
    s = yard_px(m, a_end, FIELD_W / 2)
    cv.drawLine(xl, yl_ - 10 * s * 0.9, xr, yr - 10 * s * 0.9, paint("#FFE066", 255, stroke=max(3, s * 0.25)))
    xc, yc = project(m, a_end, FIELD_W / 2)
    cv.drawLine(xc, yc, xc, yc - 10 * s * 0.9, paint("#FFE066", 255, stroke=max(3, s * 0.3)))


# ------------------------------------------------------------------ overlays
def team_stats_view(cum, team):
    rows = {"pass": [], "rush": [], "rec": []}
    for pid, s in cum.items():
        info = JER.get(pid)
        tm = info[3] if info else (team if pid == QB.get(team) or str(pid).startswith(team + "_") else None)
        if pid == QB.get(team):
            tm = team
        if tm != team:
            continue
        if s.get("pass_att", 0) > 0:
            rows["pass"].append((pid, s))
        if s.get("carries", 0) > 0:
            rows["rush"].append((pid, s))
        if s.get("targets", 0) > 0:
            rows["rec"].append((pid, s))
    rows["rush"].sort(key=lambda r: -r[1].get("rush_yds", 0))
    rows["rec"].sort(key=lambda r: -r[1].get("rec_yds", 0))
    rows["pass"].sort(key=lambda r: -r[1].get("pass_att", 0))
    return rows


def prop_for(pid, kind):
    for i, p in enumerate(PROPS):
        if p["pid"] == pid and p["stat"].startswith(kind):
            return i, p
    return None, None


def draw_box(cv, team, x, y, w, h, cum, pp):
    c = TC[team]
    rrect(cv, x, y, w, h, 16, "#0E1525", 238)
    cv.save()
    cv.clipRRect(skia.RRect.MakeRectXY(skia.Rect.MakeXYWH(x, y, w, h), 16, 16), doAntiAlias=True)
    if LOGO.get(team) is not None:
        draw_logo(cv, team, x + w - 270, y + h - 260, 330, 18)
    hgrad(cv, x, y, w, 78, c["p"], c["d"])
    cv.drawRect(skia.Rect.MakeXYWH(x, y + 78, w, 5), paint(c["s"]))
    draw_logo(cv, team, x + 14, y + 12, 54)
    text(cv, c["city"].upper(), x + 80, y + 32, "bc6", 15, c["s"], spacing=3)
    text(cv, c["nick"], x + 80, y + 63, "bc8", 32, "#FFFFFF", spacing=2)
    text(cv, "BOX SCORE", x + w - 18, y + 50, "bc7", 16, "#FFFFFF", "r", 200, spacing=2)
    rows = team_stats_view(cum, team)
    yy = y + 106
    colx = {"pass": [("C/ATT", 0.47), ("YDS", 0.62), ("TD", 0.74), ("INT", 0.85), ("SCK", 0.96)],
            "rush": [("CAR", 0.52), ("YDS", 0.68), ("AVG", 0.84), ("TD", 0.96)],
            "rec": [("REC", 0.52), ("YDS", 0.68), ("TGT", 0.84), ("TD", 0.96)]}
    limits = {"pass": 2, "rush": 5, "rec": 6}
    for sec, label, kind in (("pass", "PASSING", "pass"), ("rush", "RUSHING", "rush"), ("rec", "RECEIVING", "rec")):
        if yy > y + h - 40:
            break
        text(cv, label, x + 18, yy, "bc7", 15, c["s"], spacing=1.5)
        for lab, fx in colx[sec]:
            text(cv, lab, x + w * fx, yy, "bc7", 14, MUT, "r", spacing=1)
        cv.drawRect(skia.Rect.MakeXYWH(x + 18, yy + 7, w - 36, 2), paint(c["s"]))
        yy += 34
        for pid, s in rows[sec][:limits[sec]]:
            if yy > y + h - 20:
                break
            nm = pname(pid)
            f = font("b6", 18)
            while f.measureText(nm) > w * 0.36 and len(nm) > 6:
                nm = nm[:-2] + "."
                nm = nm.replace("..", ".")
            text(cv, nm, x + 18, yy, "b6", 18, TXT)
            if sec == "pass":
                vals = [f"{int(s.get('cmp', 0))}/{int(s.get('pass_att', 0))}", int(s.get("pass_yds", 0)), int(s.get("pass_td", 0)), int(s.get("int", 0)), int(s.get("sacks", 0))]
            elif sec == "rush":
                car = s.get("carries", 0)
                vals = [int(car), int(round(s.get("rush_yds", 0))), f"{s.get('rush_yds', 0) / car:.1f}" if car else "-", int(s.get("rush_td", 0))]
            else:
                vals = [int(s.get("rec", 0)), int(round(s.get("rec_yds", 0))), int(s.get("targets", 0)), int(s.get("rec_td", 0))]
            for j, ((lab, fx), v) in enumerate(zip(colx[sec], vals)):
                text(cv, v, x + w * fx, yy + 1, "vt", 26, AMB if lab == "YDS" else TXT, "r")
            cv.drawRect(skia.Rect.MakeXYWH(x + 18, yy + 10, w - 36, 1), paint("#FFFFFF", 18))
            yy += 31
            pi, prop = prop_for(pid, {"pass": "pass", "rush": "rush", "rec": "rec_yds"}[sec])
            if prop and yy < y + h - 20:
                cur = s.get(prop["stat"], 0)
                hit = cur > prop["line"]
                chance = pp[pi] if pp and pi is not None and pi < len(pp) else None
                cc = GREEN if hit else c["s"] if c["s"] not in ("#000000", "#101820", "#34302B") else AMB
                lab = f"PROP · {prop['stat'].replace('_', ' ').upper().replace('PASS YDS', 'PASS YDS').replace('REC YDS', 'REC YDS')} OVER {prop['line']:g}"
                text(cv, lab, x + 18, yy - 4, "bc7", 13, MUT, spacing=1)
                bx = x + 18 + tw(lab, "bc7", 13, 1) + 10
                bw = x + w - 80 - bx
                rrect(cv, bx, yy - 13, bw, 7, 4, "#FFFFFF", 30)
                rrect(cv, bx, yy - 13, bw * min(1.0, cur / prop["line"]), 7, 4, cc)
                miss = not hit and chance is not None and chance <= 0.0
                text(cv, "✓ HIT" if hit else "MISS" if miss else (f"{round(chance * 100)}%" if chance is not None else ""),
                     x + w - 18, yy - 2, "vt", 22, MUT if miss else cc, "r")
                yy += 22
        yy += 14
    cv.restore()


def draw_scorebug(cv, e, score, clock_txt, q, wp_hist, done, i):
    x0, w = (W - 1320) / 2, 1320
    y0 = 18
    hh = 96
    side_w = (w - 190) / 2
    for t, x, mirror in ((AWAY, x0, False), (HOME, x0 + side_w + 190, True)):
        c = TC[t]
        if mirror:
            hgrad(cv, x, y0, side_w, hh, c["d"], c["p"])
        else:
            hgrad(cv, x, y0, side_w, hh, c["p"], c["d"])
        cv.drawRect(skia.Rect.MakeXYWH(x, y0 + hh, side_w, 6), paint(c["s"]))
        lx = x + side_w - 96 if mirror else x
        cv.drawRect(skia.Rect.MakeXYWH(lx, y0, 96, hh), paint("#FFFFFF", 14))
        draw_logo(cv, t, lx + 9, y0 + 9, 78)
        sx = x if mirror else x + side_w - 118
        cv.drawRect(skia.Rect.MakeXYWH(sx, y0, 118, hh), paint("#000000", 90))
        text(cv, score[1] if t == AWAY else score[0], sx + 59, y0 + 80, "vt", 96, "#FFFFFF", "c")
        if mirror:
            text(cv, c["city"].upper(), x + side_w - 112, y0 + 40, "bc6", 16, c["s"] if c["s"] != "#000000" else "#FFFFFF", "r", spacing=3)
            text(cv, c["nick"], x + side_w - 112, y0 + 78, "bc8", 38, "#FFFFFF", "r", spacing=2)
        else:
            text(cv, c["city"].upper(), x + 112, y0 + 40, "bc6", 16, c["s"] if c["s"] != "#000000" else "#FFFFFF", spacing=3)
            text(cv, c["nick"], x + 112, y0 + 78, "bc8", 38, "#FFFFFF", spacing=2)
        if e and e["off"] == t and not done:
            ax = (x + 118 + 18) if mirror else (x + side_w - 118 - 30)
            path = skia.Path()
            if mirror:
                path.moveTo(ax + 13, y0 + 38); path.lineTo(ax, y0 + 48); path.lineTo(ax + 13, y0 + 58)
            else:
                path.moveTo(ax, y0 + 38); path.lineTo(ax + 13, y0 + 48); path.lineTo(ax, y0 + 58)
            path.close()
            cv.drawPath(path, paint(c["s"] if c["s"] != "#000000" else "#FFFFFF"))
    cx = x0 + side_w
    cv.drawRect(skia.Rect.MakeXYWH(cx, y0, 190, hh + 6), paint(NAVY))
    qlab = "FINAL" if done else ("OT" if q > 4 else f"{ordinal(q)} QTR")
    lw = tw(qlab, "bc8", 17, 3) + 20
    rrect(cv, cx + 95 - lw / 2, y0 + 12, lw, 24, 4, AMB)
    text(cv, qlab, cx + 95, y0 + 30, "bc8", 17, NAVY, "c", spacing=3)
    if not done:
        text(cv, clock_txt, cx + 95, y0 + 84, "vt", 56, AMB, "c")
    # strip
    sy = y0 + hh + 6
    rrect(cv, x0, sy, w, 56, 0, "#0E1525", 245)
    cv.drawRect(skia.Rect.MakeXYWH(x0 + w / 2, sy + 10, 1, 36), paint(LINE))
    if e and not done:
        dd = "1ST & GOAL" if e["togo"] >= e["yl"] - 0.5 and e["yl"] <= 10 else f"{ordinal(e['down'])} & {int(round(e['togo']))}"
        if e["kind"] in ("punt",) or "field goal" in e["kind"]:
            dd = f"{ordinal(e['down'])} & {int(round(e['togo']))}"
        s1 = f"{dd} · {spot(e['off'], e['yl'])}"
        plays, yds, tm = drive_info(i, False)
        s2 = f"DRIVE  {plays} PLAYS · {yds} YDS · {tm}"
        tot = tw(s1, "bc8", 24, 2) + 30 + tw(s2, "bc7", 20, 1)
        xx = x0 + w / 4 - tot / 2
        oc = TC[e["off"]]
        cv.drawCircle(xx - 14, sy + 27, 7, paint(oc["s"] if oc["s"] != "#000000" else "#FFFFFF"))
        cv.drawCircle(xx - 14, sy + 27, 7, paint(oc["p"], 255, stroke=3))
        text(cv, s1, xx, sy + 36, "bc8", 24, "#FFFFFF", spacing=2)
        text(cv, s2, xx + tw(s1, "bc8", 24, 2) + 30, sy + 35, "bc7", 20, SOFT, spacing=1)
    elif done:
        text(cv, PICK.get("label", "THE MOST LIKELY GAME OF 10,000 SIMS"), x0 + w / 4, sy + 36, "bc8", 22, "#FFFFFF", "c", spacing=2)
    # win chance graph, team colors
    gx, gw, gy, gh = x0 + w / 2 + 150, 330, sy + 8, 40
    text(cv, "WIN CHANCE", x0 + w / 2 + 24, sy + 34, "bc7", 18, MUT, spacing=2)
    cv.drawLine(gx, gy + gh / 2, gx + gw, gy + gh / 2, paint(LINE, 255, stroke=1))
    n = max(2, len(EV))
    pts = [(gx + gw * k / (n - 1), gy + gh * (1 - v)) for k, v in enumerate(wp_hist)]
    for (xa, ya), (xb, yb), va, vb in zip(pts, pts[1:], wp_hist, wp_hist[1:]):
        cv.drawLine(xa, ya, xb, yb, paint(TC[HOME]["lite"] if (va + vb) / 2 >= 0.5 else TC[AWAY]["lite"], 255, stroke=3.5))
    cur = wp_hist[-1] if wp_hist else 0.5          # wp is the HOME team's win chance (build_events: s[0] is home)
    lead = HOME if cur >= 0.5 else AWAY
    pct = cur if lead == HOME else 1 - cur
    lab = f"{lead} {round(pct * 100)}%"
    lw = tw(lab, "vt", 30) + 20
    rrect(cv, x0 + w - lw - 14, sy + 11, lw, 34, 6, TC[lead]["p"])
    text(cv, lab, x0 + w - 14 - lw / 2, sy + 37, "vt", 30, "#FFFFFF", "c")


def draw_playcard(cv, e, txt, a=255, big=None):
    w, h = 1000, 92
    x, y = (W - w) / 2, H - h - 28
    rrect(cv, x, y, w, h, 14, "#0E1525", int(240 * a / 255))
    cv.drawRect(skia.Rect.MakeXYWH(x, y, 10, h), paint(TC[e["off"]]["p"] if TC[e["off"]]["p"] not in ("#000000",) else TC[e["off"]]["s"], a))
    head = f"{ordinal(e['down'])} & {int(round(e['togo']))} AT {spot(e['off'], e['yl'])}" if e["kind"] not in ("kneel",) else "VICTORY FORMATION"
    text(cv, ("LAST PLAY · " + head), x + 28, y + 32, "bc7", 16, AMB, a=a, spacing=2)
    f = font("b6", 26)
    s = txt
    while f.measureText(s) > w - 190 and len(s) > 10:
        s = s[:-2]
    if s != txt:
        s = s.rstrip() + "…"
    text(cv, s, x + 28, y + 70, "b6", 26, TXT, a=a)
    y_ = e["yards"]
    if e["kind"] in ("complete", "run", "scramble", "sack") and y_ is not None:
        cv.drawRect(skia.Rect.MakeXYWH(x + w - 140, y + 16, 1, h - 32), paint(LINE, a))
        text(cv, f"{int(round(y_)):+d}", x + w - 70, y + 58, "vt", 46, AMB, "c", a)
        text(cv, "YARDS", x + w - 70, y + 80, "bc6", 13, MUT, "c", a, spacing=1.5)


def draw_banner(cv, label, team, a):
    c = TC[team] if team else None
    w, h = 900, 150
    x, y = (W - w) / 2, H / 2 - h / 2 - 20
    if c:
        hgrad(cv, x, y, w, h, c["p"], c["d"], 18)
        cv.drawRect(skia.Rect.MakeXYWH(x, y + h - 8, w, 8), paint(c["s"], a))
        draw_logo(cv, team, x + 26, y + 25, 100, a)
    else:
        rrect(cv, x, y, w, h, 18, NAVY, a)
    text(cv, label, x + w / 2 + (50 if c else 0), y + 100, "bc8", 84, "#FFFFFF", "c", a, spacing=8)


def draw_corners(cv):
    gridiron_mark(cv, 36, H - 84, 46)
    text(cv, "GRIDIRON", 92, H - 60, "bc8", 24, TXT, spacing=3)
    text(cv, "SIMCAST · MOST LIKELY GAME", 92, H - 40, "bc6", 14, AMB, spacing=2)
    sim = PICK.get("sim")
    n = E.get("n_sims", 10000)
    text(cv, f"SIM {sim + 1:,} OF {n:,}" if sim is not None else f"{n:,} SIMS", W - 36, H - 60, "bc7", 18, SOFT, "r", spacing=2)
    text(cv, META.get("sub", "").upper()[:60], W - 36, H - 40, "bc6", 14, MUT, "r", spacing=2)


# ------------------------------------------------------------------ outro: final score + scoring plays, then the full box score
SCORING = []
for _e in EV:
    if _e["post"] != _e["pre"]:
        scorer = HOME if _e["post"][0] > _e["pre"][0] else AWAY
        if _e["res"] in ("INT", "FUMBLE", "FUM"):
            scorer = HOME if _e["off"] == AWAY else AWAY
        ck, q = game_clock(_e)
        SCORING.append(dict(q=q, clock=ck, team=scorer, txt=describe(_e), score=_e["post"]))


def full_header(cv, a, title):
    rrect(cv, 0, 0, W, H, 0, NAVY, a)
    fs = E["final"]
    win = HOME if fs[0] > fs[1] else AWAY
    for t, x, mirror in ((AWAY, 120, False), (HOME, W - 120, True)):
        c = TC[t]
        w = 700
        x0 = x if not mirror else x - w
        if mirror:
            hgrad(cv, x0, 50, w, 120, c["d"], c["p"], 16)
        else:
            hgrad(cv, x0, 50, w, 120, c["p"], c["d"], 16)
        cv.drawRect(skia.Rect.MakeXYWH(x0, 162, w, 8), paint(c["s"], a))
        lx = x0 + w - 120 if mirror else x0 + 14
        draw_logo(cv, t, lx, 60, 100, a)
        sc = fs[1] if t == AWAY else fs[0]
        sx = x0 + 40 if mirror else x0 + w - 40
        text(cv, sc, sx, 150, "vt", 130, "#FFFFFF" if t == win else SOFT, "l" if mirror else "r", a)
        nx = x0 + w - 140 if mirror else x0 + 134
        text(cv, c["city"].upper(), nx, 100, "bc6", 20, c["s"] if c["s"] != "#000000" else "#FFFFFF", "r" if mirror else "l", a, spacing=3)
        text(cv, c["nick"], nx, 146, "bc8", 46, "#FFFFFF", "r" if mirror else "l", a, spacing=2)
    rrect(cv, W / 2 - 110, 78, 220, 44, 8, AMB, a)
    text(cv, "FINAL", W / 2, 112, "bc8", 34, NAVY, "c", a, spacing=6)
    text(cv, title, W / 2, 160, "bc7", 20, MUT, "c", a, spacing=3)


def draw_scoring_summary(cv, a):
    full_header(cv, a, "SCORING SUMMARY")
    x0, w = 220, W - 440
    y = 250
    rows = SCORING[:12]
    rh = min(58, (H - 330) / max(1, len(rows)))
    text(cv, "QTR", x0 + 10, y - 16, "bc7", 18, MUT, a=a, spacing=2)
    text(cv, "TIME", x0 + 90, y - 16, "bc7", 18, MUT, a=a, spacing=2)
    text(cv, "PLAY", x0 + 260, y - 16, "bc7", 18, MUT, a=a, spacing=2)
    text(cv, f"{AWAY} – {HOME}", x0 + w - 10, y - 16, "bc7", 18, MUT, "r", a, spacing=2)
    for k, r in enumerate(rows):
        yy = y + k * rh
        rrect(cv, x0, yy, w, rh - 8, 10, "#121A2C", a)
        c = TC[r["team"]]
        cv.drawRect(skia.Rect.MakeXYWH(x0, yy, 8, rh - 8), paint(c["p"] if c["p"] != "#000000" else c["s"], a))
        mid = yy + (rh - 8) / 2 + 9
        text(cv, "OT" if r["q"] > 4 else f"Q{r['q']}", x0 + 24, mid, "bc8", 24, SOFT, a=a)
        text(cv, r["clock"], x0 + 90, mid + 2, "vt", 30, TXT, a=a)
        draw_logo(cv, r["team"], x0 + 190, yy + (rh - 8) / 2 - 22, 44, a)
        t_ = r["txt"]
        f = font("b6", 24)
        while f.measureText(t_) > w - 520 and len(t_) > 10:
            t_ = t_[:-2]
        text(cv, t_ if t_ == r["txt"] else t_ + "…", x0 + 260, mid, "b6", 24, TXT, a=a)
        text(cv, f"{r['score'][1]} – {r['score'][0]}", x0 + w - 24, mid + 3, "vt", 36, AMB, "r", a)
    if not rows:
        text(cv, "No scoring", W / 2, y + 60, "b6", 28, MUT, "c", a)


def draw_full_box(cv, a):
    full_header(cv, a, "FULL BOX SCORE")
    cum = E["final_cum"]
    ST = E["stats"]
    for t, x0 in ((AWAY, 60), (HOME, W - 60 - 700)):
        c = TC[t]
        w = 700
        rows = team_stats_view(cum, t)
        y = 228
        cols = {"pass": [("C/ATT", 0.47), ("YDS", 0.60), ("TD", 0.71), ("INT", 0.82), ("SCK", 0.95)],
                "rush": [("CAR", 0.55), ("YDS", 0.69), ("AVG", 0.82), ("TD", 0.95)],
                "rec": [("REC", 0.55), ("YDS", 0.69), ("TGT", 0.82), ("TD", 0.95)]}
        n_total = sum(len(rows[k]) for k in rows)
        rh = 29 if n_total <= 18 else 25
        for sec, label in (("pass", "PASSING"), ("rush", "RUSHING"), ("rec", "RECEIVING")):
            text(cv, label, x0 + 10, y, "bc8", 18, c["s"] if c["s"] != "#000000" else AMB, a=a, spacing=2)
            for lab, fx in cols[sec]:
                text(cv, lab, x0 + w * fx, y, "bc7", 16, MUT, "r", a, spacing=1)
            cv.drawRect(skia.Rect.MakeXYWH(x0 + 10, y + 7, w - 20, 2), paint(c["s"] if c["s"] != "#000000" else AMB, a))
            y += rh + 6
            for pid, st in rows[sec]:
                text(cv, pname(pid), x0 + 10, y, "b6", 20, TXT, a=a)
                if sec == "pass":
                    vals = [f"{int(st.get('cmp', 0))}/{int(st.get('pass_att', 0))}", int(st.get("pass_yds", 0)), int(st.get("pass_td", 0)), int(st.get("int", 0)), int(st.get("sacks", 0))]
                elif sec == "rush":
                    car = st.get("carries", 0)
                    vals = [int(car), int(round(st.get("rush_yds", 0))), f"{st.get('rush_yds', 0) / car:.1f}" if car else "-", int(st.get("rush_td", 0))]
                else:
                    vals = [int(st.get("rec", 0)), int(round(st.get("rec_yds", 0))), int(st.get("targets", 0)), int(st.get("rec_td", 0))]
                for (lab, fx), v in zip(cols[sec], vals):
                    text(cv, v, x0 + w * fx, y + 1, "vt", 28, AMB if lab == "YDS" else TXT, "r", a)
                y += rh
            y += 14
    # team stats down the middle
    cx = W / 2
    y = 236
    ti = {HOME: 0, AWAY: 1}
    rows = [("TOTAL YARDS", lambda s: int(s["pass_yds"] + s["rush_yds"])), ("PASSING", lambda s: int(s["pass_yds"])),
            ("RUSHING", lambda s: int(s["rush_yds"])), ("FIRST DOWNS", lambda s: int(s["first_downs"])), ("PLAYS", lambda s: int(s["plays"])),
            ("TURNOVERS", lambda s: int(s["turnovers"])), ("SACKS TAKEN", lambda s: int(s["sacks"])),
            ("FIELD GOALS", lambda s: f"{int(s['fg_made'])}/{int(s['fg_att'])}"), ("PUNTS", lambda s: int(s["punts"]))]
    text(cv, "TEAM STATS", cx, y - 10, "bc8", 20, AMB, "c", a, spacing=3)
    y += 30
    for lab, f in rows:
        av, hv = f(ST[1]), f(ST[0])
        text(cv, av, cx - 120, y + 2, "vt", 32, TXT, "r", a)
        text(cv, lab, cx, y, "bc7", 15, MUT, "c", a, spacing=1.5)
        text(cv, hv, cx + 120, y + 2, "vt", 32, TXT, "l", a)
        y += 52


# ------------------------------------------------------------------ frame composition
def seg_at(t):
    for s in SEG:
        if s["t0"] <= t < s["t1"]:
            return s
    return None


def _raw(tg):
    s = seg_at(tg)
    blend = None
    marker = 0.0
    lines = 1.0
    rel = 0.0
    if tg < INTRO:
        i, prog, done, e = 0, 0.0, False, EV[0]
        marker = 0.0
    elif s is None:
        i, prog, done, e = len(EV) - 1, 1.0, True, EV[-1]
    elif s["type"] == "break":
        i, prog, done, e = s["i"], 0.0, False, EV[s["i"]]
    else:
        i, e, done = s["i"], EV[s["i"]], False
        rel = tg - s["t0"]
        anim = min(2.3, s["t1"] - s["t0"] - LINEUP - PRESNAP)
        if rel < LINEUP:                          # walking to the new spot: no lines, no marker yet
            prog = 0.0
            if i > 0 and EV[i - 1]["off"] == e["off"]:
                blend = ease(rel / LINEUP)
            lines = max(0.0, (rel - LINEUP + 0.3) / 0.3)
            marker = lines
        elif rel < LINEUP + PRESNAP:              # set: marker and lines on, everyone still
            prog = 0.0
            marker = 1.0
        else:                                      # the play; marker stays until the play is over
            prog = min(1.0, (rel - LINEUP - PRESNAP) / anim)
            marker = 1.0 if prog < 1.0 else max(0.0, 1 - (rel - LINEUP - PRESNAP - anim) / 0.35)
    pre_ = 1.0
    if s is not None and s["type"] == "play":
        pre_ = 0.0 if rel < LINEUP else min(1.0, (rel - LINEUP) / PRESNAP)
    O, D, ball, _ = play_positions(e, prog, pre_)
    ball = snap_ball(ball, max(0.0, (prog - 0.12) / 0.88)) if prog > 0.12 and e["kind"] not in ("punt",) and "field goal" not in e["kind"] else ball
    plist = abs_players(e, O, D)
    ba, bv = to_abs(e, ball[0], ball[1])
    ball_abs = [ba, bv, ball[2]]
    if blend is not None:
        pe = EV[i - 1]
        O2, D2, b2, _ = play_positions(pe, 1.0)
        prev = {q["id"]: q for q in abs_players(pe, O2, D2)}
        for q in plist:
            p0 = prev.get(q["id"])
            if p0:
                q["a"], q["v"] = lerp(p0["a"], q["a"], blend), lerp(p0["v"], q["v"], blend)
        pa, pv = to_abs(pe, b2[0], b2[1])
        ball_abs = [lerp(pa, ba, blend), lerp(pv, bv, blend), lerp(b2[2], ball[2], blend)]
    a_los, _ = to_abs(e, 0, 26.65)
    return dict(s=s, i=i, e=e, prog=prog, done=done, plist=plist, ball=ball_abs, a_los=a_los, marker=marker, lines=lines, rel=rel)


def scene(tg):
    """Positions averaged over a short window in the same segment: removes pops and makes every move glide."""
    sc = _raw(tg)
    if sc["s"] is None or sc["s"]["type"] != "play":
        return sc
    acc = {q["id"]: [q["a"], q["v"], 1] for q in sc["plist"]}
    b = list(sc["ball"]); nb = 1
    for k in (-3, -2, -1, 1, 2, 3):
        t2 = tg + k * 0.035
        if not (sc["s"]["t0"] <= t2 < sc["s"]["t1"]):
            continue
        r = _raw(t2)
        for q in r["plist"]:
            if q["id"] in acc:
                acc[q["id"]][0] += q["a"]; acc[q["id"]][1] += q["v"]; acc[q["id"]][2] += 1
        for j in range(3):
            b[j] += r["ball"][j]
        nb += 1
    for q in sc["plist"]:
        a, v, n = acc[q["id"]]
        q["a"], q["v"] = a / n, v / n
    sc["ball"] = [x / nb if j < 2 else x / nb for j, x in enumerate(b)]
    return sc


def raw_cam(sc):
    e = sc["e"]
    d = 1 if e["off"] == AWAY else -1
    if e["kind"] == "punt" or "field goal" in e["kind"]:
        return lerp(sc["a_los"], sc["ball"][0], 0.6)
    return lerp(sc["a_los"], sc["ball"][0], 0.7) + d * 2


def cam_at(tg, sc):
    """Camera target averaged over a short window, so it glides instead of snapping (same possession only)."""
    vals = []
    for k in range(-6, 7):
        t2 = tg + k * 0.1
        s2 = sc if k == 0 else _raw(max(0.0, min(TOTAL - 0.01, t2)))
        if s2["e"]["off"] == sc["e"]["off"]:
            vals.append(raw_cam(s2))
    return sum(vals) / len(vals)


def frame(tg):
    surf = skia.Surface(W, H)
    cv = surf.getCanvas()
    cv.clear(col(NAVY))
    bg = skia.Paint()
    bg.setShader(skia.GradientShader.MakeRadial((W / 2, H * 0.3), H * 0.9, [col("#1B2B4A"), col(NAVY)]))
    cv.drawRect(skia.Rect.MakeWH(W, H), bg)
    sc = scene(tg)
    s, i, e, prog, done = sc["s"], sc["i"], sc["e"], sc["prog"], sc["done"]
    a_los = sc["a_los"]
    dd_ = 1 if e["off"] == AWAY else -1
    a_target = cam_at(tg, sc)
    m = cam_matrix(a_target, e["off"])
    draw_field(cv, m, dd_)
    if not done:
        draw_lines(cv, m, e, a_los, sc["lines"])
        if "field goal" in e["kind"] or (e["res"] == "TD"):
            draw_goalposts(cv, m, e)
        if s is not None and s["type"] == "play":
            rel = sc["rel"]
            if rel < LINEUP and i > 0 and EV[i - 1]["off"] == e["off"]:
                draw_trails(cv, m, EV[i - 1], 1.0, 1 - rel / LINEUP)
            if prog > 0:
                draw_trails(cv, m, e, prog, 1.0)
        draw_players(cv, m, sc["plist"], sc["ball"])
        dock = 0.0
        if s is not None and s["type"] == "play" and sc["rel"] > LINEUP + PRESNAP:
            dock = min(1.0, (sc["rel"] - LINEUP - PRESNAP) / 0.45)
        draw_down_marker(cv, m, e, a_los, sc["marker"], dock)
    # stats shown: after the play once the animation ends, else before
    show_after = (s is not None and s["type"] == "play" and prog >= 1.0) or done
    cum = stats_after(i) if show_after else e["cum_pre"]
    score = (e["post"] if show_after else e["pre"])
    wp_hist = [x["wp_pre"] for x in EV[:i + 1]]
    pp = e.get("pp_post") if show_after else e.get("pp_pre")
    if done:
        wp_hist = [x["wp_pre"] for x in EV] + [EV[-1].get("wp_post", 0.5)]
        score = E["final"]
    clock_txt, q = game_clock(e)
    draw_box(cv, AWAY, 28, 196, 440, 720, cum, pp)
    draw_box(cv, HOME, W - 28 - 440, 196, 440, 720, cum, pp)
    draw_scorebug(cv, e, score, clock_txt, q, wp_hist, done, i)
    if s is not None and s["type"] == "play" and i > 0 and EV[i - 1]["off"] != e["off"] and sc["rel"] < 0.35:
        cv.drawRect(skia.Rect.MakeWH(W, H), paint(NAVY, int(255 * (1 - sc["rel"] / 0.35))))
    nxt = seg_at(tg + 0.35)
    if s is not None and s["type"] == "play" and nxt is not None and nxt is not s and nxt["type"] == "play" and EV[nxt["i"]]["off"] != e["off"]:
        cv.drawRect(skia.Rect.MakeWH(W, H), paint(NAVY, int(255 * min(1, (tg - (s["t1"] - 0.35)) / 0.35))))
    band = skia.Paint()
    band.setShader(skia.GradientShader.MakeLinear([(0, H - 230), (0, H)], [col(NAVY, 0), col(NAVY, 235)]))
    cv.drawRect(skia.Rect.MakeXYWH(0, H - 230, W, 230), band)
    draw_corners(cv)
    if s is not None and s["type"] == "play":
        if show_after:
            draw_playcard(cv, e, describe(e))
            hold = tg - (s["t0"] + LINEUP + PRESNAP + min(2.3, s["t1"] - s["t0"] - LINEUP - PRESNAP))
            if e["post"] != e["pre"] and hold < 1.8:
                a = int(255 * min(1, hold / 0.25, (1.8 - hold) / 0.3))
                scorer = HOME if e["post"][0] > e["pre"][0] else AWAY
                diff = sum(e["post"]) - sum(e["pre"])
                draw_banner(cv, "TOUCHDOWN" if diff >= 6 else "FIELD GOAL" if diff == 3 else "SAFETY", scorer, max(0, a))
            elif e["res"] in ("INT", "FUMBLE", "FUM") and hold < 1.2:
                de = HOME if e["off"] == AWAY else AWAY
                draw_banner(cv, "INTERCEPTION" if e["res"] == "INT" else "FUMBLE", de, int(255 * max(0, min(1, (1.2 - hold) / 0.3))))
        elif i > 0:
            draw_playcard(cv, EV[i - 1], describe(EV[i - 1]))
    elif s is not None and s["type"] == "break":
        lab = {2: "END OF 1ST", 3: "HALFTIME", 4: "END OF 3RD", 5: "END OF REGULATION"}.get(s["q"], "")
        draw_banner(cv, lab, None, 255)
    if tg < INTRO:
        a = int(255 * min(1, (INTRO - tg) / 0.5))
        rrect(cv, 0, 0, W, H, 0, NAVY, int(a * 0.82))
        gridiron_mark(cv, W / 2 - 60, H / 2 - 230, 120, a)
        text(cv, "GRIDIRON SIMCAST", W / 2, H / 2 - 70, "bc8", 56, TXT, "c", a, spacing=8)
        text(cv, f"{TC[AWAY]['city'].upper()} {TC[AWAY]['nick']}  AT  {TC[HOME]['city'].upper()} {TC[HOME]['nick']}", W / 2, H / 2 + 10, "bc8", 46, "#FFFFFF", "c", a, spacing=3)
        text(cv, META.get("sub", "").upper(), W / 2, H / 2 + 60, "bc6", 24, MUT, "c", a, spacing=3)
        text(cv, "THE MOST LIKELY GAME OUT OF 10,000 SIMULATIONS", W / 2, H / 2 + 120, "bc7", 26, AMB, "c", a, spacing=3)
    if done:
        to = tg - (TOTAL - OUTRO)
        fs = E["final"]
        win = HOME if fs[0] > fs[1] else AWAY
        if to < OUT_SCORE:
            draw_banner(cv, "FINAL", win, int(255 * min(1, to / 0.5)))
        elif to < OUT_BOX:
            draw_scoring_summary(cv, int(255 * min(1, (to - OUT_SCORE) / 0.5, (OUT_BOX - to) / 0.4)))
        else:
            draw_full_box(cv, int(255 * min(1, (to - OUT_BOX) / 0.5)))
    return surf


def render(path, t0=0.0, t1=None):
    t1 = TOTAL if t1 is None else min(t1, TOTAL)
    n0, n1 = int(round(t0 * FPS)), int(round(t1 * FPS))
    p = subprocess.Popen(["ffmpeg", "-v", "error", "-y", "-f", "rawvideo", "-pix_fmt", "bgra", "-s", f"{W}x{H}", "-r", str(FPS), "-i", "-",
                          "-c:v", "libx264", "-preset", "veryfast", "-crf", "20", "-pix_fmt", "yuv420p", "-movflags", "+faststart", str(path)],
                         stdin=subprocess.PIPE)
    for n in range(n0, n1):
        surf = frame(n / FPS)
        p.stdin.write(surf.makeImageSnapshot().tobytes())
    p.stdin.close()
    p.wait()


if __name__ == "__main__":
    cmd = sys.argv[1] if len(sys.argv) > 1 else "length"
    if cmd == "still":
        for ts in sys.argv[2:]:
            frame(float(ts)).makeImageSnapshot().save(str(GDIR / f"still_{ts}.png"), skia.kPNG)
    elif cmd == "part":
        render(sys.argv[2], float(sys.argv[3]), float(sys.argv[4]))
    elif cmd == "length":
        print(round(TOTAL, 1))
    elif cmd == "segs":
        for s in SEG[:40]:
            print(round(s["t0"], 1), s["type"], describe(EV[s["i"]]) if s["type"] == "play" else s.get("q"))
