"""'Thin data' flags: players whose projection rests on little or shaky recent information.

The biggest early-card edges tend to sit on exactly these players (Week 14: Richardson with 3 games, Walker back
from injury, Doubs at 15% snaps), where the books know something the box scores don't yet show.

    from gridiron.flags import Flags
    F = Flags(2026, 14)
    F.get("00-0039337", "SEA")   # -> ["back from injury (missed last game)"]

Reasons (any one makes the player 'thin data'):
    only N games this season       fewer than 4 games with offensive snaps for his current team
    back from injury / missed game   sat out one of his team's last 3 games
    snap share swing               last 2 games vs the 6 before differ by more than 30% (role change)
    new starting QB                his team's projected QB did not start its last game (pass and catch props)
"""
import json
from pathlib import Path

import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
RAW = ROOT / "data" / "raw"
MIN_GAMES = 4
SWING = 0.30


class Flags:
    def __init__(self, season, week):
        self.season, self.week = season, week
        self.ok = False
        try:
            self._load()
            self.ok = True
        except Exception as ex:                       # flags are a nice-to-have: never break a build
            print("thin-data flags unavailable:", ex)

    def _load(self):
        s, w = self.season, self.week
        pl = pd.read_parquet(RAW / "players.parquet", columns=["gsis_id", "pfr_id"])
        p2g = dict(zip(pl.pfr_id, pl.gsis_id))
        sn = pd.read_parquet(RAW / f"snap_counts_{s}.parquet",
                             columns=["game_id", "week", "team", "pfr_player_id", "offense_snaps", "offense_pct"])
        sn = sn[sn.week < w].copy()
        sn["pid"] = sn.pfr_player_id.map(p2g)
        self.team_games = sn.groupby("team").apply(lambda d: sorted(set(zip(d.week, d.game_id)))).to_dict()
        played = sn[sn.offense_snaps > 0]
        self.played = {(t, p): d.sort_values("week")[["week", "game_id", "offense_pct"]].values.tolist()
                       for (t, p), d in played.groupby(["team", "pid"])}
        inj = pd.read_parquet(RAW / f"injuries_{s}.parquet", columns=["week", "gsis_id", "report_status"])
        self.out_last = set(inj[(inj.week == w - 1) & inj.report_status.isin(["Out", "Doubtful"])].gsis_id)
        # starting QB of each team's last game vs this week's projected QB
        pbp = pd.read_parquet(RAW / f"pbp_{s}.parquet", columns=["week", "posteam", "passer_player_id", "pass_attempt"])
        pbp = pbp[(pbp.week < w) & (pbp.pass_attempt == 1) & pbp.passer_player_id.notna()]
        last = pbp[pbp.week == pbp.groupby("posteam").week.transform("max")]
        self.last_qb = last.groupby("posteam").passer_player_id.agg(lambda x: x.value_counts().index[0]).to_dict()
        self.proj_qb = {}
        f = ROOT / "data" / "report" / "players.json"
        if f.exists():
            rows = [r for r in json.loads(f.read_text())["rows"] if r["game_id"].startswith(f"{s}_{w:02d}_")]
            for r in rows:
                if r.get("pos") == "QB" and r.get("pass_att", 0) > self.proj_qb.get(r["team"], (None, 0))[1]:
                    self.proj_qb[r["team"]] = (r["player_id"], r["pass_att"])
        self.names = {}

    def get(self, pid, team, stat=None):
        if not self.ok or not pid:
            return []
        why = []
        games = self.played.get((team, pid), [])
        n = len(games)
        team_g = self.team_games.get(team, [])
        if n < MIN_GAMES:
            why.append(f"only {n} game{'s' if n != 1 else ''} this season")
        if n and team_g and games[-1][1] != team_g[-1][1]:
            why.append("back from injury (missed last game)" if pid in self.out_last else "missed last game")
        elif n and len(team_g) >= 3:
            mine = {g[1] for g in games}
            missed = [wk for wk, gid in team_g[-3:] if gid not in mine and wk > games[0][0]]
            if missed:
                why.append(f"back from a missed game (week {missed[-1]})")
        if n >= MIN_GAMES + 2:
            recent = sum(g[2] for g in games[-2:]) / 2
            before = games[-8:-2]
            base = sum(g[2] for g in before) / len(before)
            if base > 0.05 and abs(recent / base - 1) > SWING:
                why.append(f"snap share swing ({recent:.0%} last 2 games vs {base:.0%} before)")
        pq = self.proj_qb.get(team, (None,))[0]
        if pq and self.last_qb.get(team) and pq != self.last_qb[team] and stat in (None, "pass_yds", "pass_att", "cmp", "rec", "rec_yds", "atd"):
            why.append("new starting QB")
        return why
