"""Simulate a week's slate and write the report datasets (JSON rows)."""
import json
import sys
from datetime import datetime, timezone
from pathlib import Path
import numpy as np
import pandas as pd

from .forecast import Context, forecast_game, summarize, replay

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "data" / "report"
POSMAP = {"QB": "QB", "RB": "RB", "FB": "RB", "WR": "WR", "TE": "TE"}
try:
    MEDIAN_FIX = {k: v for k, v in json.load(open(ROOT / "data" / "median_fix.json")).items() if k != "note"}
except FileNotFoundError:
    MEDIAN_FIX = {}
try:
    PROP_CAL = {k: v for k, v in json.load(open(ROOT / "data" / "prop_calibration.json")).items() if k != "note"}
except FileNotFoundError:
    PROP_CAL = {}
try:
    TD_SHIFT = {k: v for k, v in json.load(open(ROOT / "data" / "td_calibration.json")).items() if k != "note"}
except FileNotFoundError:
    TD_SHIFT = {}


def td_prob(p, pos):
    """Anytime-TD chance with the backtest-validated correction for this position."""
    s = TD_SHIFT.get(pos)
    if not s:
        return p
    p = min(max(p, 1e-3), 1 - 1e-3)
    return 1 / (1 + np.exp(-(np.log(p / (1 - p)) + s)))


def r1(x):
    return None if x is None or (isinstance(x, float) and np.isnan(x)) else round(float(x), 1)


PCTS = np.arange(0.02, 0.99, 0.02)   # 2nd..98th percentile, for over/under at any line
PROP_STATS = {"QB": ["pass_yds", "pass_att", "cmp", "pass_td", "int", "rush_yds", "carries"],
              "RB": ["rush_yds", "carries", "rec", "rec_yds", "targets"],
              "WR": ["rec", "rec_yds", "targets", "rush_yds"],
              "TE": ["rec", "rec_yds", "targets"]}


def short_name(fc, pid, fallback):
    """Name of the quarterback actually simulated (an override may differ from the schedule)."""
    return fc["names"].get(pid, fallback) if pid else fallback


def pick_typical(fc):
    """Index of the simulated game (out of all of them) whose score is closest to the median home and away score.
    Ties go to the game whose winner matches the more common winner. Replay it with forecast.replay for its play log."""
    S = [(s[0]["pts"], s[1]["pts"]) for s, _ in fc["games"]]
    mh = np.median([a for a, _ in S]); ma = np.median([b for _, b in S])
    home_fav = np.mean([a > b for a, b in S]) >= 0.5
    return min(range(len(S)), key=lambda i: (abs(S[i][0] - mh) + abs(S[i][1] - ma), (S[i][0] > S[i][1]) != home_fav))


_FULL = {}


def _full_names():
    if not _FULL:
        try:
            from .forecast import RAW
            pl = pd.read_parquet(RAW / "players.parquet", columns=["gsis_id", "display_name"])
            _FULL.update(dict(zip(pl.gsis_id, pl.display_name)))
        except Exception:
            pass
    return _FULL


def _aligned(fc, pid, stat):
    """One value per sim game (0 when the player recorded nothing), with median fix and line-injury scaling."""
    v = np.array([p.get(pid, {}).get(stat, 0) for _, p in fc["games"]], dtype=float)
    for tm_, (pm, rm, ids, _) in (fc.get("ol_scale") or {}).items():
        if pid in ids:
            v = v * (rm if stat == "rush_yds" else pm if stat in ("pass_yds", "rec_yds") else 1.0)
    return v


