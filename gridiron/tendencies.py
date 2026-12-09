"""Team tendencies, measured against what an average team does in the same situation.

For each team, from games before the week being forecast (time-decayed, shrunk):
  off_proe   pass rate over expected on offense (expected = league rate for that down,
             distance, field position, score and clock situation)
  def_proe   pass rate over expected that opponents show against this defense
  go4        4th-down go-for-it rate over expected (log-odds)
  grp_share  share of targets this defense allows to WRs, TEs and RBs, relative to league
  grp_epa    expected points per target this defense allows to each group, relative to league
"""
import numpy as np
import pandas as pd

from .sim_data import dist_bin, zone_bin, score_bin, time_bin, RAW

TEAM_FIX = {"OAK": "LV", "SD": "LAC", "STL": "LA"}


class Tendencies:
    def __init__(self, ctx, season):
        """Per-game tendency sums for the seasons used to forecast `season`."""
        T = ctx.tables(season).t
        pr = T["pass_rate"]
        four = T["fourth"]
        pos = {}
        for s in (season - 1, season):
            try:
                rr = ctx.roster(s)
                pos.update(dict(zip(rr.gsis_id, rr.position)))
            except FileNotFoundError:
                pass
        rows = []
        for s in (season - 1, season):
            if s < 2016:
                continue
            p = ctx.pbp_full(s)
            # 2-point tries over expected (tries have no down, so take them before the down filter);
            # expected = league rate at that game time and margin after the TD
            g2 = T.get("go2")
            raw = pd.read_parquet(RAW / f"pbp_{s}.parquet", columns=["game_id", "season", "week", "posteam", "defteam", "qtr",
                                  "game_seconds_remaining", "extra_point_attempt", "two_point_attempt", "score_differential"])
            tr = raw[((raw.extra_point_attempt.fillna(0) == 1) | (raw.two_point_attempt.fillna(0) == 1)) & raw.score_differential.notna() & raw.posteam.notna()].copy()
            tb2 = np.select([tr.qtr <= 2, tr.qtr == 3, (tr.qtr == 4) & (tr.game_seconds_remaining > 600),
                             (tr.qtr == 4) & (tr.game_seconds_remaining > 300)], [0, 1, 2, 3], 4)
            tr["two"] = tr.two_point_attempt.fillna(0).astype(float)
            tr["xtwo"] = [g2[(int(b), int(np.clip(d, -17, 17)))] for b, d in zip(tb2, tr.score_differential)] if g2 else 0.0
            two_g = tr.groupby(["game_id", "season", "week", "posteam", "defteam"]).agg(two_sum=("two", "sum"), xtwo_sum=("xtwo", "sum"))
            p = p[p.posteam.notna() & p.down.notna()].copy()
            d = p.down.astype(int).values
            di = dist_bin(p.ydstogo.values)
            z = zone_bin(p.yardline_100.values)
            sb = score_bin(p.score_differential.values)
            tb = time_bin(p.qtr.clip(upper=4).values, p.half_seconds_remaining.values, p.game_seconds_remaining.values)
            # pass rate over expected, downs 1-3, real pass/run snaps
            m = (d <= 3) & p.play_type.isin(["pass", "run"]).values & (p.qb_kneel.fillna(0).values != 1) & (p.qb_spike.fillna(0).values != 1)
            xp = np.full(len(p), np.nan)
            xp[m] = pr[d[m] - 1, di[m], z[m], sb[m], tb[m]]
            isp = ((p.play_type == "pass") | (p.qb_scramble == 1)).astype(float).values
            p["proe"] = np.where(m, isp - xp, np.nan)
            # 4th-down go rate over expected
            m4 = (d == 4) & p.play_type.isin(["pass", "run", "punt", "field_goal"]).values
            y5 = np.clip(p.yardline_100.values // 5, 0, 19).astype(int)
            xg = np.full(len(p), np.nan)
            idx = np.where(m4)[0]
            for i in idx:
                xg[i] = four[(int(di[i]), int(y5[i]), int(sb[i]), int(tb[i]))][0]
            p["go"] = np.where(m4, p.play_type.isin(["pass", "run"]).astype(float), np.nan)
            p["xgo"] = xg
            # targets by receiver group, faced by each defense
            tg = (p.pass_attempt == 1) & (p.sack != 1) & p.receiver_player_id.notna()
            rp = p.receiver_player_id.map(pos)
            p["tgrp"] = np.where(tg, np.select([rp == "WR", rp == "TE", rp.isin(["RB", "FB"])], [0, 1, 2], -1), -1)
            g = p.groupby(["game_id", "season", "week", "posteam", "defteam"])
            agg = pd.DataFrame({
                "proe_sum": g.proe.sum(), "proe_n": g.proe.count(),
                "go_sum": g.go.sum(), "xgo_sum": g.xgo.sum(), "go_n": g.go.count(),
            })
            agg = agg.join(two_g, how="left")
            for k in (0, 1, 2):
                sub = p[p.tgrp == k].groupby(["game_id", "season", "week", "posteam", "defteam"])
                agg[f"t{k}"] = sub.size()
                agg[f"e{k}"] = sub.epa.sum()
            rows.append(agg.fillna(0).reset_index())
        t = pd.concat(rows, ignore_index=True)
        for c in ("posteam", "defteam"):
            t[c] = t[c].replace(TEAM_FIX)
        t["clock"] = t.season * 30 + t.week
        self.t = t
        self._cache = {}

    def at(self, season, week, half_life=10.0):
        k = (season, week)
        if k in self._cache:
            return self._cache[k]
        now = season * 30 + week
        h = self.t[self.t.clock < now]
        w = 0.5 ** ((now - h.clock) / half_life)
        out = {}
        off = h.assign(w=w).groupby("posteam")
        de = h.assign(w=w).groupby("defteam")
        # pass rate over expected (shrunk: 150 plays toward 0)
        num = (h.proe_sum * w).groupby(h.posteam).sum()
        den = (h.proe_n * w).groupby(h.posteam).sum()
        out["off_proe"] = (num / (den + 150)).to_dict()
        num = (h.proe_sum * w).groupby(h.defteam).sum()
        den = (h.proe_n * w).groupby(h.defteam).sum()
        out["def_proe"] = (num / (den + 300)).to_dict()
        # 4th down: (go - expected) per attempt, shrunk 25 attempts
        num = ((h.go_sum - h.xgo_sum) * w).groupby(h.posteam).sum()
        den = (h.go_n * w).groupby(h.posteam).sum()
        out["go4"] = (num / (den + 25)).to_dict()
        # 2-point tries: actual vs expected tries, shrunk with 3 expected tries, as a log-odds shift
        a2 = (h.two_sum * w).groupby(h.posteam).sum()
        e2 = (h.xtwo_sum * w).groupby(h.posteam).sum()
        out["two2"] = np.clip(np.log((a2 + 3.0) / (e2 + 3.0)), -1.0, 1.0).to_dict()
        # defense vs receiver groups
        tot = {k: (h[f"t{k}"] * w).groupby(h.defteam).sum() for k in (0, 1, 2)}
        allt = sum(tot.values())
        lg_share = {k: tot[k].sum() / allt.sum() for k in (0, 1, 2)}
        lg_epa = {k: (h[f"e{k}"] * w).sum() / tot[k].sum() for k in (0, 1, 2)}
        gs, ge = {}, {}
        for team in allt.index:
            gs[team] = {}
            ge[team] = {}
            for k in (0, 1, 2):
                share = (tot[k][team] + 300 * lg_share[k]) / (allt[team] + 300)
                gs[team][k] = float(np.clip(share / lg_share[k], 0.8, 1.25))
                e = ((h[f"e{k}"] * w).groupby(h.defteam).sum()[team] + 150 * lg_epa[k]) / (tot[k][team] + 150)
                ge[team][k] = float(e - lg_epa[k])
        out["grp_share"] = gs
        out["grp_epa"] = ge
        self._cache[k] = out
        return out
