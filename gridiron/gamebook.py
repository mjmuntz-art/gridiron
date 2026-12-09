"""The matchup report: the most common simulated game in full (score by quarter, team stats,
box score for every player, the whole play-by-play, scoring summary), then the averages
across every simulated game for every player who recorded a stat.

Used by `python -m gridiron.matchup`. Printed with `rich`; `--html` saves the same report as a page.
"""
from collections import defaultdict

import numpy as np
from rich import box
from rich.columns import Columns
from rich.console import Group
from rich.panel import Panel
from rich.rule import Rule
from rich.table import Table
from rich.text import Text

from .report import MEDIAN_FIX, POSMAP, pick_typical, td_prob
from .forecast import replay

# nickname and a team color that reads well on a dark terminal
TEAMS = {
    "ARI": ("Cardinals", "#E0405C"), "ATL": ("Falcons", "#E8384F"), "BAL": ("Ravens", "#9B7FE0"),
    "BUF": ("Bills", "#4A8FE7"), "CAR": ("Panthers", "#0AA5E0"), "CHI": ("Bears", "#F26522"),
    "CIN": ("Bengals", "#FB4F14"), "CLE": ("Browns", "#FF7A3D"), "DAL": ("Cowboys", "#8AA4C8"),
    "DEN": ("Broncos", "#FB4F14"), "DET": ("Lions", "#3BA6E0"), "GB": ("Packers", "#FFB612"),
    "HOU": ("Texans", "#E0455A"), "IND": ("Colts", "#3F7FD8"), "JAX": ("Jaguars", "#2BB3C0"),
    "KC": ("Chiefs", "#F0353F"), "LV": ("Raiders", "#C4C8CC"), "LAC": ("Chargers", "#3FB0F0"),
    "LA": ("Rams", "#FFD100"), "LAR": ("Rams", "#FFD100"), "MIA": ("Dolphins", "#2AC0C0"),
    "MIN": ("Vikings", "#A57BE0"), "NE": ("Patriots", "#E04A5A"), "NO": ("Saints", "#D3BC8D"),
    "NYG": ("Giants", "#4A7FE0"), "NYJ": ("Jets", "#3FAF6F"), "PHI": ("Eagles", "#3AB0A8"),
    "PIT": ("Steelers", "#FFB612"), "SF": ("49ers", "#E05050"), "SEA": ("Seahawks", "#69BE28"),
    "TB": ("Buccaneers", "#E04A3F"), "TEN": ("Titans", "#4B92DB"), "WAS": ("Commanders", "#FFB612"),
}
GOLD, DIM, GREEN, RED = "#E8C46A", "grey50", "#6BE08F", "#FF6B6B"
SCRIM = {"complete", "incomplete", "run", "sack", "scramble"}
POS_ORDER = {"RB": 0, "WR": 1, "TE": 2}


ALT = {"ARI": "#FFB612", "ATL": "#A5ACAF", "BAL": "#D4AF37", "BUF": "#E0455A", "CAR": "#A5ACAF", "CHI": "#8A9BB8",
       "CIN": "#E6E6E6", "CLE": "#B07A50", "DAL": "#4A7FE0", "DEN": "#6A8FC8", "DET": "#B0B7BC", "GB": "#3FAF6F",
       "HOU": "#6A8FC8", "IND": "#E6E6E6", "JAX": "#D7A22A", "KC": "#FFB81C", "LV": "#E6E6E6", "LAC": "#FFC20E",
       "LA": "#4A7FE0", "LAR": "#4A7FE0", "MIA": "#FC4C02", "MIN": "#FFC62F", "NE": "#8AA4C8", "NO": "#E6E6E6",
       "NYG": "#E0455A", "NYJ": "#E6E6E6", "PHI": "#A5ACAF", "PIT": "#E6E6E6", "SF": "#B3995D", "SEA": "#8AA4C8",
       "TB": "#B1BABF", "TEN": "#E0455A", "WAS": "#C0504D"}


def _close(c1, c2):
    rgb = lambda c: [int(c[i:i + 2], 16) for i in (1, 3, 5)]
    return sum((x - y) ** 2 for x, y in zip(rgb(c1), rgb(c2))) ** 0.5 < 90


