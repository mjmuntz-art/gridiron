# Data source registry and gap analysis (Dec 9, 2026)

The machine-readable version (row counts, all columns, missing rate for each column) is in `data_inventory.json`.
Research copies of the new free files are in `data/raw/extra/` (git-ignored). The script that fetches them is
`scripts/fetch_research.py`.

## Already integrated
nflverse play-by-play 2016-26, snap counts 2018-26, weekly rosters 2021-26, injury reports 2018-26, players,
schedules/results (with roof and recorded weather), Open-Meteo forecasts, and SportsGameOdds snapshots (ledger
and CLV only, never a model input).

## Free sources verified today (downloaded and inspected, not assumed)
| Dataset | Grain | Seasons | Live for 2026? | What it adds | Notes / limits |
|---|---|---|---|---|---|
| nflverse `pbp_participation` | play | 2016-2025 | **No** (2026 returns 404; posted after the season) | 22 player ids on every snap; offense personnel; formation (shotgun/under/pistol, 80% filled); box count; defense personnel; pass rushers; coverage type + man/zone (49% of plays, i.e. dropbacks); pressure; time to throw | `route` is filled only for the **targeted** receiver (selection bias: not a route-running distribution). Research and team priors only |
| nflverse `ftn_charting` (FTN, CC-BY-SA) | play | 2022-2026 | **Yes** (through wk 13) | QB alignment, backfield count, box count, motion, no-huddle, play action, screen, RPO, trick play, QB out of pocket, INT-worthy, throwaway, read thrown, catchable, contested, drop, blitzers, pass rushers | Team/play level, **no player participation**. Joins to pbp on game + play id (72% of FTN rows are run/pass plays) |
| nflverse `nextgen_stats` | player-week | 2016-2026 | Yes | Time to throw, CPOE, aggressiveness; receiver cushion, separation, YAC over expected; RYOE, 8+ box rate, time to LOS | Qualifying players only (thresholds). Weekly summaries, not tracking frames |
| nflverse `pfr_advstats` | player-week | 2018-2026 | Yes | QB pressures/blitzed/hurried/bad throws; drops; yards before/after contact; broken tackles; defender targets/yards allowed, pressures, missed tackles | PFR charting; ids are PFR ids (map via the players file) |
| nflverse `depth_charts` | player x timestamp | 2026 daily | **Yes, timestamped** (latest today 07:01 UTC) | Slot and rank for every position, including NB, KR, PR | Timestamps make it usable point-in-time without leakage |
| nflverse `officials` | game-official | 1999-2026 | Yes (once crews are posted) | Referee crew per game | Small samples per crew |
| nflverse `combine` | player | 2000-2026 | Static | Size and testing | Missing tests are common (players skip drills) |
| nflverse `ff_opportunity` | player-week | through 2025 | No (2026 404) | Expected fantasy opportunity | Redundant with our own usage model |
| Big Data Bowl tracking (Kaggle) | tracking frame | samples of 2017-2023 weeks | No | Frame-level tracking for model research (rush lanes, separation, catch probability) | Kaggle account + competition rules; research only. Weekly forecasting can't use frame features: it would need models that map to features we can see weekly |
| SumerSports, Sharp, StatRankings, The Kneeldown, NFLWeather | web tables | varies | Some | Team personnel tendencies, PROE, etc. | Web pages, not data feeds; check terms before any scraping. Everything they show that matters is derivable from nflverse |

## Paid sources (researched, nothing purchased)
| Provider | Price found | Unique value vs free | Programmatic use |
|---|---|---|---|
| Fantasy Points Data Suite | $200/yr (2026 list; $160 early bird) | All-routes charting, Coverage Matrix, Shadow Index, alignment, OL/defensive combos | Web tool with exports; no public API found. Check license terms for model use |
| PFF+ / PFF Pro | $99.99/yr (Premium Stats) / $199.99/yr (Pro, adds **API access**) | Player grades, pass-block/pass-rush win data, coverage assignments, alignment | PFF Pro is the only tier advertised with an API for your own models |
| FTN StatsHub / FTN Data API | StatsHub in FTN+ (~$10/mo with promo); Data API is a B2B quote | Player-level routes, coverages, concepts, participation (the free nflverse FTN file has no player-level fields) | API by quote only |
| SIS DataHub / DataHub Pro | DataHub free (limited); Pro priced by demo | Run concepts, blocking, coverage, matchups | Pro exports; raw feeds are team-grade contracts |

**Buying decision:** none yet. The Dec 8 test showed paid route data adds about 0.2% on targets beyond free
snap trends. A paid source becomes worth it only if a free proxy proves a signal (box count, pressure,
coverage tendencies) and the paid version is the only way to sharpen it. Re-evaluate after roadmap steps 2-5.

## Gap analysis
**Free and live (2026), not used yet:** depth charts; FTN play design (PA, screens, RPO, motion, box, blitz,
pressure, drops, catchable); NGS separation, YACOE, RYOE, CPOE, time to throw; PFR pressures, YBC/YAC,
broken/missed tackles, coverage allowed; officials; combine.

**Free but historical only (through 2025):** personnel groupings, formations, coverage shells and man/zone
rates, 22-man participation, targeted-route types. Usable as last-season team priors, and to train
relationships we then drive with live proxies.

**Paid only:** all-routes data, receiver alignment, shadow/press, individual OL/DL win rates and matchups,
run concepts, fronts, coverage for the current season.

**Unavailable anywhere public:** pre-snap vs post-snap coverage disguise, called plays vs adjustments, current
tracking frames.

## Leakage notes
- Participation: published after the season, so never use it inside its own season. 2025 is fine as a
  prior for 2026.
- FTN, NGS and PFR weekly: published days after each game. Use week W-1 and earlier to forecast week W.
- Depth charts: filter on `dt` before the forecast cutoff.
- PFR/FTN charting can be revised later; store snapshot dates (`date_pulled` exists in FTN).
- Weather: backtests use observed weather; live forecasts use forecast weather (gain is smaller live).
