"""Build the Gridiron website (static HTML) from the latest report, odds snapshot and ledger.

    python scripts/build_site.py 2026 14            # writes site/ (index.html, games/*.html, assets/)
    python scripts/build_site.py 2026 14 --open     # and open it in the browser

Publish: site/ is a plain folder of HTML. Put it in a GitHub repo with GitHub Pages turned on (or push it to the
repo you use for your other boards), and the link updates every time you rebuild and push.

Your own files (the generator never overwrites them):
    site/assets/logos/<TEAM>.png  (or .svg)   team logos, e.g. MIN.png, NE.png; missing ones show the team code
    data/simcast.json                          {"2026_14_MIN_NE": {"youtube": "VIDEO_ID"}} or {"mp4": "videos/x.mp4", "src": "<simcast-videos raw url>"}
Player headshots come from the free nflverse player file (links to NFL.com images).
"""
import argparse
import html
import json
import shutil
import sys
import webbrowser
from datetime import datetime
from pathlib import Path

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
REP = ROOT / "data" / "report"
SITE = ROOT / "site"
FONTS = ("https://fonts.googleapis.com/css2?family=Barlow+Condensed:wght@600;700;800"
         "&family=Inter:wght@400;500;600&family=VT323&display=swap")
COLORS = {"ARI": "#97233F", "ATL": "#A71930", "BAL": "#241773", "BUF": "#00338D", "CAR": "#0085CA", "CHI": "#0B162A",
          "CIN": "#FB4F14", "CLE": "#311D00", "DAL": "#041E42", "DEN": "#FB4F14", "DET": "#0076B6", "GB": "#203731",
          "HOU": "#03202F", "IND": "#002C5F", "JAX": "#006778", "KC": "#E31837", "LV": "#A5ACAF", "LAC": "#0080C6",
          "LA": "#003594", "MIA": "#008E97", "MIN": "#4F2683", "NE": "#6B86B8", "NO": "#D3BC8D", "NYG": "#0B2265",
          "NYJ": "#125740", "PHI": "#004C54", "PIT": "#FFB612", "SF": "#AA0000", "SEA": "#69BE28", "TB": "#D50A0A",
          "TEN": "#4B92DB", "WAS": "#5A1414"}
NICK = {"ARI": "Cardinals", "ATL": "Falcons", "BAL": "Ravens", "BUF": "Bills", "CAR": "Panthers", "CHI": "Bears",
        "CIN": "Bengals", "CLE": "Browns", "DAL": "Cowboys", "DEN": "Broncos", "DET": "Lions", "GB": "Packers",
        "HOU": "Texans", "IND": "Colts", "JAX": "Jaguars", "KC": "Chiefs", "LV": "Raiders", "LAC": "Chargers",
        "LA": "Rams", "MIA": "Dolphins", "MIN": "Vikings", "NE": "Patriots", "NO": "Saints", "NYG": "Giants",
        "NYJ": "Jets", "PHI": "Eagles", "PIT": "Steelers", "SF": "49ers", "SEA": "Seahawks", "TB": "Buccaneers",
        "TEN": "Titans", "WAS": "Commanders"}
CITY = {"ARI": "Arizona", "ATL": "Atlanta", "BAL": "Baltimore", "BUF": "Buffalo", "CAR": "Carolina", "CHI": "Chicago",
        "CIN": "Cincinnati", "CLE": "Cleveland", "DAL": "Dallas", "DEN": "Denver", "DET": "Detroit", "GB": "Green Bay",
        "HOU": "Houston", "IND": "Indianapolis", "JAX": "Jacksonville", "KC": "Kansas City", "LV": "Las Vegas",
        "LAC": "Los Angeles", "LA": "Los Angeles", "MIA": "Miami", "MIN": "Minnesota", "NE": "New England",
        "NO": "New Orleans", "NYG": "New York", "NYJ": "New York", "PHI": "Philadelphia", "PIT": "Pittsburgh",
        "SF": "San Francisco", "SEA": "Seattle", "TB": "Tampa Bay", "TEN": "Tennessee", "WAS": "Washington"}
ESPN_CODE = {"LA": "lar", "WAS": "wsh"}
STAT_LABEL = {"pass_yds": "Passing yards", "pass_att": "Pass attempts", "cmp": "Completions", "rush_yds": "Rushing yards",
              "rec": "Receptions", "rec_yds": "Receiving yards", "atd": "Anytime TD"}
YARDS = {"pass_yds", "rush_yds", "rec_yds"}
E = html.escape


def load(name):
    p = REP / f"{name}.json"
    return json.loads(p.read_text())["rows"] if p.exists() else []


def ct_time(kick):
    """'2026-12-10 20:15' (ET) -> 'Thu 7:15 PM CT'"""
    try:
        t = pd.Timestamp(kick) - pd.Timedelta(hours=1)
        return t.strftime("%a ") + t.strftime("%I:%M %p").lstrip("0") + " CT"
    except Exception:
        return kick


def line_text(team_home, team_away, home_margin):
    if home_margin is None:
        return "—"
    fav = team_home if home_margin > 0 else team_away
    return f"{fav} -{abs(home_margin):.1f}".replace(".0", "") if abs(home_margin) % 1 == 0 else f"{fav} -{abs(home_margin):.1f}"


