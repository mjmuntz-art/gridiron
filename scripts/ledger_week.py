"""The weekly forward ledger: Gridiron's honest, frozen-before-kickoff record against real lines.

    python scripts/ledger_week.py early 2026 14       # Tue/Wed: data -> 10k projections -> early line snapshot -> freeze picks
    python scripts/ledger_week.py final 2026 14 --slate thu --games MIN_NE   # Thursday, ~1 hour before kickoff
    python scripts/ledger_week.py final 2026 14 --slate sun   # Sunday ~noon CT (after inactives): rerun changed games,
                                                      # closing snapshot, closing-line value for the early picks
    python scripts/ledger_week.py final 2026 14 --slate mon   # Monday night
    python scripts/ledger_week.py final 2026 14 --v3 ~/Downloads/FROZEN_WEEK.csv   # use V3's near-kickoff lines as the close
    python scripts/ledger_week.py grade 2026 14       # after Monday night: grade picks and games, update the season record
    python scripts/ledger_week.py summary 2026        # season to date

Thursday games: run `early` before Thursday kickoff (it freezes every game of the week), and `final ... --games MIN_NE`
before Thursday night if a lineup changed.

The rules are frozen in predictions/ledger/RULES.json before the first graded week and are not changed mid-season
(change them only at a season break, and say so in the file). Commit predictions/ after `early` and `final`:
the commit time proves the picks were made before kickoff.
"""
import argparse
import json
import shutil
import subprocess
import sys
from datetime import datetime
from pathlib import Path

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "scripts"))
LED = ROOT / "predictions" / "ledger"
PICKS = LED / "picks.csv"
GAMES = LED / "games.csv"
SHADOW = LED / "shadow_picks.csv"   # model-version shadow cards: same lines and rules, newer model, never official
RULES = LED / "RULES.json"
DEFAULT_RULES = {
    "frozen_on": None,
    "stake_units": 1.0,
    "min_edge": 0.05,
    "edge_tiers": [0.05, 0.10, 0.15],
    "max_odds": 400,
    "official_card": "main lines + anytime TD; alt lines are tracked as a shadow card (graded, reported separately)",
    "markets": ["pass_yds", "pass_att", "cmp", "rush_yds", "rec", "rec_yds", "atd"],
    "one_bet_per": "player + stat + side (strongest line)",
    "price": "median-priced book of those quoting the selection (no line shopping)",
    "probability": "Gridiron 10,000-sim share past the line, yards calibrated (data/prop_calibration.json)",
    "void": "player takes no offensive snap (inactive / DNP); active with zero stats is a loss",
    "graded_on": "official box score (kneels count as QB rushes, spikes as passes)",
    "early_snapshot": "Tue/Wed after the projections run",
    "close_snapshot": "game day, about 1 hour before kickoff (Odds API) or V3's frozen near-kickoff lines",
    "thin_data": "picks on thin-data players (gridiron/flags.py: under 4 games, back from a missed game, snap-share swing, "
                 "new starting QB) go to a 'flagged' card: graded and reported separately, not on the official card",
}


def rules():
    LED.mkdir(parents=True, exist_ok=True)
    if not RULES.exists():
        r = dict(DEFAULT_RULES, frozen_on=datetime.now().strftime("%Y-%m-%d"))
        RULES.write_text(json.dumps(r, indent=1))
        print("froze ledger rules ->", RULES)
    return json.loads(RULES.read_text())


def append(path, df, key):
    if path.exists():
        old = pd.read_csv(path)
        df = pd.concat([old[~old[key].isin(df[key])], df], ignore_index=True)
    df.to_csv(path, index=False)


def site(season, week):
    """Rebuild the website so it shows the latest projections, picks and record."""
    try:
        import build_site
        build_site.build(season, week)
    except Exception as e:  # the ledger matters more than the site: never fail the run over it
        print("site build skipped:", e)


def run(cmd):
    print("$", " ".join(cmd), flush=True)
    subprocess.run(cmd, check=True)


