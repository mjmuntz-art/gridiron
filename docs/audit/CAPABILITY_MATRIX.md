# Gridiron capability matrix vs the Football Intelligence Directive (Dec 9, 2026)

Every item in the directive, checked against the code (`gridiron/`, `simcast/`, `scripts/`) and the
recorded tests (`results/CONTEXT_FEATURES_TEST.md`, `AUDIT_OF_PRIOR_PROJECT.md`). A status is based on what the
code does and what was measured, not on how much work went into it.

**Status key**
- **FV**: fully implemented and validated (walk-forward / holdout / real lines)
- **IV**: implemented, not validated enough
- **P**: partially implemented
- **R**: researched and rejected (test on file)
- **DA**: data acquired (or free and verified today), not integrated
- **N**: not implemented, no free data checked yet
- **ID**: insufficient free data (paid or nonexistent)
- **RD**: probably redundant with something already in the model
- **FI**: needs further investigation

"Live" means the data exists for the current 2026 season, so a weekly forecast can use it.
"Hist" means it exists only for past seasons (research and priors).

## How the engine works today (one paragraph)
Opponent-adjusted team ratings (ridge regression, 3 seasons, 10-week half-life) plus a QB adjustment and
game context (dome, wind, rain, injuries by position group) give expected points. A play-by-play simulator
picks run or pass from league situational tables, shifted by each team's pass rate over expected. It then draws
a **real historical play** from the same down/distance/field-position bin. Team strength enters as a tilt
toward better or worse plays, calibrated so the mean simulated score equals the score model. Targets and
carries go to players by usage share (share when on the field, plus snap trend and red-zone shares), with
random game-to-game role swings. Coaching logic covers 4th downs, 2-point tries, clock, timeouts, kneels and
pulled QBs, and is checked against 2023-25 decisions.

**What the engine has no concept of:** personnel, formation, defensive alignment, coverage, pressure, routes,
or individual matchups. Those sit inside the historical plays it samples, as league averages.

## 4. Quarterback and passing
| Item | Status | Evidence / note |
|---|---|---|
| Passing vs Cover 0/1/2/3/4/6, man/zone, single/two-high | DA (hist) | Participation 2023-25 has coverage on ~49% of plays. Not live in 2026. The receiver man/zone test failed (R); QB-level not tested |
| Pre/post-snap coverage, disguise | ID | No free source |
| Blitz and pressure response, clean pocket | DA (live) | FTN blitzers/rushers 2022-26, PFR pressures 2026, participation was_pressure. Untested |
| Pressure-to-sack | P | QB-specific sack rate in sim; not conditioned on the opponent's rush |
| Time to throw, time to pressure | DA (live) | NGS weekly time to throw; time to pressure is paid only |
| aDOT, accuracy by depth, CPOE, xPass yds | P / DA | Receiver target-depth mix used. CPOE in NGS, not integrated. A catch-rate blend found +1% (not built) |
| Play action, RPO, screens | DA (live) | FTN 2022-26 per play. Untested |
| First/secondary read, checkdowns | DA (live, partial) | FTN `read_thrown`; checkdown not tagged directly |
| Scramble drill | ID | |
| Throwaways | FV | Throwaways are no longer turned into targets; they stop the clock |
| Designed QB runs | FV | Drawn from real QB runs |
| Scramble frequency/efficiency | FV | QB-specific rates |
| Pocket movement | DA (live) | FTN `is_qb_out_of_pocket` |
| INT / fumble probability | P | From sampled plays + tilt; FTN `is_interception_worthy` unused |
| Red-zone passing | FV | Red-zone target shares (blended) |
| By formation / personnel | DA (hist) | Participation 2023-25 |
| With/without teammates | P | Shares are redistributed when players are out; no measured on/off effects |

## 5. Receivers and tight ends
| Item | Status | Evidence / note |
|---|---|---|
| Routes run, route participation, TPRR, YPRR | R | Dec 8: paid routes data adds ~0.2% on targets beyond free snap trend. Not worth buying |
| Route trees / types / combos | ID | The participation `route` field covers the **targeted receiver only**, the selection bias the directive warns about. All-routes data is paid |
| Alignment (slot/outside, boundary/field) | ID | Paid (FTN StatsIQ, PFF, Fantasy Points) |
| Pre-snap motion | DA (live) | FTN `is_motion` (team level, not player) |
| Target share, air yards share | FV / P | Share-when-on-field + snap trend (validated on real lines). Air yards via depth mix |
| Separation, cushion | DA (live) | NGS weekly (qualifiers only) |
| Catch probability, contested, drops | DA (live) | FTN catchable/contested/drop; PFR drops |
| YAC, YAC over expected | P / DA | Efficiency tilt kept; NGS YACOE unused |
| Explosive reception probability | P | Inherited from real plays + tilt; not player-specific |
| Red-zone / end-zone targets | FV | |
| Blocking roles, release tendencies | ID | |
| vs individual defenders, shadow, press/off | ID | Paid |
| On/off splits | P | Redistribution only |

