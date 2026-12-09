"""Score the walk-forward simulation backtest against baselines."""
import json
import sys
from pathlib import Path
import numpy as np
import pandas as pd
from scipy.stats import norm

ROOT = Path(__file__).resolve().parents[1]
RAW = ROOT / "data" / "raw"


def load(paths):
    recs = []
    for p in paths:
        for line in open(p):
            r = json.loads(line)
            if "error" not in r:
                recs.append(r)
    return recs


def positions():
    fr = [pd.read_parquet(RAW / f"roster_weekly_{y}.parquet", columns=["gsis_id", "position"]) for y in (2024, 2025, 2026)]
    r = pd.concat(fr).dropna().drop_duplicates("gsis_id", keep="last")
    return dict(zip(r.gsis_id, r.position))


def team_baseline(recs):
    """Team's average from earlier weeks of the same season (simple, fair baseline)."""
    tg = pd.read_parquet(ROOT / "data" / "team_games.parquet")
    tg = tg[tg.season_type == "REG"]
    out = {}
    for r in recs:
        for code in (r["home"], r["away"]):
            prior = tg[(tg.season == r["season"]) & (tg.week < r["week"]) & (tg.team == code)]
            out[(r["game_id"], code)] = {"pass_att": prior.pa.mean(), "rush_att": prior.ra.mean(),
                                         "targets": prior.tg.mean(), "pts": prior.points.mean()}
    return out


def actual_team(recs):
    tg = pd.read_parquet(ROOT / "data" / "team_games.parquet")
    tg = tg.set_index(["game_id", "team"])
    return tg


def main(paths):
    recs = load(paths)
    print(f"games scored: {len(recs)}")
    tb = team_baseline(recs)
    tga = actual_team(recs)
    # ---------------- game level ----------------
    G = []
    for r in recs:
        h, a = r["home"], r["away"]
        G.append({
            "season": r["season"],
            "pts_h": r["home_score"], "pts_a": r["away_score"],
            "sim_h": r["team"][h]["pts"][0], "sim_a": r["team"][a]["pts"][0],
            "q_h": r["team"][h]["pts"][1:], "q_a": r["team"][a]["pts"][1:],
            "margin_q": r["margin_q"], "total_q": r["total_q"], "home_win": r["home_win"],
            "spread": r["spread_line"], "total_line": r["total_line"],
            "base_h": tb[(r["game_id"], h)]["pts"], "base_a": tb[(r["game_id"], a)]["pts"],
        })
    G = pd.DataFrame(G)
    m = G.pts_h - G.pts_a
    t = G.pts_h + G.pts_a
    cov = lambda q, y: np.mean([(lo <= v <= hi) for (lo, _, hi), v in zip(q, y)])
    win = (m > 0).astype(float)
    nt = m != 0
    has_line = G.spread.notna()
    rows = [
        ("Team points MAE", np.mean(np.abs(np.r_[G.sim_h - G.pts_h, G.sim_a - G.pts_a])),
         np.mean(np.abs(np.r_[G.base_h - G.pts_h, G.base_a - G.pts_a])),
         np.mean(np.abs(np.r_[(G.total_line + G.spread) / 2 - G.pts_h, (G.total_line - G.spread) / 2 - G.pts_a][np.r_[has_line, has_line]]))),
        ("Margin MAE", np.mean(np.abs(G.margin_q.str[0] - m)), np.mean(np.abs((G.base_h - G.base_a) - m)),
         np.mean(np.abs(G.spread - m)[has_line])),
        ("Total MAE", np.mean(np.abs(G.total_q.str[0] - t)), np.mean(np.abs((G.base_h + G.base_a) - t)),
         np.mean(np.abs(G.total_line - t)[has_line])),
        ("Win prob Brier", np.mean((G.home_win - win)[nt] ** 2), np.nan,
         np.mean((norm.cdf(G.spread / 13.5) - win)[nt & has_line] ** 2)),
        ("Winner picked %", np.mean((np.sign(G.margin_q.str[0]) == np.sign(m))[nt]), np.nan,
         np.mean((np.sign(G.spread) == np.sign(m))[nt & has_line])),
    ]
    game = pd.DataFrame(rows, columns=["metric", "sim", "season-avg baseline", "Vegas (yardstick)"])
    covg = pd.DataFrame([
        ("Team points", cov(list(G.q_h) + list(G.q_a), list(G.pts_h) + list(G.pts_a))),
        ("Margin", cov(G.margin_q.str[1:], m)), ("Total", cov(G.total_q.str[1:], t))],
        columns=["80% range", "actual inside"])

    # ---------------- team volume ----------------
    TV = []
    for r in recs:
        for code in (r["home"], r["away"]):
            act = tga.loc[(r["game_id"], code)]
            for k, ak in (("pass_att", "pa"), ("rush_att", "ra"), ("targets", "tg")):
                q = r["team"][code][k]
                TV.append({"stat": k, "sim": q[0], "lo": q[1], "hi": q[3], "actual": act[ak],
                           "base": tb[(r["game_id"], code)][k]})
    TV = pd.DataFrame(TV)
    team = TV.groupby("stat").apply(lambda d: pd.Series({
        "sim MAE": np.mean(np.abs(d.sim - d.actual)), "season-avg MAE": np.mean(np.abs(d.base - d.actual)),
        "80% coverage": np.mean((d.lo <= d.actual) & (d.actual <= d.hi))}), include_groups=False)

    # ---------------- players ----------------
    pos = positions()
    PL = []
    for r in recs:
        for p in r["players"]:
            if p["baseline"] is None:
                continue
            grp = "QB" if p["is_qb"] else {"RB": "RB", "FB": "RB", "WR": "WR", "TE": "TE"}.get(pos.get(p["pid"]), None)
            if grp is None:
                continue
            for k in p["actual"]:
                PL.append({"grp": grp, "stat": k, "sim": p[k][0], "lo": p[k][1], "hi": p[k][3],
                           "actual": p["actual"][k], "base": p["baseline"][k], "played": p["played"]})
    PL = pd.DataFrame(PL)
    want = {"QB": ["pass_att", "cmp", "pass_yds", "pass_td", "int", "rush_yds"],
            "RB": ["carries", "rush_yds", "rush_td", "targets", "rec", "rec_yds"],
            "WR": ["targets", "rec", "rec_yds", "rec_td"],
            "TE": ["targets", "rec", "rec_yds", "rec_td"]}
    out = []
    for grp, stats in want.items():
        for s in stats:
            d = PL[(PL.grp == grp) & (PL.stat == s)]
            if s in ("carries", "rush_yds", "rush_td") and grp == "RB":
                d = d[d.base >= 1.0] if s == "carries" else d[PL.loc[d.index].base.notna()]
            out.append({"group": grp, "stat": s, "n": len(d),
                        "sim MAE": np.mean(np.abs(d.sim - d.actual)),
                        "recent-avg MAE": np.mean(np.abs(d.base - d.actual)),
                        "sim better by %": 100 * (1 - np.mean(np.abs(d.sim - d.actual)) / np.mean(np.abs(d.base - d.actual))),
                        "80% coverage": np.mean((d.lo <= d.actual) & (d.actual <= d.hi))})
    players = pd.DataFrame(out)
    pd.set_option("display.width", 220)
    print("\nGAME LEVEL\n", game.round(3).to_string(index=False))
    print("\nCOVERAGE\n", covg.round(3).to_string(index=False))
    print("\nTEAM VOLUME\n", team.round(3).to_string())
    print("\nPLAYERS (players with prior games for the team)\n", players.round(3).to_string(index=False))
    return game, covg, team, players