# ------------------------------------------------------------------ early
def early(season, week, sims, skip_proj=False, skip_odds=False, alts=False):
    # Explicit reruns may not overwrite a previously frozen card or freeze a late card.
    def assert_early_open():
        from scripts.pregame import eligible
        schedule_file = ROOT / "data" / "raw" / "games.csv"
        g = pd.read_csv(schedule_file)
        wk = g[(g.season == season) & (g.week == week) & g.game_type.isin(("REG", "WC", "DIV", "CON", "SB"))]
        if wk.empty or not all(eligible(r) for r in wk.itertuples()):
            raise RuntimeError("Early freeze blocked: kickoff passed or unknown")
        for path in (GAMES, PICKS):
            if path.exists():
                old = pd.read_csv(path)
                if ((old.season == season) & (old.week == week)).any():
                    raise RuntimeError("Early freeze blocked: existing frozen week")
    assert_early_open()
    R = rules()
    if not skip_proj:
        run([sys.executable, str(ROOT / "scripts" / "run_week.py"), str(season), str(week), "--sims", str(sims)])
    from gridiron import odds
    if not skip_odds:
        odds.snap_sgo(season, week, "early", alts=alts)
    assert_early_open()
    picks = odds.edges(season, week, "early", R["min_edge"], R["max_odds"])
    picks = picks[picks.stat.isin(R["markets"])].copy()
    stamp = datetime.now().isoformat(timespec="minutes")
    picks["pick_id"] = [f"{season}_{week:02d}|{p}|{s}|{sd}|{l}" for p, s, sd, l in zip(picks.player, picks.stat, picks.side, picks.line)]
    picks["season"], picks["week"], picks["frozen_at"], picks["stake"] = season, week, stamp, R["stake_units"]
    t = R["edge_tiers"]
    labels = [f"{int(100*a)}-{int(100*b)}%" for a, b in zip(t, t[1:])] + [f"{int(100*t[-1])}%+"]
    picks["tier"] = pd.cut(picks.edge, t + [1.0], labels=labels, right=False).astype(str)
    picks["card"] = np.where(picks.alt.astype(bool) & (picks.stat != "atd"), "shadow", "official")
    if R.get("thin_data"):                                  # thin-data players: off the official card, tracked as 'flagged'
        from gridiron.flags import Flags
        F = Flags(season, week)
        why = [F.get(r.player_id, r.gteam, r.stat) for r in picks.itertuples()]
        picks.loc[np.array([bool(w) for w in why]) & (picks.card == "official").values, "card"] = "flagged"
        fl = LED / "flags.csv"
        old_fl = pd.read_csv(fl) if fl.exists() else pd.DataFrame(columns=["pick_id", "thin", "why"])
        add = pd.DataFrame({"pick_id": picks.pick_id, "thin": [bool(w) for w in why], "why": ["; ".join(w) for w in why]})
        pd.concat([old_fl[~old_fl.pick_id.isin(add.pick_id)], add]).to_csv(fl, index=False)
    cols = ["pick_id", "season", "week", "frozen_at", "game_id", "player", "player_id", "gteam", "stat", "side", "line",
            "alt", "card", "book", "odds", "stake", "gridiron_median", "gridiron_p", "implied", "edge", "tier", "captured_at"]
    picks = picks[[c for c in cols if c in picks.columns]]
    for c in ("close_fair", "clv_pts", "close_line", "actual", "result", "profit"):
        picks[c] = np.nan
    assert_early_open()
    append(PICKS, picks, "pick_id")
    n_off = int((picks.card == "official").sum())
    print(f"\nledger: {n_off} official picks + {len(picks) - n_off} shadow (alt-line) picks frozen for {season} week {week} -> {PICKS}")
    # game predictions vs the Vegas lines at freeze time
    slate = json.loads((ROOT / "data" / "report" / "slate.json").read_text())["rows"]
    g = pd.DataFrame([{"game_id": s["game_id"], "season": season, "week": week, "frozen_at": stamp, "matchup": s["matchup"],
                       "home": s["home"], "away": s["away"], "home_pts": s["home_pts"], "away_pts": s["away_pts"],
                       "proj_margin": s["proj_margin"], "proj_total": s["proj_total"], "home_win_pct": s["home_win_pct"],
                       "vegas_spread_home": s.get("vegas_spread_home"), "vegas_total": s.get("vegas_total")}
                      for s in slate if s["game_id"].startswith(f"{season}_{week:02d}_")])
    for c in ("home_score", "away_score"):
        g[c] = np.nan
    append(GAMES, g, "game_id")
    print(f"ledger: {len(g)} game predictions frozen -> {GAMES}")
    site(season, week)
    print("\nNext: commit predictions/ now (the commit time proves the picks came before kickoff).")


