"""Play-by-play game simulator.

Each snap: pick run or pass from the league situational call model (shifted by the
team's pass tendency), then draw a real historical play from the matching
down/distance/field-zone bin. Team strength enters as an exponential tilt on the
drawn play's EPA: a better offense (or a worse defense) makes good plays more
likely. The tilt for each side is calibrated so the simulated mean score matches
the score model, which is what makes the sim accurate rather than just realistic.

Players: every target goes to a receiver chosen by target share, every designed
run to a rusher by carry share, scrambles to the QB. Player stats therefore sum
exactly to team stats on every simulated game.
"""
import math
import numpy as np

from .sim_data import dist_bin, zone_bin, score_bin, time_bin, tzone_bin

THETAS = np.round(np.arange(-2.0, 2.0001, 0.02), 2)
QB_RUN_TEMPLATES = True   # QB designed runs (sneaks, keepers) drawn from real QB runs
RZ_RUSH_YL, RZ_TARG_YL = 10, 15
TD_ANCHOR = True
SPIKE_P = 0.11   # chance of a spike after an in-bounds hurry-up play (tuned to ~0.27 spikes per game)
ROLE_K_T = 12.0  # targets: receivers' spreads were too wide (Dec 8 PIT check: lower 20% held only 13-16%)
ROLE_K = 6.0   # game-to-game role variation: each player's share gets a Gamma(k, 1/k) multiplier per game (0 = off)
PULL_QB = True       # starters pulled in 4th-quarter blowouts (rates from 2023-25 pbp)
GAME_PACE_SD = 0.07  # per-game pace swing (lognormal)
GAME_PASS_SD = 0.25  # per-game pass-rate swing (logit)
EFF_SD = 0.08        # per-game efficiency swing for each receiver / rusher
P_EXIT = 0.06        # chance a player leaves a game early (injury, benching, blowout rest)
CLOCK_SCALE = 1.055  # sim ran ~3% more snaps than real games; slows the clock to match (re-tuned Dec 9 after throwaways stopped running the clock)


def _shift_p(p, shift):
    """Make probability moved by a logit shift (0 = unchanged)."""
    if not shift:
        return p
    p = min(max(float(p), 1e-4), 1 - 1e-4)
    return 1.0 / (1.0 + math.exp(-(math.log(p / (1 - p)) + shift)))


class Tables:
    def __init__(self, t):
        self.t = t
        self.c = t["cols"]
        self._cdf = {}
        self._sub = {}
        self._cls = {}
        self._depth = {}
        ay = self.c["air_yards"]
        DEPTH = lambda a: np.where(a < 5, 0, np.where(a < 15, 1, 2))
        pooled = {}
        for key, arr in t["templates"].items():
            if key[0] != "pass":
                continue
            tgt = arr[(arr[:, self.c["sack"]] == 0) & (arr[:, self.c["qb_scramble"]] == 0) & (arr[:, self.c["grp"]] <= 2)]
            cls_ = DEPTH(tgt[:, ay])
            for c_ in (0, 1, 2):
                sub = tgt[cls_ == c_]
                if len(sub) >= 25:
                    self._depth[key + ("d", c_)] = sub
                pooled.setdefault((key[3], c_), []).append(sub)
        self._depth_pool = {k: np.vstack(v) for k, v in pooled.items() if sum(len(x) for x in v)}
        self._depth_c = {}
        for key, arr in t.get("coarse", {}).items():
            if key[0] != "pass":
                continue
            tgt = arr[(arr[:, self.c["sack"]] == 0) & (arr[:, self.c["qb_scramble"]] == 0) & (arr[:, self.c["grp"]] <= 2)]
            cls_ = DEPTH(tgt[:, ay])
            for c_ in (0, 1, 2):
                sub = tgt[cls_ == c_]
                if len(sub) >= 25:
                    self._depth_c[(key[1], key[2], key[3], c_)] = sub
        g = self.c["grp"]
        sk, sc = self.c["sack"], self.c["qb_scramble"]
        for key, arr in (list(t["templates"].items()) + [(("pass", -1, -1, z), a) for (k, z), a in t["fallback"].items() if k == "pass"]
                         + [(("c",) + k, a) for k, a in t.get("coarse", {}).items() if k[0] == "pass"]):
            if key[0] not in ("pass", "c"):
                continue
            n = len(arr)
            sack = arr[arr[:, sk] == 1]
            scr = arr[(arr[:, sc] == 1) & (arr[:, sk] == 0)]
            oth = arr[(arr[:, sk] == 0) & (arr[:, sc] == 0)]
            self._cls[key] = (len(sack) / n, len(scr) / n, sack, scr, oth)
        # receiver-group sub-bins for targeted passes
        for key, arr in list(t["templates"].items()) + [(("c",) + k, a) for k, a in t.get("coarse", {}).items() if k[0] == "pass"]:
            if key[0] not in ("pass", "c"):
                continue
            tgt = arr[(arr[:, self.c["sack"]] == 0) & (arr[:, self.c["qb_scramble"]] == 0)]
            for grp in (0, 1, 2):
                s = tgt[tgt[:, g] == grp]
                if len(s) >= 25:
                    self._sub[key + (grp,)] = s

    def arr(self, key):
        a = self.t["templates"].get(key)
        if a is None or len(a) < 25:
            # same down and distance in the wider band, then the field-position band alone
            ck = (key[0], key[1], key[2], self.t["fine_to_coarse"][key[3]])
            a = self.t["coarse"].get(ck)
            if a is None or len(a) < 25:
                a = self.t["fallback"][(key[0], key[3])]
        return a

    def depth_arr(self, key, cls_):
        a = self._depth.get(key + ("d", cls_))
        if a is None:
            a = self._depth_c.get((key[1], key[2], self.t["fine_to_coarse"][key[3]], cls_))
        if a is None:
            a = self._depth_pool.get((key[3], cls_))
        return a

    def draw_pass(self, key, theta, rng, f_sack, f_scr):
        """Pass play with QB-specific sack and scramble rates."""
        cls = self._cls.get(key)
        a = self.t["templates"].get(key)
        if cls is None or a is None or len(a) < 25:
            ck = ("pass", key[1], key[2], self.t["fine_to_coarse"][key[3]])
            cls = self._cls.get(("c",) + ck) or self._cls[("pass", -1, -1, key[3])]
        ps, pc, sack, scr, oth = cls
        u = rng.random()
        p_s = min(ps * f_sack, 0.4)
        p_c = min(pc * f_scr, 0.4)
        if u < p_s and len(sack) >= 5:
            arr = sack
        elif u < p_s + p_c and len(scr) >= 5:
            arr = scr
        else:
            arr = oth
        return self.draw(key, theta, rng, arr=arr)

    def draw(self, key, theta, rng, arr=None):
        arr = self.arr(key) if arr is None else arr
        ti = int(round((min(max(theta, -2), 2) + 2) / 0.02))
        ck = (id(arr), ti)
        cdf = self._cdf.get(ck)
        if cdf is None:
            e = np.clip(arr[:, self.c["epa"]], -6, 6)
            w = np.exp(THETAS[ti] * e)
            cdf = np.cumsum(w)
            cdf /= cdf[-1]
            self._cdf[ck] = cdf
        return arr[min(np.searchsorted(cdf, rng.random()), len(arr) - 1)]