class Ctx:
    """Everything the pages need, loaded once."""

    def __init__(self, season, week):
        self.season, self.week = season, week
        pre = f"{season}_{week:02d}_"
        self.slate = sorted([r for r in load("slate") if r["game_id"].startswith(pre)], key=lambda r: (r["kickoff"], r["game_id"]))
        self.teams = {(r["game_id"], r["team"]): r for r in load("team_stats")}
        self.players = [r for r in load("players") if r.get("game_id", "").startswith(pre)]
        self.props = [r for r in load("props") if r["game_id"].startswith(pre)]
        self.extras = {r["game_id"]: r for r in load("extras")}
        self.boxes = {r["game_id"]: r for r in load("boxscores")}
        from gridiron.flags import Flags
        self.flags = Flags(season, week)
        pl = pd.read_parquet(ROOT / "data" / "raw" / "players.parquet")
        self.full = dict(zip(pl.gsis_id, pl.display_name))
        self.shot = {k: v for k, v in zip(pl.gsis_id, pl.get("headshot", pd.Series(dtype=str))) if isinstance(v, str)}
        tr = ROOT / "data" / "track_record.json"
        self.track = json.loads(tr.read_text()) if tr.exists() else {"markets": {}, "tiers": []}
        sc = ROOT / "data" / "simcast.json"
        self.simcast = json.loads(sc.read_text()) if sc.exists() else {}
        self.lines = self._lines()
        self.picks, self.games_led = self._ledger()

    # ---------------- odds snapshot -> main line per player/stat (median across books)
    def _lines(self):
        from gridiron import odds
        snaps = sorted((ROOT / "data" / "odds").glob(f"{self.season}_wk{self.week:02d}_*.parquet"),
                       key=lambda p: p.stat().st_mtime)
        snaps = [p for p in snaps if "test" not in p.name]
        if not snaps:
            return {}
        s = pd.read_parquet(snaps[-1])
        s = s[~s.alt.astype(bool)]
        out = {}
        for (pl, st), g in s.groupby(["player", "stat"]):
            ln = float(g.line.median())
            over = g[(g.line == ln) & g.side.isin(["OVER", "YES"])].odds
            under = g[(g.line == ln) & g.side.isin(["UNDER", "NO"])].odds
            out[(odds.norm(pl), st)] = {"line": ln, "over": None if over.empty else float(over.median()),
                                        "under": None if under.empty else float(under.median()),
                                        "snap": snaps[-1].stem.split("_")[-1]}
        return out

    def _ledger(self):
        led = ROOT / "predictions" / "ledger"
        P = pd.read_csv(led / "picks.csv") if (led / "picks.csv").exists() else pd.DataFrame()
        G = pd.read_csv(led / "games.csv") if (led / "games.csv").exists() else pd.DataFrame()
        return P, G

    def name(self, pid, fallback=""):
        return self.full.get(pid) or fallback or str(pid)


# ------------------------------------------------------------------ small pieces
def logo(team, size):
    for ext in ("png", "svg", "webp"):
        if (SITE / "assets" / "logos" / f"{team}.{ext}").exists():
            return (f'<div class="logo" style="width:{size}px;height:{size}px;border:2px solid {COLORS.get(team, "#333")}">'
                    f'<img src="{{ROOT}}assets/logos/{team}.{ext}" alt="{team} logo"></div>')
    return (f'<div class="logo" style="width:{size}px;height:{size}px;border:2px solid {COLORS.get(team, "#333")};'
            f'font-size:{max(11, size // 3)}px">{team}</div>')


def headshot(C, pid, name, team, size):
    ini = "".join(w[0] for w in name.replace(".", " ").split()[:2]).upper()
    url = C.shot.get(pid)
    inner = (f'<span style="position:absolute">{ini}</span><img src="{E(url)}" alt="" loading="lazy" style="position:relative" '
             f'onerror="this.remove()">' if url else ini)
    return (f'<div class="head" style="width:{size}px;height:{size}px;border:2px solid {COLORS.get(team, "#333")};'
            f'font-size:{max(11, size // 4)}px">{inner}</div>')


def odds_txt(o):
    return "—" if o is None else (f"+{int(o)}" if o > 0 else str(int(o)))


def page(title, body, active, root=""):
    nav = [("Slate", f"{root}index.html#slate"), ("Picks", f"{root}index.html#picks"), ("Record", f"{root}index.html#record")]
    links = "".join(f'<a href="{u}" class="{"on" if n == active else ""}">{n}</a>' for n, u in nav)
    return f"""<!doctype html>
<html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1">
<title>{E(title)}</title><link rel="stylesheet" href="{FONTS}"><link rel="stylesheet" href="{root}assets/site.css">
<link rel="icon" type="image/svg+xml" href="{root}assets/brand/gridiron_watermark.svg"><link rel="apple-touch-icon" href="{root}assets/brand/gridiron_profile.png">
<meta name="apple-mobile-web-app-capable" content="yes"></head><body>
<header class="top"><div class="wrap topbar"><a class="brand" href="{root}index.html"><img src="{root}assets/brand/gridiron_watermark.svg" alt="" width="44" height="44" style="display:block"><span class="led" style="font-size:40px">GRIDIRON</span>
<span class="lbl" style="font-size:13px">10,000 sims per game</span></a><nav class="menu">{links}</nav></div></header>
<div class="wrap"><main>{body.replace('{ROOT}', root)}</main>
<div class="foot">Gridiron projections are simulations, not guarantees. Generated {datetime.now().strftime('%a %b %d, %I:%M %p')}.</div></div>
</body></html>"""


# ------------------------------------------------------------------ the scoreboard (featured / game header)
def scoreboard(C, g):
    h, a = g["home"], g["away"]
    gm = g["proj_margin"]
    vs = g.get("vegas_spread_home")
    full = {"h": C.teams.get((g["game_id"], h), {}), "a": C.teams.get((g["game_id"], a), {})}
    vt = g.get("vegas_total")

    def side(team, pts, win, right=False):
        block = (f'<div style="text-align:{"right" if right else "left"}"><div class="cond" style="font-size:38px">{team}</div>'
                 f'<div class="led big">{pts}</div><div class="lbl" style="font-size:13px">{win:.0f}% to win</div></div>')
        return f'<div class="team">{block + logo(team, 104) if right else logo(team, 104) + block}</div>'

    mid = f"""<div class="g3" style="text-align:center">
<div class="tile"><div class="lbl" style="font-size:12px">Total</div><div class="led" style="font-size:40px">{g['proj_total']}</div><div class="muted" style="font-size:12px">Vegas {vt if vt is not None else '—'}</div></div>
<div class="tile"><div class="lbl" style="font-size:12px">Gridiron</div><div class="led" style="font-size:40px">{-abs(gm):.1f}</div><div class="muted" style="font-size:12px">{h if gm > 0 else a}</div></div>
<div class="tile"><div class="lbl" style="font-size:12px">Vegas</div><div class="ledw" style="font-size:40px">{('-' + format(abs(vs), 'g')) if vs is not None else '—'}</div><div class="muted" style="font-size:12px">{(h if vs > 0 else a) if vs is not None else ''}</div></div></div>"""
    return f"""<div class="card hot" style="display:flex;flex-direction:column;gap:18px;padding:24px 28px">
<div style="display:flex;flex-wrap:wrap;justify-content:space-between;gap:8px"><span class="lbl">{E(ct_time(g['kickoff']))}</span><span class="lbl">Projected final · {g['sims']:,} sims</span></div>
<div class="board">{side(a, g['away_pts'], g['away_win_pct'])}{mid}{side(h, g['home_pts'], g['home_win_pct'], right=True)}</div></div>"""


