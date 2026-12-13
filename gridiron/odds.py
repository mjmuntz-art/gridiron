"""Sportsbook line snapshots, early-week edges, and closing-line value (CLV).

The idea: Gridiron's projections are ready early in the week, when prop lines are softest. Take a snapshot of the
lines then, freeze the bets Gridiron likes, take another snapshot just before kickoff, and measure whether the
market moved toward Gridiron's side. Beating the closing line is the fastest honest proof that a model has an edge;
it shows up in a few weeks instead of a full season of wins and losses.

    # 1) snapshot lines from SportsGameOdds (the service V3 uses; key in data/odds_api_key.txt, never typed into a chat)
    python -m gridiron.odds snap 2026 14 --label early            # main lines
    python -m gridiron.odds snap 2026 14 --label early --alts     # plus alternate ladders
    python -m gridiron.odds snap 2026 14 --label early --provider oddsapi   # The Odds API instead

    # or import a CSV exported from the V3 workbook's CURRENT_PROPS / FROZEN_WEEK tab
    python -m gridiron.odds import-csv path/to/export.csv 2026 14 --label close

    # 2) freeze the bets Gridiron likes against that snapshot (uses the latest report in data/report)
    python -m gridiron.odds edges 2026 14 --snap early --min-edge 0.05

    # 3) after the closing snapshot: did the market move our way?
    python -m gridiron.odds clv 2026 14 --picks early --close close

Snapshots go to data/odds/, frozen picks to predictions/odds/ (commit them before kickoff: the commit time proves
when the picks were made).
"""
import argparse
import json
import os
import re
import sys
import urllib.parse
import urllib.request
from datetime import datetime, timezone
from pathlib import Path

import numpy as np
import pandas as pd

from .props import p_over, calibrate

ROOT = Path(__file__).resolve().parents[1]
SNAP_DIR = ROOT / "data" / "odds"
PICK_DIR = ROOT / "predictions" / "odds"
API = "https://api.the-odds-api.com/v4/sports/americanfootball_nfl"

# Odds API market key -> Gridiron stat
MARKETS = {"player_pass_yds": "pass_yds", "player_pass_attempts": "pass_att", "player_pass_completions": "cmp",
           "player_rush_yds": "rush_yds", "player_receptions": "rec", "player_reception_yds": "rec_yds",
           "player_anytime_td": "atd"}
ALTS = {k + "_alternate": v for k, v in MARKETS.items() if k != "player_anytime_td"}
# V3 market names -> Gridiron stat
V3_MARKETS = {"Passing Yards": "pass_yds", "Passing Attempts": "pass_att", "Passing Completions": "cmp",
              "Rushing Yards": "rush_yds", "Receptions": "rec", "Receiving Yards": "rec_yds", "Anytime TD": "atd"}
DEFAULT_BOOKS = "draftkings,fanduel,betmgm"


# ---------------------------------------------------------------- helpers
def norm(name):
    s = str(name).lower().replace(".", "").replace("'", "").replace("-", " ")
    s = re.sub(r"\b(jr|sr|ii|iii|iv|v)\b", "", s)
    return re.sub(r"\s+", " ", s).strip()


def implied(odds):
    o = float(odds)
    return 100 / (o + 100) if o > 0 else -o / (-o + 100)


def api_key():
    k = os.environ.get("ODDS_API_KEY")
    f = ROOT / "data" / "odds_api_key.txt"
    if not k and f.exists():
        k = f.read_text().strip()
    if not k:
        raise SystemExit("No Odds API key. Put it in data/odds_api_key.txt (one line) or set ODDS_API_KEY. "
                         "That file is git-ignored; never paste the key into a chat.")
    return k


def get(url, params):
    q = urllib.parse.urlencode(params)
    with urllib.request.urlopen(f"{url}?{q}", timeout=30) as r:
        left = r.headers.get("x-requests-remaining")
        used = r.headers.get("x-requests-last")
        return json.loads(r.read().decode()), left, used


def snap_path(season, week, label):
    return SNAP_DIR / f"{season}_wk{week:02d}_{label}.parquet"


# ---------------------------------------------------------------- 1) snapshots
def week_games(season, week):
    g = pd.read_csv(ROOT / "data" / "raw" / "games.csv")
    return g[(g.season == season) & (g.week == week) & g.game_type.isin(("REG", "WC", "DIV", "CON", "SB"))]


