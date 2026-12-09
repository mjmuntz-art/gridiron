"""Download the free nflverse research datasets named in docs/audit/DATA_SOURCES.md.

Research copies only: nothing in the forecast reads these until an experiment passes and is switched on.
Saved to data/raw/extra/ (git-ignored).

    python scripts/fetch_research.py            # current season + the history the experiments need
    python scripts/fetch_research.py --seasons 2022 2023 2024 2025 2026
"""
import argparse
import sys
import urllib.error
import urllib.request
from pathlib import Path

BASE = "https://github.com/nflverse/nflverse-data/releases/download"
OUT = Path(__file__).resolve().parents[1] / "data" / "raw" / "extra"

PER_SEASON = {
    "pbp_participation/pbp_participation_{y}.parquet": range(2016, 2026),   # posted after each season
    "ftn_charting/ftn_charting_{y}.parquet": range(2022, 2100),
    "pfr_advstats/advstats_week_pass_{y}.parquet": range(2018, 2100),
    "pfr_advstats/advstats_week_rush_{y}.parquet": range(2018, 2100),
    "pfr_advstats/advstats_week_rec_{y}.parquet": range(2018, 2100),
    "pfr_advstats/advstats_week_def_{y}.parquet": range(2018, 2100),
    "depth_charts/depth_charts_{y}.parquet": range(2001, 2100),
}
ONCE = ["nextgen_stats/ngs_passing.parquet", "nextgen_stats/ngs_receiving.parquet", "nextgen_stats/ngs_rushing.parquet",
        "officials/officials.parquet", "combine/combine.parquet"]


def get(path):
    dest = OUT / Path(path).name
    try:
        urllib.request.urlretrieve(f"{BASE}/{path}", dest)
        print(f"ok    {dest.name}")
    except urllib.error.HTTPError as e:
        print(f"skip  {Path(path).name} (HTTP {e.code}: not published)")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--seasons", type=int, nargs="*", default=[2023, 2024, 2025, 2026])
    a = ap.parse_args()
    OUT.mkdir(parents=True, exist_ok=True)
    for tmpl, ok in PER_SEASON.items():
        for y in a.seasons:
            if y in ok:
                get(tmpl.format(y=y))
    for p in ONCE:
        get(p)


if __name__ == "__main__":
    sys.exit(main())