def game_card(C, g, href):
    h, a = g["home"], g["away"]
    vs = g.get("vegas_spread_home")
    vl = "—" if vs is None else f"{h if vs > 0 else a} -{abs(vs):g}"
    gl = f"{h if g['proj_margin'] > 0 else a} -{abs(g['proj_margin']):.1f}"
    aw = g["away_win_pct"]

    def line(team, pts, win):
        return (f'<div style="display:flex;align-items:center;gap:12px">{logo(team, 40)}<span class="cond" style="font-size:26px;font-weight:700;letter-spacing:1px">{team}</span>'
                f'<span class="muted" style="font-size:13px">{win:.0f}%</span></div><span class="led" style="font-size:44px">{pts}</span>')
    return f"""<a class="card gcard" href="{href}">
<div class="ghead"><span class="lbl" style="font-size:13px">{E(ct_time(g['kickoff']))}</span><span class="lbl" style="font-size:13px">Total {g['proj_total']} · Vegas {g.get('vegas_total') or '—'}</span></div>
<div style="display:grid;grid-template-columns:1fr auto;row-gap:8px;align-items:center">{line(a, g['away_pts'], aw)}{line(h, g['home_pts'], g['home_win_pct'])}</div>
<div class="bar" style="background:{COLORS.get(h, '#555')}"><span style="width:{aw}%;background:{COLORS.get(a, '#999')}"></span></div>
<div class="gfoot"><span><span class="lbl" style="font-size:12px">Gridiron</span> <span class="led gnum">{gl}</span></span><span><span class="lbl" style="font-size:12px">Vegas</span> <span class="ledw gnum">{vl}</span></span></div></a>"""


# ------------------------------------------------------------------ game page sections
def video_block(C, gid):
    v = C.simcast.get(gid, {})
    if v.get("youtube"):
        inner = f'<iframe src="https://www.youtube-nocookie.com/embed/{E(v["youtube"])}" title="SimCast" allowfullscreen></iframe>'
    elif v.get("mp4"):
        src = v["mp4"] if str(v["mp4"]).startswith("http") else "{ROOT}" + v["mp4"]
        inner = (f'<video src="{E(src)}" controls playsinline preload="metadata"></video>'
                 f'<a class="lbl" style="position:absolute;right:12px;bottom:10px" href="{E(src)}">Open video ↗</a>')
    else:
        inner = '<span class="lbl">SimCast video coming for this game</span>'
    return f'<div class="card video">{inner}</div>'


def qb_cards(C, gid):
    out = []
    g = next(x for x in C.slate if x["game_id"] == gid)
    qbs = [p for p in C.players if p["game_id"] == gid and p.get("pos") == "QB"]
    qbs.sort(key=lambda p: p["team"] != g["away"])
    for r in qbs:
        nm = C.name(r["player_id"], r["player"])
        out.append(f"""<div class="card" style="display:flex;align-items:center;gap:14px">{headshot(C, r['player_id'], nm, r['team'], 60)}
<div style="flex:1;min-width:0"><div class="lbl" style="font-size:12px">{r['team']} · QB</div><div style="font-weight:600;font-size:16px;margin:2px 0 6px">{E(nm)}</div>
<div style="display:flex;flex-wrap:wrap;gap:16px;align-items:baseline"><span><span class="led" style="font-size:28px">{r.get('cmp_med', 0):.0f}/{r.get('pass_att_med', 0):.0f}</span> <span class="lbl" style="font-size:11px">cmp</span></span>
<span><span class="led" style="font-size:28px">{r.get('pass_yds_med', 0):.0f}</span> <span class="lbl" style="font-size:11px">yds</span></span>
<span><span class="led" style="font-size:28px">{r.get('pass_td', 0):.1f}</span> <span class="lbl" style="font-size:11px">td</span></span></div></div></div>""")
    return f'<div class="g2 qbs" style="gap:20px">{"".join(out)}</div>'


def team_stats(C, g):
    a, h = C.teams.get((g["game_id"], g["away"]), {}), C.teams.get((g["game_id"], g["home"]), {})
    rows = [("Passing yards", "pass_yds"), ("Rushing yards", "rush_yds"), ("Plays", "plays"), ("Sacks taken", "sacks"), ("Turnovers", "turnovers")]
    fmt = lambda v, k: "—" if v is None else (f"{v:.0f}" if k in ("pass_yds", "rush_yds", "plays") else f"{v:.1f}")
    body = "".join(f'<div class="trow" style="grid-template-columns:1fr 76px 76px"><span class="soft" style="font-size:14px">{lab}</span>'
                   f'<span class="led" style="font-size:28px;text-align:right">{fmt(a.get(k), k)}</span><span class="led" style="font-size:28px;text-align:right">{fmt(h.get(k), k)}</span></div>'
                   for lab, k in rows)
    return (f'<div class="card" style="display:flex;flex-direction:column;gap:10px"><div style="display:grid;grid-template-columns:1fr 76px 76px">'
            f'<span class="lbl">Team stats</span><span class="lbl" style="text-align:right">{g["away"]}</span><span class="lbl" style="text-align:right">{g["home"]}</span></div>{body}</div>')


