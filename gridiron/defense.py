"""Defensive player projections: tackles, sacks and interceptions.

Each defender's share of his team's tackles, sacks and interceptions comes from the team's recent games
(half-life 4 games, last 10), counting only games he played. Shares are shrunk toward his position group's
typical share, players ruled out are removed, and the rest are renormalized. The simulation supplies the
team totals for each simulated game (opponent runs, completions, sacks, interceptions); those are split among
the defenders with the same game-to-game role variation the offense uses.

Combined tackles = solo + assisted, the usual sportsbook "tackles + assists" stat.
"""
import numpy as np
import pandas as pd

from .sim_data import RAW

TACK_COLS = ["solo_tackle_1_player_id", "solo_tackle_2_player_id", "assist_tackle_1_player_id", "assist_tackle_2_player_id",
             "assist_tackle_3_player_id", "assist_tackle_4_player_id", "tackle_with_assist_1_player_id", "tackle_with_assist_2_player_id"]
COLS = ["game_id", "season", "week", "defteam", "play_type", "special_teams_play", "sack", "complete_pass", "rush_attempt",
        "interception", "sack_player_id", "half_sack_1_player_id", "half_sack_2_player_id", "interception_player_id"] + TACK_COLS
GROUP = {"DE": "DL", "DT": "DL", "NT": "DL", "DL": "DL", "OLB": "LB", "ILB": "LB", "MLB": "LB", "LB": "LB",
         "CB": "DB", "S": "DB", "FS": "DB", "SS": "DB", "DB": "DB"}
HL, LAST = 4.0, 10


