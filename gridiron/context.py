"""Game-context features: weather, roof, rest, and injuries at every position.

Environment (from the schedule file; for upcoming games the weather comes from
gridiron.weather):
  dome        1 for a dome or closed roof
  wind_x      mph above 8 in outdoor games (0 if indoors or unknown)
  cold_x      degrees below 45F in outdoor games (0 if indoors or unknown)
  rest_adv    this team's days of rest minus the opponent's (capped at +/-7)

Injuries (from that week's final injury report): each player listed Out (1.0),
Doubtful (0.9) or Questionable (0.25) counts as his share of the team's snaps over
its last 8 games. A player who has already been out for weeks has a small recent
share, because the team ratings already reflect his absence. Summed by unit:
  offense: miss_ol, miss_wrte, miss_rb        (QBs are handled by the QB adjustment)
  defense: miss_dl, miss_lb, miss_db
"""
from pathlib import Path
import numpy as np
import pandas as pd

RAW = Path(__file__).resolve().parents[1] / "data" / "raw"
TEAM_FIX = {"OAK": "LV", "SD": "LAC", "STL": "LA"}
UNITS = {"T": "ol", "G": "ol", "C": "ol", "OL": "ol", "OT": "ol", "OG": "ol",
         "WR": "wrte", "TE": "wrte", "RB": "rb", "FB": "rb",
         "DE": "dl", "DT": "dl", "NT": "dl", "DL": "dl",
         "LB": "lb", "ILB": "lb", "OLB": "lb", "MLB": "lb",
         "CB": "db", "S": "db", "SS": "db", "FS": "db", "DB": "db"}
OFF_UNITS = ["ol", "wrte", "rb"]
DEF_UNITS = ["dl", "lb", "db"]
STATUS_W = {"Out": 1.0, "Doubtful": 0.9, "Questionable": 0.25}
ENV = ["dome", "wind_x", "rain"]  # cold_x and rest_adv tested: no gain beyond the team ratings (see results)
INJ_OWN = [f"miss_{u}" for u in OFF_UNITS]          # our offense missing players
INJ_OPP = [f"opp_miss_{u}" for u in DEF_UNITS]      # their defense missing players
CONTEXT_FEATS = ENV + INJ_OWN + INJ_OPP


def game_weather_text(seasons=range(2016, 2027)):
    """Game-day weather description from play-by-play (e.g. 'Light Rain Temp: 41 F ... Wind: NW 14 mph')."""
    fr = []
    for y in seasons:
        f = RAW / f"pbp_{y}.parquet"
        if f.exists():
            fr.append(pd.read_parquet(f, columns=["game_id", "weather"]).drop_duplicates("game_id"))
    w = pd.concat(fr).set_index("game_id").weather.fillna("")
    low = w.str.lower()
    rain = low.str.contains("rain|shower|drizzle|storm|thunder") & ~low.str.contains("no rain|chance of rain|0% chance")
    wind = pd.to_numeric(low.str.extract(r"wind:[^0-9]*?(\d+)\s*mph")[0], errors="coerce")
    calm = low.str.contains(r"wind:\s*calm")
    wind = wind.where(~calm, 0.0)
    return pd.DataFrame({"rain_txt": rain.astype(float), "wind_txt": wind})


def env_table(games, wx=None):
    g = games.copy()
    if wx is None:
        wx = game_weather_text()
    g = g.join(wx, on="game_id")
    g["wind"] = g.wind.fillna(g.wind_txt)
    out = []
    for side, opp in (("home", "away"), ("away", "home")):
        t = pd.DataFrame({"game_id": g.game_id, "team": g[f"{side}_team"].replace(TEAM_FIX)})
        outdoor = g.roof.isin(["outdoors", "open"]).values
        t["dome"] = (~outdoor & g.roof.notna().values).astype(float)
        wind = g.wind.values.astype(float)
        temp = g.temp.values.astype(float)
        t["wind_x"] = np.where(outdoor & ~np.isnan(wind), np.clip(wind - 8, 0, 30), 0.0)
        t["rain"] = np.where(outdoor, g.rain_txt.fillna(0).values, 0.0)
        t["cold_x"] = np.where(outdoor & ~np.isnan(temp), np.clip(45 - temp, 0, 50), 0.0)
        t["rest_adv"] = np.clip(g[f"{side}_rest"].values - g[f"{opp}_rest"].values, -7, 7).astype(float)
        out.append(t)
    return pd.concat(out, ignore_index=True)