def tcolor(code, other=None):
    """A team's color. Pass `other` (the opponent) for the home team: when the two colors look alike,
    the home team switches to its second color so the sides stay easy to tell apart."""
    c = TEAMS.get(code, (code, "#E6E6E6"))[1]
    if other is not None and _close(c, TEAMS.get(other, ("", "#000000"))[1]):
        c2 = ALT.get(code, "#E6E6E6")
        return c2 if not _close(c2, TEAMS.get(other, ("", "#000000"))[1]) else "#E6E6E6"
    return c


def nick(code):
    return TEAMS.get(code, (code, ""))[0]


def pname(fc, pid):
    if isinstance(pid, str) and pid.endswith("_QB2"):
        return f"{pid[:-4]} backup QB"
    return fc["names"].get(pid, pid)


def ppos(fc, code, pid):
    if pid == fc["teams"][code].qb or (isinstance(pid, str) and pid.endswith("_QB2")):
        return "QB"
    return POSMAP.get(fc["pos"].get(pid), "WR")


def mmss(sec):
    m, s = divmod(int(round(max(sec, 0))), 60)
    return f"{m}:{s:02d}"


# ---------------------------------------------------------------- the most common game

def play_rows(fc, log):
    """Turn the raw play log into readable rows with a running score that counts field goals at the kick."""
    h, a = fc["home"], fc["away"]
    teams = fc["teams"]
    rows = []
    for e in log:
        q, clk, team, down, togo, yl, kind, result, actor = e[:9]
        hs, as_ = int(e[9]), int(e[10])
        yds = e[11] if len(e) > 11 else None
        pen = e[12] if len(e) > 12 else 0.0
        fg = kind.endswith("field goal")
        if fg and result == "good":            # the log records a field goal before adding its points
            if team == h:
                hs += 3
            else:
                as_ += 3
        qclock = clk - (4 - min(q, 4)) * 900 if q <= 4 else clk
        rows.append(dict(q=int(q), clk=float(clk), qclock=qclock, team=team, down=int(down), togo=float(togo),
                         yl=float(yl), kind=kind, result=result, actor=actor, yds=yds, pen=pen, hs=hs, as_=as_, fg=fg,
                         passer=teams[team].passer(clk) if kind in ("complete", "incomplete") else None))
    prev = (0, 0)
    for r in rows:
        r["pts_h"], r["pts_a"] = r["hs"] - prev[0], r["as_"] - prev[1]
        prev = (r["hs"], r["as_"])
    return rows


def spot(fc, team, yl):
    other = fc["away"] if team == fc["home"] else fc["home"]
    if yl > 50:
        return f"{team} {int(round(100 - yl))}"
    if yl < 50:
        return f"{other} {int(round(yl))}"
    return "50"