SLATE_DAYS = {"thu": {3}, "fri": {4}, "sat": {5}, "sun": {6}, "mon": {0}, "all": set(range(7))}


def snap(season, week, label, alts=False, books=DEFAULT_BOOKS, games=None, slate="all"):
    key = api_key()
    wk = week_games(season, week)
    teams = set(wk.home_team) | set(wk.away_team)
    events, left, _ = get(f"{API}/events", {"apiKey": key, "dateFormat": "iso"})
    # Odds API uses full team names; match on the schedule's kickoff dates instead of names
    days = set(pd.to_datetime(wk.gameday).dt.date)
    ev = [e for e in events if pd.to_datetime(e["commence_time"]).tz_convert("US/Eastern").date() in days
          and pd.to_datetime(e["commence_time"]).tz_convert("US/Eastern").weekday() in SLATE_DAYS[slate]]
    markets = dict(MARKETS, **(ALTS if alts else {}))
    rows, credits = [], 0
    now = datetime.now(timezone.utc).isoformat()
    for e in ev:
        if games and not any(g.lower() in (e["home_team"] + e["away_team"]).lower() for g in games):
            continue
        data, left, used = get(f"{API}/events/{e['id']}/odds",
                               {"apiKey": key, "bookmakers": books, "markets": ",".join(markets),
                                "oddsFormat": "american", "dateFormat": "iso"})
        credits += int(used or 0)
        for bk in data.get("bookmakers", []):
            for m in bk.get("markets", []):
                stat = markets.get(m["key"])
                if not stat:
                    continue
                for o in m.get("outcomes", []):
                    side = o.get("name", "").upper()
                    if stat == "atd":
                        side = "YES" if side in ("YES", "OVER") else "NO"
                    rows.append({"captured_at": now, "event_id": e["id"], "commence": e["commence_time"],
                                 "home_name": e["home_team"], "away_name": e["away_team"], "book": bk["key"],
                                 "market": m["key"], "stat": stat, "alt": m["key"].endswith("_alternate"),
                                 "player": o.get("description", ""), "side": side,
                                 "line": float(o.get("point", 0.5) if o.get("point") is not None else 0.5),
                                 "odds": float(o["price"])})
    df = pd.DataFrame(rows)
    SNAP_DIR.mkdir(parents=True, exist_ok=True)
    out = snap_path(season, week, label)
    df.to_parquet(out)
    print(f"saved {len(df)} prices from {df.event_id.nunique() if len(df) else 0} games -> {out}")
    print(f"credits used this snapshot: {credits}; remaining this month: {left}")
    return df


# ---------------------------------------------------------------- SportsGameOdds (the service V3 uses)
SGO_API = "https://api.sportsgameodds.com/v2/events"
SGO_STATS = {"passing_yards": "pass_yds", "passing_attempts": "pass_att", "passing_completions": "cmp",
             "rushing_yards": "rush_yds", "receiving_receptions": "rec", "receiving_yards": "rec_yds"}
SGO_TD = {"touchdowns", "anytime_touchdowns", "anytimeTouchdowns", "touchdown"}


def sgo_key():
    k = os.environ.get("SGO_API_KEY")
    for name in ("sgo_api_key.txt", "odds_api_key.txt"):
        f = ROOT / "data" / name
        if not k and f.exists():
            k = f.read_text().strip()
    if not k:
        raise SystemExit("No SportsGameOdds key. Put it in data/odds_api_key.txt (one line). Never paste it into a chat.")
    return k


def sgo_get(params, key):
    q = urllib.parse.urlencode(params)
    req = urllib.request.Request(f"{SGO_API}?{q}", headers={"x-api-key": key, "User-Agent": "gridiron/1.0"})
    try:
        with urllib.request.urlopen(req, timeout=60) as r:
            return json.loads(r.read().decode())
    except urllib.error.HTTPError as e:
        body = e.read().decode(errors="replace")[:400]
        raise SystemExit(f"SportsGameOdds said HTTP {e.code}: {body}")


def player_name(pid, players):
    p = (players or {}).get(pid) or {}
    for k in ("name", "displayName", "fullName"):
        if p.get(k):
            return p[k]
    if p.get("firstName") or p.get("lastName"):
        return f"{p.get('firstName', '')} {p.get('lastName', '')}".strip()
    base = re.sub(r"_\d+_NFL$", "", pid)               # AARON_RODGERS_1_NFL -> Aaron Rodgers
    return base.replace("_", " ").title()