def player_medians(C, gid, k=6):
    ps = [p for p in C.players if p["game_id"] == gid and p.get("pos") in ("RB", "WR", "TE")]
    ps.sort(key=lambda p: -(p.get("rush_yds_med", 0) + p.get("rec_yds_med", 0)))
    rows = []
    for p in ps[:k]:
        nm = C.name(p["player_id"], p["player"])
        if p["pos"] == "RB":
            a_, au, b_, bu = p.get("carries_med", 0), "car", p.get("rush_yds_med", 0), "yds"
        else:
            a_, au, b_, bu = p.get("rec_med", 0), "rec", p.get("rec_yds_med", 0), "yds"
        rows.append(f"""<div class="trow" style="grid-template-columns:auto 1fr auto">{headshot(C, p['player_id'], nm, p['team'], 42)}
<div style="min-width:0"><div style="font-size:14px;font-weight:600">{E(nm)} <span class="muted" style="font-weight:400">{p['team']} {p['pos']}</span>{q_badge(p)}</div>
<div style="display:flex;gap:12px;align-items:baseline"><span><span class="led" style="font-size:24px">{a_:.0f}</span> <span class="lbl" style="font-size:11px">{au}</span></span><span><span class="led" style="font-size:24px">{b_:.0f}</span> <span class="lbl" style="font-size:11px">{bu}</span></span></div></div>
<span class="led" style="font-size:26px">{p.get('anytime_td_pct', 0):.0f}%</span></div>""")
    return (f'<div class="card" style="display:flex;flex-direction:column;gap:10px"><div style="display:flex;justify-content:space-between">'
            f'<span class="lbl">Player medians</span><span class="lbl">Anytime TD</span></div>{"".join(rows)}</div>')


def whatif(C, gid):
    x = C.extras.get(gid)
    if not x or not x.get("scripts"):
        return ""
    tiles = []
    for s in x["scripts"][:4]:
        ln = "".join(f'<span>{E(l["label"])}</span><span class="led" style="font-size:22px">{l["v"] if l["v"] is not None else "—"}</span>' for l in s["lines"])
        tiles.append(f"""<div class="tile" style="display:flex;flex-direction:column;gap:8px;padding:14px">
<div class="lbl" style="color:var(--text)">{E(s['name'])}</div><div style="display:flex;align-items:baseline;gap:8px"><span class="led" style="font-size:48px">{s['pct']}%</span><span class="muted" style="font-size:12px">of sims</span></div>
<div class="soft" style="font-size:13px">Typical final <b style="color:var(--text)">{E(s['score'])}</b></div>
<div style="display:grid;grid-template-columns:1fr auto;row-gap:4px;border-top:1px solid var(--line2);padding-top:8px;font-size:13px;color:var(--muted)">{ln}</div></div>""")
    return (f'<div class="card" style="display:flex;flex-direction:column;gap:12px"><div style="display:flex;flex-wrap:wrap;justify-content:space-between;gap:6px">'
            f'<span class="lbl">What if · the most common game scripts</span><span class="lbl">Most common exact score: {E(x.get("common_score", ""))}</span></div>'
            f'<div class="g4">{"".join(tiles)}</div></div>')


def prop_board(C, g):
    from gridiron import odds
    from gridiron.props import p_over, calibrate
    gid = g["game_id"]
    rows = [r for r in C.props if r["game_id"] == gid and r["stat"] in STAT_LABEL]
    rows.sort(key=lambda r: (r["stat"] not in ("pass_yds",), -(r["median"] if r["stat"] in YARDS else 10 * r["median"])))
    tr = C.track.get("markets", {})
    out = []
    shown = 0
    for r in rows:
        if r["stat"] in ("pass_att", "cmp") or shown >= 10:
            continue
        nm = C.name(r["player_id"], r["player"])
        L = C.lines.get((odds.norm(nm), r["stat"]))
        pc = r["pcts"]
        rng = f"{pc[len(pc) // 10]:.0f}-{pc[-len(pc) // 10 - 1]:.0f}" if len(pc) >= 10 else ""
        if L:
            po = calibrate(p_over(pc, L["line"]), r)
            pick = "OVER" if po >= 0.5 else "UNDER"
            p = po if pick == "OVER" else 1 - po
            price = L["over"] if pick == "OVER" else L["under"]
            edge = None if price is None else p - odds.implied(price)
            line_txt = f'<span class="ledw" style="font-size:24px">{L["line"]:g}</span>'
            hit_txt = f'<span class="led" style="font-size:24px">{100 * p:.0f}%</span> <span class="muted" style="font-size:12px">{pick.lower()} {odds_txt(price)}</span>'
            edge_txt = "—" if edge is None else f'<span class="{"edgepos" if edge > 0 else "muted"}">{100 * edge:+.1f}%</span>'
        else:
            pick = None
            line_txt, hit_txt, edge_txt = '<span class="faint">no line yet</span>', "—", "—"
        why = C.flags.get(r["player_id"], r["team"], r["stat"])
        m = tr.get(r["stat"], {})
        o, u = m.get("over"), m.get("under")
        rec = (f"overs {100 * o['hit']:.0f}% · unders {100 * u['hit']:.0f}%" if o and u else "—")
        if pick and m.get(pick.lower()):
            rec = f'<b style="color:var(--text)">{pick.lower()}s {100 * m[pick.lower()]["hit"]:.0f}%</b> ({m[pick.lower()]["n"]})'
        out.append(f"""<tr><td><div style="display:flex;align-items:center;gap:10px">{headshot(C, r['player_id'], nm, r['team'], 34)}<span><b>{E(nm)}</b>{thin_badge(why)}<br><span class="muted" style="font-size:12px">{STAT_LABEL[r['stat']]}</span>{thin_note(why)}</span></div></td>
<td data-l="Median"><span class="led" style="font-size:28px">{r['median']:.0f}</span></td><td data-l="80% range"><span class="ledw" style="font-size:22px;color:var(--soft)">{rng}</span></td>
<td data-l="Line">{line_txt}</td><td data-l="Pick" class="pk">{hit_txt}</td><td data-l="Edge">{edge_txt}</td><td data-l="This market" class="soft" style="font-size:13px">{rec}</td></tr>""")
        shown += 1
    snap = next(iter(C.lines.values()), {}).get("snap", "") if C.lines else ""
    return f"""<div class="card" style="display:flex;flex-direction:column;gap:10px"><div style="display:flex;flex-wrap:wrap;justify-content:space-between;gap:6px">
<span class="lbl">Prop board{' · lines: ' + E(snap) + ' snapshot' if snap else ''}</span><span class="lbl">Track record = Gridiron's side picks vs real lines</span></div>
<div class="scroll"><table class="props"><tr><th class="lbl" style="font-size:12px">Player · prop</th><th class="lbl" style="font-size:12px">Median</th><th class="lbl" style="font-size:12px">80% range</th>
<th class="lbl" style="font-size:12px">Line</th><th class="lbl" style="font-size:12px">Gridiron side</th><th class="lbl" style="font-size:12px">Edge</th><th class="lbl" style="font-size:12px">This market</th></tr>{''.join(out)}</table></div></div>"""