def describe(fc, r):
    """(tag, tag style, text) for one play."""
    nm = lambda pid: pname(fc, pid)
    y = None if r["yds"] is None else int(round(r["yds"]))
    ys = "" if y is None else f"{y} yd{'s' if abs(y) != 1 else ''}"
    k, res = r["kind"], r["result"]
    if k == "complete":
        tag, sty, txt = "PASS", "#6EA8FF", f"{nm(r['passer'])} pass to {nm(r['actor'])}, {ys}"
    elif k == "incomplete":
        if res == "INT":
            who = "" if r["actor"] == r["passer"] else f" intended for {nm(r['actor'])}"
            tag, sty, txt = "INT", f"bold {RED}", f"{nm(r['passer'])} pass{who}, INTERCEPTED"
        elif r["actor"] == r["passer"]:
            tag, sty, txt = "INC", DIM, f"{nm(r['passer'])} pass incomplete, thrown away"
        else:
            tag, sty, txt = "INC", DIM, f"{nm(r['passer'])} pass incomplete to {nm(r['actor'])}"
    elif k == "run":
        tag, sty, txt = "RUN", "#C3A6FF", f"{nm(r['actor'])} run, {ys}"
    elif k == "scramble":
        tag, sty, txt = "SCRM", "#F2A65A", f"{nm(r['actor'])} scrambles, {ys}"
    elif k == "sack":
        tag, sty, txt = "SACK", RED, f"{nm(r['actor'])} sacked, {ys}"
    elif k == "punt":
        tag, sty, txt = "PUNT", DIM, "Punt"
    elif r["fg"]:
        good = res == "good"
        tag, sty, txt = "FG", GOLD if good else RED, f"{k.replace('-yd', '-yard')}, {'GOOD' if good else 'NO GOOD'}"
    elif k == "kneel":
        tag, sty, txt = "KNEEL", DIM, "QB kneels"
    elif k == "spike":
        tag, sty, txt = "SPIKE", DIM, f"{nm(r['actor'])} spikes the ball to stop the clock"
    elif k == "onside":
        other = fc["away"] if r["team"] == fc["home"] else fc["home"]
        if res == "recovered":
            tag, sty, txt = "ONSIDE", f"bold {GOLD}", f"{r['team']} onside kick, RECOVERED by {r['team']}"
        else:
            tag, sty, txt = "ONSIDE", DIM, f"{r['team']} onside kick, {other} recovers"
    elif k == "penalty":
        g = int(round(r["yds"] or 0))
        defense_team = fc["away"] if r["team"] == fc["home"] else fc["home"]
        if g > 0:
            txt = f"Penalty on {defense_team}, {g} yd{'s' if g != 1 else ''}"
        elif g < 0:
            txt = f"Penalty on {r['team']}, {-g} yd{'s' if g != -1 else ''}"
        else:
            txt = "Penalty, no yardage"
        if res == "auto":
            txt += ", automatic first down"
        tag, sty, txt = "FLAG", "#F2C94C", txt + ", no play"
    else:
        tag, sty, txt = k.upper()[:5], DIM, k
    p = int(round(r.get("pen") or 0))
    if p and k in SCRIM:
        other = fc["away"] if r["team"] == fc["home"] else fc["home"]
        txt += f" + penalty on {other}, {p} yds" if p > 0 else f", penalty on {r['team']}, {-p} yds"
        tag = tag if res else "FLAG"
        sty = sty if res else "#F2C94C"
    scorer = r["pts_h"] if r["team"] == fc["home"] else r["pts_a"]
    defense = r["pts_a"] if r["team"] == fc["home"] else r["pts_h"]
    if res == "TD":
        tag, sty = "TD", f"bold {GREEN}"
        txt += ", TOUCHDOWN" + {7: " (kick good)", 8: " (2-pt good)", 6: " (try failed)"}.get(scorer, "")
    elif res == "FUMBLE":
        tag, sty, txt = "FUM", f"bold {RED}", txt + ", FUMBLE lost"
    elif res == "DOWNS":
        txt += ", turnover on downs"
    elif res == "SAFETY":
        tag, sty, txt = "SAFE", f"bold {RED}", txt + ", SAFETY"
    if res in ("INT", "FUMBLE") and defense >= 6:
        txt += ", returned for a TOUCHDOWN"
    return tag, sty, txt