def snap_sgo(season, week, label, alts=False, books=DEFAULT_BOOKS, games=None, slate="all", dump=False, pregame_only=False, kickoff_times=None):
    key = sgo_key()
    wk = week_games(season, week)
    d0 = pd.to_datetime(wk.gameday).min()
    d1 = pd.to_datetime(wk.gameday).max() + pd.Timedelta(days=1)
    params = {"leagueID": "NFL", "oddsAvailable": "true", "startsAfter": d0.strftime("%Y-%m-%dT00:00:00Z"),
              "startsBefore": d1.strftime("%Y-%m-%dT12:00:00Z"), "limit": 10, "bookmakerID": books}
    wanted = {pd.Timestamp(k).tz_convert("UTC") for k in kickoff_times} if kickoff_times else None
    if wanted:
        params["startsAfter"] = (min(wanted) - pd.Timedelta(minutes=1)).strftime("%Y-%m-%dT%H:%M:%SZ")
        params["startsBefore"] = (max(wanted) + pd.Timedelta(minutes=1)).strftime("%Y-%m-%dT%H:%M:%SZ")
    if alts:
        params["includeAltLines"] = "true"
    events, cursor = [], None
    while True:
        p = dict(params, **({"cursor": cursor} if cursor else {}))
        res = sgo_get(p, key)
        events += res.get("data", [])
        cursor = res.get("nextCursor")
        if not cursor or not res.get("data"):
            break
    if dump:
        SNAP_DIR.mkdir(parents=True, exist_ok=True)
        (SNAP_DIR / f"sgo_raw_{season}_wk{week:02d}_{label}.json").write_text(json.dumps(events[:2], indent=1)[:2_000_000])
    now = datetime.now(timezone.utc).isoformat()
    rows = []
    for e in events:
        start = (e.get("status") or {}).get("startsAt") or e.get("startsAt")
        if start is None:
            continue
        ts = pd.to_datetime(start, utc=True).tz_convert("US/Eastern")
        if pregame_only and ts <= pd.Timestamp(now):
            continue
        if wanted is not None and ts.tz_convert("UTC") not in wanted:
            continue
        if ts.weekday() not in SLATE_DAYS[slate]:
            continue
        teams = e.get("teams") or {}
        hn = json.dumps(teams.get("home", {})); an = json.dumps(teams.get("away", {}))
        if games and not any(g.lower() in (hn + an).lower() for g in games):
            continue
        players = e.get("players") or {}
        for oid, o in (e.get("odds") or {}).items():
            parts = oid.split("-")
            stat = o.get("statID") or (parts[0] if parts else "")
            ent = o.get("statEntityID") or o.get("playerID") or (parts[1] if len(parts) > 1 else "")
            period = o.get("periodID") or (parts[2] if len(parts) > 2 else "")
            bet = o.get("betTypeID") or (parts[3] if len(parts) > 3 else "")
            side = (o.get("sideID") or (parts[4] if len(parts) > 4 else "")).lower()
            if period != "game" or ent in ("home", "away", "all", "") or "_NFL" not in ent:
                continue
            if stat in SGO_STATS and bet == "ou":
                g_stat, g_side = SGO_STATS[stat], {"over": "OVER", "under": "UNDER"}.get(side)
            elif stat in SGO_TD and bet in ("yn", "ou"):
                g_stat = "atd"
                g_side = {"yes": "YES", "over": "YES", "no": "NO", "under": "NO"}.get(side)
            else:
                continue
            if g_side is None:
                continue
            name = player_name(ent, players)
            team = ((players.get(ent) or {}).get("teamID")) or ""
            for bk, b in (o.get("byBookmaker") or {}).items():
                if not isinstance(b, dict) or b.get("available") is False:
                    continue
                quotes = [(b.get("odds"), b.get("overUnder"), False)]
                for a in (b.get("altLines") or []):
                    if a.get("available") is False:
                        continue
                    quotes.append((a.get("odds"), a.get("overUnder"), True))
                for od, line, is_alt in quotes:
                    try:
                        od = float(str(od).replace("+", ""))
                    except (TypeError, ValueError):
                        continue
                    if g_stat == "atd":
                        line = 0.5 if line in (None, "") else line
                    try:
                        line = float(line)
                    except (TypeError, ValueError):
                        continue
                    if g_stat == "atd" and line != 0.5:
                        continue
                    rows.append({"captured_at": now, "event_id": e.get("eventID"), "commence": str(start),
                                 "home_name": hn, "away_name": an, "team": team, "book": bk, "market": stat,
                                 "stat": g_stat, "alt": is_alt, "player": name, "player_key": ent,
                                 "side": g_side, "line": line, "odds": od})
    df = pd.DataFrame(rows)
    SNAP_DIR.mkdir(parents=True, exist_ok=True)
    out = snap_path(season, week, label)
    fresh = df.copy()
    if pregame_only:
        if df.empty:
            print("No available pregame prices; preserving previous snapshot.", flush=True)
            return df
        if out.exists():
            old = pd.read_parquet(out)
            if not old.empty:
                valid = pd.to_datetime(old.captured_at, utc=True, errors="coerce") < pd.to_datetime(old.commence, utc=True, errors="coerce")
                old = old[valid & ~old.event_id.isin(df.event_id)]
                df = pd.concat([old, df], ignore_index=True)
    tmp = out.with_suffix(".tmp.parquet")
    df.to_parquet(tmp)
    tmp.replace(out)
    n_ev = df.event_id.nunique() if len(df) else 0
    print(f"saved {len(df)} prices ({df.player.nunique() if len(df) else 0} players) from {n_ev} games -> {out}")
    if not len(df):
        print("No player-prop prices parsed. Rerun with --dump and send me the first ~60 lines of "
              f"{SNAP_DIR}/sgo_raw_{season}_wk{week:02d}_{label}.json (it holds no key).")
    return fresh if pregame_only else df


