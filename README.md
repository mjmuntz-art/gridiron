# Gridiron: an independent NFL game and player simulator

Built December 2026 as a fresh start after an audit of the prior project
(see `AUDIT_OF_PRIOR_PROJECT.md`). Python 3.11+, NumPy, pandas, pyarrow, SciPy.

## How it works
1. **Team ratings** (`gridiron/ratings.py`): opponent-adjusted offense and defense for EPA/play
   (overall, passing, rushing), success rate, points, plays and pass rate. Weighted ridge
   regression over three seasons, 10-week half-life, refit before every week.
2. **QB adjustment** (`gridiron/qb.py`): the expected starter vs. the QBs the team's recent
   results came from.
3. **Game context** (`gridiron/context.py`, `gridiron/weather.py`): dome vs. outdoors, wind,
   rain (snow showed no reliable effect), and injuries at every position group (OL, WR/TE, RB on offense; DL, LB, DB on defense),
   each injured player weighted by his recent snap share. Cold and rest were tested and
   added nothing beyond the ratings, so they are left out. Past games use the recorded
   game-day weather; upcoming outdoor games get wind and chance of rain over the game window
   from Open-Meteo (free, no account) when run on a machine with
   internet access.
4. **Score model** (`gridiron/evaluate.py`): ratings + QB + context -> expected points per team.
   Trained only on earlier seasons (walk-forward).
5. **Play-by-play simulator** (`gridiron/sim.py`, tables from `gridiron/sim_data.py`):
   league play-calling by situation, real historical plays drawn by down/distance/field zone,
   tilted toward better or worse outcomes by team strength. The tilt is calibrated so the
   simulated average score equals the score model. Fourth downs, field goals, punts, kickoffs,
   penalties, two-point tries, clock and overtime are included.
6. **Team tendencies** (`gridiron/tendencies.py`): each offense's pass rate over expected for the
   situation (and what each defense invites), and 4th-down aggressiveness, drive play calling in the sim.
7. **Players** (`gridiron/forecast.py`): carries and targets go out by recent usage shares
   after removing players on the injury report (Out/Doubtful) or off the active roster.
   QB-specific sack and scramble rates. Player stats sum exactly to team stats.

The Vegas line is never an input. It is only used as a yardstick in evaluation.

## Setup on a Mac (once)
```bash
cd ~/Downloads && unzip -q Gridiron_NFL_Simulator_v1.zip -d ~ && cd ~/gridiron && bash setup_mac.sh
```
That creates its own Python environment in `~/gridiron/.venv`, installs the packages, downloads the
data and runs a self-check. Each later session: `cd ~/gridiron && source .venv/bin/activate`.

## Weekly use
```bash
python scripts/fetch_data.py                 # refresh (run_week.py does this for you)
python scripts/run_week.py 2026 14           # refresh, simulate the slate, save a dated copy
git add predictions && git commit -m "Week 14 forecast"   # the commit time is your record
python -m gridiron.grade predictions/<folder>             # after the games
```
Rerun after the Wednesday-Friday injury reports for the freshest player projections.

## Weekly ledger (the honest forward record)
One-time: put your SportsGameOdds key in `data/odds_api_key.txt` (one line; git-ignored, never paste it into a chat).
```bash
python scripts/ledger_week.py early 2026 14     # Tue/Wed (before Thursday kickoff): data, 10k projections,
                                                # early line snapshot, freeze the picks + game predictions
git add predictions && git commit -m "Week 14 early picks"
python scripts/ledger_week.py final 2026 14 --slate thu --games MIN_NE   # ~1 hr before Thursday kickoff
python scripts/ledger_week.py final 2026 14 --slate sun   # Sunday ~noon CT, after inactives: rerun changed games,
                                                # closing snapshot, closing-line value (CLV) for the early picks
python scripts/ledger_week.py final 2026 14 --slate mon   # Monday night
  #   ... --v3 ~/Downloads/FROZEN_WEEK.csv      # or use V3's near-kickoff lines as the close (no API credits)
git add predictions && git commit -m "Week 14 close"
python scripts/ledger_week.py grade 2026 14     # Tuesday: grade picks + games, print week and season record
python scripts/ledger_week.py summary 2026      # season to date any time
```
Rules are frozen in `predictions/ledger/RULES.json` the first time `early` runs: 1 unit flat, edge 5%+, odds no
longer than +400, one bet per player/stat/side, median-priced book (no line shopping), void if the player takes no
snap. The **official card** is main lines + anytime TD; alt-line picks are graded as a **shadow card**. The number to
watch first is CLV: if the early prices beat the closing no-vig prices on average, the edge is real; it shows up in
weeks, long before win-loss does. Single commands: `python -m gridiron.odds snap|import-csv|edges|clv` (see the file).