def game_stats(fc, rows, stats, pstats):
    """Team stats and per-player extras (long gains, sack yards) for the replayed game."""
    h, a = fc["home"], fc["away"]
    side = {h: 0, a: 1}
    T = {c: dict(stats[side[c]]) for c in (h, a)}
    for c in (h, a):
        T[c].update(pen=[0, 0], sack_yds=0, third=[0, 0], fourth=[0, 0], top=0.0, xp=[0, 0], two_made=0, fg_long=0, safeties=0)
    longs = defaultdict(lambda: {"rush": None, "rec": None})
    for i, r in enumerate(rows):
        c = r["team"]
        nxt = rows[i + 1] if i + 1 < len(rows) else None
        if r["kind"] in SCRIM and r["down"] in (3, 4):
            conv = r["result"] == "TD" or (nxt is not None and nxt["team"] == c and nxt["down"] == 1)
            key = "third" if r["down"] == 3 else "fourth"
            T[c][key][1] += 1
            T[c][key][0] += int(conv)
        g = (r["yds"] or 0) if r["kind"] == "penalty" else (r["pen"] if r["kind"] in SCRIM else 0)
        if g:
            guilty = (a if c == h else h) if g > 0 else c
            T[guilty]["pen"][0] += 1
            T[guilty]["pen"][1] += int(round(abs(g)))
        if r["kind"] == "sack" and r["yds"] is not None:
            T[c]["sack_yds"] += r["yds"]
        if r["kind"] in ("run", "scramble") and r["yds"] is not None:
            lg = longs[r["actor"]]
            lg["rush"] = r["yds"] if lg["rush"] is None else max(lg["rush"], r["yds"])
        if r["kind"] == "complete" and r["yds"] is not None:
            lg = longs[r["actor"]]
            lg["rec"] = r["yds"] if lg["rec"] is None else max(lg["rec"], r["yds"])
        if r["fg"] and r["result"] == "good":
            T[c]["fg_long"] = max(T[c]["fg_long"], int(r["kind"].split("-")[0]))
        if nxt is not None and r["q"] <= 4 and nxt["q"] <= 4 and (r["q"] <= 2) == (nxt["q"] <= 2):
            T[c]["top"] += max(0.0, r["clk"] - nxt["clk"])
        for code, gained in ((h, r["pts_h"]), (a, r["pts_a"])):
            if gained == 7:
                T[code]["xp"][0] += 1
            elif gained == 8:
                T[code]["two_made"] += 1
            elif gained == 2 and r["result"] == "SAFETY":
                T[code]["safeties"] += 1
    for c in (h, a):
        T[c]["xp"][1] = T[c]["td"] - T[c]["two_att"]
        T[c]["net_pass"] = T[c]["pass_yds"] + T[c]["sack_yds"]
        T[c]["total"] = T[c]["net_pass"] + T[c]["rush_yds"]
    return T, longs


def score_by_quarter(fc, rows):
    h, a = fc["home"], fc["away"]
    qs = sorted({r["q"] for r in rows} | {1, 2, 3, 4})
    by = {q: [0, 0] for q in qs}
    for r in rows:
        by[r["q"]][0] += r["pts_h"]
        by[r["q"]][1] += r["pts_a"]
    t = Table(box=box.ROUNDED, border_style="grey35", header_style=DIM, title="Score by quarter",
              title_style=f"bold {GOLD}", title_justify="left", expand=True)
    t.add_column("")
    for q in qs:
        t.add_column("OT" if q == 5 else f"Q{q}", justify="right")
    t.add_column("Final", justify="right", style="bold white")
    for code, j in ((a, 1), (h, 0)):
        t.add_row(Text(f"{code} {nick(code)}", style=f"bold {tcolor(code, a if code == h else None)}"),
                  *[str(by[q][j]) for q in qs], str(sum(by[q][j] for q in qs)))
    return t


def team_stats_table(fc, T):
    h, a = fc["home"], fc["away"]
    t = Table(box=box.ROUNDED, border_style="grey35", title="Team stats", title_style=f"bold {GOLD}",
              title_justify="left", expand=True, show_header=True, header_style="bold")
    t.add_column(Text(a, style=f"bold {tcolor(a)}"), justify="left", ratio=1)
    t.add_column("", justify="center", style=DIM, ratio=1)
    t.add_column(Text(h, style=f"bold {tcolor(h, a)}"), justify="right", ratio=1)
    def f(c, k):
        return {"cmp": lambda: f"{T[c]['cmp']}/{T[c]['pass_att']}",
                "third": lambda: f"{T[c]['third'][0]}-{T[c]['third'][1]}",
                "fourth": lambda: f"{T[c]['fourth'][0]}-{T[c]['fourth'][1]}",
                "sacks": lambda: f"{T[c]['sacks']}-{-int(round(T[c]['sack_yds']))}",
                "rush": lambda: f"{T[c]['rush_att']}-{int(round(T[c]['rush_yds']))}",
                "pen": lambda: f"{T[c]['pen'][0]}-{T[c]['pen'][1]}",
                "top": lambda: mmss(T[c]["top"])}.get(k, lambda: str(int(round(T[c][k]))))()
    for label, k in (("first downs", "first_downs"), ("total yards", "total"), ("passing yards", "net_pass"),
                     ("comp/att", "cmp"), ("sacked-yards", "sacks"), ("rushes-yards", "rush"),
                     ("3rd down", "third"), ("4th down", "fourth"), ("turnovers", "turnovers"),
                     ("punts", "punts"), ("penalties-yards", "pen"), ("plays", "plays"), ("possession", "top")):
        t.add_row(f(a, k), label, f(h, k))
    return t