def hists(C, gid):
    x = C.extras.get(gid)
    if not x or not x.get("hists"):
        return ""
    from gridiron import odds
    cards = []
    for hg in x["hists"]:
        b = hg["bins"]
        mx = max(b) or 1
        L = C.lines.get((odds.norm(C.name(hg["player_id"], hg["player"])), hg["stat"]))
        cut = L["line"] if L else hg["median"]
        bars = "".join(f'<div style="height:{100 * v / mx:.0f}%;background:{"#FFB547" if i * 10 + 5 >= cut else "#3A4766"}"></div>' for i, v in enumerate(b))
        what = f"over the book line ({cut:g})" if L else f"at or above the median ({cut})"
        cards.append(f"""<div class="card" style="display:flex;flex-direction:column;gap:10px"><div style="display:flex;justify-content:space-between;gap:8px"><span class="lbl">{E(C.name(hg['player_id'], hg['player']))} · {STAT_LABEL.get(hg['stat'], hg['stat']).lower()}</span><span class="lbl">10,000 sims</span></div>
<div class="hist">{bars}</div><div style="display:flex;justify-content:space-between;font-size:12px" class="muted"><span>0</span><span>{hg['top'] // 2}</span><span>{hg['top']}</span></div>
<div class="soft" style="display:flex;flex-wrap:wrap;gap:16px;font-size:13px"><span><span style="display:inline-block;width:10px;height:10px;border-radius:2px;background:#FFB547;margin-right:6px"></span>{what}</span><span class="muted">{hg['past']}% of sims go past {hg['top']}</span></div></div>""")
    return f'<div class="halves">{"".join(cards)}</div>'


def changes(C, g):
    from gridiron.forecast import Context
    if not hasattr(C, "fctx"):
        C.fctx = Context()
    ctx, season, week = C.fctx, C.season, C.week
    items = [("QB", f"{E(g.get('away_qb', ''))} ({g['away']}) vs {E(g.get('home_qb', ''))} ({g['home']})")]
    try:
        inj = ctx.injuries(season)
        wk = week if len(inj[inj.week == week]) else int(inj[inj.week < week].week.max())
        x = inj[(inj.week == wk) & inj.team.isin([g["home"], g["away"]]) & inj.report_status.isin(["Out", "Doubtful"])]
        names = [f"{r.team} {r.position} {r.full_name} ({r.report_status})" for r in x.itertuples()][:8]
        tag = "this week" if wk == week else f"Week {wk} report (this week's not out yet)"
        items.append(("Injuries", f"{tag}: " + ("; ".join(E(n) for n in names) if names else "none listed")))
    except Exception:
        pass
    try:
        ol = {t: ctx.ol_out(season, week, t) for t in (g["away"], g["home"])}
        txt = "; ".join(f"{t}: {v:.1f} starter(s) out (rush yards lowered)" for t, v in ol.items() if v > 0) or "No offensive line starters out"
        items.append(("O-line", txt))
    except Exception:
        pass
    try:
        pl = pd.read_parquet(ROOT / "data" / "raw" / "players.parquet", columns=["gsis_id", "pfr_id"])
        sn = pd.read_parquet(ROOT / "data" / "raw" / f"snap_counts_{season}.parquet")
        sn = sn[sn.team.isin([g["home"], g["away"]]) & sn.position.isin(["WR", "TE", "RB"]) & (sn.week < week)]
        moves = []
        for (tm, pn), d in sn.groupby(["team", "player"]):
            d = d.sort_values("week")
            if len(d) < 4:
                continue
            l2, l8 = d.offense_pct.tail(2).mean(), d.offense_pct.tail(8).mean()
            if l8 > 0.25 and abs(l2 / l8 - 1) > 0.15:
                moves.append((abs(l2 - l8), f"{pn} {'up' if l2 > l8 else 'down'} ({100 * l8:.0f}% to {100 * l2:.0f}%)"))
        moves.sort(reverse=True)
        if moves:
            items.append(("Role trend", "Snap share: " + "; ".join(E(m) for _, m in moves[:4])))
    except Exception:
        pass
    items.append(("Weather", E(g.get("weather") or "")))
    rows = "".join(f'<div class="trow" style="grid-template-columns:110px 1fr;align-items:baseline"><span class="lbl" style="font-size:13px;color:var(--amber)">{k}</span><span class="soft" style="font-size:14px">{v}</span></div>' for k, v in items)
    return f'<div class="card" style="display:flex;flex-direction:column;gap:10px"><span class="lbl">What changed this week</span>{rows}</div>'


def trust(C):
    t = C.track.get("tiers", [])
    if not t:
        return ""
    rows = "".join(f"""<div class="trow" style="grid-template-columns:90px 1fr 180px"><span class="lbl" style="font-size:13px">{x['tier']}</span>
<div style="display:flex;flex-direction:column;gap:4px"><div style="height:8px;border-radius:4px;background:#3A4766;width:{100 * x['said']:.0f}%"></div><div style="height:8px;border-radius:4px;background:#FFB547;width:{100 * x['hit']:.0f}%"></div></div>
<span class="soft" style="font-size:13px;text-align:right">said <span class="ledw" style="font-size:22px">{100 * x['said']:.0f}%</span> hit <span class="led" style="font-size:22px">{100 * x['hit']:.0f}%</span></span></div>""" for x in t)
    return f"""<div class="card" style="display:flex;flex-direction:column;gap:10px"><div style="display:flex;justify-content:space-between;gap:8px"><span class="lbl">Trust meter</span><span class="lbl">Said vs actually hit</span></div>{rows}
<p class="muted" style="margin:4px 0 0;font-size:13px">Stronger calls do win more often, but by less than Gridiron says. Read its percentages a notch lower. {E(C.track.get('source', ''))}</p></div>"""