def import_csv(path, season, week, label):
    """V3 export (CURRENT_PROPS or FROZEN_WEEK columns) -> snapshot format."""
    d = pd.read_csv(path, low_memory=False)
    d = d[(d.Season == season) & (d.Week == week) & d.Market.isin(V3_MARKETS)].copy()
    out = pd.DataFrame({"captured_at": d.OddsCapturedAt.astype(str), "event_id": d.EventID, "commence": d.StartsAt,
                        "team": d.Team, "book": d.Book.str.lower(), "market": d.Market, "stat": d.Market.map(V3_MARKETS),
                        "alt": d.LineType.ne("MAIN"), "player": d.Player, "side": d.Direction.str.upper(),
                        "line": pd.to_numeric(d.Line, errors="coerce"), "odds": pd.to_numeric(d.Odds, errors="coerce")})
    SNAP_DIR.mkdir(parents=True, exist_ok=True)
    p = snap_path(season, week, label)
    out.to_parquet(p)
    print(f"saved {len(out)} prices -> {p}")


# ---------------------------------------------------------------- 2) edges against the latest report
class _NoSpaceDict(dict):
    """Name lookup that also matches with spaces removed (Amon-Ra St. Brown vs AMONRA_ST_BROWN)."""
    def get(self, k, default=None):
        v = super().get(k)
        if v is not None:
            return v
        if not hasattr(self, "_ns"):
            self._ns = {kk.replace(" ", ""): vv for kk, vv in self.items()}
        return self._ns.get(str(k).replace(" ", ""), default)


def gridiron_lookup(season, week):
    """(normalized full name) -> {stat: report row}, plus anytime-TD chances, from data/report."""
    rep = ROOT / "data" / "report"
    props = json.loads((rep / "props.json").read_text())["rows"]
    players = json.loads((rep / "players.json").read_text())["rows"]
    pl = pd.read_parquet(ROOT / "data" / "raw" / "players.parquet")
    col = "display_name" if "display_name" in pl.columns else "full_name"
    full = dict(zip(pl.gsis_id, pl[col]))
    pre = f"{season}_{week:02d}_"
    L = _NoSpaceDict()
    for r in props:
        if not r["game_id"].startswith(pre):
            continue
        L.setdefault(norm(full.get(r["player_id"], r["player"])), {})[r["stat"]] = r
    for r in players:
        if r.get("game_id", "").startswith(pre) and "anytime_td_pct" in r and r.get("player_id"):
            L.setdefault(norm(full.get(r["player_id"], r["player"])), {})["atd"] = r
    return L