def game_extras(fc, S, gid, h, a):
    """What-if game scripts, same-game angles and sim pictures for the website, from the aligned sims."""
    hp, ap = S.h_pts.values, S.a_pts.values
    m = hp - ap
    names = fc["names"]
    key = {}
    for code, T in fc["teams"].items():
        qb = T.qb
        rb = max(T._r_ids, key=lambda x: _aligned(fc, x, "rush_yds").mean(), default=None)
        wr = max(T._t_ids, key=lambda x: _aligned(fc, x, "rec_yds").mean(), default=None)
        key[code] = {"qb": qb, "rb": rb, "wr": wr}
    full = _full_names()
    def nm(pid):
        return full.get(pid) or names.get(pid, str(pid))
    med = lambda v, msk: int(round(float(np.median(v[msk])))) if msk.any() else None
    # the four game scripts
    arr = {c: {"qb": _aligned(fc, key[c]["qb"], "pass_yds"), "wr": _aligned(fc, key[c]["wr"], "rec_yds"),
               "rb": _aligned(fc, key[c]["rb"], "rush_yds")} for c in (h, a)}
    lines = [(a, "qb", "pass"), (a, "wr", "rec"), (h, "qb", "pass"), (h, "rb", "rush")]
    scripts = []
    for label, msk in ((f"{a} by 8+", m <= -8), (f"{h} by 8+", m >= 8), (f"{a} by 1-7", (m <= -1) & (m >= -7)),
                       (f"{h} by 1-7", (m >= 1) & (m <= 7))):
        if not msk.any():
            continue
        ws, ls = (ap, hp) if label.startswith(a) else (hp, ap)
        win = a if label.startswith(a) else h
        lose = h if win == a else a
        scripts.append({"name": label, "pct": round(100 * float(msk.mean())),
                        "score": f"{win} {med(ws, msk)}, {lose} {med(ls, msk)}",
                        "lines": [{"label": f"{nm(key[c][k]).split(' ')[-1]} {w}", "v": med(arr[c][k], msk)} for c, k, w in lines]})
    scripts.sort(key=lambda x: -x["pct"])
    # same-game angles
    fav, dog = (h, a) if (m > 0).mean() >= 0.5 else (a, h)
    fav_win = (m > 0) if fav == h else (m < 0)
    dog_win = ~fav_win & (m != 0)
    big = (m >= 8) if fav == h else (m <= -8)
    tot = hp + ap
    r10 = lambda x: int(10 * round(float(np.median(x)) / 10))
    wr_td = np.array([p.get(key[fav]["wr"], {}).get("rec_td", 0) + p.get(key[fav]["wr"], {}).get("rush_td", 0)
                      for _, p in fc["games"]]) >= 1
    tq = r10(arr[fav]["qb"]); tr = r10(arr[dog]["rb"]); tt = int(np.ceil(np.median(tot)))
    cands = [(f"{dog} win + {nm(key[dog]['rb'])} {tr}+ rush yds", dog_win, arr[dog]["rb"] >= tr),
             (f"{tt}+ total points + {nm(key[fav]['qb'])} {tq}+ pass yds", tot >= tt, arr[fav]["qb"] >= tq),
             (f"{fav} by 8+ + {nm(key[fav]['wr'])} TD", big, wr_td),
             (f"{dog} win + {nm(key[fav]['qb'])} under {tq} pass yds", dog_win, arr[fav]["qb"] < tq)]
    combos = []
    for label, x, y in cands:
        j, ind = float((x & y).mean()), float(x.mean() * y.mean())
        combos.append({"name": label, "together": round(100 * j), "unrelated": round(100 * ind),
                       "lift": round(100 * (j - ind))})
    # sim pictures: the favourite's top receiver and the underdog's top back
    hists = []
    for pid, stat, label in ((key[fav]["wr"], "rec_yds", "receiving yards"), (key[dog]["rb"], "rush_yds", "rushing yards")):
        v = _aligned(fc, pid, stat)
        top = int(10 * np.ceil(np.percentile(v, 97) / 10))
        edges = np.arange(0, top + 10, 10)
        c, _ = np.histogram(v[v < top], bins=edges)
        hists.append({"player": nm(pid), "player_id": pid, "stat": stat, "title": f"{nm(pid)} · {label}",
                      "median": int(round(float(np.median(v)))), "top": top, "bins": c.tolist(),
                      "past": round(100 * float((v >= top).mean()), 1)})
    from collections import Counter
    common = Counter(zip(ap.astype(int), hp.astype(int))).most_common(1)[0][0]
    return {"game_id": gid, "scripts": scripts, "combos": combos, "hists": hists,
            "common_score": f"{a} {common[0]}, {h} {common[1]}",
            "key_players": {c: {k: v for k, v in key[c].items()} for c in key}}


