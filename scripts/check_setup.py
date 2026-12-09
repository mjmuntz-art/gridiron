"""Self-check after setup: versions, data files, a quick simulation, and a weather lookup."""
import sys
from pathlib import Path
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
ok = True


def check(label, fn):
    global ok
    try:
        msg = fn()
        print(f"  OK    {label}{': ' + msg if msg else ''}")
    except Exception as e:
        ok = False
        print(f"  FAIL  {label}: {e}")


print("Gridiron self-check")
check("Python", lambda: sys.version.split()[0])
check("packages", lambda: (__import__("numpy").__version__ + " / pandas " + __import__("pandas").__version__
                           + " / pyarrow " + __import__("pyarrow").__version__ + " / scipy " + __import__("scipy").__version__))
raw = ROOT / "data" / "raw"
check("data files", lambda: f"{len(list(raw.glob('*.parquet')))} parquet files, schedule {'present' if (raw / 'games.csv').exists() else 'MISSING'}")


def sim():
    import numpy as np
    from gridiron import sim_data
    from gridiron.sim import Tables, Team, simulate_game
    T = Tables(sim_data.get(2026))
    g = lambda c: Team(c, c + "QB", [(c + "RB", 1.0)], [(c + "WR", 1.0, 0)])
    rng = np.random.default_rng(1)
    pts = [sum(s[i]["pts"] for i in (0, 1)) for s, _, _ in (simulate_game(T, g("H"), g("A"), 0, 0, rng) for _ in range(200))]
    return f"200 test games, average total {np.mean(pts):.1f}"


check("simulator", sim)


def weather():
    from gridiron.weather import kickoff_weather
    import datetime
    d = (datetime.date.today() + datetime.timedelta(days=1)).isoformat()
    w, t, r = kickoff_weather("GB", d, "13:00")
    if w is None:
        raise RuntimeError("could not reach Open-Meteo (forecasts will use average weather)")
    return f"Green Bay tomorrow 1pm: wind {w:.0f} mph, {t:.0f}F, rain chance {0 if r is None else round(100 * r)}%"


check("weather forecast", weather)
print("\nAll good. Try:  python -m gridiron.matchup DET BUF" if ok else "\nSomething failed above; send me the output.")