def combos(C, gid):
    x = C.extras.get(gid)
    if not x or not x.get("combos"):
        return ""
    tiles = "".join(f"""<div class="tile" style="display:flex;flex-direction:column;gap:8px;padding:14px"><div style="font-size:14px;font-weight:600;min-height:40px">{E(c['name'])}</div>
<div style="display:flex;align-items:baseline;gap:10px"><span class="led" style="font-size:44px">{c['together']}%</span><span class="muted" style="font-size:12px">of sims</span></div>
<div class="soft" style="font-size:13px">If unrelated: <span class="ledw" style="font-size:20px">{c['unrelated']}%</span> · <span class="edgepos">{c['lift']:+d} pts together</span></div></div>""" for c in x["combos"])
    return (f'<div class="card" style="display:flex;flex-direction:column;gap:12px"><div style="display:flex;flex-wrap:wrap;justify-content:space-between;gap:6px">'
            f'<span class="lbl">Same-game angles · outcomes that hit together</span><span class="lbl">Compare with the book\'s parlay price</span></div><div class="g4">{tiles}</div></div>')


def logo_url(team):
    """Your own logo file if it is in site/assets/logos, otherwise ESPN's dark-background logo."""
    for ext in ("png", "svg", "webp"):
        if (SITE / "assets" / "logos" / f"{team}.{ext}").exists():
            return f"{{ROOT}}assets/logos/{team}.{ext}"
    return f"https://a.espncdn.com/i/teamlogos/nfl/500-dark/{ESPN_CODE.get(team, team.lower())}.png"


def box_section(C, g):
    """Box scores: median box + four real sims, with kicking, defense, scoring plays and play-by-play (site_src/box.js)."""
    gid = g["game_id"]
    b = C.boxes.get(gid)
    if not b:
        return ""
    teams = (g["home"], g["away"])
    ids = set()
    for x in [b["median"], *b["games"].values()]:
        ids |= {p["pid"] for p in x["players"]} | {p["pid"] for t in x["defense"].values() for p in t}
        ids |= {k["pid"] for k in x["kicking"].values() if k.get("pid")}
    meta = {"nick": {t: NICK.get(t, t) for t in teams}, "city": {t: CITY.get(t, "") for t in teams},
            "colors": {t: COLORS.get(t, "#445") for t in teams}, "logos": {t: logo_url(t) for t in teams},
            "shots": {p: C.shot[p] for p in ids if p in C.shot}}
    data = json.dumps(b, separators=(",", ":")).replace("</", "<\\/")
    return f"""<section id="box" class="bx"><div class="secthead"><h2 class="cond" style="font-size:40px">BOX SCORES</h2><span class="lbl" style="font-size:13px">Median box + four real sims · {b['N']:,} sims</span></div>
<div id="bx" class="bx"><div class="card bx-board" data-bx="board"></div><div class="bx-tabs" data-bx="tabs"></div>
<div class="card"><div class="bx-explain"><div data-bx="exp"></div><span class="bx-chip" data-bx="chip"></span></div><div class="lbl" style="text-align:center;margin-bottom:10px">Team stats</div><div class="bx-ts" data-bx="ts"></div></div>
<div class="bx-two" data-bx="two"></div><div class="card" data-bx="scoring"></div><div class="card" data-bx="pbp"></div></div>
<script>window.BOX={data};window.BOXMETA={json.dumps(meta)};</script><script src="{{ROOT}}assets/box.js"></script></section>"""


def game_page(C, g):
    gid = g["game_id"]
    body = f"""<section style="display:flex;flex-direction:column;gap:20px">{scoreboard(C, g)}
<div class="row"><div class="grow">{video_block(C, gid)}{qb_cards(C, gid)}</div><aside class="side">{team_stats(C, g)}{player_medians(C, gid)}</aside></div>
{whatif(C, gid)}</section>
{box_section(C, g)}
<section id="props" style="display:flex;flex-direction:column;gap:20px"><div class="secthead"><h2 class="cond" style="font-size:40px">PROPS</h2><span class="lbl" style="font-size:13px">Hit chances use the full 10,000-sim range</span></div>
{prop_board(C, g)}{hists(C, gid)}<div class="halves">{changes(C, g)}{trust(C)}</div>{combos(C, gid)}</section>"""
    return page(f"{g['away']} @ {g['home']} · Gridiron", body, "Slate", root="../")


# ------------------------------------------------------------------ index
def q_badge(p):
    """Questionable players: chance he plays (E7); his numbers are for games he plays."""
    v = p.get("play_pct")
    if v is None or v != v:
        return ""
    return f' <span class="thin" title="Questionable: plays in {int(v)}% of the sims; his numbers are for games he plays">Q · {int(v)}%</span>'


def thin_badge(why):
    return f' <span class="thin" title="{E("; ".join(why))}">THIN DATA</span>' if why else ""


def thin_note(why):
    return f'<br><span class="thin-why">{E(" · ".join(why))}</span>' if why else ""


def save_flags(C, d):
    """Keep the thin-data reasons with the ledger the first time a week's card is shown (for grading splits)."""
    if not C.flags.ok or not len(d) or "pick_id" not in d:
        return
    f = ROOT / "predictions" / "ledger" / "flags.csv"
    old = pd.read_csv(f) if f.exists() else pd.DataFrame(columns=["pick_id", "thin", "why"])
    new = d[~d.pick_id.isin(old.pick_id)]
    if not len(new):
        return
    why = [C.flags.get(getattr(r, "player_id", None), getattr(r, "gteam", None), r.stat) for r in new.itertuples()]
    add = pd.DataFrame({"pick_id": new.pick_id, "thin": [bool(w) for w in why], "why": ["; ".join(w) for w in why]})
    pd.concat([old, add]).to_csv(f, index=False)