## 6. Route vs coverage
| Item | Status | Note |
|---|---|---|
| Target probability vs coverage (man/zone) | R | Dec 8 test (2024-25): no gain, even with hindsight of the actual coverage |
| Route efficiency / catch / YAC by route x coverage | ID | Needs all-routes data (paid) |
| Coverage-type splits (Cover 1/3/...) | DA (hist) | Untested. Likely the same result as man/zone, but a QB-level test is cheap |
| OC route concepts, QB preferences vs coverage | ID | |

## 7. Running backs
| Item | Status | Note |
|---|---|---|
| Carry shares, rotation | FV | Share-when-on-field, snap trend, role swings |
| Goal-line / short-yardage allocation | FV | Red-zone carry shares |
| Rushing distributions (not YPC) | FV | Real plays sampled, so the full distribution is preserved |
| Run direction / gap | DA (hist + live) | pbp run_location/run_gap. Untested |
| Run concepts (zone, power, counter...) | ID | Paid (FTN StatsIQ, SIS) |
| RYOE, yards before/after contact, broken tackles, missed tackles | DA (live) | NGS RYOE, PFR YBC/YAC/BT. Untested. The Dec 8 sim efficiency tilt for rushing was turned off (worse) |
| Stuff rate, explosive rate, success rate | P | Inherited from sampled plays |
| Workload / fatigue | N | |
| vs specific defenders / OL combos | P | Own OL injuries: rush yards -9% per missing starter (kept) |

## 8. Run concept vs defensive front
| Item | Status | Note |
|---|---|---|
| Box count | DA (hist + live) | Participation `defenders_in_box` 2016-25; FTN `n_defense_box` 2022-26; NGS 8+ box rate. **Untested; the best free lead for the rushing market (the weakest market vs the books)** |
| Fronts (odd/even, tite, bear, over/under) | ID | Paid |
| Base/nickel/dime | DA (hist) | Participation `defense_personnel` |

## 9. Offensive line
| Item | Status | Note |
|---|---|---|
| OL injuries | FV | Rush only; the pass effect was already priced by the books |
| Individual linemen grades, win rates | ID | PFF/ESPN; ESPN win rates are public season tables only |
| Continuity / exact combos | N | Buildable from participation (hist) + depth charts (live). Untested |
| Pressure / sacks allowed (team) | DA (live) | PFR pressures by QB-game |

## 10-12. Defense (DL, LB, secondary)
| Item | Status | Note |
|---|---|---|
| Team pass rush / pressure rate | DA (live) | PFR def pressures/blitzes; FTN rushers/blitzers |
| Individual pass rush | P | Defender sack projections from rate x snap share (validated +9.5% vs recent average) |
| Individual OL vs DL matchups | ID | |
| Tackles, sacks, INTs (player props) | IV | Validated vs recent average; over/under not calibrated against real lines |
| Missed tackles | DA (live) | PFR |
| LB coverage, run fits | ID | |
| Individual coverage (targets/yds allowed) | DA (live) | PFR def advstats |
| Opponent defensive injuries | R | Dec 8: inconsistent sign across seasons. Dropped |
| "Matchup defense" (pass/run split + share allowed by position) | R | Dec 7: made game and player results worse |

## 13. Defensive tendencies
| Item | Status | Note |
|---|---|---|
| What each defense invites (pass rate) | FV | tendencies.py |
| Coverage frequency, personnel, man rate | DA (hist) | Participation 2023-25 (e.g. 2025 MIN D: Cover 2 37%, man 19%; NE: Cover 1 26%, man 32%) |
| Box count, blitz, rushers | DA (live) | FTN 2026 (MIN blitzes on 70% of dropbacks vs 32% league) |
| Conditioning on offensive personnel/formation/situation | N | |

## 14. Personnel, lineups, substitutions
| Item | Status | Note |
|---|---|---|
| Offensive personnel packages (11, 12, 21...) | DA (hist) | Participation through 2025. FTN 2026 has backfield count only |
| Depth charts | DA (live) | **Daily timestamped 2026 snapshots, unused.** The Dec 8 note says the books' remaining edge is news / depth charts / roles |
| Snap participation | FV | Used for shares, trend, defenders |
| Starting lineups / injuries / availability | FV | Out/Doubtful/IR removal, overrides, expected QB |
| 22-player configurations on each snap | N | Architectural (sim samples plays, not lineups) |
| Situational subs (3rd down, goal line, 2-minute) | P | Red-zone shares only |
| Role changes | P | Snap trend catches some of it; thin-data flags mark the rest |