class Defense:
    def __init__(self, seasons):
        p = pd.concat([pd.read_parquet(RAW / f"pbp_{y}.parquet", columns=COLS) for y in seasons
                       if (RAW / f"pbp_{y}.parquet").exists()], ignore_index=True)
        p = p[p.defteam.notna() & (p.special_teams_play.fillna(0) == 0)]
        # long table of defender credits per game
        parts = []
        for c in TACK_COLS:
            x = p[p[c].notna()][["game_id", "season", "week", "defteam", c]].rename(columns={c: "pid"}); x["tk"] = 1.0
            parts.append(x)
        x = p[p.sack_player_id.notna()][["game_id", "season", "week", "defteam", "sack_player_id"]].rename(columns={"sack_player_id": "pid"}); x["sk"] = 1.0; parts.append(x)
        for c in ("half_sack_1_player_id", "half_sack_2_player_id"):
            x = p[p[c].notna()][["game_id", "season", "week", "defteam", c]].rename(columns={c: "pid"}); x["sk"] = 0.5; parts.append(x)
        x = p[p.interception_player_id.notna()][["game_id", "season", "week", "defteam", "interception_player_id"]].rename(columns={"interception_player_id": "pid"}); x["it"] = 1.0; parts.append(x)
        d = pd.concat(parts, ignore_index=True).fillna({"tk": 0.0, "sk": 0.0, "it": 0.0})
        self.pg = d.groupby(["game_id", "season", "week", "defteam", "pid"])[["tk", "sk", "it"]].sum().reset_index()
        # team totals and tackle opportunities per game
        p["opp"] = ((p.rush_attempt.fillna(0) == 1) | (p.complete_pass.fillna(0) == 1) | (p.sack.fillna(0) == 1)).astype(float)
        tg = p.groupby(["game_id", "season", "week", "defteam"]).agg(opp=("opp", "sum"), sacks=("sack", "sum"), ints=("interception", "sum"),
                                                                     cmp=("complete_pass", "sum"), rush=("rush_attempt", "sum")).reset_index()
        tk = self.pg.groupby(["game_id", "defteam"]).tk.sum().rename("tk_total")
        self.tg = tg.merge(tk, on=["game_id", "defteam"], how="left").fillna({"tk_total": 0.0})
        self.tg["clock"] = self.tg.season * 30 + self.tg.week
        self.pg["clock"] = self.pg.season * 30 + self.pg.week
        self.tk_per_opp = float(self.tg.tk_total.sum() / self.tg.opp.sum())
        self._pg_team = {t: g for t, g in self.pg.groupby("defteam")}
        self._tg_team = {t: g.sort_values("clock") for t, g in self.tg.groupby("defteam")}
        # defensive snap share per game (players with no snaps while active count as 0)
        pl = pd.read_parquet(RAW / "players.parquet", columns=["gsis_id", "pfr_id"])
        p2g = dict(zip(pl.pfr_id, pl.gsis_id))
        sn = pd.concat([pd.read_parquet(RAW / f"snap_counts_{y}.parquet", columns=["game_id", "season", "week", "team", "pfr_player_id", "defense_pct"])
                        for y in seasons if (RAW / f"snap_counts_{y}.parquet").exists()], ignore_index=True)
        sn["pid"] = sn.pfr_player_id.map(p2g)
        sn = sn[sn.pid.notna()]
        sn["team"] = sn.team.replace({"OAK": "LV", "SD": "LAC", "STL": "LA"})
        sn = sn[sn.defense_pct > 0]
        self.snaps = {(g, p): float(x) for g, p, x in zip(sn.game_id, sn.pid, sn.defense_pct)}
        self.snap_by_game = sn.groupby(["game_id", "team"]).pid.apply(set).to_dict()
        ro = pd.concat([pd.read_parquet(RAW / f"roster_weekly_{y}.parquet", columns=["season", "week", "team", "gsis_id", "status"])
                        for y in seasons if (RAW / f"roster_weekly_{y}.parquet").exists()], ignore_index=True)
        self.active = ro[ro.status == "ACT"].groupby(["season", "week", "team"]).gsis_id.apply(set).to_dict()
        self.roster_now = ro.groupby(["season", "week", "team"]).gsis_id.apply(set).to_dict()
        pos = {}
        for y in seasons:
            f = RAW / f"roster_weekly_{y}.parquet"
            if f.exists():
                r = pd.read_parquet(f, columns=["gsis_id", "position"])
                pos.update(dict(zip(r.gsis_id, r.position)))
        self.grp = {k: GROUP.get(v) for k, v in pos.items() if GROUP.get(v)}

    def shares(self, season, week, team, out=()):
        """{pid: {"tk", "sk", "it": share of team totals, "snap": expected snap share, "grp"}} before (season, week).
        share ~ expected snap share x the player's rate per unit of snap share, shrunk toward his position group."""
        now = season * 30 + week
        tt = self._tg_team.get(team)
        if tt is None:
            return {}
        tg = tt[tt.clock < now].tail(LAST)
        if tg.empty:
            return {}
        tg = tg.assign(w=0.5 ** (np.arange(len(tg))[::-1] / HL)).reset_index(drop=True)
        pt = self._pg_team[team]
        win = pt[pt.game_id.isin(set(tg.game_id))]
        cred = {(g, p): (a, b, c) for g, p, a, b, c in zip(win.game_id, win.pid, win.tk, win.sk, win.it)}
        G = list(zip(tg.game_id, tg.season, tg.week, tg.w, tg.tk_total, tg.sacks, tg.ints))
        gids = set(tg.game_id)
        cands = set(p for (g, p) in cred) | {p for g in gids for p in self.snap_by_game.get((g, team), ())}
        cands = {p for p in cands if self.grp.get(p)} - set(out)
        # only players on the team's active roster now (the latest weekly roster up to this week): drops defenders
        # who were traded, released or moved to IR since those games (Dec 9: 105 of 2,212 box-score lines were such)
        cur = None
        for wk_ in range(week, 0, -1):
            cur = self.active.get((season, wk_, team))
            if cur:
                break
        if cur:
            cands &= cur
        rows = {}
        for pid in cands:
            num = {"tk": 0.0, "sk": 0.0, "it": 0.0}
            den = {"tk": 0.0, "sk": 0.0, "it": 0.0}
            snap_w = snap_n = 0.0
            for gid, ses, wk, w, tkt, skt, itt in G:
                act = self.active.get((ses, wk, team))
                pct = self.snaps.get((gid, pid))
                if pct is None:
                    if act is not None and pid in act:
                        pct = 0.0                  # active but did not play defense
                    else:
                        continue                   # not on the active roster that week: skip the game
                snap_w += w * pct; snap_n += w
                c = cred.get((gid, pid), (0.0, 0.0, 0.0))
                num["tk"] += w * c[0]; den["tk"] += w * pct * tkt
                num["sk"] += w * c[1]; den["sk"] += w * pct * skt
                num["it"] += w * c[2]; den["it"] += w * pct * itt
            if snap_n == 0:
                continue
            rows[pid] = dict(snap=snap_w / snap_n, num=num, den=den, grp=self.grp[pid])
        if not rows:
            return {}
        # group rates per unit of snap share, then player rates shrunk toward them
        res = {}
        m = {"tk": 15.0, "sk": 2.0, "it": 1.0}             # pseudo team-events of exposure
        for k in ("tk", "sk", "it"):
            grate = {}
            for g in ("DL", "LB", "DB"):
                n_ = sum(v["num"][k] for v in rows.values() if v["grp"] == g); d_ = sum(v["den"][k] for v in rows.values() if v["grp"] == g)
                grate[g] = n_ / d_ if d_ > 0 else 0.0
            for pid, v in rows.items():
                rate = (v["num"][k] + m[k] * grate[v["grp"]]) / (v["den"][k] + m[k])
                res.setdefault(pid, {"snap": v["snap"], "grp": v["grp"]})[k] = v["snap"] * rate
        for k in ("tk", "sk", "it"):
            tot = sum(v[k] for v in res.values())
            if tot > 0:
                for v in res.values():
                    v[k] /= tot
        return {p: v for p, v in res.items() if v["snap"] > 0.02}

    def recent_avg(self, season, week, team, pid):
        """Per-game average over this defender's recent games (the baseline to beat)."""
        now = season * 30 + week
        pt = self._pg_team.get(team)
        if pt is None:
            return None
        g = pt[(pt.pid == pid) & (pt.clock < now)].sort_values("clock").tail(8)
        return g[["tk", "sk", "it"]].mean() if len(g) else None


def split_game(rng, shares, tackles, sacks, ints, k=6.0):
    """Split one simulated game's defensive totals among defenders (multinomial, with role variation)."""
    pids = list(shares)
    out = {p: {"tackles": 0, "sacks": 0.0, "def_int": 0} for p in pids}
    if not pids:
        return out
    for key, total, stat in (("tk", tackles, "tackles"), ("sk", sacks, "sacks"), ("it", ints, "def_int")):
        if total <= 0:
            continue
        w = np.array([shares[p].get(key, 0.0) for p in pids]) * rng.gamma(k, 1.0 / k, len(pids))
        if not np.isfinite(w).all() or w.sum() <= 0:
            w = np.ones(len(pids))
        w = w / w.sum()
        draw = rng.multinomial(int(total), w)
        for p, n in zip(pids, draw):
            out[p][stat] += n
    return out
