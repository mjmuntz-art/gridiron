"""Build a tidy team-game table from nflverse play-by-play.

One row per team per game (offense perspective), with the opponent, efficiency
stats, volume and points. Everything downstream reads this table, so the
definitions live in one place.
"""
from pathlib import Path
import numpy as np
import pandas as pd

RAW = Path(__file__).resolve().parents[1] / "data" / "raw"
OUT = Path(__file__).resolve().parents[1] / "data" / "team_games.parquet"

COLS = ["game_id", "season", "week", "season_type", "posteam", "defteam", "home_team",
        "play_type", "epa", "success", "pass", "rush", "sack", "qb_dropback",
        "pass_attempt", "rush_attempt", "two_point_attempt", "qb_kneel", "qb_spike",
        "wp", "passer_player_id", "yards_gained", "interception", "fumble_lost",
        "receiver_player_id"]


TEAM_FIX = {"OAK": "LV", "SD": "LAC", "STL": "LA"}


def load_pbp(seasons):
    frames = []
    for y in seasons:
        p = pd.read_parquet(RAW / f"pbp_{y}.parquet", columns=COLS)
        for c in ("posteam", "defteam", "home_team"):
            p[c] = p[c].replace(TEAM_FIX)
        frames.append(p)
    return pd.concat(frames, ignore_index=True)


def build(seasons=range(2016, 2027)):
    p = load_pbp(seasons)
    p = p[p.season_type.isin(["REG", "POST"]) & p.posteam.notna() & p.epa.notna()]
    p = p[(p["pass"] == 1) | (p["rush"] == 1)]
    p = p[p.two_point_attempt.fillna(0) == 0]
    p["garbage"] = (p.wp < 0.05) | (p.wp > 0.95)
    p["pa"] = ((p.pass_attempt == 1) & (p.sack != 1)).astype(int)
    p["ra"] = ((p.rush_attempt == 1) & (p.qb_kneel != 1)).astype(int)
    p["tg"] = ((p.pass_attempt == 1) & p.receiver_player_id.notna()).astype(int)
    p["db"] = (p.qb_dropback == 1).astype(int)
    p["to"] = (p.interception.fillna(0) + p.fumble_lost.fillna(0)).clip(upper=1)
    key = ["game_id", "season", "week", "season_type", "posteam", "defteam", "home_team"]
    g = p.groupby(key)
    t = pd.DataFrame({
        "plays": g.size(),
        "epa": g.epa.mean(),
        "sr": g.success.mean(),
        "pass_epa": p[p["pass"] == 1].groupby(key).epa.mean(),
        "rush_epa": p[p["rush"] == 1].groupby(key).epa.mean(),
        "pass_rate": g["pass"].mean(),
        "pa": g.pa.sum(), "ra": g.ra.sum(), "tg": g.tg.sum(), "db": g.db.sum(),
        "to": g["to"].sum(),
        # efficiency with garbage time removed (better signal)
        "epa_clean": p[~p.garbage].groupby(key).epa.mean(),
    }).reset_index()
    # main passer (most dropbacks) per team-game
    qb = (p[p.passer_player_id.notna()].groupby(key + ["passer_player_id"]).size()
          .reset_index(name="n").sort_values("n").drop_duplicates(key, keep="last"))
    t = t.merge(qb[key + ["passer_player_id"]], on=key, how="left")
    t = t.rename(columns={"posteam": "team", "defteam": "opp", "passer_player_id": "qb"})
    t["home"] = (t.team == t.home_team).astype(int)

    games = pd.read_csv(RAW / "games.csv")
    games = games[games.season.isin(list(seasons))].copy()
    for c in ("home_team", "away_team"):
        games[c] = games[c].replace(TEAM_FIX)
    sc = pd.concat([
        games.assign(team=games.home_team, points=games.home_score, opp_points=games.away_score),
        games.assign(team=games.away_team, points=games.away_score, opp_points=games.home_score),
    ])[["game_id", "team", "points", "opp_points", "location"]]
    t = t.merge(sc, on=["game_id", "team"], how="left")
    t.loc[t.location == "Neutral", "home"] = 0
    t["neutral"] = (t.location == "Neutral").astype(int)
    t = t.drop(columns=["home_team", "location"])
    t.to_parquet(OUT, index=False)
    return t


if __name__ == "__main__":
    t = build()
    print(t.shape, t.season.min(), t.season.max())
    print(t.groupby("season").game_id.nunique().to_dict())