class Team:
    """Everything the sim needs about one side."""
    def __init__(self, code, qb, rushers, targets, pass_shift=0.0, pace=1.0, f_sack=1.0, f_scr=1.0, two_shift=0.0,
                 t_eff=None, r_eff=None, t_depth=None, pass_tilt=0.0, run_tilt=0.0, grp_eff=None,
                 go_shift=0.0, grp_mult=None, rz_rushers=None, rz_targets=None, fg_shift=0.0, xp_shift=0.0, q_play=None):
        self.code = code
        self.q_play = q_play or {}            # Questionable player -> chance he plays this game (E7)
        self.fg_shift, self.xp_shift = fg_shift, xp_shift   # kicker skill: logit shifts on FG / XP make rates (E5)
        self.qb = qb                          # player id
        self.rushers = rushers                # list of (id, share)
        self.targets = targets                # list of (id, share, grp)
        self.pass_shift = pass_shift          # logit shift on pass probability
        self.two_shift = two_shift            # log-odds shift on 2-point tries (team tendency)
        self.pace = pace                      # >1 = slower
        self.g_pace, self.g_pass, self.g_eff = 1.0, 0.0, {}
        self.f_sack = f_sack                  # QB sack rate / league
        self.f_scr = f_scr                    # QB scramble rate / league
        self.t_eff = t_eff or {}              # receiver -> extra tilt on plays thrown to him
        self.r_eff = r_eff or {}              # rusher -> extra tilt on his carries
        # receiver -> cumulative probabilities of a short / medium / deep target
        self.t_depth = {k: np.cumsum(v) for k, v in (t_depth or {}).items()}
        self.pass_tilt = pass_tilt            # matchup: this offense's passing vs this defense, relative to running
        self.run_tilt = run_tilt
        self.grp_eff = grp_eff or {}          # receiver group (0 WR, 1 TE, 2 RB) -> tilt vs this defense
        self.go_shift = go_shift              # 4th-down aggressiveness (log-odds shift on going for it)
        self._r_ids = [r[0] for r in rushers]
        self._r_cdf = np.cumsum([r[1] for r in rushers]) / sum(r[1] for r in rushers)
        gm = grp_mult or {}
        self._t_ids = [t[0] for t in targets]
        self._t_grp = [t[2] for t in targets]
        tw = [t[1] * gm.get(t[2], 1.0) for t in targets]
        self._t_cdf = np.cumsum(tw) / sum(tw)

        self.exits = {}                       # player -> game clock at which he leaves (this game)
        # red-zone roles (goal-line back, red-zone targets); fall back to overall shares
        self._rzr = None
        if rz_rushers:
            self._rzr = ([r[0] for r in rz_rushers], np.cumsum([r[1] for r in rz_rushers]) / sum(r[1] for r in rz_rushers))
        self._rzt = None
        if rz_targets:
            tw2 = [t[1] * gm.get(t[2], 1.0) for t in rz_targets]
            self._rzt = ([t[0] for t in rz_targets], [t[2] for t in rz_targets], np.cumsum(tw2) / sum(tw2))

    def new_game_roles(self, rng):
        """Per-game role swings: targets and carries shares get a random multiplier for this game."""
        self.g_pace = math.exp(rng.normal(0.0, GAME_PACE_SD)) if GAME_PACE_SD else 1.0
        self.g_pass = rng.normal(0.0, GAME_PASS_SD) if GAME_PASS_SD else 0.0
        self.g_eff = ({pid: rng.normal(0.0, EFF_SD) for pid in sorted(set(self._r_ids) | set(self._t_ids))}
                      if EFF_SD else {})
        if not ROLE_K:
            return
        if not hasattr(self, "_base"):
            self._base = (self._r_cdf.copy(), self._t_cdf.copy(), self._rzr, self._rzt)
        rc, tc, rzr, rzt = self._base
        def jitter(cdf):
            w = np.diff(np.concatenate([[0.0], cdf]))
            w = w * rng.gamma(ROLE_K, 1.0 / ROLE_K, len(w))
            return np.cumsum(w) / w.sum()
        self._r_cdf = jitter(rc)
        mt = rng.gamma(ROLE_K_T, 1.0 / ROLE_K_T, len(tc))
        wt = np.diff(np.concatenate([[0.0], tc])) * mt
        self._t_cdf = np.cumsum(wt) / wt.sum()
        if rzt:
            w2 = np.diff(np.concatenate([[0.0], rzt[2]])) * mt   # same game role near the goal line
            self._rzt = (rzt[0], rzt[1], np.cumsum(w2) / w2.sum())
        if rzr:
            self._rzr = (rzr[0], jitter(rzr[1]))

    def gone(self, pid, clock):
        e = self.exits.get(pid)
        return e is not None and clock < e

    def pick_rusher(self, rng, clock=3600.0, yl=50.0):
        ids, cdf = (self._rzr if (self._rzr and yl <= RZ_RUSH_YL) else (self._r_ids, self._r_cdf))
        for _ in range(6):
            pid = ids[min(np.searchsorted(cdf, rng.random()), len(ids) - 1)]
            if not self.gone(pid, clock):
                return pid
        return pid

    def pick_target(self, rng, clock=3600.0, yl=50.0):
        ids, grps, cdf = (self._rzt if (self._rzt and yl <= RZ_TARG_YL) else (self._t_ids, self._t_grp, self._t_cdf))
        for _ in range(6):
            i = min(np.searchsorted(cdf, rng.random()), len(ids) - 1)
            if not self.gone(ids[i], clock):
                break
        return ids[i], grps[i]

    def passer(self, clock):
        return self.code + "_QB2" if self.gone(self.qb, clock) else self.qb