## Website
`python scripts/build_site.py 2026 14 --open` builds `site/` (home page + one page per game) from the latest
projections, odds snapshot and ledger. The ledger commands rebuild it automatically. To publish, put `site/` in a
GitHub repo with Pages turned on and push after each rebuild. Your own files: `site/assets/logos/<TEAM>.png`
(team logos; missing ones show the team code) and `data/simcast.json` (`{"2026_14_MIN_NE": {"youtube": "VIDEO_ID"}}`).
Headshots link to the NFL images in the free nflverse player file. Game pages need `data/report/extras.json`
(what-if scripts, same-game angles, sim pictures), which every projection run now writes.

## Betting tools
```bash
python -m gridiron.props "J.Gibbs" rush_yds 72.5 --over -115 --under -105   # calibrated over/under vs price
python -m gridiron.ledger add "J.Gibbs" rush_yds 72.5 over -115              # log a bet with the model's chance
python -m gridiron.ledger grade                                              # after games
python -m gridiron.ledger summary                                            # record, profit, edge buckets
```
The dashboard has the same line checker. Over/under chances are calibrated: the raw simulation is
slightly too confident (a raw 60% yardage over is really ~58%), so a correction fit on 2025 and checked on 2026
(and the reverse) is applied (`data/prop_calibration.json`). QB attempts, completions and rushing yards, and RB rushing
and receiving yards carry tested median corrections (`data/median_fix.json`). Each simulated game also gives
every player a random usage swing (about ±40%), because real roles vary from game to game; that keeps medians
and ranges honest. Edges under ~3 points are inside the model's error.

## Game day
Edit `data/overrides.json` (see `data/overrides_EXAMPLE.json`): late scratches, questionable players
confirmed active, a starting QB change, or game weather. Then rerun just that game:
`python scripts/run_week.py 2026 14 --games MIN_NE`. Outdoor weather pulls automatically on a machine
with internet; the override wins if you set one. Final inactives (90 minutes before kickoff) have no
automatic source yet, so list them in the overrides file.

## Any matchup
```bash
python -m gridiron.matchup DET BUF                   # home team first; as of the upcoming week
python -m gridiron.matchup DET BUF --neutral         # neutral site
python -m gridiron.matchup DET CHI --week 12         # a past week, shows the actual result too
python -m gridiron.matchup NE MIN --home-qb "T.DeVito" --away-qb "K.Cousins"
python -m gridiron.matchup GB BUF --wind 18 --rain 0.8   # what-if weather (rain = chance, 0-1)
python -m gridiron.matchup DET BUF --html            # also save the report as a web page in reports/ and open it
```
Starters default to each team's most recent starting QB. The report needs `rich` (in requirements.txt: `pip install -r requirements.txt`).

The report has two parts:
1. **Most common game**: the simulated game closest to the median score for both teams, in full. Score by
   quarter, team stats, a box score for every player who recorded a stat (plus kicking), the scoring
   summary and every play, penalties included.
2. **Averages across all simulated games**: projected score, win chances, total range, team averages, and
   every player with at least one touch or target per 10 games (passing, rushing, receiving with 80% ranges,
   anytime-TD chances). Player numbers carry the same tested median corrections as the dashboard.