def run(season, week, n=10000, only=None, pregame_only=False, on_game=None):
    if only is not None and not only:
        return []
    from scripts.pregame import eligible, kickoff
    incremental = pregame_only or on_game is not None
    completed = []
    OUT.mkdir(parents=True, exist_ok=True)
    ctx = Context()
    g = ctx.games
    wk = g[(g.season == season) & (g.week == week) & g.game_type.isin(("REG", "WC", "DIV", "CON", "SB"))].sort_values(["gameday", "gametime"])
    slate, team_rows, player_rows, dist_rows, log_rows, prop_rows, extras_rows = [], [], [], [], [], [], []
    box_rows = []
    from .boxscore import build as build_box
    full = _full_names()
    for r in wk.itertuples():
        if only is not None and r.game_id not in only:
            continue
        if pregame_only and not eligible(r):
            print("skip (kickoff passed or unknown)", r.game_id, flush=True)
            continue
        if incremental:
            slate, team_rows, player_rows, dist_rows, log_rows, prop_rows, extras_rows = [], [], [], [], [], [], []
            box_rows = []
        if pd.isna(r.home_qb_id) or pd.isna(r.away_qb_id):
            print("skip (no QB listed)", r.game_id)
            continue
        fc = forecast_game(ctx, season, week, r.home_team, r.away_team, n=n, keep_logs=0, seed=2026,
                           neutral=str(getattr(r, "location", "")) == "Neutral")   # Super Bowl / international neutral sites
        S, margin, total, P = summarize(fc)
        h, a = r.home_team, r.away_team
        hw = float((margin > 0).mean() + 0.5 * (margin == 0).mean())
        slate.append({
            "game_id": r.game_id, "kickoff": f"{r.gameday} {r.gametime}", "home": h, "away": a,
            "matchup": f"{a} @ {h}", "home_qb": short_name(fc, fc["home_qb"], r.home_qb_name), "away_qb": short_name(fc, fc["away_qb"], r.away_qb_name),
            "home_pts": r1(S.h_pts.mean()), "away_pts": r1(S.a_pts.mean()),
            "home_pts_med": r1(S.h_pts.median()), "away_pts_med": r1(S.a_pts.median()),
            "home_win_pct": round(100 * hw, 1), "away_win_pct": round(100 * (1 - hw), 1),
            "tie_pct": round(100 * float((margin == 0).mean()), 1),
            "proj_margin": r1(margin.mean()), "proj_total": r1(total.mean()),
            "total_lo": r1(total.quantile(0.1)), "total_hi": r1(total.quantile(0.9)),
            "margin_lo": r1(margin.quantile(0.1)), "margin_hi": r1(margin.quantile(0.9)),
            "ot_pct": None,
            "weather": ("dome" if r.roof in ("dome", "closed") else (fc.get("weather_note") or "override or recorded conditions")),
            "vegas_spread_home": None if pd.isna(r.spread_line) else float(r.spread_line),
            "vegas_total": None if pd.isna(r.total_line) else float(r.total_line),
            "sims": n,
        })
        # total & margin distributions (counts in bins)
        for kind, ser, edges in (("total", total, np.arange(0, 101, 4)), ("home_margin", margin, np.arange(-50, 51, 4))):
            cnt, _ = np.histogram(ser.clip(edges[0], edges[-1] - 1e-9), bins=edges)
            for lo, c in zip(edges[:-1], cnt):
                dist_rows.append({"game_id": r.game_id, "kind": kind, "bin": f"{int(lo)} to {int(lo + 3)}",
                                  "lo": int(lo), "pct": round(100 * c / n, 2)})
        for side, code in (("h", h), ("a", a)):
            row = {"key": f"{r.game_id}|{code}", "game_id": r.game_id, "team": code, "opp": a if code == h else h, "home": int(code == h)}
            for k in ("pts", "plays", "pass_att", "cmp", "pass_yds", "sacks", "int", "rush_att", "rush_yds",
                      "turnovers", "first_downs", "punts", "fg_made", "td"):
                v = S[f"{side}_{k}"]
                row[k] = r1(v.mean())
                row[k + "_lo"] = r1(v.quantile(0.1))
                row[k + "_hi"] = r1(v.quantile(0.9))
            team_rows.append(row)
        pos = fc["pos"]
        for code, T in fc["teams"].items():
            pool = list(dict.fromkeys([T.qb] + T._r_ids + T._t_ids))
            for pid in pool:
                if pid not in P:
                    continue
                d = P[pid]
                is_qb = pid == T.qb
                ps = "QB" if is_qb else POSMAP.get(pos.get(pid), "WR")
                if ps == "QB" and not is_qb:
                    continue
                td = d.rush_td + d.rec_td
                row = {"game_id": r.game_id, "team": code, "player": fc["names"].get(pid, pid), "pos": ps,
                       "player_id": pid}
                stats = (["pass_att", "cmp", "pass_yds", "pass_td", "int", "carries", "rush_yds"] if is_qb
                         else ["carries", "rush_yds", "targets", "rec", "rec_yds"])
                for k in stats:
                    fx = MEDIAN_FIX.get(f"{ps}|{k}", 1.0)
                    row[k] = r1(d[k].mean() * fx)
                    row[k + "_med"] = r1(d[k].median() * fx)
                    row[k + "_lo"] = r1(d[k].quantile(0.1) * fx)
                    row[k + "_hi"] = r1(d[k].quantile(0.9) * fx)
                row["anytime_td_pct"] = round(100 * td_prob(float((td >= 1).mean()), ps), 1)
                pp_ = d.attrs.get("p_play", 1.0)
                if pp_ < 0.999:                      # Questionable: chance he plays; his numbers are for games he plays
                    row["play_pct"] = round(100 * pp_)
                if is_qb:
                    row["p_250_pass_yds"] = round(100 * float((d.pass_yds >= 250).mean()), 1)
                    row["p_2plus_pass_td"] = round(100 * td_prob(float((d.pass_td >= 2).mean()), "QB2"), 1)
                else:
                    row["p_60_rush_yds"] = round(100 * float((d.rush_yds * MEDIAN_FIX.get(f"{ps}|rush_yds", 1.0) >= 60).mean()), 1)
                    row["p_60_rec_yds"] = round(100 * float((d.rec_yds >= 60).mean()), 1)
                    row["p_5plus_rec"] = round(100 * float((d.rec >= 5).mean()), 1)
                    row["p_100_scrimmage"] = round(100 * float(((d.rush_yds + d.rec_yds) >= 100).mean()), 1)
                    row["p_3plus_rec"] = round(100 * float((d.rec >= 3).mean()), 1)
                    row["touches"] = r1((d.carries + d.rec).mean())
                if is_qb or row.get("touches", 0) >= 0.5 or row.get("targets", 0) >= 0.5:
                    player_rows.append(row)
                    for k in PROP_STATS.get(ps, []):
                        v = d[k]
                        if v.mean() < (0.3 if k in ("pass_td", "int", "rec", "targets", "carries") else 3):
                            continue
                        f = MEDIAN_FIX.get(f"{ps}|{k}", 1.0)
                        q = (v.quantile(PCTS) * f).round(1).tolist()
                        ca, cb = PROP_CAL.get("yards" if k.endswith("yds") else "counts", [0.0, 1.0])
                        prop_rows.append({"key": f"{r.game_id}|{pid}|{k}", "game_id": r.game_id, "player_id": pid,
                                          "player": row["player"], "team": code, "pos": ps, "stat": k,
                                          "median": round(float(v.median() * f), 1), "cal_a": ca, "cal_b": cb,
                                          "pcts": q})
        # defenders: tackles (solo + assisted), sacks, interceptions
        for code, dd in fc.get("defense", {}).items():
            arr = dd["arr"]
            for j, pid in enumerate(dd["pids"]):
                tk, sk, it = arr[:, j, 0], arr[:, j, 1], arr[:, j, 2]
                if tk.mean() < 1.0 and sk.mean() < 0.1:
                    continue
                row = {"game_id": r.game_id, "team": code, "player": dd["names"][pid], "pos": dd["grp"][pid], "player_id": pid,
                       "snap_pct": round(100 * dd["snap"][pid]), "tackles": r1(tk.mean()), "tackles_med": r1(np.median(tk)),
                       "tackles_lo": r1(np.quantile(tk, 0.1)), "tackles_hi": r1(np.quantile(tk, 0.9)),
                       "sacks": round(float(sk.mean()), 2), "def_int": round(float(it.mean()), 2),
                       "p_sack": round(100 * float((sk >= 1).mean()), 1), "p_int": round(100 * float((it >= 1).mean()), 1),
                       "p_5plus_tackles": round(100 * float((tk >= 5).mean()), 1)}
                player_rows.append(row)
                if tk.mean() >= 2.0:
                    prop_rows.append({"key": f"{r.game_id}|{pid}|tackles", "game_id": r.game_id, "player_id": pid,
                                      "player": row["player"], "team": code, "pos": row["pos"], "stat": "tackles",
                                      "median": r1(np.median(tk)), "cal_a": 0.0, "cal_b": 1.0,
                                      "pcts": np.quantile(tk, PCTS).round(1).tolist()})
        extras_rows.append(game_extras(fc, S, r.game_id, h, a))
        try:
            box_rows.append({"game_id": r.game_id, **build_box(ctx, fc, full)})
        except Exception as ex:                     # never let the website piece stop a projection run
            print("  box score skipped:", r.game_id, ex)
        # one representative simulated game, play by play
        i = pick_typical(fc)
        for j, e in enumerate(replay(fc, i)[2]):
            q, clk, team, down, togo, yl, kind, result, actor = e[:9]
            hs, as_ = e[9], e[10]
            yds = e[11] if len(e) > 11 else None
            clk = max(0, clk)
            qclock = clk - (4 - min(q, 4)) * 900 if q <= 4 else clk
            mm, ss = divmod(int(round(max(qclock, 0))), 60)
            who = fc["names"].get(actor, "") if isinstance(actor, str) else ""
            log_rows.append({"key": f"{r.game_id}|{j + 1}", "game_id": r.game_id, "n": j + 1, "qtr": int(q) if q <= 4 else "OT",
                             "clock": f"{mm}:{ss:02d}", "offense": team,
                             "situation": f"{int(down)}&{int(round(togo))} at {'own ' + str(int(100 - yl)) if yl > 50 else ('opp ' + str(int(yl)) if yl < 50 else '50')}",
                             "play": {"complete": "pass complete", "incomplete": "pass incomplete", "scramble": "QB scramble"}.get(kind, kind), "player": who,
                             "yards": None if yds is None else int(round(yds)), "result": result,
                             "score": f"{a} {int(as_)} - {h} {int(hs)}"})
        if pregame_only and not eligible(r):
            print("discard (simulation finished after kickoff)", r.game_id, flush=True)
            continue
        if incremental:
            stamp = datetime.now(timezone.utc).isoformat(timespec="microseconds")
            if pregame_only and not eligible(r, datetime.fromisoformat(stamp)):
                print("discard (simulation finished after kickoff)", r.game_id, flush=True)
                continue
            slate[-1]["forecast_generated_at"] = stamp
            slate[-1]["scheduled_kickoff_utc"] = kickoff(r).isoformat() if kickoff(r) else None
            _write_report(season, week, n, slate, (("slate", slate), ("team_stats", team_rows), ("players", player_rows),
                       ("distributions", dist_rows), ("sample_game", log_rows), ("props", prop_rows),
                       ("extras", extras_rows), ("boxscores", box_rows)), merge=True)
            completed.extend(slate)
            if on_game is not None:
                on_game(slate[-1])
        print(r.game_id, f"{a} {slate[-1]['away_pts']} @ {h} {slate[-1]['home_pts']}  home win {slate[-1]['home_win_pct']}%", flush=True)
    if incremental:
        return completed
    _write_report(season, week, n, slate, (("slate", slate), ("team_stats", team_rows), ("players", player_rows),
                       ("distributions", dist_rows), ("sample_game", log_rows), ("props", prop_rows),
                       ("extras", extras_rows), ("boxscores", box_rows)), merge=only is not None)
    return slate


def _write_report(season, week, n, slate, datasets, merge):
    stamp = datetime.now(timezone.utc).isoformat(timespec="seconds")
    redone = {row["game_id"] for row in slate}
    for name, rows in datasets:
        if merge and (OUT / f"{name}.json").exists():
            # game-day rerun: keep every other game of the week, replace only the rerun games
            old = json.loads((OUT / f"{name}.json").read_text()).get("rows", [])
            rows = [x for x in old if x.get("game_id") not in redone and str(x.get("game_id", "")).startswith(f"{season}_{week:02d}_")] + rows
        target = OUT / f"{name}.json"
        tmp = target.with_suffix(".json.tmp")
        tmp.write_text(json.dumps({"rows": rows, "meta": [
            {"label": "Generated", "value": stamp},
            {"label": "Model", "value": "Gridiron v1: opponent-adjusted EPA ratings + QB adjustment -> calibrated play-by-play simulation"},
            {"label": "Season / week", "value": f"{season} week {week}"},
            {"label": "Simulations per game", "value": str(n)}]}))
        tmp.replace(target)


if __name__ == "__main__":
    run(int(sys.argv[1]), int(sys.argv[2]), n=int(sys.argv[3]) if len(sys.argv) > 3 else 10000)