def prob_side(row, stat, line, side):
    """Gridiron's chance that `side` wins at `line` (calibrated like the report)."""
    if stat == "atd":
        p = row["anytime_td_pct"] / 100
        return p if side == "YES" else 1 - p
    po = calibrate(p_over(row["pcts"], line), row)
    return po if side == "OVER" else 1 - po


def edges(season, week, snap_label, min_edge=0.05, max_odds=400):
    s = pd.read_parquet(snap_path(season, week, snap_label))
    L = gridiron_lookup(season, week)
    rows = []
    for r in s.itertuples():
        g = L.get(norm(r.player), {}).get(r.stat)
        if g is None:
            continue
        p = prob_side(g, r.stat, r.line, r.side)
        imp = implied(r.odds)
        rows.append({**r._asdict(), "game_id": g.get("game_id"), "player_id": g.get("player_id"), "gteam": g.get("team"),
                     "gridiron_median": g.get("median"), "gridiron_p": round(p, 4),
                     "implied": round(imp, 4), "edge": round(p - imp, 4)})
    d = pd.DataFrame(rows).drop(columns=["Index"], errors="ignore")
    if d.empty:
        raise SystemExit("No snapshot lines matched the latest report. Is the report for this week?")
    print(f"matched {len(d)} of {len(s)} prices to Gridiron projections")
    # one price per selection: the median-priced book, so results don't depend on line shopping
    k = ["player", "stat", "line", "side"]
    rank = d.groupby(k).odds.transform(lambda x: x.rank(method="first"))
    mid = d.groupby(k).odds.transform(lambda x: (len(x) + 1) // 2)
    d = d.loc[rank == mid]
    picks = d[(d.edge >= min_edge) & (d.odds <= max_odds)].sort_values("edge", ascending=False)
    # one bet per player/stat/side (the strongest line), so the card doesn't stack the same opinion
    picks = picks.drop_duplicates(["player", "stat", "side"])
    PICK_DIR.mkdir(parents=True, exist_ok=True)
    stamp = datetime.now().strftime("%Y%m%d_%H%M")
    out = PICK_DIR / f"{season}_wk{week:02d}_{snap_label}_picks_{stamp}.csv"
    picks.to_csv(out, index=False)
    (PICK_DIR / f"{season}_wk{week:02d}_{snap_label}_picks_latest.txt").write_text(out.name)
    print(f"{len(picks)} picks with edge >= {min_edge:.0%} -> {out}")
    show = picks[["player", "stat", "side", "line", "book", "odds", "gridiron_median", "gridiron_p", "implied", "edge"]]
    print(show.head(30).to_string(index=False))
    return picks


# ---------------------------------------------------------------- 3) closing-line value
def clv(season, week, picks_label, close_label, frozen_picks=None):
    """Calculate CLV using a frozen pick file or the existing authoritative ledger rows."""
    if frozen_picks is None:
        name = (PICK_DIR / f"{season}_wk{week:02d}_{picks_label}_picks_latest.txt").read_text().strip()
        P = pd.read_csv(PICK_DIR / name)
    else:
        P = frozen_picks.copy()
        name = f"{season}_wk{week:02d}_{picks_label}_ledger_picks.csv"
    if P.empty:
        raise ValueError("No frozen picks available")
    parts = [pd.read_parquet(snap_path(season, week, lb)) for lb in close_label.split("+")
             if snap_path(season, week, lb).exists()]
    parts = [part for part in parts if not part.empty]
    if not parts:
        raise ValueError("No closing odds available")
    C = pd.concat(parts, ignore_index=True)
    if frozen_picks is not None:
        C["_capture"] = pd.to_datetime(C.captured_at, utc=True, errors="coerce")
        valid = C["_capture"] < pd.to_datetime(C.commence, utc=True, errors="coerce")
        C = C[valid].copy()
        if C.empty:
            raise ValueError("No verifiable pregame closing prices")
        C = C.sort_values("_capture").drop_duplicates(
            ["event_id", "player", "stat", "line", "side", "book"], keep="last")
    C["nm"] = C.player.map(norm)
    P["nm"] = P.player.map(norm)
    # closing fair chance for each side: no-vig where both sides of that book/line exist, else raw implied
    C["imp"] = C.odds.map(implied)
    grp = ["nm", "stat", "line", "book"]
    both = C.groupby(grp).side.transform("nunique") == 2
    C["fair"] = np.where(both, C.imp / C.groupby(grp).imp.transform("sum"), C.imp)
    fair = C.groupby(["nm", "stat", "line", "side"]).fair.median()
    main_line = C[~C.alt].groupby(["nm", "stat"]).line.median()
    book_main = C[~C.alt].groupby(["nm", "stat", "book"]).line.median()
    out = []
    for r in P.itertuples():
        f = fair.get((r.nm, r.stat, r.line, r.side))
        cl = book_main.get((r.nm, r.stat, r.book), main_line.get((r.nm, r.stat)))
        moved = None
        if cl is not None and r.stat != "atd" and not r.alt:
            moved = (cl - r.line) * (1 if r.side == "OVER" else -1)   # >0: line moved toward our side
        out.append({"player": r.player, "stat": r.stat, "side": r.side, "line": r.line, "odds": r.odds,
                    "bet_implied": r.implied, "close_fair": None if f is None else round(float(f), 4),
                    "clv_pts": None if f is None else round(float(f) - r.implied, 4),
                    "close_main_line": cl, "line_moved_our_way": moved, "edge_at_bet": r.edge})
    o = pd.DataFrame(out)
    have = o.dropna(subset=["clv_pts"])
    print(f"{len(o)} picks; {len(have)} found at the same line in the closing snapshot")
    if len(have):
        print(f"average CLV {100 * have.clv_pts.mean():+.2f} pts | beat the close {100 * (have.clv_pts > 0).mean():.1f}% "
              f"(the price you got vs the closing no-vig chance; above 0 means you beat the close even after the vig)")
    mv = o.dropna(subset=["line_moved_our_way"])
    if len(mv):
        print(f"main lines: moved our way {100 * (mv.line_moved_our_way > 0).mean():.1f}%, "
              f"against {100 * (mv.line_moved_our_way < 0).mean():.1f}%, unchanged {100 * (mv.line_moved_our_way == 0).mean():.1f}%")
    PICK_DIR.mkdir(parents=True, exist_ok=True)
    path = PICK_DIR / (name.replace("_picks.csv", "_clv.csv") if frozen_picks is not None else name.replace("_picks_", "_clv_"))
    o.to_csv(path, index=False)
    print("saved", path)
    return o


def main(argv=None):
    ap = argparse.ArgumentParser()
    sub = ap.add_subparsers(dest="cmd", required=True)
    a1 = sub.add_parser("snap"); a1.add_argument("season", type=int); a1.add_argument("week", type=int)
    a1.add_argument("--label", required=True); a1.add_argument("--alts", action="store_true")
    a1.add_argument("--books", default=DEFAULT_BOOKS); a1.add_argument("--games", help="e.g. Vikings,Patriots")
    a1.add_argument("--slate", default="all", choices=list(SLATE_DAYS))
    a1.add_argument("--provider", default="sgo", choices=["sgo", "oddsapi"], help="sgo = SportsGameOdds (default)")
    a1.add_argument("--dump", action="store_true", help="also save raw API JSON (first 2 games) for debugging")
    a2 = sub.add_parser("import-csv"); a2.add_argument("path"); a2.add_argument("season", type=int)
    a2.add_argument("week", type=int); a2.add_argument("--label", required=True)
    a3 = sub.add_parser("edges"); a3.add_argument("season", type=int); a3.add_argument("week", type=int)
    a3.add_argument("--snap", required=True); a3.add_argument("--min-edge", type=float, default=0.05)
    a3.add_argument("--max-odds", type=float, default=400)
    a4 = sub.add_parser("clv"); a4.add_argument("season", type=int); a4.add_argument("week", type=int)
    a4.add_argument("--picks", required=True); a4.add_argument("--close", required=True)
    a = ap.parse_args(argv)
    if a.cmd == "snap":
        fn = snap_sgo if a.provider == "sgo" else snap
        kw = {"dump": a.dump} if a.provider == "sgo" else {}
        fn(a.season, a.week, a.label, a.alts, a.books, a.games.split(",") if a.games else None, a.slate, **kw)
    elif a.cmd == "import-csv":
        import_csv(a.path, a.season, a.week, a.label)
    elif a.cmd == "edges":
        edges(a.season, a.week, a.snap, a.min_edge, a.max_odds)
    else:
        clv(a.season, a.week, a.picks, a.close)


if __name__ == "__main__":
    main()