class InjuryIndex:
    def __init__(self, seasons):
        snaps = pd.concat([pd.read_parquet(RAW / f"snap_counts_{y}.parquet") for y in seasons
                           if (RAW / f"snap_counts_{y}.parquet").exists()])
        snaps = snaps[snaps.game_type == "REG"].copy()
        snaps["team"] = snaps.team.replace(TEAM_FIX)
        snaps["pct"] = snaps[["offense_pct", "defense_pct"]].max(axis=1)
        self.snaps = snaps
        self.pct = {(r.pfr_player_id, r.game_id): r.pct for r in snaps.itertuples()}
        self.pos = snaps.drop_duplicates("pfr_player_id", keep="last").set_index("pfr_player_id").position.to_dict()
        tg = snaps.drop_duplicates(["team", "game_id"])[["team", "game_id", "season", "week"]]
        self.team_games = {t: d.sort_values(["season", "week"])[["game_id", "season", "week"]].values.tolist()
                           for t, d in tg.groupby("team")}
        pl = pd.read_parquet(RAW / "players.parquet", columns=["gsis_id", "pfr_id", "position"])
        self.g2p = dict(zip(pl.gsis_id, pl.pfr_id))
        self.gpos = dict(zip(pl.gsis_id, pl.position))
        inj = pd.concat([pd.read_parquet(RAW / f"injuries_{y}.parquet") for y in seasons
                         if (RAW / f"injuries_{y}.parquet").exists()])
        inj = inj[inj.game_type == "REG"].copy()
        inj["team"] = inj.team.replace(TEAM_FIX)
        self.inj = inj

    def recent_share(self, pfr, team, season, week, n=8):
        games = [g for g in self.team_games.get(team, []) if (g[1], g[2]) < (season, week)][-n:]
        if not games or pfr is None:
            return 0.0
        return float(np.mean([self.pct.get((pfr, g[0]), 0.0) for g in games]))

    def report(self, team, season, week):
        """Injury rows for this week, or last week's Out list if this week's isn't out yet."""
        r = self.inj[(self.inj.season == season) & (self.inj.week == week)]
        if len(r):
            return r[r.team == team]
        lw = self.inj[(self.inj.season == season) & (self.inj.week < week) & (self.inj.team == team)]
        if not len(lw):
            return lw
        lw = lw[lw.week == lw.week.max()]
        return lw[lw.report_status == "Out"]

    def unit_missing(self, team, season, week):
        out = {u: 0.0 for u in OFF_UNITS + DEF_UNITS}
        for r in self.report(team, season, week).itertuples():
            w = STATUS_W.get(r.report_status, 0)
            if not w:
                continue
            pfr = self.g2p.get(r.gsis_id)
            unit = UNITS.get(self.pos.get(pfr) or r.position or self.gpos.get(r.gsis_id))
            if unit is None:
                continue
            out[unit] += w * self.recent_share(pfr, team, season, week)
        return out


def injury_table(index, keys):
    """keys: DataFrame with game_id, team, opp, season, week."""
    rows = []
    cache = {}
    for r in keys.itertuples():
        for t in (r.team, r.opp):
            k = (t, r.season, r.week)
            if k not in cache:
                cache[k] = index.unit_missing(t, r.season, r.week)
        own, opp = cache[(r.team, r.season, r.week)], cache[(r.opp, r.season, r.week)]
        row = {"game_id": r.game_id, "team": r.team}
        row.update({f"miss_{u}": own[u] for u in OFF_UNITS})
        row.update({f"opp_miss_{u}": opp[u] for u in DEF_UNITS})
        rows.append(row)
    return pd.DataFrame(rows)
