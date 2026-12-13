"""Weekly and game-day workflow: refresh data, rebuild ratings table, simulate the slate, save a dated copy.

    python scripts/run_week.py 2026 14            # 10,000 sims per game
    python scripts/run_week.py 2026 14 --sims 10000
    python scripts/run_week.py 2026 14 --games MIN_NE      # game day: just this game, freshest data
    python scripts/run_week.py 2026 14 --changed           # final pregame pass: refresh injuries/rosters and
                                                           # rerun only games whose lineups changed since the last run

Game day: edit data/overrides.json first (late scratches, QB change, weather), then rerun.

The dated copy in predictions/ is the honest record: commit it to git before kickoff,
and the commit time proves when the forecast was made. Grade it after the games with
    python -m gridiron.grade predictions/2026_wk14_<stamp>
"""
import argparse
import json
import os
import shutil
import subprocess
import sys
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))


def lineup_keys(season, week):
    """Per game: each team's QB, usage shares (who is available and how much they play) and any overrides."""
    from gridiron.forecast import Context, load_overrides
    ctx = Context()
    g = ctx.games
    wk = g[(g.season == season) & (g.week == week) & g.game_type.isin(("REG", "WC", "DIV", "CON", "SB"))]
    ov = load_overrides()
    out = {}
    for r in wk.itertuples():
        k = {"override": json.dumps({x: ov.get(x) for x in ("out", "questionable_ok", "qb")}, sort_keys=True)
                         + json.dumps(ov.get("weather", {}).get(r.game_id), sort_keys=True)}
        for side, team, qb in (("home", r.home_team, r.home_qb_id), ("away", r.away_team, r.away_qb_id)):
            qb = None if qb != qb else qb
            try:
                rush, targ, names, _ = ctx.usage(season, week, team, qb)
            except Exception as e:  # keep going; a team we can't read is treated as changed
                k[side] = {"qb": qb, "error": str(e)}
                continue
            k[side] = {"team": team, "qb": qb,
                       "names": {p: names.get(p, p) for p, _ in rush} | {p: names.get(p, p) for p, _, _ in targ},
                       "car": {p: round(v, 3) for p, v in rush}, "tgt": {p: round(v, 3) for p, v, _ in targ}}
        out[r.game_id] = k
    return out


