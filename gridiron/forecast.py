"""End-to-end game forecast: ratings -> expected points -> calibrated simulation.

Only information available before kickoff is used:
  * team ratings fit on games before this week
  * points mapping trained on seasons before this season
  * starting QB (schedule listing for past games; expected starter for future games)
  * player usage from this team's earlier games, filtered by that week's roster
    status and injury report (Out / Doubtful removed, Questionable down-weighted)
"""
from functools import lru_cache
from pathlib import Path
import numpy as np
import pandas as pd

from . import sim_data
from .ratings import fit_week, STATS
from .qb import qb_game_table, rate_qbs_now, REPLACEMENT
from .evaluate import fit_points_model, FEATS as _F
from .sim import Tables, Team, simulate_game

ROOT = Path(__file__).resolve().parents[1]
RAW = ROOT / "data" / "raw"
TEAM_FIX = {"OAK": "LV", "SD": "LAC", "STL": "LA"}
from .context import ENV, INJ_OWN, INJ_OPP, InjuryIndex, OFF_UNITS, DEF_UNITS
FEATS = ["epa_clean_off", "epa_clean_def", "pass_epa_off", "pass_epa_def", "rush_epa_off",
         "rush_epa_def", "points_off", "points_def", "sr_off", "sr_def", "qb_adj"] + ENV + INJ_OWN + INJ_OPP
LAM = {"epa_clean": 3000, "pass_epa": 2500, "rush_epa": 4000, "points": 6.0, "plays": 6.0,
       "pass_rate": 3000, "sr": 3000}
USE_RZ_ROLES = True   # separate goal-line carry and red-zone target shares
RZ_RUSH_YL, RZ_TARG_YL = 10, 15   # carries inside the 10, targets inside the 15
RZ_K_RUSH, RZ_K_TARG = 8.0, 10.0  # plays of blending toward the overall share
USE_PROE = True      # run/pass: situational pass rate over expected (offense + what the defense invites)
USE_GO4 = True
USE_TWO_TEND = True
EXPECTED_QB = False       # backtests set True (see backtest.py)
USE_DEFENSE = True        # defender tackles / sacks / INTs from recent snap-weighted shares       # team 2-point tendency (tries over expected)
USE_MATCHUP = False  # pass vs run defense split + what the defense allows by position: tested Dec 7, made results worse
USAGE_HL = 4.0
USE_SWP = True     # target share when playing (Dec 8: tested vs book-line misses)
SWP_HL, SWP_K = 8.0, 0.5
USE_SWP_RUSH = True
USE_SNAP_TREND = True
USE_INACTIVES = True    # game-day inactives from ESPN (E9): listed players are out
USE_RETURN_FIX = True   # players back from 2+ missed games: drop the injury-shortened game, no snap-trend penalty (E8)
USE_Q_PLAY = True       # Questionable players play or sit in each sim (odds by final practice status); own props judged when he plays (E7)
USE_KICKER = True       # kicker make-rate skill (E5, Dec 9: 19/20 FG and 18/20 XP season-pair tests better)
USE_DEPTH = True        # depth-chart role multipliers on target/carry shares (E1, Dec 9: better vs real 2026 lines out of sample)
USE_OL_INJ = True       # own offensive-line starters ruled out: rush yards -9% per full-time starter (passing part dropped: books already price it)
OL_PASS_PER, OL_RUSH_PER = 0.0, 0.09
USAGE_POWER = 4.0    # how strongly past games are weighted by lineup similarity (0 = not at all)
USAGE_OFFSET = 0.0
USE_PLAYER_EFF = True
USE_RUSH_EFF = False
K_DEPTH = 30.0     # targets of shrinkage toward the position group's depth mix
THETA_SD = 0.075   # game-day strength variation (calibrated, see calibrate_sd)


def load_overrides():
    """Game-day overrides you edit by hand: data/overrides.json
    {"out": ["J.Jacobs", "00-0036264"],          players ruled out late (name as in play-by-play, or ID)
     "questionable_ok": ["T.Kelce"],             questionable players confirmed active (full share)
     "qb": {"NE": "T.DeVito"},                   starting QB changes
     "weather": {"2026_14_MIN_NE": {"wind": 14, "rain": 0.6}}}   wind mph, rain chance 0-1
    """
    import json
    p = ROOT / "data" / "overrides.json"
    if not p.exists():
        return {}
    try:
        return json.load(open(p))
    except Exception:
        return {}