def shadow(season, week, version):
    """Shadow card: the picks the CURRENT model makes against the same early snapshot, under the same rules.
    Written to shadow_picks.csv only (the official card stays frozen); graded alongside it on Tuesday."""
    R = rules()
    from gridiron import odds
    s = pd.read_parquet(odds.snap_path(season, week, "early"))
    L = odds.gridiron_lookup(season, week)
    rows = []
    for r in s.itertuples():
        g = L.get(odds.norm(r.player), {}).get(r.stat)
        if g is None:
            continue
        p = odds.prob_side(g, r.stat, r.line, r.side)
        imp = odds.implied(r.odds)
        rows.append({**r._asdict(), "game_id": g.get("game_id"), "player_id": g.get("player_id"), "gteam": g.get("team"),
                     "gridiron_median": g.get("median"), "gridiron_p": round(p, 4), "implied": round(imp, 4), "edge": round(p - imp, 4)})
    d = pd.DataFrame(rows).drop(columns=["Index"], errors="ignore")
    k = ["player", "stat", "line", "side"]
    rank = d.groupby(k).odds.transform(lambda x: x.rank(method="first"))
    mid = d.groupby(k).odds.transform(lambda x: (len(x) + 1) // 2)
    d = d.loc[rank == mid]
    picks = d[(d.edge >= R["min_edge"]) & (d.odds <= R["max_odds"])].sort_values("edge", ascending=False)
    picks = picks.drop_duplicates(["player", "stat", "side"])
    picks = picks[picks.stat.isin(R["markets"])].copy()
    # only games that haven't kicked off yet
    from gridiron.forecast import Context
    gm = Context().games.set_index("game_id")
    picks = picks[[pd.isna(gm.loc[g_, "home_score"]) if g_ in gm.index else False for g_ in picks.game_id]]
    stamp = datetime.now().isoformat(timespec="minutes")
    picks["pick_id"] = [f"{season}_{week:02d}|{version}|{p}|{s_}|{sd}|{l}" for p, s_, sd, l in zip(picks.player, picks.stat, picks.side, picks.line)]
    picks["season"], picks["week"], picks["frozen_at"], picks["stake"], picks["version"] = season, week, stamp, R["stake_units"], version
    t = R["edge_tiers"]
    labels = [f"{int(100*a)}-{int(100*b)}%" for a, b in zip(t, t[1:])] + [f"{int(100*t[-1])}%+"]
    picks["tier"] = pd.cut(picks.edge, t + [1.0], labels=labels, right=False).astype(str)
    picks["card"] = np.where(picks.alt.astype(bool) & (picks.stat != "atd"), "shadow", "official")
    if R.get("thin_data"):
        from gridiron.flags import Flags
        F = Flags(season, week)
        why = [F.get(r.player_id, r.gteam, r.stat) for r in picks.itertuples()]
        picks.loc[np.array([bool(w) for w in why]) & (picks.card == "official").values, "card"] = "flagged"
    cols = ["pick_id", "version", "season", "week", "frozen_at", "game_id", "player", "player_id", "gteam", "stat", "side", "line",
            "alt", "card", "book", "odds", "stake", "gridiron_median", "gridiron_p", "implied", "edge", "tier", "captured_at"]
    picks = picks[[c for c in cols if c in picks.columns]]
    for c in ("actual", "result", "profit"):
        picks[c] = np.nan
    append(SHADOW, picks, "pick_id")
    off = pd.read_csv(PICKS)
    off = off[(off.season == season) & (off.week == week)]
    A = set(zip(off.player, off.stat, off.side, off.line))
    B = set(zip(picks.player, picks.stat, picks.side, picks.line))
    print(f"shadow card {version}: {len(picks)} picks ({int((picks.card == 'official').sum())} official-type); "
          f"same as frozen {len(A & B)}, new {len(B - A)}, frozen picks it drops {len(A - B)} -> {SHADOW}")


def _grade_file(path, ctx, season, week, played):
    from gridiron.backtest import actual_players
    P = pd.read_csv(path)
    P["result"] = P["result"].astype(object)
    n = 0
    for i, r in P[(P.season == season) & (P.week == week)].iterrows():
        g = ctx.games[ctx.games.game_id == r.game_id]
        if g.empty or pd.isna(g.home_score.iloc[0]):
            continue
        if r.player_id not in played.get(r.game_id, set()):
            P.at[i, "result"], P.at[i, "profit"], P.at[i, "actual"] = "void", 0.0, np.nan
            n += 1
            continue
        a = actual_players(ctx, season, r.game_id).get(r.player_id, {})
        val = (1.0 if a.get("rush_td", 0) + a.get("rec_td", 0) > 0 else 0.0) if r.stat == "atd" else float(a.get(r.stat, 0.0))
        if r.stat == "atd":
            win, push = ((val == 1) if r.side == "YES" else (val == 0)), False
        else:
            push = val == r.line
            win = (val > r.line) if r.side == "OVER" else (val < r.line)
        o = float(r.odds)
        payout = r.stake * (o / 100 if o > 0 else 100 / -o)
        P.at[i, "actual"] = val
        P.at[i, "result"] = "push" if push else ("win" if win else "loss")
        P.at[i, "profit"] = 0.0 if push else round(payout if win else -r.stake, 3)
        n += 1
    P.to_csv(path, index=False)
    return P[(P.season == season) & (P.week == week)], n


def compare_shadow(season, week):
    """Frozen card vs each shadow version for the week, on the same graded picks rules."""
    if not SHADOW.exists():
        return
    O = pd.read_csv(PICKS); O = O[(O.season == season) & (O.week == week)]
    S = pd.read_csv(SHADOW); S = S[(S.season == season) & (S.week == week)]
    def rec(x):
        x = x[x.result.isin(["win", "loss", "push"])]
        w, l = int((x.result == "win").sum()), int((x.result == "loss").sum())
        st = x.stake.sum()
        return f"{w}-{l}, {x.profit.sum():+.2f}u ({100 * x.profit.sum() / st:+.1f}% ROI)" if st else "no graded picks"
    print("\nFrozen card vs shadow (same Wednesday lines, same rules):")
    for lab, x in [("frozen", O)] + [(f"shadow {v}", g) for v, g in S.groupby("version")]:
        print(f"  {lab:14s} official {rec(x[x.card == 'official'])} | flagged {rec(x[x.card == 'flagged'])}")
    for v, g in S.groupby("version"):
        A = set(O.pick_id.str.split("|", n=1).str[1]); g = g.assign(k=g.pick_id.str.split("|", n=2).str[2])
        only = g[~g.k.isin(A)]
        drop = O[~O.pick_id.str.split("|", n=1).str[1].isin(set(g.k))]
        print(f"  {v}: picks only in the shadow {rec(only)} | frozen picks the shadow dropped {rec(drop)}")


# ------------------------------------------------------------------ final (game day)
def final(season, week, sims, v3=None, games=None, skip_odds=False, slate="sun", kickoffs=None):
    """Run before each kickoff window: --slate thu (Thursday night), sun (Sunday, about an hour before the 1 pm games),
    mon (Monday night). Each window gets its own closing snapshot; CLV is computed against all of them so far."""
    from gridiron import odds
    # Capture prices first; a long simulation must not turn closing prices into live prices.
    odds_ok = bool(skip_odds or v3)
    odds_kwargs = {"kickoff_times": kickoffs} if kickoffs else {}
    expected = len(games.split(",")) if games else None

    def covers_window(rows):
        return bool(not rows.empty and (expected is None or rows.event_id.nunique() >= expected))

    if v3:
        odds.import_csv(v3, season, week, f"close_{slate}")
    elif not skip_odds:
        try:
            captured = odds.snap_sgo(season, week, f"close_{slate}", slate=slate,
                                     alts=True, pregame_only=True, **odds_kwargs)
            odds_ok = covers_window(captured)
            if captured.empty:
                raise ValueError("No alternate-request prices returned")
        except (Exception, SystemExit) as exc:
            print(f"WARNING: alternate closing odds unavailable ({type(exc).__name__}); trying main lines", flush=True)
            try:
                captured = odds.snap_sgo(season, week, f"close_{slate}", slate=slate,
                                         alts=False, pregame_only=True, **odds_kwargs)
                odds_ok = covers_window(captured)
            except (Exception, SystemExit) as fallback:
                print(f"WARNING: closing odds unavailable ({type(fallback).__name__}); continuing simulations", flush=True)
    cmd = [sys.executable, str(ROOT / "scripts" / "run_week.py"), str(season), str(week), "--sims", str(sims), "--changed", "--slate", slate]
    if games:
        cmd += ["--games", games]
    run(cmd)
    close_labels = [f"close_{x}" for x in ("thu", "fri", "sat", "sun", "mon")]
    try:
        if not any(odds.snap_path(season, week, label).exists() for label in close_labels):
            raise FileNotFoundError("No closing odds snapshots")
        P = pd.read_csv(PICKS)
        frozen = P[(P.season == season) & (P.week == week)].copy()
        if frozen.empty:
            raise ValueError("No frozen ledger picks for this week")
        c = odds.clv(season, week, "early", "+".join(close_labels), frozen_picks=frozen)
        key = {f"{season}_{week:02d}|{r.player}|{r.stat}|{r.side}|{r.line}": r for r in c.itertuples()}
        for i, r in P.iterrows():
            k = key.get(r.pick_id)
            if k is not None:
                P.at[i, "close_fair"], P.at[i, "clv_pts"], P.at[i, "close_line"] = k.close_fair, k.clv_pts, k.close_main_line
        P.to_csv(PICKS, index=False)
        print("ledger: closing-line value saved.")
    except (Exception, SystemExit) as exc:
        # The ledger is ancillary to the forecast. Never reconstruct an early card after kickoff.
        print(f"WARNING: CLV unavailable: {type(exc).__name__}: {exc}", flush=True)
    site(season, week)
    print("Final update complete. Commit predictions/ again.")
    return {"odds_ok": odds_ok}


# ------------------------------------------------------------------ grade
def grade(season, week, fetch=True):
    if fetch:
        run([sys.executable, str(ROOT / "scripts" / "fetch_data.py"), "--current"])
    from gridiron.forecast import Context
    from gridiron.backtest import actual_players
    ctx = Context()
    played = ctx.off_played(season)
    P = pd.read_csv(PICKS)
    P["result"] = P["result"].astype(object)
    sel = (P.season == season) & (P.week == week)
    n = 0
    for i, r in P[sel].iterrows():
        g = ctx.games[ctx.games.game_id == r.game_id]
        if g.empty or pd.isna(g.home_score.iloc[0]):
            continue
        if r.player_id not in played.get(r.game_id, set()):
            P.at[i, "result"], P.at[i, "profit"], P.at[i, "actual"] = "void", 0.0, np.nan
            n += 1
            continue
        a = actual_players(ctx, season, r.game_id).get(r.player_id, {})
        val = (1.0 if a.get("rush_td", 0) + a.get("rec_td", 0) > 0 else 0.0) if r.stat == "atd" else float(a.get(r.stat, 0.0))
        if r.stat == "atd":
            win = (val == 1) if r.side == "YES" else (val == 0)
            push = False
        else:
            push = val == r.line
            win = (val > r.line) if r.side == "OVER" else (val < r.line)
        o = float(r.odds)
        payout = r.stake * (o / 100 if o > 0 else 100 / -o)
        P.at[i, "actual"] = val
        P.at[i, "result"] = "push" if push else ("win" if win else "loss")
        P.at[i, "profit"] = 0.0 if push else round(payout if win else -r.stake, 3)
        n += 1
    P.to_csv(PICKS, index=False)
    G = pd.read_csv(GAMES)
    sc = ctx.games.set_index("game_id")
    for i, r in G[(G.season == season) & (G.week == week)].iterrows():
        if r.game_id in sc.index and not pd.isna(sc.loc[r.game_id, "home_score"]):
            G.at[i, "home_score"], G.at[i, "away_score"] = sc.loc[r.game_id, "home_score"], sc.loc[r.game_id, "away_score"]
    G.to_csv(GAMES, index=False)
    print(f"graded {n} picks")
    if SHADOW.exists():
        _, ns = _grade_file(SHADOW, ctx, season, week, played)
        print(f"graded {ns} shadow picks")
        compare_shadow(season, week)
    summary(season, week)
    site(season, week)


# ------------------------------------------------------------------ summary
def _record(df, label):
    d = df[df.result.isin(["win", "loss"])]
    if d.empty:
        return
    w = int((d.result == "win").sum())
    st = d.stake.sum()
    clv = df.clv_pts.dropna()
    clv_txt = f" | CLV {100 * clv.mean():+.2f} pts, beat close {100 * (clv > 0).mean():.0f}%" if len(clv) else ""
    print(f"  {label:<26} {w}-{len(d) - w}  ({100 * w / len(d):.1f}%)  {d.profit.sum():+7.2f}u  ROI {100 * d.profit.sum() / st:+6.1f}%"
          f" | Gridiron expected {100 * d.gridiron_p.mean():.1f}%{clv_txt}")


def summary(season, week=None):
    P = pd.read_csv(PICKS) if PICKS.exists() else pd.DataFrame()
    G = pd.read_csv(GAMES) if GAMES.exists() else pd.DataFrame()
    for title, mask in ((f"WEEK {week}", None if week is None else (P.season == season) & (P.week == week)),
                        (f"SEASON {season} TO DATE", P.season == season if len(P) else None)):
        if mask is None or not len(P):
            continue
        d = P[mask]
        if d.empty:
            continue
        print(f"\n=== PROPS: {title} ===")
        off = d[d.card == "official"] if "card" in d else d
        _record(off, "OFFICIAL CARD")
        for t, s in off.groupby("tier"):
            _record(s, f"  edge {t}")
        for m, s in off.groupby("stat"):
            _record(s, f"  {m}")
        for sd, s in off.groupby("side"):
            _record(s, f"  {sd.lower()}")
        if "card" in d:
            _record(d[d.card == "shadow"], "shadow card (alt lines)")
            _record(d[d.card == "flagged"], "flagged card (thin data, not played)")
        v = (d.result == "void").sum()
        if v:
            print(f"  ({v} void: player did not play)")
    if len(G):
        g = G[(G.season == season) & G.home_score.notna()]
        if week is not None:
            gw = g[g.week == week]
        for title, x in (([(f"WEEK {week}", gw)] if week is not None else []) + [(f"SEASON {season} TO DATE", g)]):
            if x.empty:
                continue
            m = x.home_score - x.away_score
            t = x.home_score + x.away_score
            win = (np.sign(x.proj_margin) == np.sign(m)).mean()
            vwin = (np.sign(x.vegas_spread_home) == np.sign(m)).mean()
            ats = x[(m != x.vegas_spread_home)]
            ats_w = ((ats.proj_margin > ats.vegas_spread_home) == ((ats.home_score - ats.away_score) > ats.vegas_spread_home)).mean()
            tot = x[t != x.vegas_total]
            tot_w = ((tot.proj_total > tot.vegas_total) == ((tot.home_score + tot.away_score) > tot.vegas_total)).mean()
            print(f"\n=== GAMES: {title} ({len(x)}) ===")
            print(f"  winners {100 * win:.0f}% (Vegas favorite {100 * vwin:.0f}%) | margin miss {np.abs(x.proj_margin - m).mean():.1f} "
                  f"(Vegas {np.abs(x.vegas_spread_home - m).mean():.1f}) | total miss {np.abs(x.proj_total - t).mean():.1f} "
                  f"(Vegas {np.abs(x.vegas_total - t).mean():.1f})")
            print(f"  vs spread {100 * ats_w:.0f}% ({len(ats)} games) | vs total {100 * tot_w:.0f}% ({len(tot)} games)")


def main():
    ap = argparse.ArgumentParser()
    sp = ap.add_subparsers(dest="cmd", required=True)
    e = sp.add_parser("early"); e.add_argument("season", type=int); e.add_argument("week", type=int)
    e.add_argument("--sims", type=int, default=10000); e.add_argument("--skip-proj", action="store_true")
    e.add_argument("--skip-odds", action="store_true", help="reuse an existing data/odds/<season>_wk<week>_early.parquet")
    e.add_argument("--alts", action="store_true")
    f = sp.add_parser("final"); f.add_argument("season", type=int); f.add_argument("week", type=int)
    f.add_argument("--sims", type=int, default=10000); f.add_argument("--v3"); f.add_argument("--games")
    f.add_argument("--skip-odds", action="store_true")
    f.add_argument("--kickoffs", help="comma-separated UTC timestamps for this kickoff window")
    f.add_argument("--status-file", type=Path)
    f.add_argument("--slate", default="sun", choices=["thu", "fri", "sat", "sun", "mon"])
    g = sp.add_parser("grade"); g.add_argument("season", type=int); g.add_argument("week", type=int)
    g.add_argument("--no-fetch", action="store_true")
    s = sp.add_parser("summary"); s.add_argument("season", type=int); s.add_argument("week", type=int, nargs="?")
    sh = sp.add_parser("shadow"); sh.add_argument("season", type=int); sh.add_argument("week", type=int)
    sh.add_argument("--version", required=True, help="label for the model version, e.g. v17")
    a = ap.parse_args()
    if a.cmd == "early":
        early(a.season, a.week, a.sims, a.skip_proj, a.skip_odds, a.alts)
    elif a.cmd == "final":
        result = final(a.season, a.week, a.sims, a.v3, a.games, a.skip_odds, a.slate,
                       a.kickoffs.split(",") if a.kickoffs else None)
        if a.status_file:
            a.status_file.write_text(json.dumps(result))
    elif a.cmd == "grade":
        grade(a.season, a.week, not a.no_fetch)
    elif a.cmd == "shadow":
        shadow(a.season, a.week, a.version)
    else:
        summary(a.season, a.week)


if __name__ == "__main__":
    main()
