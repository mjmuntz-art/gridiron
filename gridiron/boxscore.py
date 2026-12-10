"""Box scores for the website: a median box plus four real single sims (most likely, flip side, blowout, upset),
each with kicking, defense, line score, scoring plays and full play-by-play.

    from gridiron.boxscore import build
    data = build(ctx, fc)          # fc = forecast_game(...) result (needs fc['_replay'] and fc['defense'])
"""
from collections import Counter

import numpy as np

STATS = ["cmp", "pass_att", "pass_yds", "pass_td", "int", "sacks", "carries", "rush_yds", "rush_td",
         "targets", "rec", "rec_yds", "rec_td"]
TS = ["pts", "plays", "first_downs", "pass_yds", "rush_yds", "turnovers", "sacks", "cmp", "pass_att", "rush_att",
      "pass_td", "rush_td", "fg_made", "fg_att", "punts", "int", "td", "two_att"]
MIN_TOUCH = 0.25          # median box shows players who touch the ball in at least this share of sims


def _norm(pp):
    """Merge player keys that were stored as (pid, group) tuples (old Hail Mary bug) into the pid."""
    q = {}
    for k, v in pp.items():
        k = k[0] if isinstance(k, tuple) else k
        d = q.setdefault(k, {x: 0.0 for x in STATS})
        for x in STATS:
            d[x] += float(v.get(x, 0))
    return q


def _kicker(ctx, season, week, team):
    r = ctx.roster(season)
    k = r[(r.team == team) & (r.position == "K") & (r.week <= week)]
    if not len(k):
        return None, "Kicker"
    k = k[k.week == k.week.max()].iloc[0]
    return k.gsis_id, k.full_name


def _field(team, opp, yl):
    """yl = yards to the opponent's end zone -> 'MIN 25' style spot."""
    yl = int(round(float(yl)))
    if yl == 50:
        return "50"
    return f"{team} {100 - yl}" if yl > 50 else f"{opp} {yl}"


def _ord(n):
    return {1: "1st", 2: "2nd", 3: "3rd", 4: "4th"}.get(int(n), f"{int(n)}th")


def _clock(q, c):
    """Game clock (seconds left in game) -> 'Q3 12:41'."""
    c = float(c)
    qs = max(0.0, c - (4 - min(int(q), 4)) * 900) if int(q) <= 4 else c
    qs = min(qs, 900.0)
    return f"{int(qs // 60)}:{int(qs % 60):02d}"