class Context:
    def __init__(self):
        self.tg = pd.read_parquet(ROOT / "data" / "team_games.parquet")
        g = pd.read_csv(RAW / "games.csv")
        for c in ("home_team", "away_team"):
            g[c] = g[c].replace(TEAM_FIX)
        self.games = g
        self.reg = self.tg[self.tg.season_type == "REG"].copy()
        self.reg["clock"] = self.reg.season * 30 + self.reg.week
        self.qt = qb_game_table(self.reg, g)
        self.teams = sorted(self.reg.team.unique())
        self._coef = {}
        self._fit = {}
        self._pbp = {}
        self._tables = {}
        self._roster = {}
        self._inj = {}

    # ---------- team level ----------
    def fit(self, season, week):
        k = (season, week)
        if k not in self._fit:
            now = season * 30 + week
            hist = self.reg[(self.reg.clock < now) & (self.reg.clock >= now - 90)]
            self._fit[k] = fit_week(hist, self.teams, 10.0, None, LAM, now)
        return self._fit[k]

    def coef(self, season):
        """Points mapping trained on all completed seasons before `season` (walk-forward)."""
        if season not in self._coef:
            from .evaluate import run
            import gridiron.evaluate as ev
            if not hasattr(self, "_train"):
                P, _ = run(use_env=True, use_inj=True, train_from=2018, first_eval=2019)
                self._train = P
            tr = self._train[(self._train.season < season) & (self._train.season >= 2018)]
            ev.FEATS = FEATS
            self._coef[season] = fit_points_model(tr)
        return self._coef[season]

    def inj_index(self):
        if not hasattr(self, "_inj_index"):
            self._inj_index = InjuryIndex(range(2018, 2027))
        return self._inj_index

    def context(self, season, week, team, opp, home_team, wind=None, rain=None):
        """Dome, wind, rain and injury features for one side of a game.
        Past games use the recorded game-day weather; future games use the forecast passed in."""
        from .context import game_weather_text
        if not hasattr(self, "_wx"):
            self._wx = game_weather_text()
        g = self.games
        row = g[(g.season == season) & (g.week == week) & (g.home_team == home_team)]
        roof = row.roof.iloc[0] if len(row) else "outdoors"
        outdoor = roof in ("outdoors", "open") or pd.isna(roof)
        if len(row):
            gid = row.game_id.iloc[0]
            if wind is None and pd.notna(row.wind.iloc[0]):
                wind = float(row.wind.iloc[0])
            if gid in self._wx.index:
                if wind is None and pd.notna(self._wx.wind_txt.get(gid)):
                    wind = float(self._wx.wind_txt[gid])
                if rain is None:
                    rain = float(self._wx.rain_txt[gid])
        c = {"dome": 0.0 if outdoor else 1.0,
             "wind_x": float(np.clip(wind - 8, 0, 30)) if (outdoor and wind is not None) else 0.0,
             "rain": float(rain) if (outdoor and rain is not None) else 0.0}
        ix = self.inj_index()
        own, oth = ix.unit_missing(team, season, week), ix.unit_missing(opp, season, week)
        c.update({f"miss_{u}": own[u] for u in OFF_UNITS})
        c.update({f"opp_miss_{u}": oth[u] for u in DEF_UNITS})
        return c

    def features(self, season, week, team, opp, home, qb, home_team=None, wind=None, rain=None):
        f = self.fit(season, week)
        idx = {t: i for i, t in enumerate(self.teams)}
        row = {}
        for s, (mu, o, d, hfa) in f.items():
            row[f"{s}_mu"] = mu
            row[f"{s}_off"] = o[idx[team]]
            row[f"{s}_def"] = d[idx[opp]]
            row[f"{s}_hfa"] = hfa
        rating, mix = rate_qbs_now(self.qt, season, week)
        qr = rating.get(qb, REPLACEMENT)
        row["qb_adj"] = qr - mix.get(team, qr)
        row["qb_rating"] = qr
        row["home"] = home
        row.update(self.context(season, week, team, opp, home_team or (team if home else opp), wind, rain))
        return row

    def expected_points(self, season, week, team, opp, home, qb, home_team=None, wind=None, rain=None):
        r = self.features(season, week, team, opp, home, qb, home_team, wind, rain)
        c = self.coef(season)
        x = np.array([1.0] + [r[k] for k in FEATS] + [r["home"], r["points_mu"]])
        return float(x @ c), r

    # ---------- player level ----------
    def pbp(self, season):
        if season not in self._pbp:
            cols = ["game_id", "season", "week", "season_type", "posteam", "play_type", "qb_scramble",
                    "rusher_player_id", "receiver_player_id", "passer_player_id", "rusher_player_name",
                    "receiver_player_name", "passer_player_name", "two_point_attempt", "qb_kneel",
                    "sack", "pass_attempt", "yards_gained", "complete_pass", "touchdown", "td_player_id",
                    "interception", "qb_dropback", "epa", "air_yards", "yardline_100"]
            p = pd.read_parquet(RAW / f"pbp_{season}.parquet", columns=cols)
            p = p[(p.season_type == "REG") & (p.two_point_attempt.fillna(0) == 0)].copy()
            p["posteam"] = p.posteam.replace(TEAM_FIX)
            self._pbp[season] = p
        return self._pbp[season]

    def pbp_full(self, season):
        if not hasattr(self, "_pbpf"):
            self._pbpf = {}
        if season not in self._pbpf:
            cols = ["game_id", "season", "week", "season_type", "posteam", "defteam", "down", "ydstogo",
                    "yardline_100", "score_differential", "qtr", "half_seconds_remaining",
                    "game_seconds_remaining", "play_type", "qb_kneel", "qb_spike", "qb_scramble",
                    "pass_attempt", "sack", "receiver_player_id", "epa", "two_point_attempt"]
            p = pd.read_parquet(RAW / f"pbp_{season}.parquet", columns=cols)
            p = p[(p.season_type == "REG") & (p.two_point_attempt.fillna(0) == 0)].copy()
            self._pbpf[season] = p
        return self._pbpf[season]

    def defense(self, season):
        if not hasattr(self, "_def"):
            self._def = {}
        if season not in self._def:
            from .defense import Defense
            self._def[season] = Defense([season - 1, season])
        return self._def[season]

    def def_out(self, season, week, team):
        """Defenders not expected to play: injury report Out/Doubtful (or last week's Out list if this week's report
        isn't out), anyone not on the active roster in the latest roster week, and late-scratch overrides."""
        r = self.roster(season)
        rw = r[(r.week == week) & (r.team == team)]
        if len(rw) == 0:
            rw = r[(r.team == team) & (r.week == r[r.team == team].week.max())]
        out = set(rw[rw.status != "ACT"].gsis_id)
        inj = self.injuries(season)
        iw = inj[(inj.week == week) & (inj.team == team)]
        if len(iw) or len(inj[inj.week == week]):
            out |= set(iw[iw.report_status.isin(["Out", "Doubtful"])].gsis_id)
        else:
            lw = inj[(inj.week < week) & (inj.team == team)]
            lw = lw[lw.week == lw.week.max()] if len(lw) else lw
            out |= set(lw[lw.report_status == "Out"].gsis_id)
        ov = set(load_overrides().get("out", []))
        if ov:
            nm = {pid: (f"{fn.split()[0][0]}.{' '.join(fn.split()[1:])}" if isinstance(fn, str) and fn.split() else pid)
                  for pid, fn in zip(rw.gsis_id, rw.full_name)}
            out |= {pid for pid, n in nm.items() if n in ov or pid in ov}
        return out

    def expected_qb(self, season, week, team):
        """The QB a pregame forecast would expect, using only what's known before kickoff:
        - quarterbacks only (by roster position; trick-play passers don't count);
        - the team's regular starter (most starts in its last 8 games) if he missed recent games while on the injury
          report and is no longer listed Out/Doubtful or on IR this week (a starter returning from injury);
        - otherwise the most recent starter, unless he is Out/Doubtful/IR this week; then the next QB by recent starts.
        Used by backtests so they do not know who actually started."""
        p = self.pbp(season)
        p = p[(p.posteam == team) & (p.week < week) & (p.pass_attempt == 1) & p.passer_player_id.notna()]
        if p.empty and season > 2016:
            p = self.pbp(season - 1)
            p = p[(p.posteam == team) & (p.pass_attempt == 1) & p.passer_player_id.notna()]
        if p.empty:
            return None
        pos = {}
        for s_ in (season - 1, season):
            try:
                rr = self.roster(s_)
                pos.update(dict(zip(rr.gsis_id, rr.position)))
            except Exception:
                pass
        p = p[p.passer_player_id.map(lambda x: pos.get(x, "QB") == "QB")]
        if p.empty:
            return None
        starters = p.groupby("week").passer_player_id.agg(lambda x: x.value_counts().index[0])
        last_st = starters.iloc[-1]
        recent_st = starters[starters.index >= starters.index.max() - 8 + 1] if len(starters) else starters
        att = p[p.week >= p.week.max() - 8].passer_player_id.value_counts()
        regular = recent_st.value_counts().index[0] if len(recent_st) else last_st
        out, was_hurt = set(), set()
        try:
            inj = self.injuries(season)
            iw = inj[(inj.week == week) & (inj.team == team)]
            if not len(inj[inj.week == week]):
                # this week's report isn't out yet (early-week run): carry last week's Out/Doubtful/IR forward
                lw = inj[(inj.team == team) & (inj.week < week)]
                iw = lw[lw.week == lw.week.max()] if len(lw) else lw
            out |= set(iw[iw.report_status.isin(["Out", "Doubtful"])].gsis_id)
            past = inj[(inj.team == team) & (inj.week < week) & (inj.week >= week - 6)]
            was_hurt = set(past[past.report_status.isin(["Out", "Doubtful", "Questionable"])].gsis_id)
            r = self.roster(season)
            rw = r[(r.team == team) & (r.week == week)]
            out |= set(rw[rw.status == "RES"].gsis_id)        # injured reserve is known before the week
            was_hurt |= set(r[(r.team == team) & (r.week < week) & (r.week >= week - 6) & (r.status == "RES")].gsis_id)
        except Exception:
            pass
        order = []
        if regular != last_st and regular in was_hurt and regular not in out:
            order.append(regular)                              # starter back from injury
        order += [last_st] + [x for x in att.index if x not in (last_st, regular)] + [regular]
        for q in order:
            if q not in out:
                return q
        return order[0]

    def off_played(self, season):
        """{game_id: set of gsis ids with offensive snaps}"""
        if not hasattr(self, "_offp"):
            self._offp = {}
            self._snp = {}
        if season not in self._offp:
            pl = pd.read_parquet(RAW / "players.parquet", columns=["gsis_id", "pfr_id"])
            p2g = dict(zip(pl.pfr_id, pl.gsis_id))
            d = {}
            for y in (season - 1, season):
                fp = RAW / f"snap_counts_{y}.parquet"
                if not fp.exists():
                    continue
                sn = pd.read_parquet(fp, columns=["game_id", "pfr_player_id", "offense_snaps", "offense_pct"])
                sn = sn[sn.offense_snaps > 0]
                for g, pf, pct in zip(sn.game_id, sn.pfr_player_id, sn.offense_pct):
                    gid = p2g.get(pf)
                    if gid:
                        d.setdefault(g, set()).add(gid)
                        self._snp[(g, gid)] = float(pct)
            self._offp[season] = d
        return self._offp[season]

    def ol_out(self, season, week, team):
        """Full-time-starter equivalents of this team's offensive line ruled Out/Doubtful this week
        (each lineman's snap share over the last 4 games x how often he played). Dec 8 test: leave-one-season-out
        on 2024-26, rush and receiving yards residuals improved in all three seasons."""
        key = (season, week, team)
        if not hasattr(self, "_olc"):
            self._olc = {}
        if key in self._olc:
            return self._olc[key]
        val = 0.0
        try:
            if not hasattr(self, "_olsn"):
                self._olsn = {}
            if season not in self._olsn:
                pl = pd.read_parquet(RAW / "players.parquet", columns=["gsis_id", "pfr_id"])
                p2g = dict(zip(pl.pfr_id, pl.gsis_id))
                sn = pd.read_parquet(RAW / f"snap_counts_{season}.parquet")
                sn = sn[sn.position.isin(["T", "G", "C", "OL", "OT", "OG"])].copy()
                sn["pid"] = sn.pfr_player_id.map(p2g)
                self._olsn[season] = sn.dropna(subset=["pid"])
            sn = self._olsn[season]
            prev = sn[(sn.team == team) & (sn.week < week) & (sn.week >= week - 4)]
            if len(prev):
                inj = self.injuries(season)
                iw = inj[(inj.week == week) & (inj.team == team)]
                if len(iw) or len(inj[inj.week == week]):
                    out = set(iw[iw.report_status.isin(["Out", "Doubtful"])].gsis_id)
                else:
                    lw = inj[(inj.week < week) & (inj.team == team)]
                    lw = lw[lw.week == lw.week.max()] if len(lw) else lw
                    out = set(lw[lw.report_status == "Out"].gsis_id)
                ng = prev.week.nunique()
                g = prev.groupby("pid").agg(pct=("offense_pct", "mean"), n=("week", "nunique"))
                g = g[g.index.isin(out)]
                val = float((g.pct * g.n / ng).sum())
        except Exception:
            val = 0.0
        self._olc[key] = val
        return val

    def tend(self, season):
        if not hasattr(self, "_tend"):
            self._tend = {}
        if season not in self._tend:
            from .tendencies import Tendencies
            self._tend[season] = Tendencies(self, season)
        return self._tend[season]

    def roster(self, season):
        if season not in self._roster:
            r = pd.read_parquet(RAW / f"roster_weekly_{season}.parquet",
                                columns=["season", "week", "team", "gsis_id", "position", "status", "full_name"])
            r["team"] = r.team.replace(TEAM_FIX)
            self._roster[season] = r
        return self._roster[season]

    def injuries(self, season):
        if season not in self._inj:
            i = pd.read_parquet(RAW / f"injuries_{season}.parquet")
            i["team"] = i.team.replace(TEAM_FIX)
            self._inj[season] = i
        return self._inj[season]

    def usage(self, season, week, team, qb, half_life=None, max_games=8):
        """Carry and target shares from the team's earlier games, availability-filtered."""
        half_life = USAGE_HL if half_life is None else half_life
        self._qplay = {}
        self._ret_pre = {}
        p = self.pbp(season)
        p = p[(p.posteam == team) & (p.week < week)]
        weeks = sorted(p.week.unique())[-max_games:]
        if len(weeks) < 3 and season - 1 >= 2016:   # early season: borrow last season
            q = self.pbp(season - 1)
            q = q[q.posteam == team]
            pw = sorted(q.week.unique())[-(max_games - len(weeks)):]
            q = q[q.week.isin(pw)].copy()
            q["age"] = len(weeks) + (max(pw) - q.week) + 1 if len(pw) else 0
        else:
            q = None
        p = p[p.week.isin(weeks)].copy()
        p["age"] = (max(weeks) - p.week) if len(weeks) else 0
        if q is not None and len(q):
            p = pd.concat([p, q])
        w = 0.5 ** (p.age / half_life)
        runs = p[(p.play_type == "run") & (p.qb_kneel != 1) & (p.qb_scramble != 1) & p.rusher_player_id.notna()]
        tg = p[(p.pass_attempt == 1) & (p.sack != 1) & p.receiver_player_id.notna()]
        p["gkey"] = p.season.astype(str) + "_" + p.week.astype(str)
        runs = runs.assign(gkey=p.loc[runs.index, "gkey"], w=w.loc[runs.index])
        tg = tg.assign(gkey=p.loc[tg.index, "gkey"], w=w.loc[tg.index])
        car = runs.groupby("rusher_player_id").w.sum()
        tar = tg.groupby("receiver_player_id").w.sum()
        names = pd.concat([runs.set_index("rusher_player_id").rusher_player_name,
                           tg.set_index("receiver_player_id").receiver_player_name,
                           p.dropna(subset=["passer_player_id"]).set_index("passer_player_id").passer_player_name])
        names = names[~names.index.duplicated()].to_dict()

        # availability
        r = self.roster(season)
        rw = r[(r.week == week) & (r.team == team)]
        if len(rw) == 0:
            rw = r[(r.team == team) & (r.week == r[r.team == team].week.max())]
        pos = dict(zip(rw.gsis_id, rw.position))
        active = set(rw[rw.status.isin(["ACT"])].gsis_id)
        inj = self.injuries(season)
        iw = inj[(inj.week == week) & (inj.team == team)]
        if len(iw) or len(inj[inj.week == week]):
            out = set(iw[iw.report_status.isin(["Out", "Doubtful"])].gsis_id)
            ques = set(iw[iw.report_status == "Questionable"].gsis_id)
            if USE_Q_PLAY:
                import json as _json
                if not hasattr(self, "_qtab"):
                    fp = Path(__file__).resolve().parents[1] / "data" / "questionable_play.json"
                    self._qtab = _json.load(open(fp)) if fp.exists() else {"default": 0.66}
                qr = iw[iw.report_status == "Questionable"]
                for pid_, ps_ in zip(qr.gsis_id, qr.practice_status.fillna("")):
                    key = str(ps_).split(" ")[0] if str(ps_).strip() else "default"
                    pct = self.recent_off_pct(season, week, pid_)
                    cuts = self._qtab.get("role_cuts", [0.0001, 0.3, 0.6])
                    role = "no snaps/none" if pct < cuts[0] else "<30%" if pct < cuts[1] else "30-60%" if pct < cuts[2] else "60%+"
                    t_ = self._qtab.get("by_role", {}).get(role, {})
                    self._qplay[pid_] = float(t_.get(key, t_.get("default", self._qtab["default"])))
        else:
            # this week's report isn't out yet: carry forward last week's Out list only
            lw = inj[(inj.week < week) & (inj.team == team)]
            lw = lw[lw.week == lw.week.max()] if len(lw) else lw
            out = set(lw[lw.report_status == "Out"].gsis_id)
            ques = set()
        allpos = {}
        for s in (season - 1, season):
            try:
                rr = self.roster(s)
                allpos.update(dict(zip(rr.gsis_id, rr.position)))
            except FileNotFoundError:
                pass

        ov = load_overrides()
        ov_out = set(ov.get("out", []))
        ov_ok = set(ov.get("questionable_ok", []))

        if USE_INACTIVES:
            from .inactives import load as _load_ina
            ina_ = _load_ina(season, week).get(team, set())
        else:
            ina_ = set()

        def avail(pid):
            if pid in ov_out or names.get(pid) in ov_out:
                return 0.0
            if pid in ina_:
                return 0.0
            if pid in out:
                return 0.0
            if active and pid not in active:
                return 0.0
            if pid in ques and not (pid in ov_ok or names.get(pid) in ov_ok):
                return 1.0 if USE_Q_PLAY else 0.8
            return 1.0

        # Re-weight past games by how much they look like this week's lineup: games where the
        # players available now were playing count most, so a starter back from injury gets
        # his starter's share and backups lose the share they had only while he was out.
        u = car.add(tar, fill_value=0)
        u_av = u[[pid for pid in u.index if avail(pid) > 0]]
        if len(u_av) and u_av.sum() > 0:
            gw = pd.concat([runs[["gkey", "w"]], tg[["gkey", "w"]]]).drop_duplicates("gkey").set_index("gkey").w
            in_game = pd.concat([runs[["gkey", "rusher_player_id"]].rename(columns={"rusher_player_id": "pid"}),
                                 tg[["gkey", "receiver_player_id"]].rename(columns={"receiver_player_id": "pid"})]).drop_duplicates()
            ov = {}
            for gk, sub in in_game.groupby("gkey"):
                ov[gk] = u_av.reindex(sub.pid.unique()).fillna(0).sum() / u_av.sum()
            gwt = pd.Series({gk: gw[gk] * (USAGE_OFFSET + max(ov.get(gk, 0), 0.05)) ** USAGE_POWER for gk in gw.index})
            runs = runs.assign(gw=pd.to_numeric(runs.gkey.astype(object).map(gwt.to_dict()), errors="coerce").fillna(0.0))
            tg = tg.assign(gw=pd.to_numeric(tg.gkey.astype(object).map(gwt.to_dict()), errors="coerce").fillna(0.0))
            car = runs.groupby("rusher_player_id").gw.sum()
            tar = tg.groupby("receiver_player_id").gw.sum()
        if USE_SWP and len(tg):
            # Target share *when he plays*: each game's share of team targets, averaged over the games
            # he was on the field for (offensive snaps, or a touch). Counting missed games as zeros, or
            # pooling targets across games, dragged returning starters down and lagged role changes.
            played = self.off_played(season) if hasattr(self, "off_played") else {}
            gage = p.groupby("game_id").age.min()
            gw_ = 0.5 ** (gage / SWP_HL)
            T_g = tg.groupby("game_id").size()
            t_ig = tg.groupby(["game_id", "receiver_player_id"]).size()
            touch = set(zip(runs.game_id, runs.rusher_player_id)) | set(t_ig.index)
            prior = tar / (tar.sum() or 1.0)
            # E8: a player who missed the team's last 2+ games: his last game before that is often the one he got
            # hurt in (few snaps, few touches) and would drag his share and his snap trend down. Skip it when his
            # snap share there was under 60% of his usual, and don't apply the trend to him.
            order_g = list(gage.sort_values().index)
            ret_, inj_ = set(), {}
            if USE_RETURN_FIX:
                snp_ = getattr(self, "_snp", {})
                for pid in set(tar.index) | set(car.index):
                    mine = [g for g in order_g if pid in played.get(g, ()) or (g, pid) in touch]
                    if not mine or order_g.index(mine[0]) < 2:
                        continue
                    ret_.add(pid)
                    s0 = snp_.get((mine[0], pid))
                    oth = [snp_[(g, pid)] for g in mine[1:5] if (g, pid) in snp_]
                    if s0 is not None and oth and s0 < 0.6 * float(np.mean(oth)):
                        inj_[pid] = mine[0]
            swp = {}
            for pid in tar.index:
                num = den = 0.0
                for gid in T_g.index:
                    if inj_.get(pid) == gid:
                        continue
                    if pid in played.get(gid, ()) or (gid, pid) in touch:
                        num += gw_[gid] * t_ig.get((gid, pid), 0) / T_g[gid]
                        den += gw_[gid]
                swp[pid] = (num + SWP_K * prior.get(pid, 0.0)) / (den + SWP_K)
            tar = pd.Series(swp)
            if USE_RETURN_FIX and ret_:
                # E8: a returner's target share = his share in the last 4 games he played for this team before the
                # absence (injury-shortened game skipped), not a mix that counts the missed games as zeros
                for pid in ret_:
                    pre = self.pre_absence_share(season, week, team, pid, inj_.get(pid))
                    if pre is not None and pid in tar.index:
                        tar[pid] = pre[0]
                    if pre is not None:
                        ret_pre = getattr(self, "_ret_pre", {})
                        ret_pre[pid] = pre
                        self._ret_pre = ret_pre
            if USE_SNAP_TREND:
                # role trend: snap share over his last couple of games vs his usual (Dec 8 test on 2024-25:
                # targets 1.0-1.2% better, carries 1.1-1.3%, about as much as routes-run data would give)
                gl_ = 0.5 ** (gage / 2.0)
                def trend(pid):
                    if pid in ret_:
                        return 1.0
                    xs = [(gw_[g], gl_[g], self._snp[(g, pid)]) for g in T_g.index.union(runs.game_id.unique()) if (g, pid) in self._snp]
                    if len(xs) < 2:
                        return 1.0
                    a = np.array(xs)
                    s8, s2 = np.average(a[:, 2], weights=a[:, 0]), np.average(a[:, 2], weights=a[:, 1])
                    return float(np.clip(s2 / max(s8, 0.05), 0.5, 1.6))
                tr_ = {pid: trend(pid) for pid in set(tar.index) | set(car.index)}
                tar = pd.Series({pid: v * tr_.get(pid, 1.0) for pid, v in tar.items()})
            if USE_SWP_RUSH and len(runs):
                R_g = runs.groupby("game_id").size()
                c_ig = runs.groupby(["game_id", "rusher_player_id"]).size()
                prior_c = car / (car.sum() or 1.0)
                swc = {}
                for pid in car.index:
                    num = den = 0.0
                    for gid in R_g.index:
                        if inj_.get(pid) == gid:
                            continue
                        if pid in played.get(gid, ()) or (gid, pid) in touch:
                            num += gw_.get(gid, 0.0) * c_ig.get((gid, pid), 0) / R_g[gid]
                            den += gw_.get(gid, 0.0)
                    swc[pid] = (num + SWP_K * prior_c.get(pid, 0.0)) / (den + SWP_K)
                car = pd.Series(swc)
                if USE_RETURN_FIX:
                    for pid in ret_:
                        pre = getattr(self, "_ret_pre", {}).get(pid)
                        if pre is not None and pid in car.index:
                            car[pid] = pre[1]
            if USE_SNAP_TREND:
                car = pd.Series({pid: v * tr_.get(pid, 1.0) for pid, v in car.items()})
        # Quarterbacks by listed position, not "anyone who threw a pass": trick-play passes by
        # running backs (McCaffrey, Henry) used to get them treated as backup QBs.
        passers = set(p[p.passer_player_id.notna()].passer_player_id.unique())
        usual_qbs = {x for x in passers if allpos.get(x, pos.get(x)) == "QB"}
        rushers = []
        for pid, v in car.items():
            if pid in usual_qbs and pid != qb:
                continue  # a QB who isn't starting doesn't get designed runs
            a = avail(pid) if pid != qb else 1.0
            if a > 0:
                rushers.append((pid, v * a))
        # starting QB designed-run share: if the starter is new, give him the usual QB share
        qb_runs = sum(v for pid, v in car.items() if pid in usual_qbs)
        if qb not in dict(rushers) and qb_runs > 0:
            rushers.append((qb, qb_runs))
        targets = []
        for pid, v in tar.items():
            a = avail(pid)
            if a > 0:
                ps_ = pos.get(pid, allpos.get(pid, "WR"))
                grp = 0 if ps_ == "WR" else 1 if ps_ == "TE" else 2 if ps_ in ("RB", "FB") else 0
                targets.append((pid, v * a, grp))
        tot_r = sum(v for _, v in rushers) or 1
        tot_t = sum(v for _, v, _ in targets) or 1
        rushers = [(pid, v / tot_r) for pid, v in rushers if v / tot_r >= 0.005]
        targets = [(pid, v / tot_t, g) for pid, v, g in targets if v / tot_t >= 0.005]
        if USE_DEPTH:
            rushers, targets = self.depth_adjust(season, week, team, qb, rushers, targets, pos, allpos)
        # red-zone roles: shares near the goal line, blended with overall shares when the sample is small
        self._rz = {}
        if USE_RZ_ROLES:
            wcol = "gw" if "gw" in runs.columns else "w"
            def rz_shares(df, col, base, yl_max, k):
                sub = df[df.yardline_100 <= yl_max]
                wv = pd.to_numeric(sub[wcol], errors="coerce").fillna(0.0) if wcol in sub else pd.Series(1.0, index=sub.index)
                cnt = wv.groupby(sub[col]).sum().to_dict()
                total = sum(cnt.get(pid, 0.0) for pid, *_ in base)
                out_ = []
                for item in base:
                    pid, sh = item[0], item[1]
                    c = cnt.get(pid, 0.0)
                    if pid == qb and pid not in cnt:  # new starter inherits the team's usual QB goal-line share
                        c = sum(v for p_, v in cnt.items() if p_ in usual_qbs)
                    out_.append((pid, (c + k * sh) / (total + k)) + tuple(item[2:]))
                s_ = sum(x[1] for x in out_) or 1.0
                return [(x[0], x[1] / s_) + tuple(x[2:]) for x in out_]
            if wcol == "gw":
                runs["gw"], tg["gw"] = runs["gw"], tg["gw"]
            self._rz = {"rush": rz_shares(runs, "rusher_player_id", rushers, RZ_RUSH_YL, RZ_K_RUSH),
                        "targ": rz_shares(tg, "receiver_player_id", targets, RZ_TARG_YL, RZ_K_TARG)}
        if not rushers:
            rushers = [(qb, 1.0)]
        if not targets:
            targets = [(team + "_WR", 1.0, 0)]
        names.setdefault(qb, qb)
        return rushers, targets, names, pos

    def pre_absence_share(self, season, week, team, pid, skip_game=None, n=4):
        """(target share, carry share) in his last n games for this team before `week` (this season, then last),
        skipping `skip_game` (the injury-shortened game). None if he has no such games."""
        rows = []
        for y in (season, season - 1):
            if y < 2016:
                continue
            p = self.pbp(y)
            g = p[(p.posteam == team) & ((p.week < week) if y == season else True)]
            mine = g[(g.receiver_player_id == pid) | (g.rusher_player_id == pid)].game_id.unique()
            for gid in sorted(mine, key=lambda x: g[g.game_id == x].week.iloc[0], reverse=True):
                if gid == skip_game:
                    continue
                gg = g[g.game_id == gid]
                t = gg[gg.receiver_player_id.notna() & (gg.pass_attempt == 1)]
                c = gg[(gg.play_type == "run") & (gg.qb_scramble == 0)]
                rows.append(((t.receiver_player_id == pid).sum() / max(len(t), 1), (c.rusher_player_id == pid).sum() / max(len(c), 1)))
                if len(rows) >= n:
                    break
            if len(rows) >= n:
                break
        if not rows:
            return None
        a = np.array(rows)
        return float(a[:, 0].mean()), float(a[:, 1].mean())

    def recent_off_pct(self, season, week, pid, n_weeks=4):
        """Average offensive snap share over the team's previous n_weeks (0 if he took no snaps)."""
        if not hasattr(self, "_snpq"):
            self._snpq = {}
        if season not in self._snpq:
            fp = RAW / f"snap_counts_{season}.parquet"
            if not fp.exists():
                self._snpq[season] = None
            else:
                s = pd.read_parquet(fp, columns=["week", "pfr_player_id", "offense_pct", "game_type"])
                s = s[s.game_type == "REG"]
                if not hasattr(self, "_pfr2g"):
                    pl = pd.read_parquet(RAW / "players.parquet", columns=["gsis_id", "pfr_id"]).dropna()
                    self._pfr2g = dict(zip(pl.pfr_id, pl.gsis_id))
                s = s.assign(gsis=s.pfr_player_id.map(self._pfr2g))
                self._snpq[season] = s
        s = self._snpq[season]
        if s is None:
            return 0.0
        x = s[(s.gsis == pid) & (s.week < week) & (s.week >= week - n_weeks)]
        return float(x.offense_pct.mean()) if len(x) else 0.0

    def kicks(self):
        """Every FG / XP attempt since 2016 with the league make curve of the three seasons before its season."""
        if hasattr(self, "_kicks"):
            return self._kicks
        out = []
        for y in range(2016, int(self.games.season.max()) + 1):
            fp = RAW / f"pbp_{y}.parquet"
            if not fp.exists():
                continue
            p = pd.read_parquet(fp, columns=["game_id", "season", "week", "season_type", "posteam", "kicker_player_id", "kick_distance",
                                             "field_goal_attempt", "field_goal_result", "extra_point_attempt", "extra_point_result"])
            fg = p[(p.field_goal_attempt == 1) & p.kick_distance.notna()].assign(kind="fg", made=lambda d: (d.field_goal_result == "made").astype(float))
            xp = p[p.extra_point_attempt == 1].assign(kind="xp", made=lambda d: (d.extra_point_result == "good").astype(float), kick_distance=33.0)
            out.append(pd.concat([fg, xp])[["game_id", "season", "week", "season_type", "posteam", "kicker_player_id", "kick_distance", "kind", "made"]])
        k = pd.concat(out)
        k["posteam"] = k.posteam.replace(TEAM_FIX)
        k["t"] = k.season * 100 + k.week
        p0 = np.full(len(k), np.nan)
        for y in sorted(k.season.unique()):
            lg = k[(k.season < y) & (k.season >= y - 3)]
            if lg.empty:
                continue
            f = lg[lg.kind == "fg"]
            d = f.groupby(f.kick_distance.clip(18, 66).astype(int)).made.agg(["sum", "size"])
            rate = ((d["sum"] + 1) / (d["size"] + 2)).rolling(5, center=True, min_periods=1).mean()
            curve = np.interp(np.arange(0, 80), rate.index.values, rate.values)
            m = (k.season == y).values
            p0[m] = np.where(k.kind.values[m] == "xp", lg[lg.kind == "xp"].made.mean(),
                             curve[np.minimum(k.kick_distance.values[m], 79).astype(int)])
        k["res"] = k.made - np.clip(p0, 0.02, 0.995)
        self._kicks = k.dropna(subset=["res"])
        return self._kicks

    def kicker_shift(self, season, week, team):
        """E5: logit shifts on FG / XP make rates for the team's expected kicker (his most recent team kicker),
        from his makes over the league curve on his previous 60 kicks before this week, shrunk (K = 40)."""
        import json as _json
        if not hasattr(self, "_kcoef"):
            fp = Path(__file__).resolve().parents[1] / "data" / "kicker_coef.json"
            self._kcoef = _json.load(open(fp)) if fp.exists() else None
        c = self._kcoef
        if not c:
            return 0.0, 0.0
        k = self.kicks()
        t = season * 100 + week
        prior = k[k.t < t]
        mine = prior[prior.posteam == team]
        if mine.empty:
            return 0.0, 0.0
        kicker = mine.sort_values("t").kicker_player_id.dropna()
        if kicker.empty:
            return 0.0, 0.0
        kicker = kicker.iloc[-1]
        h = prior[prior.kicker_player_id == kicker].sort_values("t").tail(int(c["window"]))
        skill = c["scale"] * h.res.sum() / (len(h) + c["K"])
        return float(c["fg_skill"] * skill), float(c["xp_skill"] * skill)

    def depth_chart(self, season, team, when):
        """{gsis_id: (pos, is_starter)} from the latest daily depth chart taken before `when` (None if no chart)."""
        import json as _json
        if not hasattr(self, "_dc"):
            self._dc = {}
        if season not in self._dc:
            d = None
            for fp in (RAW / f"depth_charts_{season}.parquet", RAW / "extra" / f"depth_charts_{season}.parquet"):
                if fp.exists():
                    d = pd.read_parquet(fp)
                    break
            if d is not None and "dt" in d.columns:
                d = d[d.pos_abb.isin(["RB", "WR", "TE"]) & d.gsis_id.notna()][["dt", "team", "gsis_id", "pos_abb", "pos_rank"]].copy()
                d["dt"] = pd.to_datetime(d.dt).dt.tz_convert(None)
            else:
                d = None      # weekly-format charts (2024 and earlier) were not validated
            self._dc[season] = d
        d = self._dc[season]
        if d is None:
            return None
        x = d[(d.team == team) & (d.dt < when)]
        if x.empty:
            return None
        x = x[x.dt == x.dt.max()]
        out = {}
        for pid, ps_, rk in zip(x.gsis_id, x.pos_abb, x.pos_rank):
            st = rk <= (3 if ps_ == "WR" else 1)
            if pid not in out or st:
                out[pid] = (ps_, st)
        return out

    def depth_adjust(self, season, week, team, qb, rushers, targets, pos, allpos):
        """E1: multiply each RB/WR/TE share by exp(b . depth features) and renormalize (team totals unchanged).
        Features: starter, backup, unlisted, promoted / demoted vs the chart a week earlier."""
        import json as _json
        if not hasattr(self, "_dcoef"):
            fp = Path(__file__).resolve().parents[1] / "data" / "depth_coef.json"
            self._dcoef = _json.load(open(fp)) if fp.exists() else None
        if not self._dcoef:
            return rushers, targets
        g = self.games
        row = g[(g.season == season) & (g.week == week) & ((g.home_team == team) | (g.away_team == team))]
        if row.empty:
            return rushers, targets
        when = pd.to_datetime(row.gameday.iloc[0])
        now = self.depth_chart(season, team, when)
        if not now:
            return rushers, targets
        prev = self.depth_chart(season, team, when - pd.Timedelta(days=7))
        def mult(pid, stat):
            if pid == qb or allpos.get(pid, pos.get(pid)) == "QB":
                return 1.0
            b = self._dcoef[stat]
            cur, was = now.get(pid), (prev or {}).get(pid)
            st = bool(cur and cur[1])
            x = {"starter": st, "backup": bool(cur) and not st, "unlisted": cur is None,
                 "promoted": bool(prev) and st and not (was and was[1]), "demoted": bool(prev) and bool(was and was[1]) and not st}
            return float(np.exp(sum(b[k] for k, v in x.items() if v)))
        r2 = [(pid, v * mult(pid, "carries")) for pid, v in rushers]
        t2 = [(pid, v * mult(pid, "targets"), gp) for pid, v, gp in targets]
        sr, stt = sum(v for _, v in r2) or 1.0, sum(v for _, v, _ in t2) or 1.0
        return [(pid, v / sr) for pid, v in r2], [(pid, v / stt, gp) for pid, v, gp in t2]

    def player_eff(self, season, week, rushers, targets, k_t=80.0, k_r=150.0, half_life=16.0, cap=0.25):
        """Per-player efficiency tilt: each player's expected points per target (or carry) from
        the last two seasons, heavily shrunk toward his team's average, converted to a tilt.
        Relative to teammates, so it changes who produces, not how much the team produces."""
        if not USE_PLAYER_EFF:
            return {}, {}, {}
        fr = []
        for s in (season - 1, season):
            if s < 2016:
                continue
            p = self.pbp(s)
            p = p[p.week < week] if s == season else p
            p = p.assign(age=(season - s) * 18 + (week - p.week))
            fr.append(p)
        p = pd.concat(fr, ignore_index=True)
        p = p[p.epa.notna()]
        w = 0.5 ** (p.age / half_life)
        tg = p[(p.pass_attempt == 1) & (p.sack != 1) & p.receiver_player_id.notna()]
        rn = p[(p.play_type == "run") & (p.qb_kneel != 1) & (p.qb_scramble != 1) & p.rusher_player_id.notna()]

        def tilt(df, col, ids_shares, k, var):
            ws = w.loc[df.index]
            g = pd.DataFrame({"pid": df[col], "w": ws, "we": ws * df.epa}).groupby("pid").sum()
            league = (g.we.sum() / g.w.sum())
            raw = {pid: ((g.we.get(pid, 0.0) + k * league) / (g.w.get(pid, 0.0) + k)) for pid, _ in ids_shares}
            tot = sum(sh for _, sh in ids_shares) or 1.0
            team_mean = sum(raw[pid] * sh for pid, sh in ids_shares) / tot
            return {pid: float(np.clip((raw[pid] - team_mean) / var, -cap, cap)) for pid, _ in ids_shares}

        t_eff = tilt(tg, "receiver_player_id", [(t[0], t[1]) for t in targets], k_t, 2.3)
        # Rushing efficiency was tested (Dec 7 backtest) and made rushing projections worse:
        # per-carry efficiency is mostly noise, so carries all use the team's efficiency.
        r_eff = {} if not USE_RUSH_EFF else tilt(rn, "rusher_player_id", list(rushers), k_r, 1.1)
        # depth mix (short <5, medium 5-14, deep 15+ air yards), shrunk toward his position group
        tgd = tg[tg.air_yards.notna()]
        cls_ = np.where(tgd.air_yards < 5, 0, np.where(tgd.air_yards < 15, 1, 2))
        wd = w.loc[tgd.index].values
        dm = pd.DataFrame({"pid": tgd.receiver_player_id.values, "c": cls_, "w": wd}).pivot_table(
            index="pid", columns="c", values="w", aggfunc="sum", fill_value=0.0).reindex(columns=[0, 1, 2], fill_value=0.0)
        GROUP_MIX = {0: np.array([0.30, 0.45, 0.25]), 1: np.array([0.40, 0.48, 0.12]), 2: np.array([0.85, 0.14, 0.01])}
        t_depth = {}
        for pid, _, grp in targets:
            prior = GROUP_MIX.get(grp, GROUP_MIX[0])
            obs = dm.loc[pid].values if pid in dm.index else np.zeros(3)
            mix = (obs + K_DEPTH * prior) / (obs.sum() + K_DEPTH)
            t_depth[pid] = mix / mix.sum()
        return t_eff, r_eff, t_depth

    def qb_rates(self, season, week, qb, k=200):
        """Starter's sack and scramble rate relative to league, from prior dropbacks (shrunk)."""
        fr = []
        for s in (season - 2, season - 1, season):
            if s < 2016:
                continue
            p = self.pbp(s)
            if s == season:
                p = p[p.week < week]
            fr.append(p[p.qb_dropback == 1])
        d = pd.concat(fr)
        lg_s, lg_c = d.sack.mean(), d.qb_scramble.mean()
        who = d.passer_player_id.fillna(d.rusher_player_id)
        mine = d[who == qb]
        n = len(mine)
        rs = (mine.sack.sum() + k * lg_s) / (n + k)
        rc = (mine.qb_scramble.sum() + k * lg_c) / (n + k)
        return rs / lg_s, rc / lg_c

    def tables(self, season):
        if season not in self._tables:
            self._tables[season] = Tables(sim_data.get(season))
        return self._tables[season]


