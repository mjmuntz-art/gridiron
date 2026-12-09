"""Simulate any matchup, scheduled or not.

    python -m gridiron.matchup DET BUF                    # home team first, as of next week
    python -m gridiron.matchup DET BUF --neutral          # neutral site
    python -m gridiron.matchup KC CIN --season 2026 --week 10   # a past week: compare with what happened
    python -m gridiron.matchup NE MIN --away-qb "K.Cousins" --home-qb "T.DeVito"
    python -m gridiron.matchup GB BUF --wind 18 --rain 0.7      # what-if weather
    python -m gridiron.matchup DET BUF --html             # also save the report as a web page and open it

The report shows the most common simulated game in full (score by quarter, team stats, box score,
scoring summary, every play), then the averages across all simulated games for every player.

Each team's starter defaults to whoever started its most recent game. Ratings use
only games before the chosen week.
"""
import argparse
import pandas as pd

from .forecast import Context, forecast_game, summarize


def last_starter(ctx, team, season, week):
    q = ctx.qt[(ctx.qt.team == team) & ((ctx.qt.season < season) | ((ctx.qt.season == season) & (ctx.qt.week < week)))]
    q = q.sort_values(["season", "week"])
    return q.starter.iloc[-1]


def find_qb(ctx, name, team, season):
    p = ctx.pbp(season)
    p = p[p.passer_player_name.fillna("").str.lower() == name.lower()]
    if p.empty:
        raise SystemExit(f"No passer named {name!r} in {season}. Use the play-by-play spelling, e.g. 'P.Mahomes'.")
    return p.passer_player_id.mode().iloc[0]


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("home")
    ap.add_argument("away")
    ap.add_argument("--season", type=int, default=2026)
    ap.add_argument("--week", type=int, default=None, help="default: the week after the latest completed games")
    ap.add_argument("--neutral", action="store_true")
    ap.add_argument("--home-qb")
    ap.add_argument("--away-qb")
    ap.add_argument("--sims", type=int, default=10000)
    ap.add_argument("--wind", type=float, help="kickoff wind in mph (default: forecast or recorded)")
    ap.add_argument("--rain", type=float, help="chance of rain 0-1, e.g. 0.7 (default: forecast or recorded)")
    ap.add_argument("--html", nargs="?", const="auto", help="also save the report as a web page (and open it)")
    ap.add_argument("--no-open", action="store_true", help="with --html: save the page without opening it")
    a = ap.parse_args()
    ctx = Context()
    week = a.week or int(ctx.reg[ctx.reg.season == a.season].week.max()) + 1
    h, w = a.home.upper(), a.away.upper()
    hq = find_qb(ctx, a.home_qb, h, a.season) if a.home_qb else last_starter(ctx, h, a.season, week)
    aq = find_qb(ctx, a.away_qb, w, a.season) if a.away_qb else last_starter(ctx, w, a.season, week)
    from rich.console import Console
    from rich.progress import Progress, BarColumn, TextColumn, TimeRemainingColumn
    from rich.terminal_theme import TerminalTheme
    from .gamebook import build, GOLD
    con = Console(record=bool(a.html))
    with Progress(TextColumn("[bold]Simulating {task.description}"), BarColumn(complete_style=GOLD),
                  TextColumn("{task.completed:,}/{task.total:,}"), TimeRemainingColumn(),
                  console=Console(stderr=True), transient=True) as prog:
        task = prog.add_task(f"{w} at {h}", total=a.sims)
        fc = forecast_game(ctx, a.season, week, h, w, home_qb=hq, away_qb=aq, n=a.sims, neutral=a.neutral,
                           keep_logs=0, wind=a.wind, rain=a.rain, seed=2026,
                           progress=lambda k: prog.update(task, completed=k))
    S, margin, total, P = summarize(fc)
    site = "neutral site" if a.neutral else f"at {h}"
    g = ctx.games
    real = g[(g.season == a.season) & (g.week == week) & (g.home_team == h) & (g.away_team == w)]
    actual = None
    if len(real) and pd.notna(real.home_score.iloc[0]):
        actual = (int(real.home_score.iloc[0]), int(real.away_score.iloc[0]))
    parts, _ = build(fc, S, margin, total, P, site, week, actual)
    for part in parts:
        con.print(part)
    if a.html:
        from pathlib import Path
        out = Path(a.html) if a.html != "auto" else (Path(__file__).resolve().parents[1] / "reports" /
                                                    f"{a.season}_wk{week:02d}_{w}_at_{h}.html")
        out.parent.mkdir(parents=True, exist_ok=True)
        theme = TerminalTheme((22, 24, 29), (214, 216, 220),
                              [(22, 24, 29), (255, 107, 107), (107, 224, 143), (232, 196, 106), (110, 168, 255),
                               (195, 166, 255), (95, 208, 192), (214, 216, 220)],
                              [(125, 130, 140), (255, 140, 140), (140, 240, 170), (245, 215, 130), (150, 190, 255),
                               (215, 190, 255), (130, 225, 210), (255, 255, 255)])
        con.save_html(str(out), theme=theme)
        print(f"\nSaved {out}")
        import sys, subprocess
        if sys.platform == "darwin" and not a.no_open:
            subprocess.run(["open", str(out)])

if __name__ == "__main__":
    main()
