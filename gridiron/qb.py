"""Quarterback adjustment.

Each QB gets a rating: his opponent-unadjusted dropback EPA per play from prior
games where he was the starter, time-decayed, shrunk toward replacement level.
The feature fed to the score model is (this game's starter rating) minus (the
weighted rating of the QBs the team actually used in the games its team rating is
built on). It is positive when a better QB than usual starts, negative for a backup.

The starter comes from the schedule's listed starting QB, which is known before
kickoff. For future games we pass the expected starter explicitly.
"""
import numpy as np
import pandas as pd

REPLACEMENT = -0.12   # dropback EPA of a typical backup
PRIOR_DB = 250        # dropbacks of shrinkage toward replacement


def qb_game_table(tg, games):
    g = games[["game_id", "home_team", "away_team", "home_qb_id", "away_qb_id"]]
    starters = pd.concat([
        g.rename(columns={"home_team": "team", "home_qb_id": "starter"})[["game_id", "team", "starter"]],
        g.rename(columns={"away_team": "team", "away_qb_id": "starter"})[["game_id", "team", "starter"]],
    ])
    t = tg.merge(starters, on=["game_id", "team"], how="left")
    t["starter"] = t.starter.fillna(t.qb)
    return t


def qb_features(t, half_life=16.0):
    """Return DataFrame game_id, team, qb_adj, qb_rating using only earlier games."""
    t = t.sort_values(["season", "week"]).copy()
    t["clock"] = t.season * 30 + t.week
    out = []
    for (season, week), cur in t.groupby(["season", "week"]):
        now = season * 30 + week
        hist = t[(t.clock < now) & (t.clock >= now - 120)]
        w = 0.5 ** ((now - hist.clock) / half_life) * hist.db
        # rating of each QB from games he started (attribute team dropback EPA to starter)
        num = (w * hist.pass_epa.fillna(0)).groupby(hist.starter).sum()
        den = w.groupby(hist.starter).sum()
        rating = (num + REPLACEMENT * PRIOR_DB * 0.3) / (den + PRIOR_DB * 0.3)
        # team's recent QB mix, weighted the way the team ratings weight games (hl ~10)
        w_team = 0.5 ** ((now - hist.clock) / 10.0)
        hist_r = pd.to_numeric(hist.starter.astype(object).map(rating.to_dict()), errors="coerce").fillna(REPLACEMENT).astype(float)
        mix = (w_team * hist_r).groupby(hist.team).sum() / w_team.groupby(hist.team).sum()
        for r in cur.itertuples():
            qr = float(rating.get(r.starter, REPLACEMENT))
            out.append({"game_id": r.game_id, "team": r.team, "qb_rating": qr,
                        "qb_adj": qr - mix.get(r.team, qr)})
    return pd.DataFrame(out)


def rate_qbs_now(t, now_season, now_week, half_life=16.0):
    """Ratings as of a given week (for forecasting future games)."""
    t = t.copy()
    t["clock"] = t.season * 30 + t.week
    now = now_season * 30 + now_week
    hist = t[(t.clock < now) & (t.clock >= now - 120)]
    w = 0.5 ** ((now - hist.clock) / half_life) * hist.db
    num = (w * hist.pass_epa.fillna(0)).groupby(hist.starter).sum()
    den = w.groupby(hist.starter).sum()
    rating = (num + REPLACEMENT * PRIOR_DB * 0.3) / (den + PRIOR_DB * 0.3)
    w_team = 0.5 ** ((now - hist.clock) / 10.0)
    hist_r = pd.to_numeric(hist.starter.astype(object).map(rating.to_dict()), errors="coerce").fillna(REPLACEMENT).astype(float)
    mix = (w_team * hist_r).groupby(hist.team).sum() / w_team.groupby(hist.team).sum()
    return rating, mix
