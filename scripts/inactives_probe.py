"""Probe: does ESPN's free game API list game-day inactives, and do they match the official list?

Runs on GitHub Actions (the build workspace can't reach ESPN). For finished games of a week it reads ESPN's per-game
team rosters (core API) and compares players flagged inactive / did-not-play with nflverse's official INA status
for that week (matched on ESPN ids). Prints what it finds; changes nothing.

    python scripts/inactives_probe.py 2026 13
"""
import io
import json
import sys
import urllib.request

import pandas as pd

UA = {"User-Agent": "Mozilla/5.0 (gridiron research probe)"}


def get(url):
    with urllib.request.urlopen(urllib.request.Request(url, headers=UA), timeout=30) as r:
        return json.loads(r.read().decode())


def main(season, week, n_games=2):
    sb = get(f"https://site.api.espn.com/apis/site/v2/sports/football/nfl/scoreboard?seasontype=2&week={week}&dates={season}")
    ev = sb.get("events", [])
    print(f"scoreboard: {len(ev)} events")
    r = pd.read_parquet(io.BytesIO(urllib.request.urlopen(urllib.request.Request(
        f"https://github.com/nflverse/nflverse-data/releases/download/weekly_rosters/roster_weekly_{season}.parquet", headers=UA)).read()))
    r = r[r.week == week]
    ina = set(r[r.status == "INA"].espn_id.dropna().astype(str))
    print(f"nflverse INA players this week: {len(ina)}")
    for e in ev[:n_games]:
        eid = e["id"]
        print(f"\n=== {e['shortName']} ({eid}) status {e['status']['type']['name']}")
        summ = get(f"https://site.api.espn.com/apis/site/v2/sports/football/nfl/summary?event={eid}")
        print("summary keys:", sorted(summ.keys()))
        for inj in summ.get("injuries", [])[:2]:
            print("  injuries block:", inj.get("team", {}).get("abbreviation"), [(x.get("athlete", {}).get("displayName"), x.get("status")) for x in inj.get("injuries", [])[:6]])
        for c in e["competitions"][0]["competitors"]:
            tid, ab = c["team"]["id"], c["team"]["abbreviation"]
            try:
                ro = get(f"https://sports.core.api.espn.com/v2/sports/football/leagues/nfl/events/{eid}/competitions/{eid}/competitors/{tid}/roster?limit=200")
            except Exception as ex:
                print(f"  {ab}: roster endpoint failed: {ex}")
                continue
            ents = ro.get("entries", [])
            keys = sorted({k for x in ents for k in x.keys()})
            flagged = [x for x in ents if x.get("active") is False or x.get("didNotPlay") is True]
            ids = {str(x.get("playerId")) for x in flagged}
            print(f"  {ab}: roster entries {len(ents)}; entry keys {keys}")
            print(f"     flagged inactive/DNP: {len(flagged)}; matching nflverse INA: {len(ids & ina)}; INA on this team not flagged: "
                  f"{len(set(r[(r.status == 'INA') & (r.team == ab)].espn_id.dropna().astype(str)) - ids)}")
            ina_t = set(r[(r.status == "INA") & (r.team == ab)].espn_id.dropna().astype(str))
            def brief(x):
                return {k: (v if not isinstance(v, dict) else ("ref" if "$ref" in v else sorted(v.keys())[:4])) for k, v in x.items() if k not in ("athlete", "position")}
            ins = [x for x in ents if str(x.get("playerId")) in ina_t]
            outs = [x for x in ents if str(x.get("playerId")) not in ina_t]
            print("     INA entries:", [brief(x) for x in ins[:3]])
            print("     others     :", [brief(x) for x in outs[:2]])
            from collections import Counter
            for fld in ("valid", "starter", "didNotPlay", "active", "period"):
                print(f"     {fld}: INA {Counter(str(x.get(fld)) for x in ins)}  others {Counter(str(x.get(fld)) for x in outs)}")
            print("     has statistics: INA", sum(1 for x in ins if x.get("statistics")), "/", len(ins), " others", sum(1 for x in outs if x.get("statistics")), "/", len(outs))


if __name__ == "__main__":
    main(int(sys.argv[1]), int(sys.argv[2]))