def picks_card(C):
    P = C.picks
    rows = ""
    if len(P):
        d = P[(P.season == C.season) & (P.week == C.week)]
        if "card" in d:
            d = d[d.card == "official"]
        d = d.sort_values("edge", ascending=False)
        save_flags(C, d)
        d = d.head(15)
        for r in d.itertuples():
            why = C.flags.get(getattr(r, "player_id", None), getattr(r, "gteam", None), r.stat)
            res = getattr(r, "result", "")
            res = "" if not isinstance(res, str) else f' <span class="pill">{res}</span>'
            rows += (f'<div class="trow" style="grid-template-columns:2fr 1fr 1fr 1fr"><span style="font-size:14px"><b>{E(str(r.player))}</b> '
                     f'<span class="muted">{STAT_LABEL.get(r.stat, r.stat)} {str(r.side).lower()} {r.line:g}</span>{res}{thin_badge(why)}</span>'
                     f'<span class="ledw" style="font-size:22px">{odds_txt(r.odds)}</span><span class="led" style="font-size:22px">{100 * r.gridiron_p:.0f}%</span>'
                     f'<span class="edgepos">{100 * r.edge:+.1f}%</span></div>')
    flagged = ""
    if len(P) and "card" in P:
        fz = P[(P.season == C.season) & (P.week == C.week) & (P.card == "flagged")].sort_values("edge", ascending=False)
        if len(fz):
            fl = {}
            f = ROOT / "predictions" / "ledger" / "flags.csv"
            if f.exists():
                ff = pd.read_csv(f)
                fl = dict(zip(ff.pick_id, ff.why.fillna("")))
            items = "".join(f'<div class="trow" style="grid-template-columns:2fr 1fr 1fr"><span style="font-size:13px"><b>{E(str(r.player))}</b> '
                            f'<span class="muted">{STAT_LABEL.get(r.stat, r.stat)} {str(r.side).lower()} {r.line:g}</span><br>'
                            f'<span class="thin-why">{E(fl.get(r.pick_id, ""))}</span></span>'
                            f'<span class="ledw" style="font-size:20px">{odds_txt(r.odds)}</span><span class="muted" style="font-size:14px">{100 * r.edge:+.1f}%</span></div>'
                            for r in fz.itertuples())
            flagged = (f'<details class="flagged"><summary><span class="thin">THIN DATA</span> {len(fz)} picks kept off the card '
                       f'(tracked and graded separately, not played) — tap to see them</summary>{items}</details>')
    if not rows:
        rows = '<div class="trow faint" style="grid-template-columns:1fr;font-size:14px">Picks appear here once the early run freezes them.</div>'
    return f"""<div id="picks" class="card hot" style="display:flex;flex-direction:column;gap:10px"><h2 class="cond" style="font-size:30px">OFFICIAL CARD</h2>
<p class="muted" style="margin:0;font-size:14px">Frozen before kickoff: the bet, the price, Gridiron's hit chance and the edge (read the chance a notch lower; see the trust meter on any game page). Picks on thin-data players (few games, back from a missed game, role change, new QB) are kept off the card: the books may know something the stats don't.</p>
<div style="display:grid;grid-template-columns:2fr 1fr 1fr 1fr;gap:10px;padding-top:6px"><span class="lbl" style="font-size:12px">Bet</span><span class="lbl" style="font-size:12px">Price</span><span class="lbl" style="font-size:12px">Hit</span><span class="lbl" style="font-size:12px">Edge</span></div>{rows}{flagged}</div>"""


def record_card(C):
    P = C.picks
    tiles = []
    if len(P) and "result" in P:
        d = P[(P.season == C.season) & P.result.isin(["win", "loss"])]
        if "card" in d:
            d = d[d.card == "official"]
        if len(d):
            w = int((d.result == "win").sum())
            roi = d.profit.sum() / d.stake.sum()
            clv = P[(P.season == C.season)].clv_pts.dropna() if "clv_pts" in P else pd.Series(dtype=float)
            tiles += [(f"{w}-{len(d) - w}", "Official card", "season to date"), (f"{100 * roi:+.1f}%", "ROI", f"{d.profit.sum():+.1f} units")]
            tiles += [(f"{100 * clv.mean():+.1f}" if len(clv) else "—", "CLV pts", "price vs close"),
                      (f"{100 * (clv > 0).mean():.0f}%" if len(clv) else "—", "Beat the close", "share of picks")]
    if not tiles:
        tiles = [("—", "Official card", "first graded week pending"), ("—", "ROI", ""), ("—", "CLV pts", "price vs close"), ("—", "Beat the close", "")]
    G = C.games_led
    if len(G):
        g = G[(G.season == C.season) & G.home_score.notna() & G.away_score.notna()].copy()
        if len(g):
            margin = g.home_score - g.away_score
            total = g.home_score + g.away_score
            def record(pred, actual, line):
                ok = pred.notna() & actual.notna() & line.notna()
                p, a = pred[ok] - line[ok], actual[ok] - line[ok]
                # A zero projected edge is no selection; an actual tie to the line is a push.
                active = p.abs() > 1e-9
                p, a = p[active], a[active]
                pushes = int((a.abs() <= 1e-9).sum())
                wins = int(((p * a) > 0).sum())
                losses = len(a) - pushes - wins
                return f"{wins}-{losses}" + (f"-{pushes}" if pushes else "")
            zero = pd.Series(0.0, index=g.index)
            tiles += [(record(g.proj_margin, margin, zero), "Game winners", "frozen early forecasts"),
                      (record(g.proj_margin, margin, g.vegas_spread_home), "Against spread", "frozen early lines"),
                      (record(g.proj_total, total, g.vegas_total), "Game totals", "frozen early lines")]
    t = "".join(f'<div class="tile"><div class="led" style="font-size:46px">{v}</div><div class="lbl" style="font-size:13px">{k}</div><div class="muted" style="font-size:12px">{s}</div></div>' for v, k, s in tiles)
    return f'<div id="record" class="card hot" style="display:flex;flex-direction:column;gap:14px"><h2 class="cond" style="font-size:30px">SEASON RECORD</h2><div class="g2">{t}</div></div>'


