"""E6: travel, time zones, body clock, altitude, surface and international games in the score model.

Same walk-forward as the weather/injury tests (evaluate.run with use_env + use_inj = the current model): every
season's points model is trained only on earlier seasons. Candidates added to each team's row:
  tz_shift    hours between the team's home time zone and the venue's (0 for the home team at home)
  early_west  team based in Pacific / Mountain time playing a 1 pm ET (before 2 pm) kickoff in the East
  altitude    visiting team in Denver
  turf        game on artificial turf
  intl        game outside the US (both teams)

    GRID_ROOT=/path/to/workspace python research/e6_travel.py
"""
import json
import os
import sys
from pathlib import Path

import numpy as np
import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import gridiron.context as C          # noqa: E402
import gridiron.evaluate as EV        # noqa: E402

RES = Path(os.environ.get("GRID_ROOT", Path(__file__).resolve().parents[1])) / "results"
TZ = {**{t: 0 for t in "ATL BAL BUF CAR CIN CLE DET IND JAX MIA NE NYG NYJ PHI PIT TB WAS".split()},
      **{t: -1 for t in "CHI DAL GB HOU KC MIN NO TEN".split()},
      "DEN": -2, "ARI": -2.5,
      **{t: -3 for t in "LAC LA LV SF SEA OAK SD STL".split()}}
TZ["STL"] = -1
INTL = {"london": 5, "wembley": 5, "tottenham": 5, "twickenham": 5, "dublin": 5, "croke": 5, "munich": 6, "allianz": 6,
        "frankfurt": 6, "deutsche bank": 6, "berlin": 6, "olympiastadion": 6, "madrid": 6, "bernabeu": 6, "azteca": -1,
        "mexico": -1, "sao paulo": 1, "corinthians": 1, "neo quimica": 1, "melbourne": 15, "mcg": 15, "rio": 1, "maracana": 1}
CANDS = ["tz_shift", "early_west", "altitude", "turf", "intl"]
_orig_env = C.env_table


def env_plus(games, wx=None):
    base = _orig_env(games, wx)
    g = games.copy()
    stad = g.stadium.fillna("").str.lower()
    off_us = [next((v for k, v in INTL.items() if k in s), None) for s in stad]
    rows = []
    for side in ("home", "away"):
        team = g[f"{side}_team"].replace(C.TEAM_FIX)
        home_tz = g.home_team.replace(C.TEAM_FIX).map(TZ).fillna(0).values
        venue_tz = np.array([o if o is not None else h for o, h in zip(off_us, home_tz)], dtype=float)
        my_tz = team.map(TZ).fillna(0).values
        shift = np.abs(venue_tz - my_tz)
        early = g.gametime.fillna("13:00").str[:2].astype(int).values < 14
        t = pd.DataFrame({"game_id": g.game_id, "team": team})
        t["tz_shift"] = np.clip(shift, 0, 8) / 3
        t["early_west"] = ((my_tz <= -2) & (venue_tz >= -1) & early).astype(float)
        t["altitude"] = ((g.home_team.values == "DEN") & (side == "away") & (g.location.values != "Neutral")).astype(float)
        t["turf"] = (~g.surface.fillna("grass").str.lower().str.contains("grass")).astype(float).values
        t["intl"] = np.array([o is not None for o in off_us], dtype=float)
        rows.append(t)
    extra = pd.concat(rows, ignore_index=True)
    return base.merge(extra, on=["game_id", "team"], how="left")


def evaluate(extra):
    C.env_table = env_plus
    saved = list(C.ENV)
    C.ENV[:] = saved + extra
    try:
        P, G = EV.run(use_env=True, use_inj=True)
    finally:
        C.ENV[:] = saved
        C.env_table = _orig_env
    out = {}
    for lab, ss in (("2020-24", (2020, 2021, 2022, 2023, 2024)), ("2025-26", (2025, 2026))):
        s = EV.score(P, G, ss)
        m = s[s.baseline == "Model"].iloc[0]
        out[lab] = dict(margin=round(m.margin_mae, 4), total=round(m.total_mae, 4), team_pts=round(m.team_points_mae, 4),
                        brier=round(m.win_brier, 4), winners=round(m.winner_pct, 4))
    return out


def main():
    rep = {"current model": evaluate([])}
    for c in CANDS:
        rep[f"+ {c}"] = evaluate([c])
    rep["+ all"] = evaluate(CANDS)
    for k, v in rep.items():
        print(f"{k:16s}", "  ".join(f"{lab}: margin {x['margin']:.3f} total {x['total']:.3f} pts {x['team_pts']:.3f} brier {x['brier']:.4f}"
                                       for lab, x in v.items()))
    json.dump(rep, open(RES / "e6_travel.json", "w"), indent=1)
    print("saved", RES / "e6_travel.json")


if __name__ == "__main__":
    sys.exit(main())