SENS = np.array([[53.0, -12.0], [-12.0, 53.0]])  # d(points)/d(theta), measured


CAL_N, CAL_ITERS, CAL_FINAL = 400, 4, 2000


def calibrate(tables, home, away, target_h, target_a, n=None, iters=None, seed=7):
    """Find strength tilts so simulated mean points hit the score model.
    Same random numbers each iteration (common random numbers) keeps the steps stable.
    The early steps use CAL_N games; the last two use CAL_FINAL games, so the mean they match is
    accurate to about +/-0.2 points (400 games alone leaves about +/-0.5)."""
    n = n or CAL_N
    iters = iters or CAL_ITERS
    th = np.array([(target_h - 22.0) / 53.0, (target_a - 22.0) / 53.0])
    inv = np.linalg.inv(SENS)
    for it in range(iters):
        rng = np.random.default_rng(seed)
        ph = pa = 0.0
        n_it = max(n, CAL_FINAL) if it >= iters - 2 else n
        for _ in range(n_it):
            dh, da = rng.normal(0, THETA_SD, 2)
            s, _, _ = simulate_game(tables, home, away, th[0] + dh, th[1] + da, rng)
            ph += s[0]["pts"]
            pa += s[1]["pts"]
        err = np.array([target_h - ph / n_it, target_a - pa / n_it])
        th = th + inv @ err
    return th