def weekly_header(C):
    """Render all matchups once; the browser controls rotation without rerunning forecasts."""
    finals = {}
    if not C.games_led.empty:
        for r in C.games_led.itertuples():
            if pd.notna(r.home_score) and pd.notna(r.away_score):
                finals[r.game_id] = (int(r.away_score), int(r.home_score))
    panels, ticker = [], []
    for i, g in enumerate(C.slate):
        gid = g["game_id"]
        final = finals.get(gid)
        label = f"{g['away']} @ {g['home']}"
        status = f"Final {final[0]}–{final[1]}" if final else ct_time(g["kickoff"])
        kick = g.get("scheduled_kickoff_utc") or ""
        if not kick:
            try:
                kick = pd.Timestamp(g["kickoff"]).tz_localize("America/New_York").tz_convert("UTC").isoformat()
            except (ValueError, TypeError):
                kick = ""
        spread = g.get("vegas_spread_home")
        edge = abs(g["proj_margin"] - spread) if spread is not None and pd.notna(spread) else ""
        upset = spread is not None and pd.notna(spread) and g["proj_margin"] * spread < 0
        stamp = g.get("forecast_generated_at") or ""
        panels.append(f'''<div class="feature-panel" data-game="{i}" data-kick="{E(str(kick))}" data-final="{int(final is not None)}"
 data-label="{E(label)}" data-edge="{edge}" data-margin="{abs(g['proj_margin'])}" data-upset="{int(upset)}" data-stamp="{E(str(stamp))}" {'hidden' if i else ''}>
<div class="feature-status"><span class="lbl">{E(status)}</span><span class="muted">Archived projection, not a live score</span></div>
{scoreboard(C, g)}<a class="feature-link lbl" href="games/{E(gid)}.html">Full game page · SimCast · Props →</a></div>''')
        ticker.append(f'''<button type="button" class="ticker-game" data-select="{i}" aria-pressed="{'true' if i == 0 else 'false'}">
<span class="lbl">{E(status)}</span><strong>{E(label)}</strong><span class="muted">{E(f"{final[0]}–{final[1]}" if final else f"{g['away_pts']}–{g['home_pts']} projected")}</span></button>''')
    return f'''<section id="weekly-center" class="weekly-center" aria-label="Weekly command center">
<div class="secthead"><h1 class="cond" style="font-size:34px">WEEK {C.week} INTELLIGENCE</h1><span class="lbl" id="week-status">Forecast dashboard</span></div>
<div class="week-metrics">
<div class="tile"><span class="lbl">Games remaining</span><div class="led" id="week-remaining">—</div></div>
<div class="tile"><span class="lbl">Next kickoff · CT</span><div class="week-value" id="week-next">—</div><span class="muted" id="week-countdown"></span></div>
<div class="tile"><span class="lbl">Largest spread gap</span><div class="week-value" id="week-edge">—</div></div>
<div class="tile"><span class="lbl">Closest forecast</span><div class="week-value" id="week-close">—</div></div>
<div class="tile"><span class="lbl">Projected upsets</span><div class="week-value" id="week-upsets">—</div></div>
<div class="tile"><span class="lbl">Latest forecast · CT</span><div class="week-value" id="week-update">—</div></div></div>
<div class="week-ticker" aria-label="All weekly matchups">{''.join(ticker)}</div>
<div class="feature-controls"><span class="lbl" id="feature-label">Featured matchup</span><div>
<button type="button" id="feature-prev" aria-label="Previous matchup">‹</button>
<button type="button" id="feature-play" aria-pressed="false">Pause rotation</button>
<button type="button" id="feature-next" aria-label="Next matchup">›</button></div></div>
{''.join(panels)}
<noscript><p class="muted">Enable JavaScript for automatic matchup rotation and countdowns. All games remain available below.</p></noscript>
<script src="assets/weekly.js" defer></script></section>'''


def index_page(C):
    games = C.slate
    if not games:
        raise SystemExit("No games for this week in data/report. Run the projections first.")
    body = f""" {weekly_header(C)}
<section id="slate" style="display:flex;flex-direction:column;gap:18px"><div class="secthead"><h2 class="cond" style="font-size:40px">WEEK {C.week} SLATE</h2>
<span class="lbl" style="font-size:13px">Tap a game for its scoreboard, SimCast and props</span></div>
<div class="slate">{''.join(game_card(C, g, f"games/{g['game_id']}.html") for g in games)}</div></section>
<section class="halves">{picks_card(C)}{record_card(C)}</section>"""
    return page(f"Gridiron · Week {C.week}", body, "Slate")


def fetch_videos(C):
    """SimCast videos are too big for main, so they live on the simcast-videos branch ({"mp4": "videos/x.mp4",
    "src": "<raw url>"} in data/simcast.json). Copy each into the built site so Pages serves it as video/mp4."""
    import urllib.request
    for gid, v in C.simcast.items():
        url = v.get("src") or v.get("release")
        if not (url and v.get("mp4")) or str(v["mp4"]).startswith("http"):
            continue
        dst = SITE / v["mp4"]
        if dst.exists() and dst.stat().st_size > 1_000_000:
            continue
        dst.parent.mkdir(parents=True, exist_ok=True)
        try:
            with urllib.request.urlopen(url, timeout=300) as r, open(dst, "wb") as f:
                shutil.copyfileobj(r, f)
            print(f"video {gid}: {dst.stat().st_size / 1e6:.0f} MB")
        except Exception as ex:
            print(f"video {gid}: could not fetch ({ex})")


def build(season, week):
    C = Ctx(season, week)
    (SITE / "games").mkdir(parents=True, exist_ok=True)
    (SITE / "assets" / "logos").mkdir(parents=True, exist_ok=True)
    shutil.copy(ROOT / "site_src" / "site.css", SITE / "assets" / "site.css")
    shutil.copy(ROOT / "site_src" / "box.js", SITE / "assets" / "box.js")
    shutil.copy(ROOT / "site_src" / "weekly.js", SITE / "assets" / "weekly.js")
    shutil.copytree(ROOT / "site_src" / "brand", SITE / "assets" / "brand", dirs_exist_ok=True)
    (SITE / "index.html").write_text(index_page(C))
    for g in C.slate:
        (SITE / "games" / f"{g['game_id']}.html").write_text(game_page(C, g))
    fetch_videos(C)
    (SITE / ".nojekyll").write_text("")
    print(f"site built: {SITE / 'index.html'} ({len(C.slate)} game pages)"
          + ("" if C.lines else " · no odds snapshot yet, prop lines show 'no line yet'")
          + ("" if C.extras else " · no extras.json yet (rerun projections) so what-if/angles/pictures are hidden")
          + ("" if C.boxes else " · no boxscores.json yet (rerun projections) so box scores are hidden"))
    return SITE / "index.html"


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("season", type=int)
    ap.add_argument("week", type=int)
    ap.add_argument("--open", action="store_true")
    a = ap.parse_args()
    p = build(a.season, a.week)
    if a.open:
        webbrowser.open(p.as_uri())