def box_score(fc, code, other, pstats, longs, T):
    col = tcolor(code, other if code == fc["home"] else None)
    mine = [pid for pid in pstats if team_of(fc, pid) == code]
    def tbl(title, cols):
        t = Table(box=box.SIMPLE_HEAD, header_style=DIM, title=title, title_style=f"bold {col}",
                  title_justify="left", expand=True, pad_edge=False)
        for i, c in enumerate(cols):
            t.add_column(c, justify="left" if i == 0 else "right", ratio=3 if i == 0 else 1)
        return t
    parts = []
    passers = [p for p in mine if pstats[p]["pass_att"] or pstats[p]["sacks"]]
    if passers:
        t = tbl(f"{code} passing", ["", "C/ATT", "YDS", "TD", "INT", "SACK"])
        for p in sorted(passers, key=lambda p: -pstats[p]["pass_att"]):
            s = pstats[p]
            t.add_row(pname(fc, p), f"{s['cmp']}/{s['pass_att']}", str(int(round(s["pass_yds"]))), str(s["pass_td"]),
                      str(s["int"]), str(s["sacks"]))
        parts.append(t)
    rushers = [p for p in mine if pstats[p]["carries"]]
    if rushers:
        t = tbl(f"{code} rushing", ["", "CAR", "YDS", "AVG", "TD", "LONG"])
        for p in sorted(rushers, key=lambda p: (-pstats[p]["rush_yds"], -pstats[p]["carries"])):
            s = pstats[p]
            lg = longs[p]["rush"]
            t.add_row(pname(fc, p), str(s["carries"]), str(int(round(s["rush_yds"]))),
                      f"{s['rush_yds'] / s['carries']:.1f}", str(s["rush_td"]), "" if lg is None else str(int(round(lg))))
        parts.append(t)
    rec = [p for p in mine if pstats[p]["targets"]]
    if rec:
        t = tbl(f"{code} receiving", ["", "REC", "TGT", "YDS", "TD", "LONG"])
        for p in sorted(rec, key=lambda p: (-pstats[p]["rec_yds"], -pstats[p]["targets"])):
            s = pstats[p]
            lg = longs[p]["rec"]
            t.add_row(pname(fc, p), str(s["rec"]), str(s["targets"]), str(int(round(s["rec_yds"]))), str(s["rec_td"]),
                      "" if lg is None else str(int(round(lg))))
        parts.append(t)
    k = T[code]
    kick = Text.assemble(("Kicking  ", f"bold {col}"),
                         (f"FG {k['fg_made']}/{k['fg_att']}" + (f" (long {k['fg_long']})" if k["fg_made"] else ""), "white"),
                         ("   XP ", DIM), (f"{k['xp'][0]}/{k['xp'][1]}", "white"),
                         *((("   2-pt ", DIM), (f"{k['two_made']}/{k['two_att']}", "white")) if k["two_att"] else ()),
                         ("   punts ", DIM), (str(k["punts"]), "white"))
    parts.append(kick)
    return Panel(Group(*parts), title=Text(f" {code} {nick(code)} box score ", style=f"bold {col}"),
                 title_align="left", border_style="grey35", box=box.ROUNDED)


def team_of(fc, pid):
    if isinstance(pid, str) and pid.endswith("_QB2"):
        return pid[:-4]
    for code, T in fc["teams"].items():
        if pid == T.qb or pid in T._r_ids or pid in T._t_ids:
            return code
    return None