def _new_stats():
    return {"pts": 0, "plays": 0, "pass_att": 0, "cmp": 0, "pass_yds": 0, "pass_td": 0, "int": 0,
            "sacks": 0, "rush_att": 0, "rush_yds": 0, "rush_td": 0, "targets": 0, "fg_made": 0,
            "fg_att": 0, "punts": 0, "turnovers": 0, "td": 0, "first_downs": 0, "two_att": 0, "two_att_h1": 0}


class _Log(list):
    """Play log list that also carries .pats (each touchdown's try result)."""
    pats = ()


def simulate_game(tables, home, away, theta_home, theta_away, rng, log=False, hfa_neutral=False, start=None):
    """Simulate one game. Returns (team_stats dict, player_stats dict, play log or None)."""
    T = tables.t
    C = tables.c
    teams = {0: home, 1: away}
    theta = {0: theta_home, 1: theta_away}
    stats = {0: _new_stats(), 1: _new_stats()}
    pstats = {}
    plog = _Log() if log else None
    pat_log = []
    if plog is not None:
        plog.pats = pat_log                        # extra-point / 2-point result of each TD, in order

    def ps(pid):
        d = pstats.get(pid)
        if d is None:
            d = pstats[pid] = {"pass_att": 0, "cmp": 0, "pass_yds": 0, "pass_td": 0, "int": 0,
                               "sacks": 0, "carries": 0, "rush_yds": 0, "rush_td": 0,
                               "targets": 0, "rec": 0, "rec_yds": 0, "rec_td": 0}
        return d

    absent = set()
    for tm_ in (home, away):
        tm_.new_game_roles(rng)
        tm_.exits = {}
        for pid in sorted(set(tm_._r_ids) | set(tm_._t_ids) | {tm_.qb}):
            if rng.random() < P_EXIT:
                tm_.exits[pid] = rng.uniform(0, 3600)
        skill = set(tm_._r_ids) | set(tm_._t_ids)
        for pid in sorted(tm_.q_play):                  # Questionable: sits the whole game with 1 - p
            if pid in skill and pid != tm_.qb and rng.random() >= tm_.q_play[pid]:
                tm_.exits[pid] = 1e9
                absent.add(pid)
    clock = 3600.0
    first_recv = 0 if rng.random() < 0.5 else 1
    off = first_recv
    yl = float(np.clip(rng.choice(T["kick_start"]), 1, 99))
    down, togo = 1, 10.0
    ot = False
    ot_poss = [0, 0]

    if start is not None:   # resume from a mid-game snap (live win / prop chances)
        clock = float(start["clock"]); off = int(start["off"]); yl = float(start["yl"])
        down, togo = int(start["down"]), float(start["togo"])
        stats[0]["pts"], stats[1]["pts"] = int(start["pts"][0]), int(start["pts"][1])
        first_recv = int(start.get("first_recv", first_recv))

    def score_diff(o):
        return stats[o]["pts"] - stats[1 - o]["pts"]

    def qtr_of(c):
        if c <= 0 and ot:
            return 5
        return 1 if c > 2700 else 2 if c > 1800 else 3 if c > 900 else 4

    pending = []   # plays to log after the current one (onside kicks)

    def kickoff_to(team, scored=False):
        nonlocal off, yl, down, togo
        kicker = 1 - team
        if scored and not ot and 0 < clock <= 300:
            # onside kick chance by the kicking team's margin (real 2023-25 rates, last 5 minutes)
            m = stats[kicker]["pts"] - stats[team]["pts"]
            if m < 0:
                if clock <= 120:
                    p_on = 0.40 if m <= -17 else 0.85
                else:
                    p_on = 0.50 if m <= -17 else 0.90 if m <= -9 else 0.42 if m <= -4 else 0.32
                if rng.random() < p_on:
                    got = rng.random() < 0.07          # 7% recovered under the 2024+ kickoff rules
                    off = kicker if got else team
                    yl = 55.0 if got else 46.0
                    down, togo = 1, 10.0
                    if plog is not None:
                        pending.append((qtr_of(clock), clock, teams[kicker].code, 0, 0.0, 0.0, "onside",
                                        "recovered" if got else "", 0, stats[0]["pts"], stats[1]["pts"], 0.0))
                    return
        off = team
        yl = float(np.clip(rng.choice(T["kick_start"]), 1, 99))
        down, togo = 1, 10.0

    def change_poss(new_yl):
        nonlocal off, yl, down, togo
        if ot:
            ot_poss[off] += 1
        off = 1 - off
        yl = float(np.clip(new_yl, 1, 99))
        down, togo = 1, min(10.0, yl)

    def touchdown(team):
        stats[team]["pts"] += 6
        stats[team]["td"] += 1
        q = qtr_of(clock if not ot else 0)
        d = stats[team]["pts"] - stats[1 - team]["pts"]
        if "go2" in T:   # real 2-point decision rates by game time and margin after the TD
            tb = 4 if (ot or q >= 4 and clock <= 300) else 3 if (q >= 4 and clock <= 600) else 2 if q >= 4 else 1 if q == 3 else 0
            p2 = T["go2"][(tb, int(max(-17, min(17, d))))]
            if teams[team].two_shift:
                p2 = 1 / (1 + math.exp(-(math.log(max(p2, 1e-4) / max(1 - p2, 1e-4)) + teams[team].two_shift)))
            go2 = rng.random() < p2
        else:
            go2 = (q >= 4 and d in (-2, -5, -10, 1, 5)) or rng.random() < 0.04
        if go2:
            stats[team]["two_att"] += 1
            if q <= 2 and not ot: stats[team]["two_att_h1"] += 1
            if rng.random() < T["two_pt"]:
                stats[team]["pts"] += 2
                pat = "2-pt good"
            else:
                pat = "2-pt failed"
        elif rng.random() < _shift_p(T["xp_make"], teams[team].xp_shift):
            stats[team]["pts"] += 1
            pat = "kick good"
        else:
            pat = "extra point NO GOOD"
        if plog is not None:                       # play-by-play only: what happened on the try
            pat_log.append(pat)

    def end_half_check(prev, cur):
        return (prev > 1800 >= cur)

    half_switched = start is not None and clock <= 1800
    ot_clock = 0.0
    # timeouts: 3 per team per half (2 each in overtime); a mid-game start assumes some were used late in a half
    hs0 = (clock - 1800 if clock > 1800 else clock) if start is not None else 1800
    tos = [3, 3] if hs0 > 300 else [2, 2]
    two_min = [start is not None and clock <= 120]

    while True:
        if pending:
            if plog is not None:
                plog.extend(pending)
            pending.clear()
        # ----- end of regulation / overtime handling -----
        if not ot and clock <= 0:
            if stats[0]["pts"] != stats[1]["pts"]:
                break
            ot = True
            ot_clock = 600.0
            tos = [2, 2]
            r = 0 if rng.random() < 0.5 else 1
            kickoff_to(r)
            ot_poss = [0, 0]
            continue
        if ot:
            if ot_clock <= 0:
                break
            both = ot_poss[0] >= 1 and ot_poss[1] >= 1
            if both and stats[0]["pts"] != stats[1]["pts"]:
                break
        cur_time = ot_clock if ot else clock
        half_sec = cur_time if ot else (clock - 1800 if clock > 1800 else clock)
        q = qtr_of(clock) if not ot else 5
        tm = teams[off]
        sd = score_diff(off)
        sd_b = int(score_bin(np.array([sd]))[0])
        tb = int(time_bin(np.array([min(q, 4)]), np.array([half_sec]), np.array([cur_time if not ot else 600]))[0])
        zb = int(zone_bin(np.array([yl]))[0])
        db_ = int(dist_bin(np.array([togo]))[0])
        prev_clock = clock
        pre = (clock if not ot else ot_clock, down, togo, yl)
        pre_off = off

        # kneel to end the game / half
        # The real time-between-snaps tables already include ordinary timeouts; timeouts are tracked only so a
        # leading team kneels when the opponent can no longer stop the clock (a team down 3+ scores stops trying).
        if not ot and q == 4 and clock <= 120 and not two_min[0]:   # timeouts left at the two-minute warning
            two_min[0] = True
            tos = [int(rng.choice([3, 2, 1, 0], p=[0.35, 0.35, 0.2, 0.1])) for _ in range(2)]
        kneels = 5 - down
        opp_to = tos[1 - off] if sd <= 16 else 0
        if not ot and q == 4 and sd > 0 and clock <= 40 * kneels - 38 * min(opp_to, kneels) - 2:
            stats[off]["plays"] += 1
            kq = tm.passer(clock)            # a kneel counts as a QB carry for about -1 yard, as in real stats
            ps(kq)["carries"] += 1; ps(kq)["rush_yds"] -= 1
            stats[off]["rush_att"] += 1; stats[off]["rush_yds"] -= 1
            if opp_to > 0 and clock > 3:
                tos[1 - off] -= 1
                el = 2.0
            else:
                el = 40.0
            clock -= el
            if plog is not None:
                plog.append((q, clock, tm.code, down, togo, yl, "kneel", "", -1, stats[0]["pts"], stats[1]["pts"]))
            down += 1
            if down > 4:
                change_poss(100 - yl)
            continue
        if not ot and q == 2 and down <= 3 and ((half_sec <= 30 and yl >= 75) or (half_sec <= 7 and yl > 60 and rng.random() < 0.6)):
            kq = tm.passer(clock)
            ps(kq)["carries"] += 1; ps(kq)["rush_yds"] -= 1
            stats[off]["rush_att"] += 1; stats[off]["rush_yds"] -= 1; stats[off]["plays"] += 1
            clock = 1800.0
            if plog is not None:
                plog.append((q, clock, tm.code, down, togo, yl, "kneel", "", 0, stats[0]["pts"], stats[1]["pts"]))
            # second half kickoff
            kickoff_to(1 - first_recv)
            half_switched = True
            tos = [3, 3]
            continue

        # ----- last snap of a half from 41-70 yards out: long field goal or Hail Mary (real 2023-25 mix) -----
        long_fg = (not ot and half_sec <= 7 and 40 < yl <= 48 and
                   ((q == 2 and rng.random() < 0.6) or (q == 4 and -3 <= sd <= 0)))
        if (not long_fg and not ot and half_sec <= 7 and 40 < yl <= 70 and down <= 4 and
                (q == 2 or (q == 4 and sd < 0 and (sd <= -4 or yl > 48)))):
            st = stats[off]
            qb_now = tm.passer(clock)
            qbp = ps(qb_now)
            tgt = tm.pick_target(rng, clock, yl)[0]   # pid only (was storing the (pid, group) tuple)
            u = rng.random()
            st["plays"] += 1; st["pass_att"] += 1; qbp["pass_att"] += 1
            res_hm, yds_hm, actor = "", 0.0, tgt
            if tgt is not None:
                st["targets"] += 1; ps(tgt)["targets"] += 1
            if u < 0.017 and tgt is not None:      # real 2022-25 last-snap passes from 41-70: 1.7% TD, 9.7% INT, 35% caught short
                yds_hm, res_hm = yl, "TD"
                st["cmp"] += 1; qbp["cmp"] += 1; ps(tgt)["rec"] += 1
                st["pass_yds"] += yds_hm; qbp["pass_yds"] += yds_hm; ps(tgt)["rec_yds"] += yds_hm
                st["pass_td"] += 1; qbp["pass_td"] += 1; ps(tgt)["rec_td"] += 1
                touchdown(off)
            elif u < 0.114:
                res_hm = "INT"; st["int"] += 1; qbp["int"] += 1; st["turnovers"] += 1; actor = tgt
            elif u < 0.468 and tgt is not None:
                yds_hm = float(min(yl - 1, 6 + 22 * rng.random()))
                st["cmp"] += 1; qbp["cmp"] += 1; ps(tgt)["rec"] += 1
                st["pass_yds"] += yds_hm; qbp["pass_yds"] += yds_hm; ps(tgt)["rec_yds"] += yds_hm
            if plog is not None:
                plog.append((q, clock, tm.code, down, togo, yl, "complete" if yds_hm > 0 else "incomplete", res_hm, actor,
                             stats[0]["pts"], stats[1]["pts"], yds_hm))
            if q == 2:
                clock = 1800.0
                half_switched = True
                tos = [3, 3]
                kickoff_to(1 - first_recv)
            else:
                clock = 0.0
            continue

        # ----- choose play -----
        kind = None
        late_fg = half_sec <= 12 and yl <= 40 and (q in (2, 4) or ot) and (q != 4 or -3 <= sd <= 0 or ot)
        if late_fg or long_fg:
            kind = "fg"
        elif down == 4:
            choice = T["fourth"][(db_, int(min(yl // 5, 19)), sd_b, tb)]
            if tm.go_shift:
                g0 = min(max(choice[0], 1e-3), 0.999)
                g1 = 1 / (1 + math.exp(-(math.log(g0 / (1 - g0)) + tm.go_shift)))
                rest = choice[1] + choice[2]
                choice = (g1, choice[1] / rest * (1 - g1) if rest else 0, choice[2] / rest * (1 - g1) if rest else 0)
            u = rng.random()
            kind = "go" if u < choice[0] else "punt" if u < choice[0] + choice[1] else "fg"
            if kind == "fg" and yl > 45:
                kind = "punt" if yl > 38 else "go"
            if kind == "punt" and yl < 35:
                kind = "fg"
            # late-game sanity: a trailing team doesn't punt the game away
            late = (q == 4 or ot) and sd < 0
            secs_left = ot_clock if ot else clock
            if late and (secs_left <= 150 or (sd <= -9 and secs_left <= 420) or (sd <= -17 and secs_left <= 900)):
                kind = "fg" if (-3 <= sd < 0 and yl <= 38) else "go"
            # leading late: kick the FG if it is a makeable one rather than going for it
            if (q == 4 and sd >= 0 and secs_left <= 240 and kind == "go" and yl <= 35 and togo > 2):
                kind = "fg"
        if kind in (None, "go"):
            if rng.random() < T["pen_rate"]:
                pen = T["pen"][rng.integers(len(T["pen"]))]
                gain, auto = pen
                if log == "full":   # the matchup report shows penalties; SimCast logs (log=True) leave them out
                    plog.append((q, pre[0], tm.code, pre[1], pre[2], pre[3], "penalty", "auto" if auto else "",
                                 0, stats[0]["pts"], stats[1]["pts"], float(gain) if 0 < yl - gain < 100 else 0.0))
                if 0 < yl - gain < 100:
                    yl -= gain
                    if gain >= togo or auto:
                        down, togo = 1, min(10.0, yl)
                    else:
                        togo = max(1.0, togo - gain)
                el = 3.0
                clock -= el if not ot else 0
                if ot:
                    ot_clock -= el
                continue
            if PULL_QB and not ot and q == 4 and abs(sd) >= 14 and clock <= 900 and not tm.gone(tm.qb, clock):
                a_ = abs(sd)
                hz = (0.12 if clock <= 420 else 0.0) if a_ < 21 else (0.25 if clock <= 420 else 0.15) if a_ < 28 else (0.30 if clock <= 420 else 0.22)
                if hz and rng.random() < hz / 5.0:
                    tm.exits[tm.qb] = max(tm.exits.get(tm.qb, -1.0), clock + 1.0)
            if down <= 3:
                p = T["pass_rate"][down - 1, db_, zb, sd_b, tb]
                lp = math.log(p / (1 - p)) + tm.pass_shift + tm.g_pass
                is_pass = rng.random() < 1 / (1 + math.exp(-lp))
            else:
                is_pass = rng.random() < 0.62
            kind = "pass" if is_pass else "run"

        st = stats[off]
        if kind == "punt":
            st["punts"] += 1
            arr = T["punts"].get(int(min(yl // 5, 19)))
            new_yl = float(rng.choice(arr)) if arr is not None else 80.0
            el = 8.0
            if plog is not None:
                plog.append((q, pre[0], tm.code, pre[1], pre[2], pre[3], "punt", "", 0, stats[0]["pts"], stats[1]["pts"]))
            clock -= el if not ot else 0
            if ot:
                ot_clock -= el
            change_poss(new_yl)
        elif kind == "fg":
            st["fg_att"] += 1
            dist = int(min(yl + 17, 79))
            made = rng.random() < _shift_p(T["fg_make"][dist], tm.fg_shift)
            el = 5.0
            if plog is not None:
                plog.append((q, pre[0], tm.code, pre[1], pre[2], pre[3], f"{dist}-yd field goal", "good" if made else "no good", 0, stats[0]["pts"], stats[1]["pts"]))
            clock -= el if not ot else 0
            if ot:
                ot_clock -= el
            if made:
                st["pts"] += 3
                st["fg_made"] += 1
                if ot:
                    ot_poss[off] += 1
                kickoff_to(1 - off, scored=True)
            else:
                change_poss(min(80.0, 100 - (yl + 7)))
        else:
            key = (kind, down - 1, db_, int(tzone_bin(np.array([yl]))[0]))
            rusher = None
            theta_pass = theta[off] + tm.pass_tilt
            theta_run = theta[off] + tm.run_tilt
            if kind == "pass":
                row = tables.draw_pass(key, theta_pass, rng, tm.f_sack, tm.f_scr)
            else:
                rusher = tm.pick_rusher(rng, clock, yl)
                rk = key
                if QB_RUN_TEMPLATES and rusher in (tm.qb, tm.code + "_QB2"):
                    rk = ("qbrun",) + key[1:]
                row = tables.draw(rk, theta_run + tm.r_eff.get(rusher, 0.0) + tm.g_eff.get(rusher, 0.0), rng)
            target = None
            throwaway = kind == "pass" and row[C["sack"]] == 0 and row[C["qb_scramble"]] == 0 and row[C["grp"]] > 2
            if kind == "pass" and row[C["sack"]] == 0 and row[C["qb_scramble"]] == 0 and not throwaway:
                target, grp = tm.pick_target(rng, clock, yl)
                dc = tm.t_depth.get(target)
                if dc is not None:
                    sub = tables.depth_arr(key, int(min(np.searchsorted(dc, rng.random()), 2)))
                else:
                    sub = tables._sub.get(key + (grp,))
                    if sub is None:
                        sub = tables._sub.get(("c", "pass", key[1], key[2], tables.t["fine_to_coarse"][key[3]], grp))
                row = tables.draw(key, theta_pass + tm.t_eff.get(target, 0.0) + tm.g_eff.get(target, 0.0) + tm.grp_eff.get(grp, 0.0), rng, arr=sub)
            yards = row[C["yards_gained"]]
            # A real touchdown stays a touchdown: plays are drawn from a field-position band, so a TD
            # recorded from the 12 and copied to the 13 would otherwise fall one yard short.
            if TD_ANCHOR and row[C["touchdown"]] == 1 and row[C["def_td"]] == 0 and row[C["interception"]] == 0 and row[C["fumble_lost"]] == 0:
                yards = max(yards, yl)
            if yards > yl and row[C["interception"]] == 0 and row[C["fumble_lost"]] == 0:
                yards = float(yl)   # can't gain more than the distance to the goal line (band-copied plays)
            el = float(rng.choice(T["elapsed"][(2 if (q >= 4 and sd > 0 and cur_time <= 300) else 1 if (half_sec <= 120 or (q >= 4 and sd < 0 and cur_time <= 300)) else 0,
                                                0 if row[C["complete_pass"]] == 1 else 1 if (kind == "pass" and (target is not None or throwaway)) else 2)]))
            el *= CLOCK_SCALE
            if tb == 0 or tb == 2:
                el *= tm.pace * tm.g_pace
            st["plays"] += 1
            turnover = row[C["interception"]] == 1 or row[C["fumble_lost"]] == 1
            # actors and stats
            qb_now = tm.passer(clock)
            qbp = ps(qb_now)
            if kind == "pass":
                if row[C["sack"]] == 1:
                    st["sacks"] += 1
                    qbp["sacks"] += 1
                    actor = qb_now
                elif row[C["qb_scramble"]] == 1:
                    st["rush_att"] += 1
                    st["rush_yds"] += yards
                    qbp["carries"] += 1
                    qbp["rush_yds"] += yards
                    actor = qb_now
                elif throwaway:
                    st["pass_att"] += 1
                    qbp["pass_att"] += 1
                    actor = qb_now
                    if row[C["interception"]] == 1:
                        qbp["int"] += 1
                        st["int"] += 1
                else:
                    st["pass_att"] += 1
                    st["targets"] += 1
                    qbp["pass_att"] += 1
                    rp = ps(target)
                    rp["targets"] += 1
                    actor = target
                    if row[C["complete_pass"]] == 1:
                        st["cmp"] += 1
                        st["pass_yds"] += yards
                        qbp["cmp"] += 1
                        qbp["pass_yds"] += yards
                        rp["rec"] += 1
                        rp["rec_yds"] += yards
                    if row[C["interception"]] == 1:
                        qbp["int"] += 1
                        st["int"] += 1
            else:
                if rusher == tm.qb and tm.gone(tm.qb, clock):
                    rusher = qb_now
                rp = ps(rusher)
                rp["carries"] += 1
                rp["rush_yds"] += yards
                st["rush_att"] += 1
                st["rush_yds"] += yards
                actor = rusher
            if ot:
                ot_clock -= el
            else:
                clock -= el
            pen = row[C["pen_yds"]] if "pen_yds" in C else 0.0
            new_yl = yl - yards - (pen if not (row[C["interception"]] == 1 or row[C["fumble_lost"]] == 1) else 0.0)
            result = ""
            if turnover:
                st["turnovers"] += 1
                result = "INT" if row[C["interception"]] == 1 else "FUMBLE"
                if row[C["def_td"]] == 1:
                    touchdown(1 - off)
                    if ot:
                        ot_poss[off] += 1
                    kickoff_to(off, scored=True)  # scoring team (defense) kicks to the original offense
                else:
                    if row[C["interception"]] == 1:
                        spot = yl - row[C["air_yards"]]
                        if spot <= 0:          # picked off in the end zone: touchback
                            change_poss(80.0)
                        else:
                            change_poss(100 - spot - row[C["return_yards"]])
                    else:
                        change_poss(100 - new_yl)
            elif new_yl <= 0:
                result = "TD"
                if kind == "pass" and row[C["sack"]] == 0 and row[C["qb_scramble"]] == 0:
                    qbp["pass_td"] += 1
                    ps(actor)["rec_td"] += 1
                    st["pass_td"] += 1
                else:
                    ps(actor)["rush_td"] += 1
                    st["rush_td"] += 1
                touchdown(off)
                if ot:
                    ot_poss[off] += 1
                kickoff_to(1 - off, scored=True)
            elif new_yl >= 100:
                result = "SAFETY"
                stats[1 - off]["pts"] += 2
                kickoff_to(1 - off)
            else:
                yl = new_yl
                if yards + pen >= togo or (pen > 0 and row[C["pen_fd"]] == 1):
                    st["first_downs"] += 1
                    down, togo = 1, min(10.0, yl)
                else:
                    down += 1
                    togo -= yards + pen
                    if down > 4:
                        result = "DOWNS"
                        change_poss(100 - yl)
            if plog is not None:
                if kind == "pass":
                    detail = ("sack" if row[C["sack"]] == 1 else "scramble" if row[C["qb_scramble"]] == 1
                              else "complete" if row[C["complete_pass"]] == 1 else "incomplete")
                else:
                    detail = "run"
                entry = (q, pre[0], tm.code, pre[1], pre[2], pre[3], detail, result, actor, stats[0]["pts"], stats[1]["pts"], yards)
                if log == "full":   # plus penalty yards enforced on the play
                    entry += (0.0 if turnover else float(pen),)
                plog.append(entry)
            # spike: hurry-up after an in-bounds play late in a half (counts as an incomplete pass, wastes a down)
            hs_now = clock - 1800 if clock > 1800 else clock
            if (not ot and result == "" and off == pre_off and down <= 3 and el > 15 and 8 < hs_now <= 90
                    and (q == 2 or (q == 4 and sd <= 0)) and rng.random() < SPIKE_P):
                clock -= 3.0
                down += 1
                st["pass_att"] += 1; st["plays"] += 1
                ps(tm.passer(clock))["pass_att"] += 1
                if plog is not None:
                    plog.append((q, clock + 3.0, tm.code, down - 1, togo, yl, "spike", "", tm.passer(clock), stats[0]["pts"], stats[1]["pts"], 0.0))
        # halftime
        if not ot and not half_switched and prev_clock > 1800 >= clock:
            clock = 1800.0
            half_switched = True
            tos = [3, 3]
            kickoff_to(1 - first_recv)
        if not ot and clock < 0:
            clock = 0
    for pid in absent:                                  # mark Questionable players who sat (summaries drop these games)
        pstats[pid] = {"absent": 1}
    return stats, pstats, plog


def run_many(tables, home, away, th, ta, n, seed=0):
    rng = np.random.default_rng(seed)
    out = []
    for _ in range(n):
        s, p, _ = simulate_game(tables, home, away, th, ta, rng)
        out.append((s, p))
    return out
