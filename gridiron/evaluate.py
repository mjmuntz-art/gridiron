"""Walk-forward evaluation of the score model against simple baselines.

Every prediction for season S, week W uses ratings fit on games before W and a
points mapping trained only on seasons before S. The Vegas line is reported as a
yardstick only; it is never a model input.
"""
from pathlib import Path
import numpy as np
import pandas as pd
from scipy.stats import norm

from .ratings import build_features
from .qb import qb_game_table, qb_features

ROOT = Path(__file__).resolve().parents[1]
FEATS = ["epa_clean_off", "epa_clean_def", "pass_epa_off", "pass_epa_def",
         "rush_epa_off", "rush_epa_def", "points_off", "points_def", "sr_off", "sr_def"]


BASE_FEATS = tuple(FEATS)


def elo_preds(games):
    """538-style Elo with margin-of-victory multiplier. Returns home spread."""
    games = games.sort_values(["season", "week", "gameday"])
    elo, out, last = {}, {}, None
    for r in games.itertuples():
        if r.season != last:
            elo = {t: 1505 * 1 / 3 + v * 2 / 3 for t, v in elo.items()}
            last = r.season
        h, a = elo.get(r.home_team, 1505), elo.get(r.away_team, 1505)
        hfa = 0 if r.location == "Neutral" else 48
        diff = h + hfa - a
        out[r.game_id] = diff / 25.0
        if np.isnan(r.home_score):
            continue
        mov = r.home_score - r.away_score
        exp = 1 / (1 + 10 ** (-diff / 400))
        res = 1.0 if mov > 0 else 0.0 if mov < 0 else 0.5
        mult = np.log(abs(mov) + 1) * 2.2 / ((diff if mov > 0 else -diff) * 0.001 + 2.2)
        k = 20 * mult
        elo[r.home_team] = h + k * (res - exp)
        elo[r.away_team] = a - k * (res - exp)
    return out


def fit_points_model(train):
    X = np.column_stack([np.ones(len(train)), train[FEATS].values, train.home.values,
                         train.points_mu.values])
    y = train.points.values
    coef, *_ = np.linalg.lstsq(X, y, rcond=None)
    return coef


def predict_points(coef, df):
    X = np.column_stack([np.ones(len(df)), df[FEATS].values, df.home.values, df.points_mu.values])
    return X @ coef


def run(test_seasons=(2025, 2026), half_life=10.0, lam=None, verbose=True, use_qb=True, use_elo=False,
        use_env=False, use_inj=False, train_from=2017, first_eval=2019):
    tg = pd.read_parquet(ROOT / "data" / "team_games.parquet")
    games = pd.read_csv(ROOT / "data" / "raw" / "games.csv")
    games = games[games.season >= 2016].copy()
    for c in ("home_team", "away_team"):
        games[c] = games[c].replace({"OAK": "LV", "SD": "LAC", "STL": "LA"})
    f = build_features(tg, half_life=half_life, lam=lam)
    df = f.merge(tg[["game_id", "team", "season", "week", "home", "points", "plays", "season_type"]],
                 on=["game_id", "team"])
    df = df[df.season_type == "REG"]
    global FEATS
    base = list(BASE_FEATS)
    if use_qb:
        qt = qb_game_table(tg[tg.season_type == "REG"], games)
        qf = qb_features(qt)
        df = df.merge(qf, on=["game_id", "team"], how="left")
        df["qb_adj"] = df.qb_adj.fillna(0)
        FEATS = base + ["qb_adj"]
    else:
        FEATS = base
    if use_env:
        from .context import env_table, ENV
        df = df.merge(env_table(games), on=["game_id", "team"], how="left")
        df[ENV] = df[ENV].fillna(0)
        FEATS = FEATS + ENV
    if use_inj:
        from .context import InjuryIndex, injury_table, INJ_OWN, INJ_OPP
        idx = InjuryIndex(range(2018, 2027))
        it = injury_table(idx, df[df.season >= 2018][["game_id", "team", "opp", "season", "week"]])
        df = df.merge(it, on=["game_id", "team"], how="left")
        df[INJ_OWN + INJ_OPP] = df[INJ_OWN + INJ_OPP].fillna(0)
        FEATS = FEATS + INJ_OWN + INJ_OPP
    if use_elo:
        eh = elo_preds(games)
        hm = games.set_index("game_id").home_team
        df["elo"] = [eh.get(g_, 0) * (1 if hm.get(g_) == t_ else -1) for g_, t_ in zip(df.game_id, df.team)]
        FEATS = FEATS + ["elo"]
    preds = []
    for s in sorted(df.season.unique()):
        if s < first_eval:
            continue
        train = df[(df.season < s) & (df.season >= train_from)]
        coef = fit_points_model(train)
        cur = df[df.season == s].copy()
        cur["pred"] = predict_points(coef, cur)
        preds.append(cur)
    P = pd.concat(preds)
    P["league"] = P.points_mu
    # game level
    g = games.set_index("game_id")
    P["is_home"] = P.team.values == g.loc[P.game_id, "home_team"].values
    h = P[P.is_home].set_index("game_id")
    a = P[~P.is_home].set_index("game_id")
    G = h[["season", "week", "points", "pred", "league"]].join(
        a[["points", "pred", "league"]], rsuffix="_a")
    G = G.join(g[["spread_line", "total_line", "result", "total"]])
    elo = elo_preds(games)
    G["elo_margin"] = [elo.get(i, np.nan) for i in G.index]
    G["margin"] = G.points - G.points_a
    G["tot"] = G.points + G.points_a
    G["m_pred"] = G.pred - G.pred_a
    G["t_pred"] = G.pred + G.pred_a
    G["m_league"] = G.league - G.league_a
    G["t_league"] = G.league + G.league_a
    G["m_mkt"] = G.spread_line
    G["t_mkt"] = G.total_line
    G = G.dropna(subset=["points", "points_a"])
    return P, G


def score(P, G, seasons):
    Ps = P[P.season.isin(seasons) & P.points.notna()]
    Gs = G[G.season.isin(seasons)]
    SD = 13.5
    win = (Gs.margin > 0).astype(float)
    tie = Gs.margin == 0
    def brier(m):
        p = norm.cdf(m / SD)
        return np.mean(((p - win)[~tie]) ** 2)
    rows = []
    for name, tp, mp, totp in [
        ("Model", Ps.pred, Gs.m_pred, Gs.t_pred),
        ("League average", Ps.league, Gs.m_league, Gs.t_league),
        ("Elo (margin only)", None, Gs.elo_margin, None),
        ("Vegas line (yardstick)", None, Gs.m_mkt, Gs.t_mkt),
    ]:
        rows.append({
            "baseline": name,
            "team_points_mae": np.mean(np.abs(tp - Ps.points)) if tp is not None else np.nan,
            "margin_mae": np.nanmean(np.abs(mp - Gs.margin)),
            "total_mae": np.nanmean(np.abs(totp - Gs.tot)) if totp is not None else np.nan,
            "win_brier": brier(mp),
            "winner_pct": np.mean((np.sign(mp) == np.sign(Gs.margin))[~tie]),
            "games": int(mp.notna().sum()),
        })
    return pd.DataFrame(rows)


if __name__ == "__main__":
    P, G = run()
    pd.set_option("display.width", 200)
    for s in [(2019, 2020, 2021, 2022, 2023, 2024), (2025,), (2026,), (2025, 2026)]:
        print(s); print(score(P, G, s).round(3).to_string(index=False))