## 15. Formation, motion, play design
| Item | Status | Note |
|---|---|---|
| Shotgun / under center / pistol | DA (live) | FTN `qb_location`; pbp `shotgun` |
| Empty, I-form, trips, bunch, stacks, splits | DA (hist, partial) | Participation formation (3 values) + personnel; finer detail paid |
| Motion, no-huddle, PA, RPO, screens | DA (live) | FTN |
| Tempo | P | League time-between-snaps tables + per-game pace swing; team pace through ratings |
| Effect of presentation on the defense/outcomes | N | |

## 16. Coaching
| Item | Status | Note |
|---|---|---|
| Neutral pass rate / PROE | FV | |
| 4th-down aggressiveness | FV | |
| 2-point tendency | FV | Team shift on a league table |
| Clock management, timeouts, kneels, late-game calls | FV | Dec 8 coaching audit vs 2023-25 |
| Personnel / formation / motion preferences | DA | See 14-15 |
| Opening scripts, halftime adjustments | N | Testable from pbp; little expected |
| Coordinator profiles, transfer across teams | N / FI | Needs a coordinator table (no nflverse source; would be hand-built) |

## 17. Availability, injuries, fatigue
| Item | Status | Note |
|---|---|---|
| Injury report, practice status, inactives | FV / P | Report + overrides; final inactives have no automatic source |
| Own OL injuries | FV | |
| Position-weighted injury context in the score model | FV | |
| First game back, snap restrictions | N | Testable |
| Short rest / bye | R | Rest added nothing beyond ratings |
| In-game injuries | P | P_EXIT 6% per player per game |
| Age curves, rookies | P | Thin-data flags keep shaky players off the card; no age/athletic prior |

## 18. Drives and game state
| Item | Status | Note |
|---|---|---|
| Plays, drives, seconds per play, 3-and-outs, red-zone trips, TD/FG/punt rates | FV | Sim matches league: drives 10.71 vs 10.72, snaps 62.5 vs 62.5 |
| Penalties | P | Sampled with plays; no team/crew rates |
| Garbage time, game-state feedback | FV | Late play calling, pulled QBs |
| Overtime | FV | |

## 19. Special teams
| Item | Status | Note |
|---|---|---|
| FG by distance | P | **League curve only: no kicker skill, no wind/cold on kicks** |
| XP | P | League rate |
| Kickoffs / touchbacks / returns | P | League tables, no returner stats |
| Punts | P | League tables |
| Onside kicks | FV | |
| Blocked kicks, ST penalties | P | Only if present in sampled plays |

## 20. Environment
| Item | Status | Note |
|---|---|---|
| Dome, wind, rain | FV | Walk-forward tested |
| Cold, snow, rest | R | |
| Altitude, travel, time zones, international, surface | N | Cheap to test on the score model |
| Forecast vs observed weather | P | Backtests use observed weather (noted as optimistic) |

## 21. Officiating
| Item | Status | Note |
|---|---|---|
| Crew assignments and penalty tendencies | DA | nflverse officials (1999-26). Untested; small-sample risk |

## 22. Physical / athletic
| Item | Status | Note |
|---|---|---|
| Combine, size, speed | DA | nflverse combine. Use case: priors for rookies and thin-data players |
| Tracking measurements | P (DA) | NGS weekly summaries |

## 26-27. Architecture
| Directive step | Status |
|---|---|
| 1-3 Pregame conditions, availability/roles, game state | FV |
| 4 Offensive personnel | N |
| 5 Formation / play design | N |
| 6 Defensive personnel response | N |
| 7 Correlated strategy selection | P (pass rate over expected for offense and defense) |
| 8 Blocking, pressure, movement | N (inside sampled plays) |
| 9 QB / carrier decisions | P |
| 10-12 Opportunity allocation, outcomes, state updates | FV |
| 13 Subs, injuries, coaching adjustments | P |
| 15 Consistent team + player distributions | FV (player stats sum exactly to team stats on every sim) |
| Hierarchical / shrinkage methods | P: shrinkage and half-lives everywhere; no formal hierarchical model |

## 28. Outputs
| Output | Status |
|---|---|
| Score, points, total, margin, win %, team yards, plays, TDs, FGs, turnovers, sacks | FV |
| QB / RB / WR / TE volume, yards, TDs, anytime TD | FV (real-line validation) |
| Longest completion / rush / reception | N (logs exist; not summarized) |
| Snaps, routes | N |
| Tackles, sacks, INTs | IV |
| Pressures, TFL, PBU, forced fumbles | N |
| FG attempts/made, XPs, punts | P (team level) |
| Return yardage | N |
| Distributions, percentiles, 80% ranges | FV (ranges checked: 72-84% coverage) |
