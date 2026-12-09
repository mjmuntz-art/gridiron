"""Download the public nflverse data Gridiron uses into data/raw/.

    python scripts/fetch_data.py            # everything (2016 -> current season)
    python scripts/fetch_data.py --current  # just refresh the current season + schedule
"""
import argparse
import urllib.request
from pathlib import Path

RAW = Path(__file__).resolve().parents[1] / "data" / "raw"
BASE = "https://github.com/nflverse/nflverse-data/releases/download"
CURRENT = 2026


def get(url, dest):
    print("->", dest.name, flush=True)
    urllib.request.urlretrieve(url, dest)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--current", action="store_true")
    a = ap.parse_args()
    RAW.mkdir(parents=True, exist_ok=True)
    seasons = [CURRENT] if a.current else range(2016, CURRENT + 1)
    for y in seasons:
        get(f"{BASE}/pbp/play_by_play_{y}.parquet", RAW / f"pbp_{y}.parquet")
    for y in ([CURRENT] if a.current else range(2018, CURRENT + 1)):
        get(f"{BASE}/weekly_rosters/roster_weekly_{y}.parquet", RAW / f"roster_weekly_{y}.parquet")
        get(f"{BASE}/injuries/injuries_{y}.parquet", RAW / f"injuries_{y}.parquet")
        get(f"{BASE}/snap_counts/snap_counts_{y}.parquet", RAW / f"snap_counts_{y}.parquet")
    for y in sorted({CURRENT - 1, CURRENT}):   # daily timestamped depth charts (E1); 2025+ only
        if y >= 2025:
            get(f"{BASE}/depth_charts/depth_charts_{y}.parquet", RAW / f"depth_charts_{y}.parquet")
    get(f"{BASE}/players/players.parquet", RAW / "players.parquet")
    get(f"{BASE}/schedules/games.csv", RAW / "games.csv")


if __name__ == "__main__":
    main()