def play_by_play(fc, rows):
    h, a = fc["home"], fc["away"]
    out = [Rule(Text(" Play-by-play ", style=f"bold {GOLD}"), style="grey35")]
    def new_grid():
        g = Table.grid(padding=(0, 1), expand=True)
        g.add_column(justify="right", width=5, no_wrap=True)
        g.add_column(width=5, no_wrap=True)
        g.add_column(width=7, no_wrap=True)
        g.add_column(width=5, no_wrap=True)
        g.add_column(ratio=1)
        g.add_column(justify="right", width=14, no_wrap=True)
        return g
    grid, cur_q, cur_team = None, None, None
    for r in rows:
        if r["q"] != cur_q:
            if grid is not None:
                out.append(grid)
            cur_q, cur_team = r["q"], None
            label = "Overtime" if r["q"] == 5 else f"Quarter {r['q']}"
            out.append(Rule(Text(f" {label} ", style="bold white"), style="grey35", align="left"))
            grid = new_grid()
        if r["team"] != cur_team:
            cur_team = r["team"]
            col = tcolor(cur_team, a if cur_team == h else None)
            grid.add_row("", "", "", Text("▸", style=col),
                         Text.assemble((f"{cur_team} ball", f"bold {col}"), (f" at {spot(fc, cur_team, r['yl'])}", DIM)), "")
        tag, sty, txt = describe(fc, r)
        dd = f"{r['down']}&{int(round(r['togo']))}"
        scored = r["pts_h"] or r["pts_a"]
        score = Text(f"{a} {r['as_']}-{r['hs']} {h}", style="bold white") if scored else Text("")
        style = None
        if scored:
            style = "on #1F3A2A" if (r["result"] == "TD" or (r["fg"] and r["result"] == "good")) and \
                (r["pts_h"] if r["team"] == h else r["pts_a"]) else "on #3A1F1F"
        grid.add_row(Text(mmss(r["qclock"]), style=DIM), Text(dd, style=DIM), Text(spot(fc, r["team"], r["yl"]), style=DIM),
                     Text(tag, style=sty), Text(txt, style="white"), score, style=style)
    if grid is not None:
        out.append(grid)
    return Group(*out)


def scoring_summary(fc, rows):
    h, a = fc["home"], fc["away"]
    t = Table(box=box.ROUNDED, border_style="grey35", title="Scoring summary", title_style=f"bold {GOLD}",
              title_justify="left", expand=True, header_style=DIM)
    t.add_column("Q", width=3)
    t.add_column("Time", width=6)
    t.add_column("Team", width=5)
    t.add_column("Play", ratio=1)
    t.add_column("Score", justify="right", width=11)
    for r in rows:
        if not (r["pts_h"] or r["pts_a"]):
            continue
        code = h if r["pts_h"] else a
        _, _, txt = describe(fc, r)
        t.add_row("OT" if r["q"] == 5 else str(r["q"]), mmss(r["qclock"]),
                  Text(code, style=f"bold {tcolor(code, a if code == h else None)}"), txt,
                  Text(f"{r['as_']}-{r['hs']}", style="bold white"))
    return t


# ---------------------------------------------------------------- averages over every sim