LABELS = {"pass_att": "Pass attempts", "cmp": "Completions", "pass_yds": "Passing yards",
          "pass_td": "Passing TDs", "int": "Interceptions", "rush_yds": "Rushing yards",
          "carries": "Carries", "rush_td": "Rushing TDs", "targets": "Targets", "rec": "Receptions",
          "rec_yds": "Receiving yards", "rec_td": "Receiving TDs"}


def export(game, covg, players, n_games, seasons_note):
    from datetime import datetime, timezone
    out = ROOT / "data" / "report"
    out.mkdir(parents=True, exist_ok=True)
    names = {"Team points MAE": "Team points error (points)", "Margin MAE": "Margin error (points)",
             "Total MAE": "Total error (points)", "Win prob Brier": "Win probability Brier score",
             "Winner picked %": "Winners picked"}
    rows = []
    for r in game.itertuples():
        scale = 100 if r.metric == "Winner picked %" else 1
        rows.append({"metric": names[r.metric], "sim": round(r.sim * scale, 3),
                     "baseline": None if np.isnan(r._3) else round(r._3 * scale, 3),
                     "vegas": None if np.isnan(r._4) else round(r._4 * scale, 3), "games": n_games})
    for r in covg.itertuples():
        rows.append({"metric": f"{r._1} inside 80% range (%)", "sim": round(100 * r._2, 1),
                     "baseline": None, "vegas": None, "games": n_games})
    prow = []
    for r in players.itertuples():
        prow.append({"key": f"{r.group}|{r.stat}", "group": r.group, "stat": r.stat,
                     "stat_label": LABELS[r.stat], "n": int(r.n), "sim_mae": round(r._4, 3),
                     "base_mae": round(r._5, 3), "better_pct": round(r._6, 1), "coverage": round(r._7, 3)})
    stamp = datetime.now(timezone.utc).isoformat(timespec="seconds")
    meta = [{"label": "Generated", "value": stamp}, {"label": "Backtest", "value": seasons_note},
            {"label": "Method", "value": "Walk-forward: each game simulated (500 sims) with ratings, QB and usage built only from earlier games; points mapping trained on earlier seasons."}]
    (out / "accuracy_game.json").write_text(json.dumps({"rows": rows, "meta": meta}))
    (out / "accuracy_players.json").write_text(json.dumps({"rows": prow, "meta": meta}))


if __name__ == "__main__":
    paths = sys.argv[1:] or [ROOT / "data" / "bt_a.jsonl", ROOT / "data" / "bt_b.jsonl"]
    g, c, t, p = main(paths)
    export(g, c, p, len(load(paths)), "2025 weeks 5-18 and 2026 weeks 5-13, regular season")