Matchups use the same random seed as the weekly report, so a scheduled game matches the dashboard.
Widen the Terminal window to at least 80 columns. The page from `--html` shows the same report.

## Checking accuracy
```bash
python -m gridiron.evaluate                  # score model, 2019-2026 walk-forward
python -m gridiron.backtest data/bt.jsonl <game_ids>      # full simulations
python -m gridiron.score_backtest data/bt.jsonl
```

## Coaching logic

Play calls, fourth downs, two-point tries and kneel-downs come from what real coaches did in the same
situation over the four prior seasons (score before the snap, time left, down, distance, field position).
Onside kicks, spikes and end-of-half heaves follow real rates, and each team's 2-point tendency is included.
Late in games the sim uses separate windows (4th quarter 10-5 min, 5-2 min, last 2 min) and separate scores
(down 1-3, tied, up 1-3, ...), so a team protecting a lead runs the ball the way real teams do. Each team has
3 timeouts per half; a leading team only kneels once the trailing team's timeouts can no longer stop the clock.
Audited against 2023-2025 decisions: see results/CONTEXT_FEATURES_TEST.md, "Coaching logic audit".
After updating, rebuild the play tables (they changed): `python -m gridiron.sim_data 2025` and `python -m gridiron.sim_data 2026`.

## Defenders

The weekly report includes defender tackles (solo + assisted), sacks and interceptions: each defender's recent snap
share times his per-snap rates, with injured / inactive players removed, split from each simulated game's totals.
Tested on 2025-26 vs each defender's recent average: tackles about 5% better, sacks and interceptions about 10%.
Tackle over/under chances are not calibrated against real lines yet.

Grading uses official stats (what books settle on): kneel-downs count as QB rushes, spikes as incomplete passes.

## Known limits (next improvements, in order of expected payoff)
- Receivers have their own target-depth mix and efficiency; running backs share the team's per-carry efficiency (a per-player version tested worse).
- Anytime-TD chances carry a backtest-validated correction for WRs, and 2+ passing TD chances one for QBs (`data/td_calibration.json`).
- Defense-specific matchups (pass vs run defense split, what a defense allows to WR/TE/RB) were tested and made results worse; not used.
- Personnel groupings (11/12/21) and defensive fronts/coverages are not modeled yet.
- No coaching or roster-move adjustments; defense-specific pass/run splits are not used in the sim tilt.
- Rain is learned from games where it actually rained; forecasts only give a chance of rain, so real-world gains are smaller than the backtest shows. Snow is not adjusted (15 games since 2018, no clear effect).
- Injured defenders change the team's expected points, not individual defensive stats (no tackles/sacks by player yet).

## Autopilot (GitHub Actions)

`.github/workflows/gridiron.yml` checks every hour at :40 and runs whatever is due (`scripts/auto_run.py`), all times Central:

| When | Job | What it does |
|---|---|---|
| Wed from 8 am | `early` | full projections, early odds snapshot, early card frozen (skipped if the week is already in the ledger) |
| Thu/Fri/Sat 7-10 am | `daily` | fresh injury reports + rosters, reruns only games whose lineups changed, rebuilds the site |
| 15-85 min before each game day's first kickoff | `final-thu/fri/sat/sun/mon` | closing run + closing odds snapshot, CLV |
| any hour 7 am-10 pm, Wed-Mon | `update` | injury report, roster moves (signings, releases, trades, IR, call-ups, depth chart) or `data/overrides.json` changed since the last run: reruns only the affected games (at most every 2 hours; inside 95 min of a kickoff the closing run takes over) |
| Tue/Wed from 9 am | `grade` | grades last week's card |

Every run commits its results to the repo (the commit time is the proof the picks came before kickoff) and republishes the website to GitHub Pages.
Manual run: **Actions -> Gridiron -> Run workflow**, pick a job (or `auto`). Late scratches: edit `data/overrides.json` on GitHub before the Sunday run.
The odds key lives only in the repo secret `SGO_API_KEY` (Settings -> Secrets and variables -> Actions); the workflow writes it to a temp file and deletes it before committing.