def describe(o, k, tol=0.02):
    notes = []
    if o.get("override") != k.get("override"):
        notes.append("overrides changed")
    for side in ("home", "away"):
        a, b = o.get(side, {}), k.get(side, {})
        t = b.get("team", side)
        if a.get("qb") != b.get("qb"):
            notes.append(f"{t} QB changed")
        nm = {**a.get("names", {}), **b.get("names", {})}
        for kind, label in (("tgt", "targets"), ("car", "carries")):
            x, y = a.get(kind, {}), b.get(kind, {})
            gone = [nm.get(p, p) for p in x if p not in y and x[p] >= 0.05]
            new = [nm.get(p, p) for p in y if p not in x and y[p] >= 0.05]
            moved = [p for p in set(x) & set(y) if abs(x[p] - y[p]) > tol]
            if gone:
                notes.append(f"{t} lost {', '.join(gone)} ({label})")
            if new:
                notes.append(f"{t} added {', '.join(new)} ({label})")
            if moved and not (gone or new):
                notes.append(f"{t} {label} shares shifted")
    return notes


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("season", type=int)
    ap.add_argument("week", type=int)
    ap.add_argument("--sims", type=int, default=10000)
    ap.add_argument("--no-fetch", action="store_true")
    ap.add_argument("--games", help="only these games, e.g. MIN_NE,BUF_GB (game-day rerun)")
    ap.add_argument("--slate", default="all", choices=["all", "mon", "tue", "wed", "thu", "fri", "sat", "sun"])
    ap.add_argument("--changed", action="store_true",
                    help="rerun only games whose lineup (QB, who is out, usage shares, overrides) changed since the last run")
    a = ap.parse_args()
    if not a.no_fetch:
        subprocess.run([sys.executable, str(ROOT / "scripts" / "fetch_data.py"), "--current"], check=True)
    from gridiron import prep, report
    prep.build()
    only = None
    if a.games:
        only = {f"{a.season}_{a.week:02d}_{g.strip().upper()}" for g in a.games.split(",")}
    from gridiron.forecast import Context
    from scripts.pregame import select_games
    g = Context().games
    wk = g[(g.season == a.season) & (g.week == a.week) & g.game_type.isin(("REG", "WC", "DIV", "CON", "SB"))]
    only = select_games(wk.itertuples(), slate=a.slate, requested=only)
    if not only:
        print("No eligible pregame matchups. Nothing to rerun.", flush=True)
        return
    keys = lineup_keys(a.season, a.week)
    store = ROOT / "data" / "report" / "lineups.json"
    old_keys = json.loads(store.read_text()) if store.exists() else {}
    if a.changed:
        changed = []
        for gid, k in keys.items():
            if gid not in only:
                continue
            o = old_keys.get(gid)
            if o is None:
                print(f"{gid}: no earlier run -> rerun"); changed.append(gid); continue
            notes = describe(o, k)
            if notes:
                print(f"{gid}: " + "; ".join(notes)); changed.append(gid)
        if not changed:
            print("No lineup changes since the last run. Nothing to rerun."); return
        only &= set(changed)
    if not only:
        print("No eligible changed games.", flush=True)
        return

    def checkpoint(row):
        gid = row["game_id"]
        old_keys[gid] = keys[gid]
        store.parent.mkdir(parents=True, exist_ok=True)
        store.write_text(json.dumps(old_keys, indent=1))
        stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S%fZ")
        dest = ROOT / "predictions" / "checkpoints" / gid / stamp
        dest.mkdir(parents=True, exist_ok=False)
        for f in (ROOT / "data" / "report").glob("*.json"):
            payload = json.loads(f.read_text())
            if f.name == "lineups.json":
                payload = {gid: old_keys[gid]}
            else:
                payload["rows"] = [x for x in payload.get("rows", []) if x.get("game_id") == gid]
            (dest / f.name).write_text(json.dumps(payload))
        (dest / "manifest.json").write_text(json.dumps({
            "game_id": gid, "forecast_generated_at": row["forecast_generated_at"],
            "scheduled_kickoff_utc": row["scheduled_kickoff_utc"],
            "github_run_id": os.environ.get("GITHUB_RUN_ID"),
            "github_run_attempt": os.environ.get("GITHUB_RUN_ATTEMPT"),
            "simulations": a.sims
        }, indent=2))
        print("checkpoint saved", dest, flush=True)
        if os.environ.get("GRIDIRON_CHECKPOINT_PUSH") == "1":
            # No ledger or secrets are staged here. A rejected push leaves the
            # checkpoint on the runner for the failure-recovery artifact.
            subprocess.run(["git", "add", "--", "data/report", str(dest.relative_to(ROOT))], cwd=ROOT, check=True)
            subprocess.run(["git", "commit", "-m", f"checkpoint: {gid} {stamp}"], cwd=ROOT, check=True)
            subprocess.run(["git", "push"], cwd=ROOT, check=True)

    completed = report.run(a.season, a.week, n=a.sims, only=only,
                           pregame_only=True, on_game=checkpoint)
    if not completed:
        print("No new pregame simulations finished.", flush=True)
        return
    stamp = datetime.now(timezone.utc).strftime("%Y%m%d_%H%M%S_%f")
    dest = ROOT / "predictions" / f"{a.season}_wk{a.week:02d}_{stamp}"
    dest.mkdir(parents=True, exist_ok=False)
    for f in (ROOT / "data" / "report").glob("*.json"):
        shutil.copy(f, dest / f.name)
    print("saved", dest)


if __name__ == "__main__":
    main()
