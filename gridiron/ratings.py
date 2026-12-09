"""Opponent-adjusted team ratings, refit before every week using only prior games.

For each stat (EPA/play, pass EPA, rush EPA, points, plays, pass rate) we fit
    stat[team, game] = league + offense[team] + defense[opp] + hfa*home
by weighted ridge regression. Older games are down-weighted with an exponential
half-life, and the offseason counts as extra elapsed time so teams regress
toward average between seasons.
"""
import numpy as np
import pandas as pd

STATS = ["epa_clean", "pass_epa", "rush_epa", "points", "plays", "pass_rate", "sr"]


def week_clock(df):
    """Monotone time in 'weeks', with an offseason gap between seasons."""
    return df.season * 30 + df.week  # 30-week season spacing => ~12 week gap


def fit_week(hist, teams, half_life, offseason_gap, lam, now):
    idx = {t: i for i, t in enumerate(teams)}
    n = len(teams)
    age = now - hist.clock.values
    # extra decay across season boundaries
    w_time = 0.5 ** (age / half_life)
    out = {}
    o = hist.team.astype(object).map(idx).astype(int).values
    d = hist.opp.astype(object).map(idx).astype(int).values
    m = len(hist)
    X = np.zeros((m, 2 * n + 1))
    X[np.arange(m), o] = 1
    X[np.arange(m), n + d] = 1
    X[:, -1] = hist.home.values
    for s in STATS:
        y = hist[s].values.astype(float)
        ok = ~np.isnan(y)
        wgt = w_time * (hist.plays.values if s not in ("points", "plays") else 60)
        wgt = wgt * ok
        mu = np.sum(wgt[ok] * y[ok]) / np.sum(wgt[ok])
        yy = np.where(ok, y - mu, 0)
        A = X.T @ (X * wgt[:, None])
        pen = np.full(2 * n + 1, lam[s])
        pen[-1] = 1e-6
        coef = np.linalg.solve(A + np.diag(pen), X.T @ (wgt * yy))
        out[s] = (mu, coef[:n], coef[n:2 * n], coef[-1])
    return out


def build_features(tg, half_life=10.0, lam=None, first_season=2017):
    """Return one row per team-game with pregame offense/opp-defense ratings."""
    lam = lam or {"epa_clean": 3000, "pass_epa": 2500, "rush_epa": 4000,
                  "points": 6.0, "plays": 6.0, "pass_rate": 3000, "sr": 3000}
    tg = tg.copy()
    tg["clock"] = week_clock(tg)
    tg = tg[tg.season_type == "REG"].copy()  # ratings from regular season only
    teams = sorted(tg.team.unique())
    idx = {t: i for i, t in enumerate(teams)}
    rows = []
    for (season, week), cur in tg[tg.season >= first_season].groupby(["season", "week"]):
        now = season * 30 + week
        hist = tg[tg.clock < now]
        hist = hist[hist.clock >= now - 30 * 3]  # three seasons back is plenty
        fit = fit_week(hist, teams, half_life, None, lam, now)
        for r in cur.itertuples():
            row = {"game_id": r.game_id, "team": r.team, "opp": r.opp}
            for s, (mu, off, de, hfa) in fit.items():
                row[f"{s}_mu"] = mu
                row[f"{s}_off"] = off[idx[r.team]]
                row[f"{s}_def"] = de[idx[r.opp]]
                row[f"{s}_hfa"] = hfa
            rows.append(row)
    return pd.DataFrame(rows)