def forecast_game(ctx, season, week, home, away, home_qb=None, away_qb=None, n=2000, seed=11,
                  neutral=False, keep_logs=3, wind=None, rain=None, progress=None):
    g = ctx.games
    row = g[(g.season == season) & (g.week == week) & (g.home_team == home) & (g.away_team == away)]
    ov = load_overrides()
    override_note = None
    if len(row) and wind is None and rain is None and row.game_id.iloc[0] in ov.get("weather", {}):
        w_ = ov["weather"][row.game_id.iloc[0]]
        wind, rain = w_.get("wind"), w_.get("rain")
        override_note = f"override: wind {wind} mph, rain chance {0 if rain is None else round(100 * rain)}%"
    def ov_qb(team):
        nm = ov.get("qb", {}).get(team)
        if not nm:
            return None
        p = ctx.pbp(season)
        hit = p[p.passer_player_name.fillna("").str.lower() == nm.lower()].passer_player_id
        if hit.empty and season > 2016:
            p = ctx.pbp(season - 1)
            hit = p[p.passer_player_name.fillna("").str.lower() == nm.lower()].passer_player_id
        return hit.mode().iloc[0] if not hit.empty else nm
    home_qb = home_qb or ov_qb(home)
    away_qb = away_qb or ov_qb(away)
    if EXPECTED_QB:   # backtests: the starter a pregame forecast would expect, not the one who actually started
        home_qb = home_qb or ctx.expected_qb(season, week, home)
        away_qb = away_qb or ctx.expected_qb(season, week, away)
    if home_qb is None:
        home_qb = row.home_qb_id.iloc[0] if len(row) and pd.notna(row.home_qb_id.iloc[0]) else None
    if away_qb is None:
        away_qb = row.away_qb_id.iloc[0] if len(row) and pd.notna(row.away_qb_id.iloc[0]) else None
    if home_qb is None or away_qb is None:
        raise ValueError("Starting QB unknown; pass home_qb/away_qb explicitly")
    weather_note = override_note
    future = len(row) and pd.isna(row.home_score.iloc[0])
    if future and wind is None and rain is None and row.roof.iloc[0] in ("outdoors", "open"):
        from .weather import kickoff_weather
        fw, ft, fr = kickoff_weather(home, row.gameday.iloc[0], row.gametime.iloc[0])
        if fw is not None:
            wind, rain = fw, fr
            weather_note = f"forecast: wind {fw:.0f} mph, {ft:.0f}F, rain chance {0 if fr is None else round(100 * fr)}%"
        else:
            weather_note = "forecast unavailable (average conditions used)"
    eh, fh = ctx.expected_points(season, week, home, away, 0 if neutral else 1, home_qb, home, wind, rain)
    ea, fa = ctx.expected_points(season, week, away, home, 0, away_qb, home, wind, rain)
    T = ctx.tables(season)

    tn = ctx.tend(season).at(season, week) if (USE_PROE or USE_MATCHUP or USE_GO4) else None

    def mk(team, opp, qb, f_off, f_opp_off):
        rush, targ, names, pos = ctx.usage(season, week, team, qb)
        mu = f_off["pass_rate_mu"]
        if USE_PROE:
            # situational pass rate over expected: this offense's habit plus what this defense invites
            lift = tn["off_proe"].get(team, 0.0) + tn["def_proe"].get(opp, 0.0)
            shift = lift / (0.58 * 0.42)
        else:
            shift = (f_off["pass_rate_off"] + f_off["pass_rate_def"]) / (mu * (1 - mu))
        go_shift = 0.0
        two_shift = 0.0
        if USE_GO4:
            go_shift = float(np.clip(tn["go4"].get(team, 0.0) / 0.12, -1.0, 1.0))
        if USE_TWO_TEND:
            two_shift = float(tn.get("two2", {}).get(team, 0.0))
        pass_tilt = run_tilt = 0.0
        grp_eff, grp_mult = {}, {}
        if USE_MATCHUP:
            # this offense's passing vs this defense's pass D, and the same for the run
            pass_tilt = float(np.clip((f_off["pass_epa_off"] + f_off["pass_epa_def"]) / 2.3, -0.2, 0.2))
            run_tilt = float(np.clip((f_off["rush_epa_off"] + f_off["rush_epa_def"]) / 1.1, -0.2, 0.2))
            ge = tn["grp_epa"].get(opp, {})
            grp_eff = {k: float(np.clip(v / 2.3, -0.12, 0.12)) for k, v in ge.items()}
            grp_mult = tn["grp_share"].get(opp, {})
        pmu = f_off["plays_mu"]
        exp_plays = pmu + f_off["plays_off"] + f_off["plays_def"]
        pace = float(np.clip(pmu / exp_plays, 0.85, 1.15))
        fs, fc_ = ctx.qb_rates(season, week, qb)
        rz = dict(ctx._rz)
        te, re_, td_ = ctx.player_eff(season, week, rush, targ)
        fgs, xps = ctx.kicker_shift(season, week, team) if USE_KICKER else (0.0, 0.0)
        ov_ok_ = set(load_overrides().get("questionable_ok", []))
        qp = {pid_: v for pid_, v in getattr(ctx, "_qplay", {}).items()
              if USE_Q_PLAY and pid_ != qb and pid_ not in ov_ok_ and names.get(pid_) not in ov_ok_}
        return Team(team, qb, rush, targ, pass_shift=shift, pace=pace, f_sack=fs, f_scr=fc_,
                    t_eff=te, r_eff=re_, t_depth=td_, pass_tilt=pass_tilt, run_tilt=run_tilt,
                    grp_eff=grp_eff, go_shift=go_shift, two_shift=two_shift, grp_mult=grp_mult,
                    rz_rushers=rz.get("rush"), rz_targets=rz.get("targ"), fg_shift=fgs, xp_shift=xps, q_play=qp), names, pos

    H, nh, posh = mk(home, away, home_qb, fh, fa)
    A, na, posa = mk(away, home, away_qb, fa, fh)
    # each game gets its own random streams (derived from the matchup), so calibration error and simulation noise
    # are independent across games instead of repeating the same draws in every game
    import zlib
    gseed = int(seed) * 1_000_003 + zlib.crc32(f"{season}|{week}|{home}|{away}".encode()) % 1_000_000
    th = calibrate(T, H, A, eh, ea, seed=gseed + 7)
    seed = gseed
    games, logs = [], []
    for i in range(n):
        rng = np.random.default_rng([seed, i])   # one seed per game, so any game can be replayed with its play log
        dh, da = rng.normal(0, THETA_SD, 2)
        s, p, lg = simulate_game(T, H, A, th[0] + dh, th[1] + da, rng, log=i < keep_logs)
        games.append((s, p))
        if lg is not None:
            logs.append(lg)
        if progress is not None and (i + 1) % 100 == 0:
            progress(i + 1)
    names = {**na, **nh}
    ol_scale = {}
    if USE_OL_INJ:
        for tm_, T_ in ((home, H), (away, A)):
            o = ctx.ol_out(season, week, tm_)
            if o > 0:
                ids = set(T_._r_ids) | set(T_._t_ids) | {T_.qb, tm_ + "_QB2"}
                ol_scale[tm_] = (max(0.75, 1 - OL_PASS_PER * o), max(0.7, 1 - OL_RUSH_PER * o), ids, round(o, 2))
    defense = defense_sims(ctx, season, week, home, away, games, seed) if USE_DEFENSE else {}
    return dict(defense=defense, season=season, week=week, home=home, away=away, home_qb=home_qb, away_qb=away_qb,
                exp_home=eh, exp_away=ea, theta=th, games=games, logs=logs, names=names,
                teams={home: H, away: A}, features={home: fh, away: fa}, pos={**posa, **posh},
                wind=wind, weather_note=weather_note, ol_scale=ol_scale, _replay=(T, H, A, th, seed))