def averages(fc, S, margin, total, P):
    h, a = fc["home"], fc["away"]
    n = len(S)
    hw = float((margin > 0).mean() + 0.5 * (margin == 0).mean())
    ha, aa = S.h_pts.mean(), S.a_pts.mean()
    ca, chh = tcolor(a), tcolor(h, a)
    W = 30
    na = int(round(W * (1 - hw)))
    bar = Text.assemble(("█" * na, ca), ("█" * (W - na), chh))
    fav, by = (h, margin.mean()) if margin.mean() >= 0 else (a, -margin.mean())
    head = Table.grid(expand=True)
    head.add_column(justify="left", ratio=1)
    head.add_column(justify="center", ratio=2)
    head.add_column(justify="right", ratio=1)
    qbs = fc["names"]
    head.add_row(Text.assemble((f"{a} {nick(a)}", f"bold {ca}"), (f"  {qbs.get(fc['away_qb'], '')}", DIM)),
                 Text(""), Text.assemble((f"{qbs.get(fc['home_qb'], '')}  ", DIM), (f"{h} {nick(h)}", f"bold {chh}")))
    head.add_row(Text(f"{aa:.1f}", style="bold white"), Text(f"{fav} by {by:.1f}", style=DIM),
                 Text(f"{ha:.1f}", style="bold white"))
    head.add_row(Text(f"{100 * (1 - hw):.0f}% win", style=ca), bar, Text(f"{100 * hw:.0f}% win", style=chh))
    head.add_row("", Text(f"total {total.mean():.1f}  (80% of games {total.quantile(.1):.0f}-{total.quantile(.9):.0f})"
                          f"   median score {a} {S.a_pts.median():.0f} - {h} {S.h_pts.median():.0f}", style=DIM), "")
    parts = [Panel(head, border_style="grey35", box=box.ROUNDED,
                   title=Text(f" Averages across {n:,} simulated games ", style=f"bold {GOLD}"), title_align="left")]

    t = Table(box=box.ROUNDED, border_style="grey35", title="Team averages", title_style=f"bold {GOLD}",
              title_justify="left", expand=True, header_style="bold")
    t.add_column(Text(a, style=f"bold {ca}"), ratio=1)
    t.add_column("", justify="center", style=DIM, ratio=1)
    t.add_column(Text(h, style=f"bold {chh}"), justify="right", ratio=1)
    for label, k in (("points", "pts"), ("first downs", "first_downs"), ("pass yards", "pass_yds"),
                     ("rush yards", "rush_yds"), ("plays", "plays"), ("sacks allowed", "sacks"),
                     ("turnovers", "turnovers"), ("touchdowns", "td"), ("field goals", "fg_made"), ("punts", "punts")):
        t.add_row(f"{S['a_' + k].mean():.1f}", label, f"{S['h_' + k].mean():.1f}")
    parts.append(t)

    for code in (a, h):
        parts.append(player_averages(fc, code, P))
    parts.append(Text("Player numbers include the tested median corrections, the same ones the dashboard uses. "
                      "Ranges are the middle 80% of simulated games. Every player with at least one touch or "
                      "target per 10 games is listed.", style=DIM))
    return parts


