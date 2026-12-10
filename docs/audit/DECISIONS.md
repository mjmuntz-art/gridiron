# Decision log

| Date | Decision | Why |
|---|---|---|
| Dec 6 | Retire the prior engine; build Gridiron fresh | No accuracy gain over a constant; tests measured machinery, not accuracy |
| Dec 7 | Vegas lines are never a model input, only a yardstick | Keep Gridiron an independent forecast |
| Dec 7-8 | Every change must improve both directions (fit one season / test the other) | Guards against tuning to noise on small samples |
| Dec 8 | Don't buy routes data | +0.2% on targets beyond free snap trends |
| Dec 8 | Drop man/zone splits, matchup defense, opponent injuries | Each failed out-of-sample |
| Dec 8 | Freeze ledger rules in RULES.json on first run | Honest forward record |
| Dec 9 | Thin-data picks go to a flagged card, not the official card | Worse ROI in weeks 5-13; user's call |
| Dec 9 | Audit against the Football Intelligence Directive; new free data downloaded as research copies only | Directive section 35; no production change until a test passes |
| Dec 9 | Roadmap order: depth charts, box count, pressure, receiver efficiency first | Live 2026 data aimed at the weakest markets; architecture (personnel layer) only after they show signal |
| Dec 9 | SimCast formations/defense to use real team tendencies (2025 participation + 2026 FTN) | Presentation only; no validation needed |
| Dec 9 | SimCast real-tendency work moved to the end of the roadmap | Owner: focus on testing model items 1-6 first |
| Dec 9 | Items rejected in earlier tests stay rejected unless the personnel layer (#11) gives a new way to test them | Each failed out-of-sample in the form tested |
| Dec 9 | Route work uses targeted routes only (route mix and outcomes given a target); no all-routes data needed | Owner's call; free data covers it; target share stays with the usage model |
| Dec 9 | E1 depth charts kept (USE_DEPTH); depth-chart role changes now also trigger automatic reruns | Small but consistent out-of-sample gain on real 2026 lines in all three receiving/rushing markets |
| Dec 9 | E2 rushing: box count and run-gap matchups rejected; rusher contact yards left off (not proven) | Failed out of sample / not significant on real lines |
| Dec 9 | E3 pressure matchups rejected; the sim's sack/pressure logic stays as is | No out-of-sample gain on QB stats or sacks once the baseline is fitted fairly |
| Dec 9 | E4/E4b receiver efficiency and targeted-route profiles rejected | Per-target gains in backtests, but worse against real 2026 receptions lines |
| Dec 9 | E5 kicker skill kept (USE_KICKER); wind/cold on kicks rejected | 19/20 FG and 18/20 XP season-pair tests better |
| Dec 9 | E6 travel / time zone / altitude / turf / international rejected | Within noise on the walk-forward score model |
| Dec 9 | E7 Questionable handling kept: play-or-sit by practice status x role; own props conditional on playing | Better on real 2026 lines for the players and their teammates (83% of resamples overall) |
| Dec 9 | E8 returner fix kept: a player back from 2+ missed games gets his pre-absence share | Better on real 2026 lines (96% of resamples) and lower error on 2025 |
| Dec 9 | E9 ESPN game-day inactives wired into the final runs (safe if empty); timing to be confirmed from the Thursday log | nflverse's daily refresh is too late; ESPN's game roster flag matched the official lists after the game |
| Dec 9 | v17 confirmed as the production model; median fix and prop calibration kept as they were | Better on real lines overall and on the 2024 holdout; refits didn't beat the current corrections |