def defense_sims(ctx, season, week, home, away, games, seed):
    """Split each simulated game's defensive totals (tackles, sacks, interceptions) among the active defenders."""
    from .defense import split_game
    D = ctx.defense(season)
    r = ctx.roster(season)
    out = {}
    for ti, team in ((0, home), (1, away)):
        o = 1 - ti                                     # the offense this defense faced
        sh = D.shares(season, week, team, out=ctx.def_out(season, week, team))
        if not sh:
            continue
        pids = list(sh)
        arr = np.zeros((len(games), len(pids), 3))
        rng = np.random.default_rng([seed, 777, ti])
        for i, (st, _) in enumerate(games):
            so = st[o]
            tk = int(round(D.tk_per_opp * (so["rush_att"] + so["cmp"] + so["sacks"])))
            res = split_game(rng, sh, tk, so["sacks"], so["int"])
            for j, p in enumerate(pids):
                arr[i, j] = (res[p]["tackles"], res[p]["sacks"], res[p]["def_int"])
        rr = r[r.gsis_id.isin(pids)].drop_duplicates("gsis_id", keep="last")
        nm = {pid: (f"{fn.split()[0][0]}.{' '.join(fn.split()[1:])}" if isinstance(fn, str) and fn.split() else pid)
              for pid, fn in zip(rr.gsis_id, rr.full_name)}
        out[team] = dict(pids=pids, arr=arr, names={p: nm.get(p, p) for p in pids}, grp={p: sh[p]["grp"] for p in pids},
                         snap={p: sh[p]["snap"] for p in pids})
    return out