def player_averages(fc, code, P):
    other = fc["away"] if code == fc["home"] else fc["home"]
    col = tcolor(code, other if code == fc["home"] else None)
    pool = [pid for pid in P if team_of(fc, pid) == code]
    fx = lambda ps, k: MEDIAN_FIX.get(f"{ps}|{k}", 1.0)
    rng = lambda v, f: f"{v.quantile(.1) * f:.0f}-{v.quantile(.9) * f:.0f}"
    def tbl(title, cols):
        t = Table(box=box.SIMPLE_HEAD, header_style=DIM, title=title, title_style=f"bold {col}",
                  title_justify="left", expand=True, pad_edge=False)
        for i, c in enumerate(cols):
            if i == 0:
                t.add_column(c, ratio=1, no_wrap=True, overflow="ellipsis")
            else:
                t.add_column(c, justify="right", no_wrap=True)
        return t
    qt = tbl(f"{code} passing", ["", "C/ATT", "YDS", "80% RANGE", "TD", "INT", "RUSH"])
    rt = tbl(f"{code} rushing", ["", "POS", "CAR", "YDS", "80% RANGE"])
    ct = tbl(f"{code} receiving", ["", "POS", "TGT", "REC", "YDS", "80% RANGE"])
    tds, skill = [], []
    for pid in pool:
        d = P[pid]
        ps = ppos(fc, code, pid)
        td = float(((d.rush_td + d.rec_td) >= 1).mean())
        if ps == "QB":
            if d.pass_att.mean() < 0.1 and d.carries.mean() < 0.1:
                continue
            qt.add_row(pname(fc, pid), f"{d.cmp.mean() * fx('QB', 'cmp'):.1f}/{d.pass_att.mean() * fx('QB', 'pass_att'):.1f}",
                       f"{d.pass_yds.mean():.0f}", rng(d.pass_yds, 1.0) if d.pass_att.mean() >= 5 else "",
                       f"{d.pass_td.mean():.1f}", f"{d.int.mean():.1f}", f"{d.rush_yds.mean() * fx('QB', 'rush_yds'):.0f}")
            if d.carries.mean() >= 0.1:
                rt.add_row(pname(fc, pid), "QB", f"{d.carries.mean():.1f}", f"{d.rush_yds.mean() * fx('QB', 'rush_yds'):.0f}",
                           rng(d.rush_yds, fx("QB", "rush_yds")) if d.carries.mean() >= 3 else "")
        elif d.carries.mean() + d.targets.mean() >= 0.1:
            skill.append((POS_ORDER.get(ps, 3), pid, ps, d))
        else:
            continue
        tds.append((td_prob(td, ps), pid))
    for _, pid, ps, d in sorted(skill, key=lambda x: (x[0], -x[3].carries.mean())):
        if d.carries.mean() >= 0.1:
            f = fx(ps, "rush_yds")
            rt.add_row(pname(fc, pid), ps, f"{d.carries.mean():.1f}", f"{d.rush_yds.mean() * f:.0f}",
                       rng(d.rush_yds, f) if d.carries.mean() >= 3 else "")
    for _, pid, ps, d in sorted(skill, key=lambda x: (x[0] if x[0] else 9, -x[3].targets.mean())):
        if d.targets.mean() >= 0.1:
            f = fx(ps, "rec_yds")
            ct.add_row(pname(fc, pid), ps, f"{d.targets.mean():.1f}", f"{d.rec.mean():.1f}", f"{d.rec_yds.mean() * f:.0f}",
                       rng(d.rec_yds, f) if d.targets.mean() >= 2 else "")
    items = [Text.assemble((pname(fc, pid), "white"), (f" {100 * p_:.0f}%", GOLD))
             for p_, pid in sorted(tds, key=lambda x: -x[0]) if p_ >= 0.01]
    td_block = Group(Text(f"{code} anytime touchdown", style=f"bold {col}"), Columns(items, padding=(0, 3), equal=True))
    return Panel(Group(qt, rt, ct, td_block), title=Text(f" {code} {nick(code)} player averages ", style=f"bold {col}"),
                 title_align="left", border_style="grey35", box=box.ROUNDED)


# ---------------------------------------------------------------- the whole report

def build(fc, S, margin, total, P, site, week, actual=None):
    h, a = fc["home"], fc["away"]
    i = pick_typical(fc)
    stats, pstats, log = replay(fc, i, penalties=True)
    rows = play_rows(fc, log)
    T, longs = game_stats(fc, rows, stats, pstats)
    title = Text.assemble(("GRIDIRON  ", f"bold {GOLD}"), (f"{a} {nick(a)}", f"bold {tcolor(a)}"), ("  at  " if site != "neutral site" else "  vs  ", DIM),
                          (f"{h} {nick(h)}", f"bold {tcolor(h, a)}"),
                          (f"\n{fc['season']} week {week} · {site} · {len(S):,} simulated games", DIM))
    if fc.get("weather_note"):
        title.append(f"\nWeather: {fc['weather_note']}", style=DIM)
    out = [Panel(title, border_style=GOLD, box=box.HEAVY), Text("")]
    out.append(Rule(Text(" MOST COMMON GAME ", style=f"bold black on {GOLD}"), style=GOLD))
    out.append(Text(f"Game #{i + 1:,} of {len(S):,} · closest to the median score for both teams",
                    style=DIM, justify="center"))
    out += [score_by_quarter(fc, rows), team_stats_table(fc, T),
            box_score(fc, a, h, pstats, longs, T), box_score(fc, h, a, pstats, longs, T),
            scoring_summary(fc, rows), play_by_play(fc, rows), Text("")]
    out.append(Rule(Text(" 10,000-SIM AVERAGES " if len(S) == 10000 else f" {len(S):,}-SIM AVERAGES ",
                         style=f"bold black on {GOLD}"), style=GOLD))
    out += averages(fc, S, margin, total, P)
    if actual:
        out.append(Panel(Text(f"Actual result: {a} {actual[1]} - {h} {actual[0]}", style="bold white"),
                         border_style=GREEN, box=box.ROUNDED))
    return out, (stats, pstats, rows, T)