def build(ctx, fc, full_names=None):
    from .forecast import replay
    H, A = fc["home"], fc["away"]
    side = {0: H, 1: A}
    full = full_names or {}
    G = [(s, _norm(pp)) for s, pp in fc["games"]]
    N = len(G)
    nm = lambda p: ("Backup QB" if str(p).endswith("_QB2") else full.get(p) or fc["names"].get(p, str(p)))
    team = {}
    for code, T in fc["teams"].items():
        for p in [T.qb, code + "_QB2", *T._r_ids, *T._t_ids]:
            team[p] = code
    pids = sorted({p for _, pp in G for p in pp})
    col = {p: j for j, p in enumerate(pids)}
    M = {s: np.array([[pp.get(p, {}).get(s, 0) for p in pids] for _, pp in G], float) for s in STATS}
    for code, (pm, rm, ids, _) in (fc.get("ol_scale") or {}).items():
        for p in ids:
            if p in col:
                M["rush_yds"][:, col[p]] *= rm
                M["pass_yds"][:, col[p]] *= pm
                M["rec_yds"][:, col[p]] *= pm
    T = {k: np.array([[float(s[i].get(k, 0)) for i in (0, 1)] for s, _ in G]) for k in TS}
    hp, ap = T["pts"][:, 0], T["pts"][:, 1]
    mg = hp - ap
    fav = H if (mg > 0).mean() >= 0.5 else A
    dog = A if fav == H else H
    fm = mg if fav == H else -mg                       # favourite's margin per sim

    # ---------- which sims to show ----------
    key = []
    for code in (H, A):
        js = [col[p] for p in pids if team.get(p) == code]
        tot = lambda j: M["pass_yds"][:, j].mean() + M["rush_yds"][:, j].mean() + M["rec_yds"][:, j].mean()
        key += sorted(js, key=tot, reverse=True)[:5]
    feat = np.column_stack([hp, ap, T["pass_yds"][:, 0], T["pass_yds"][:, 1], T["rush_yds"][:, 0], T["rush_yds"][:, 1]]
                           + [M["pass_yds"][:, j] + M["rush_yds"][:, j] + M["rec_yds"][:, j] for j in key])
    med, sd = np.median(feat, 0), feat.std(0) + 1e-9
    # Player realism (Dec 9): every regular player (2+ median touches or 10+ pass attempts), on targets, catches,
    # carries, attempts and yards, so the shown game has no wild line (e.g. 15 targets for a back, 140 yards for a TE3).
    regs = [col[p] for p in pids if team.get(p) in (H, A) and
            (np.median(M["targets"][:, col[p]] + M["carries"][:, col[p]]) >= 2 or np.median(M["pass_att"][:, col[p]]) >= 10)]
    cols, wts, cinfo = [], [], []
    for j in regs:
        vol = float(np.median(M["targets"][:, j] + M["carries"][:, j] + 0.5 * M["pass_att"][:, j]))
        for s_ in ("targets", "rec", "carries", "rec_yds", "rush_yds", "pass_att", "pass_yds"):
            v = M[s_][:, j]
            if v.std() > 0 and np.median(v) > 0:          # only stats this player normally records
                cols.append(v)
                wts.append(vol)
                cinfo.append((pids[j], s_))
    P = np.column_stack(cols) if cols else np.zeros((N, 1))
    W = np.array(wts if wts else [1.0])
    W = W / W.sum()

    SV = [np.sort(P[:, c]) for c in range(P.shape[1])]

    def _real(X):
        # each stat's percentile within its own sim distribution (ties split): 0 = median, 1 = most extreme.
        # Weighted by the player's usual volume, so the stars' lines must look normal; a deep backup matters little.
        ext = np.empty_like(X, dtype=float)
        for c in range(X.shape[1]):
            lo = np.searchsorted(SV[c], X[:, c], "left")
            hi = np.searchsorted(SV[c], X[:, c], "right")
            ext[:, c] = np.abs(2 * (lo + hi) / (2.0 * N) - 1)
        tail = np.clip(ext - 0.8, 0, None) / 0.2                    # 0 below the 90th pct band, 1 at the extreme
        return 3.0 * (ext ** 2) @ W + 30.0 * (tail ** 2) @ W

    def realism(i_all):
        return _real(P)

    xtra = T["pts"] - 6 * T["td"] - 3 * T["fg_made"]                # points from tries (+ safeties)
    clean = ~((T["td"] - T["two_att"]) > xtra).any(1)               # no sure missed extra point (5% kicks)
    qb2 = [col[p] for p in pids if str(p).endswith("_QB2")]
    if qb2:                                                         # and both starting QBs play the whole game
        clean &= ~(M["pass_att"][:, qb2] > 0).any(1)


    R_ = realism(None)

    def dist():
        z = (feat - med) / sd
        z[:, :2] *= 2                                  # the score matters most
        return (z ** 2).sum(1) / z.shape[1] + R_

    # Big plays (Dec 10): a real game has about one 40+ yard play from scrimmage (2025: 1.1 a game; 36% of games have a
    # 40+ yard TD). One long gain shouldn't make a player's line count as a wild outlier, so the best candidates are
    # re-scored with each 40+ yard play capped at 25 yards for the realism check, and a game with about one big play is
    # preferred over one with none. Only changes which sim is shown; projections and props are untouched.
    BIG, CAP, BIG_W, TRIES = 40.0, 25.0, 0.35, 60
    qbs = {H: fc["teams"][H].qb, A: fc["teams"][A].qb}
    cidx = {}
    for c, (pid_, st_) in enumerate(cinfo):
        cidx.setdefault(pid_, {})[st_] = c
    fidx = {}                                          # feat columns: 2/3 team pass yds, 4/5 team rush yds, 6+ key players
    for k, j in enumerate(key):
        fidx[pids[j]] = 6 + k

    def rescore(i, base):
        """(score, overtime?) for sim i: base distance without the long plays' excess yards, plus a big-play count term."""
        lg = replay(fc, int(i))[2]
        x = P[i].copy()
        f = feat[i].copy()
        nbig = 0
        for e in lg:
            det, actor, yds = str(e[6]), e[8], float(e[11]) if len(e) > 11 else 0.0
            if det not in ("run", "complete") or yds < BIG:
                continue
            nbig += 1
            cut = yds - CAP
            tm = 0 if e[2] == H else 1
            stat = "rush_yds" if det == "run" else "rec_yds"
            if actor in cidx and stat in cidx[actor]:
                x[cidx[actor][stat]] -= cut
            if det == "complete" and qbs[e[2]] in cidx and "pass_yds" in cidx[qbs[e[2]]]:
                x[cidx[qbs[e[2]]]["pass_yds"]] -= cut
            f[(2 if det == "complete" else 4) + tm] -= cut
            if actor in fidx:
                f[fidx[actor]] -= cut
            if det == "complete" and qbs[e[2]] in fidx:
                f[fidx[qbs[e[2]]]] -= cut
        z = (f - med) / sd
        z[:2] *= 2
        sc = (z ** 2).sum() / z.size + _real(x[None, :])[0] + BIG_W * (nbig - 1) ** 2
        return sc, any(int(e[0]) > 4 for e in lg)

    def _pick(mask, no_ot):
        d = dist()
        d[~mask] = np.inf
        best, best_i = np.inf, int(np.argmin(d))
        for i in np.argsort(d)[:TRIES]:
            if not np.isfinite(d[i]):
                break
            sc, ot = rescore(i, d[i])
            if no_ot and ot:
                continue
            if sc < best:
                best, best_i = sc, int(i)
        return best_i

    def closest(mask):
        if (mask & clean).any():
            mask = mask & clean
        return _pick(mask, False)

    def closest_reg(mask, tries=25):
        """Like closest, but skip overtime games (about 6% of sims) for the 'most likely' pick."""
        m = mask & clean if (mask & clean).any() else mask
        return _pick(m, True)

    # Most likely: the favourite wins, with its most common winning score; the most typical game with that score
    fav_win = fm > 0
    top_score, top_n = Counter(zip(hp[fav_win], ap[fav_win])).most_common(1)[0]
    top_mask = fav_win & (hp == top_score[0]) & (ap == top_score[1])
    dog_win = fm < 0
    flip_mask = dog_win & (fm == np.round(np.median(fm[dog_win]))) if dog_win.any() else dog_win
    blow_cut = float(np.percentile(fm, 90))
    up_cut = float(np.percentile(-fm[dog_win], 80)) if dog_win.sum() >= 20 else 1.0
    pick = {
        "typical": (closest_reg(top_mask), None),           # favourite's most common winning score
        "flip": (closest(flip_mask if flip_mask.any() else dog_win), float(dog_win.mean())),
        "blowout": (closest(fm >= blow_cut), float((fm >= blow_cut).mean())),
        "upset": (closest(-fm >= up_cut), float((-fm >= up_cut).mean())),
    }

    kick = {c: _kicker(ctx, fc["season"], fc["week"], c) for c in (H, A)}
    D = fc.get("defense") or {}

    def defense_line(code, i=None):
        d = D.get(code)
        if not d:
            return []
        rows = []
        for j, p in enumerate(d["pids"]):
            if i is None:
                a = d["arr"][:, j, :]
                rows.append({"pid": p, "name": full.get(p) or d["names"][p], "grp": d["grp"][p],
                             "tk": float(np.median(a[:, 0])), "sk": float(a[:, 1].mean()), "int": float(a[:, 2].mean()),
                             "p_sk": float((a[:, 1] >= 0.5).mean()), "p_int": float((a[:, 2] >= 1).mean())})
            else:
                tk, sk, it = d["arr"][i, j]
                if tk or sk or it:
                    rows.append({"pid": p, "name": full.get(p) or d["names"][p], "grp": d["grp"][p],
                                 "tk": int(tk), "sk": float(sk), "int": int(it)})
        rows.sort(key=lambda r: (-r["tk"], -r["sk"]))
        return rows[:8] if i is None else rows

    def game(i):
        s, pp = G[i]
        _, _, lg = replay(fc, i, penalties=True)
        pats = list(getattr(lg, "pats", []))
        new_drive = True
        qb = {H: fc["teams"][H].qb, A: fc["teams"][A].qb}
        P = []
        for p, st in pp.items():
            row = {k: round(float(M[k][i, col[p]])) for k in STATS}
            if row["pass_att"] or row["carries"] or row["targets"]:
                P.append({"pid": p, "name": nm(p), "team": team.get(p, "?"), **row})
        line = {H: [0, 0, 0, 0, 0], A: [0, 0, 0, 0, 0]}
        scoring, plays = [], []
        last = (0, 0)
        kstat = {c: {"fg": 0, "fga": 0, "lng": 0, "xp": 0, "xpa": 0, "two": 0} for c in (H, A)}
        for e in lg:
            q, clock, tm, down, togo, yl, det, res, actor, h, a = e[:11]
            yds = float(e[11]) if len(e) > 11 else 0.0
            onpen = float(e[12]) if len(e) > 12 else 0.0
            opp = A if tm == H else H
            qq = min(int(q), 5)
            if "field goal" in str(det) and res == "good" and (h, a) == last:   # FG rows log the pre-kick score
                h, a = (h + 3, a) if tm == H else (h, a + 3)
            dh, da = h - last[0], a - last[1]
            if dh or da:
                line[H][qq - 1] += dh
                line[A][qq - 1] += da
            who = nm(actor) if isinstance(actor, str) else ""
            passer = nm(qb[tm]) if det in ("complete", "incomplete", "sack", "scramble", "spike") else ""
            if det == "complete":
                txt = f"{passer} pass to {who} for {int(round(yds))} yds"
            elif det == "incomplete" and res == "INT":
                txt = f"{passer} pass" + (f" intended for {who}" if who and who != passer else "")
            elif det == "incomplete":
                txt = (f"{passer} pass incomplete intended for {who}" if who and who != passer
                       else f"{passer} pass incomplete (thrown away)")
            elif det == "run":
                txt = f"{who} run for {int(round(yds))} yds"
            elif det == "scramble":
                txt = f"{passer} scrambles for {int(round(yds))} yds"
            elif det == "sack":
                txt = f"{passer} sacked for {int(round(yds))} yds"
            elif det == "punt":
                txt = "Punt"
            elif "field goal" in str(det):
                dist = int(str(det).split("-")[0])
                kstat[tm]["fga"] += 1
                if res == "good":
                    kstat[tm]["fg"] += 1
                    kstat[tm]["lng"] = max(kstat[tm]["lng"], dist)
                txt = f"{kick[tm][1]} {dist}-yd field goal is {'GOOD' if res == 'good' else 'NO GOOD'}"
            elif det == "kneel":
                txt = "QB kneel"
            elif det == "spike":
                txt = f"{passer} spikes the ball"
            elif det == "penalty":
                g_ = int(round(yds))
                txt = (f"Penalty on {opp}, {g_} yds" + (" — automatic first down" if res == "auto" else "") if g_ > 0
                       else f"Penalty on {tm}, {-g_} yds" if g_ < 0 else "Penalty declined/offsetting")
            else:
                txt = str(det)
            if onpen:
                txt += f" · plus {int(round(onpen))}-yd penalty on {opp}" if onpen > 0 else f" · {int(round(-onpen))}-yd penalty on {tm}"
            if res == "TD":
                pat = pats.pop(0) if pats else ""
                kstat[tm]["xp"] += pat == "kick good"
                kstat[tm]["two"] += pat == "2-pt good"
                txt += f" — TOUCHDOWN ({pat})" if pat else " — TOUCHDOWN"
            elif res == "INT":
                txt += " — INTERCEPTED"
            elif res in ("FUMBLE", "FUM"):
                txt += " — FUMBLE, lost"
            elif res == "DOWNS":
                txt += " — turnover on downs"
            elif res == "SAFETY":
                txt += " — SAFETY"
            if (dh or da) and res != "TD" and "field goal" not in str(det) and res != "SAFETY":
                scorer, pts = (H, dh) if dh else (A, da)
                if scorer != tm and res in ("INT", "FUMBLE", "FUM"):
                    pat = pats.pop(0) if pats else ""
                    txt += f" — returned for a TOUCHDOWN by {scorer}" + (f" ({pat})" if pat else "")
                    kstat[scorer]["xp"] += pat == "kick good"
                    kstat[scorer]["two"] += pat == "2-pt good"
                elif pts == 2:
                    txt = f"SAFETY ({scorer}) · " + txt
                else:
                    txt = f"{scorer} return touchdown · then " + txt
            tg = "Goal" if float(togo) >= float(yl) - 0.5 and float(yl) <= 10 else int(round(float(togo)))
            dd = "" if down is None else f"{_ord(down)} & {tg} at {_field(tm, opp, yl)}"
            row_spot = _field(tm, opp, yl)
            row = {"q": qq, "clk": _clock(q, clock), "tm": tm, "dd": dd, "spot": row_spot, "txt": txt, "h": int(h), "a": int(a),
                   "score": bool(dh or da), "new": new_drive or (plays and plays[-1].get("tm") != tm)}
            plays.append(row)
            new_drive = False
            if dh or da:
                scoring.append(row)
                if res == "SAFETY":
                    kicker_team = tm                       # team scored upon free-kicks
                else:
                    kicker_team = H if dh else A
                plays.append({"q": qq, "note": f"{kicker_team} kicks off", "tm": kicker_team, "h": int(h), "a": int(a)})
                new_drive = True
            elif res in ("INT", "FUMBLE", "FUM", "DOWNS") or det == "punt" or ("field goal" in str(det) and res != "good"):
                new_drive = True
            last = (h, a)
        # where the next possession starts, for punts and kickoffs
        for j, r in enumerate(plays):
            if r.get("note") or r.get("txt") == "Punt":
                nxt = next((x for x in plays[j + 1:] if not x.get("note")), None)
                if nxt and nxt["tm"] != (r["tm"] if r.get("txt") == "Punt" else r["tm"]):
                    spot = nxt["dd"].split(" at ")[-1]
                    if r.get("note"):
                        r["note"] += f" · {nxt['tm']} starts at {spot}"
                    else:
                        r["txt"] = f"Punt — {nxt['tm']} takes over at {spot}"
        for c in (H, A):
            k = kstat[c]
            ti = 0 if c == H else 1
            k["xpa"] = int(s[ti]["td"] - s[ti]["two_att"])
            k.update(pid=kick[c][0], name=kick[c][1], pts=3 * k["fg"] + k["xp"], punts=int(s[0 if c == H else 1]["punts"]))
        ot = any(r["q"] == 5 for r in plays)
        return {"score": [int(s[0]["pts"]), int(s[1]["pts"])],
                "team": {k: [round(float(s[0].get(k, 0))), round(float(s[1].get(k, 0)))] for k in TS},
                "players": P, "kicking": kstat,
                "defense": {c: defense_line(c, i) for c in (H, A)},
                "line": {c: line[c][:5 if ot else 4] for c in (H, A)},
                "scoring": scoring, "plays": plays}

    out = {"home": H, "away": A, "fav": fav, "dog": dog, "N": N, "homewin": float((mg > 0).mean()),
           "blow_cut": blow_cut, "up_cut": up_cut, "games": {}}
    for k, (i, like) in pick.items():
        g = game(i)
        if like is None:
            like = float(((np.sign(mg) == np.sign(mg[i])) & (np.abs(mg - mg[i]) <= 3)).mean())
        out["games"][k] = {**g, "sim": i, "like": like}
    out["games"]["typical"]["score_share"] = float(top_n / N)
    out["games"]["typical"]["fav_win"] = float(fav_win.mean())

    # ---------- median box ----------
    mb = []
    for p in pids:
        j = col[p]
        touch = ((M["pass_att"][:, j] + M["carries"][:, j] + M["targets"][:, j]) > 0).mean()
        if touch < MIN_TOUCH:
            continue
        row = {k: float(np.median(M[k][:, j])) for k in STATS}
        row.update(pid=p, name=nm(p), team=team.get(p, "?"), touch=float(touch),
                   td=float(((M["rush_td"][:, j] + M["rec_td"][:, j]) > 0).mean()),
                   ptd=float((M["pass_td"][:, j] >= 2).mean()),
                   rng={k: [round(float(np.percentile(M[k][:, j], 10))), round(float(np.percentile(M[k][:, j], 90)))]
                        for k in ("pass_yds", "rush_yds", "rec_yds")})
        mb.append(row)
    kmed = {}
    for ti, c in ((0, H), (1, A)):
        fg, fga = T["fg_made"][:, ti], T["fg_att"][:, ti]
        xpa = T["td"][:, ti] - T["two_att"][:, ti]
        kmed[c] = {"pid": kick[c][0], "name": kick[c][1], "fg": float(np.median(fg)), "fga": float(np.median(fga)),
                   "xp": float(np.median(xpa)), "xpa": float(np.median(xpa)),
                   "pts": float(np.median(3 * fg + xpa)), "p2fg": float((fg >= 2).mean()),
                   "punts": float(np.median(T["punts"][:, ti]))}
    out["median"] = {"score": [float(np.median(hp)), float(np.median(ap))],
                     "team": {k: [float(np.median(T[k][:, 0])), float(np.median(T[k][:, 1]))] for k in TS},
                     "players": mb, "kicking": kmed, "defense": {c: defense_line(c) for c in (H, A)},
                     "common": [[int(a), int(b), round(c / N, 4)] for (a, b), c in Counter(zip(hp, ap)).most_common(5)]}
    return out