def replay(fc, i, penalties=False):
    """Re-simulate game i of a forecast with its play log (same seed, so it is the identical game).
    penalties=True also logs penalties (pre-snap ones as their own rows, on-play yards as a 13th field)."""
    T, H, A, th, seed = fc["_replay"]
    rng = np.random.default_rng([seed, i])
    dh, da = rng.normal(0, THETA_SD, 2)
    s, p, lg = simulate_game(T, H, A, th[0] + dh, th[1] + da, rng, log="full" if penalties else True)
    assert (s[0]["pts"], s[1]["pts"]) == (fc["games"][i][0][0]["pts"], fc["games"][i][0][1]["pts"]), "replay mismatch"
    return s, p, lg


def summarize(fc):
    home, away = fc["home"], fc["away"]
    S = pd.DataFrame([{**{f"h_{k}": v for k, v in s[0].items()}, **{f"a_{k}": v for k, v in s[1].items()}}
                      for s, _ in fc["games"]])
    margin = S.h_pts - S.a_pts
    total = S.h_pts + S.a_pts
    rows = []
    for pid_team, T in fc["teams"].items():
        pass
    players = {}
    for i, (s, p) in enumerate(fc["games"]):
        for pid, st in p.items():
            players.setdefault(pid, []).append(st)
    n = len(fc["games"])
    keys = ["pass_att", "cmp", "pass_yds", "pass_td", "int", "carries", "rush_yds", "rush_td",
            "targets", "rec", "rec_yds", "rec_td"]
    P = {}
    for pid, lst in players.items():
        # Questionable players who sat out a sim game (E7) are left out of their own distribution: their props are
        # judged only in games they play, as sportsbooks settle them. Teammates already absorbed the work in those games.
        n_abs = sum(1 for st in lst if st.get("absent"))
        lst = [st for st in lst if not st.get("absent")]
        arr = pd.DataFrame(lst).reindex(columns=keys).fillna(0)
        n_pl = n - n_abs
        # players absent from a sim game recorded zero in that game
        if len(arr) < n_pl:
            arr = pd.concat([arr, pd.DataFrame(0, index=range(n_pl - len(arr)), columns=keys)], ignore_index=True)
        arr.attrs["p_play"] = n_pl / n
        P[pid] = arr
    # offensive-line injuries: scale this team's yardage (players and team totals) in every sim game
    for tm_, (pm, rm, ids, _) in (fc.get("ol_scale") or {}).items():
        for pid in ids:
            if pid in P:
                P[pid]["pass_yds"] = P[pid]["pass_yds"] * pm
                P[pid]["rec_yds"] = P[pid]["rec_yds"] * pm
                P[pid]["rush_yds"] = P[pid]["rush_yds"] * rm
        side = "h_" if tm_ == home else "a_"
        for col, m in (("pass_yds", pm), ("rush_yds", rm)):
            if side + col in S:
                S[side + col] = S[side + col] * m
    return S, margin, total, P
