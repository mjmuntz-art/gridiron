"""Game-day inactives from ESPN's free game API (E9).

Each team's official inactive list comes out about 90 minutes before kickoff. nflverse only refreshes its roster
file once a day (around 1 am CT), too late. ESPN's per-game team roster marks inactives with didNotPlay = true
(valid = false); after the game this matched the official list (Dec 9 probe, 2026 week 13).

fetch(season, week) is called by the pre-kickoff runs on GitHub Actions. It writes
  data/inactives/<season>_wk<week>.json   {team: [gsis ids]} accepted lists (3-12 players a team, else ignored)
and appends one timestamped line per team to data/inactives/log.csv, so we can see when ESPN posts the lists.
The forecast (Context.usage) treats listed players as out.

    python -m gridiron.inactives 2026 14
"""
import json
import sys
import urllib.request
from datetime import datetime, timezone
from pathlib import Path

import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "data" / "inactives"
UA = {"User-Agent": "Mozilla/5.0 (gridiron)"}
FIX = {"WSH": "WAS", "LAR": "LA"}


def _get(url):
    with urllib.request.urlopen(urllib.request.Request(url, headers=UA), timeout=30) as r:
        return json.loads(r.read().decode())


def fetch(season, week):
    OUT.mkdir(parents=True, exist_ok=True)
    pl = pd.read_parquet(ROOT / "data" / "raw" / "players.parquet", columns=["gsis_id", "espn_id"]).dropna()
    e2g = {str(int(float(e))): g for e, g in zip(pl.espn_id, pl.gsis_id) if str(e).replace(".0", "").isdigit()}
    sb = _get(f"https://site.api.espn.com/apis/site/v2/sports/football/nfl/scoreboard?seasontype=2&week={week}&dates={season}")
    fp = OUT / f"{season}_wk{week}.json"
    acc = json.load(open(fp)) if fp.exists() else {}
    now = datetime.now(timezone.utc).isoformat(timespec="minutes")
    log = []
    for e in sb.get("events", []):
        eid, status = e["id"], e["status"]["type"]["name"]
        kick = e.get("date", "")
        for c in e["competitions"][0]["competitors"]:
            tid, ab = c["team"]["id"], FIX.get(c["team"]["abbreviation"], c["team"]["abbreviation"])
            try:
                ro = _get(f"https://sports.core.api.espn.com/v2/sports/football/leagues/nfl/events/{eid}/competitions/{eid}/competitors/{tid}/roster?limit=200")
            except Exception as ex:
                log.append(dict(utc=now, team=ab, event=eid, status=status, kickoff=kick, entries=0, flagged=0, accepted=False, note=f"roster error {ex}"))
                continue
            ents = ro.get("entries", [])
            flag = [str(x.get("playerId")) for x in ents if x.get("didNotPlay") is True]
            ok = 3 <= len(flag) <= 12
            if ok and status == "STATUS_SCHEDULED":
                acc[ab] = sorted({e2g[f] for f in flag if f in e2g})
            log.append(dict(utc=now, team=ab, event=eid, status=status, kickoff=kick, entries=len(ents), flagged=len(flag),
                            accepted=bool(ok and status == "STATUS_SCHEDULED"), note=""))
    json.dump(acc, open(fp, "w"), indent=1)
    lf = OUT / "log.csv"
    pd.DataFrame(log).to_csv(lf, mode="a", header=not lf.exists(), index=False)
    print(f"inactives: {sum(r['accepted'] for r in log)} team lists accepted, {sum(1 for r in log if r['flagged'])} teams with any flagged")
    return acc


def load(season, week):
    fp = OUT / f"{season}_wk{week}.json"
    if not fp.exists():
        return {}
    try:
        return {t: set(v) for t, v in json.load(open(fp)).items()}
    except Exception:
        return {}


if __name__ == "__main__":
    fetch(int(sys.argv[1]), int(sys.argv[2]))
