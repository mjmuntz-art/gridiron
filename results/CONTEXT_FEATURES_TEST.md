# Weather, roof, rest and injury features: test results (Dec 7, 2026)

Score model, walk-forward (train 2018+ on earlier seasons only):

| Model | 2020-24 margin | 2020-24 total | 2025-26 margin | 2025-26 total | 2025-26 winners |
|---|---|---|---|---|---|
| Previous | 10.074 | 10.565 | 9.867 | 10.744 | 63.6% |
| + weather/roof/rest | 10.103 | 10.479 | 9.859 | 10.693 | 63.6% |
| + injuries (all positions) | 10.049 | 10.594 | 9.852 | 10.684 | 64.9% |
| + both | 10.080 | 10.498 | 9.852 | 10.641 | 64.4% |
| **Kept: dome + wind + injuries** | **10.061** | **10.497** | **9.855** | **10.645** | **64.6%** |

Cold and rest were dropped: no gain beyond the team ratings.
Injury effects (points per fully missing regular): own OL -0.66, WR/TE -0.89, RB -1.39;
opponent DL +1.50, LB +1.21, DB +0.57. Dome +1.46; each mph of wind above 8: -0.19.

Full simulation backtest (335 games): total MAE 10.526 -> 10.371, team points 7.484 -> 7.445,
margin 10.169 -> 10.166, Brier 0.222 -> 0.224, winners 64.4% -> 63.2% (within simulation noise).


## Rain and snow (added Dec 7, 2026)

Outdoor games 2019-2026, real total vs. model (before rain was added): dry +0.0 (1,302 games),
rain -6.4 +/- 1.3 (105), snow +0.6 +/- 3.4 (15). Wind gaps were filled from the play-by-play
weather text (outdoor wind coverage 82% -> 96% since 2018).

| Model | 2020-24 margin | 2020-24 total | 2025-26 margin | 2025-26 total | 2025-26 team pts |
|---|---|---|---|---|---|
| Previous (dome + wind + injuries) | 10.061 | 10.497 | 9.855 | 10.645 | 7.42 |
| + wind filled from text | 10.061 | 10.481 | 9.855 | 10.589 | 7.40 |
| **+ rain (kept)** | **10.060** | **10.421** | **9.863** | **10.548** | **7.37** |

Coefficients: dome +1.22, wind -0.21 per mph above 8, rain -3.32 per team.
Caveat: rain here is what actually fell; forecasts supply a chance of rain, so expect less gain live.
Also fixed: simulations were not exactly repeatable run to run (set ordering); now deterministic.
The full simulation backtest was not rerun for this step; game-level gains above are from the
score-model walk-forward, which matched the simulation backtest closely in the previous step.

## Touchdown calibration and player efficiency (Dec 7, 2026)

Full 335-game simulation backtest (current model incl. rain): team points 7.458, margin 10.198,
total 10.307 (Vegas 10.213), 80% ranges 80-82%.

Anytime TD, 6,666 skill-player games: sim Brier 0.1337 vs recent-TD-rate 0.1498. Overconfident at
the top (55% predicted -> 39% actual). RBs overpredicted (28.8% vs 23.5%). A full recalibration did
not improve accuracy when fit on 2025 and tested on 2026, so it was rejected. Simple level shifts
that improved accuracy in both directions (fit 2025/test 2026 and fit 2026/test 2025) were kept:
RB -0.35 and QB rushing +0.28 (logit scale). WR, TE and QB 2+ passing TD: no consistent fix, left alone.

Player efficiency (receiver target-depth mix + receiver and rusher efficiency tilts):
WR rec yds vs recent average +3.8% -> +4.1%, TE rec yds +1.6% -> +3.6%, TE rec +4.0% -> +5.4%,
RB rec yds +2.6% -> +4.1%; RB rush yds -2.1% -> -3.6% and QB rush yds -8.7% -> -11.0% (worse).
Game level: total 10.307 -> 10.228, margin 10.198 -> 10.132, team points 7.458 -> 7.397.
Kept receiving efficiency; turned rushing efficiency off (not separately re-run).

## Rushing fixes, run/pass tendencies, matchup defense (Dec 7, 2026)

Fast-mode backtests (250 sims/game, same 335 games). "Better by" = sim vs each player's recent average.

| | v6 (before) | A: RB bug fix + real QB runs | B: A + run/pass tendencies + 4th-down | C: B + matchup defense |
|---|---|---|---|---|
| Margin MAE | 10.132 | 10.034 | 10.066 | 10.235 |
| Total MAE | 10.228 | 10.344 | 10.339 | 10.314 |
| Winners picked | 63.5% | 62.9% | **65.3%** | 62.3% |
| Team pass att MAE | 6.051 | 6.023 | **5.996** | 6.021 |
| Team rush att MAE | 5.712 | 5.718 | **5.642** | 5.660 |
| RB carries | -5.2% | +5.2% | **+5.6%** | +5.7% |
| RB rush yds | -3.6% | +1.9% | **+2.2%** | +1.7% |
| QB rush yds | -11.0% | -4.5% | -4.9% | -4.5% |
| QB pass yds | +10.3% | +10.7% | **+11.9%** | +11.3% |
| WR rec yds | +4.1% | +4.1% | +4.3% | +4.5% |

- Bug: any player who had thrown a pass (trick plays by McCaffrey, Henry and others) was treated as a
  backup QB and given zero carries. Fixed by using listed position.
- QB designed runs now come from real QB runs (3.55 yds/carry) instead of RB carries (4.35).
- Run/pass: each offense's pass rate over expected (vs. league in the same down/distance/field/score/clock),
  plus what each defense invites; replaces a raw pass rate that mixed in game script.
- 4th-down: each team's go-for-it rate over expected.
- Matchup defense (pass/run defense split in the play tilt; target share and efficiency allowed to WR/TE/RB)
  made game and most player results worse: turned off.
- Kept: version B.


## Centering medians and honest over/under chances (Dec 7, 2026, afternoon)

Structural fixes found by comparing an average simulated team with real 2025 league averages:
- Throwaways (passes with no receiver) were being turned into catchable targets: completion rate 66.9% vs 64.3% real.
- Penalty yards on plays (e.g. pass interference) were missing, so the sim needed extra real yards to score.
- Plays were drawn from wide field-position bands (e.g. 11-20 yard line), cutting off touchdowns
  (an 11-yard TD copied to the 18 became an 11-yard gain). Bands are now 1-2 yards wide near the goal
  line, with fallbacks by down and distance. Goal-line TD rate per snap now 41.9% (real 41.0%).
Average simulated team now: 20.7 completions (real 20.6), 227 pass yds (225), 118 rush yds (118), 21.4 pts (23.0).

Fast backtest (335 games), vs previous version: QB pass yds over/under 45/55 -> 49.8/50.1; targets +2 pts
better vs recent average at every position; WR rec yds +4.3% -> +5.3%; RB rush yds +2.2% -> +3.6%;
QB rush yds -4.9% -> -1.9%. Game level: margin 10.07 -> 10.13, winners 65.3% -> 62.9% (within noise; watch).

Median corrections kept only where fitting on one season balanced the other in both directions:
QB rush yds x0.88, RB rush yds x0.94. Others (completions, TE rec yds, etc.) flipped direction between
seasons, so no correction.

Over/under chance calibration at sportsbook-style half-point lines: the raw simulation is too confident
(model 57% over -> actual 52%). logit(p_true) = a + b*logit(p_model): yards a=-0.061 b=0.724,
counts a=-0.110 b=0.808; nearly identical when fit on either season, improves the other season both ways.

## Full backtest of the current model (Dec 7 evening, 500 sims/game)
Team points 7.402, margin 10.073, total 10.321 (Vegas 10.213), Brier 0.221, winners 64.4% (Vegas 65.6%);
80% ranges 80-83%. The fast-mode dip (winners 62.9%) was simulation noise.
Players vs recent average: QB pass yds +12.3%, cmp +13.5%, QB rush yds -2.5%, RB carries +6.6%,
RB rush yds +3.6%, WR rec yds +5.4%, TE rec yds +4.5%, WR/TE targets +4.9%/+5.2%.

## Red-zone roles and the touchdown fix (Dec 7 evening)

- Red-zone roles: carries inside the 10 and targets inside the 15 use each player's share near the goal
  line, blended toward his overall share (8 carries / 10 targets of blending).
- Touchdown fix: plays are drawn from field-position bands; a real TD recorded from the 12 and copied to
  the 13 used to fall a yard short. A real touchdown now stays a touchdown anywhere in its band.
  Per-snap TD rates: inside 5 39.6% (real 41.0%), 6-10 21.4% (19.6%), 11-20 10.2% (9.2%).
  Offensive TDs per team 2.19 -> 2.43 (real 2.43); drives per team 10.71 (real 10.72); points 22.0 (23.0).

Fast backtest (335 games) vs previous: total MAE 10.389 -> 10.183 (Vegas 10.213), team points 7.493 -> 7.401,
margin 10.129 -> 10.085, Brier 0.221 -> 0.224, winners 62.9% -> 63.5%.
Players vs recent average: RB rush TD -7.8% -> +0.3%; RB predicted anytime TD 28.9% -> 25.0% (actual 23.6%);
WR rec yds +5.3% -> +5.9%; TE rec yds +4.3% -> +4.7%; RB rec yds +4.7% -> +5.3%; WR rec TD +3.0% -> -0.7%;
QB pass TD +7.9% -> +7.1%; QB INT +2.7% -> +1.2%. Anytime-TD Brier 0.1316 -> 0.1309. Kept.

Refits on this version (each kept only if it improved the other season in both directions):
- TD shifts: RB correction retired (fixed structurally); WR -0.17; QB 2+ pass TD -0.15.
- Median corrections: QB completions x0.97 (new), QB rush yds x0.86, RB rush yds x0.95.
  QB completions now 49.2/50.8 over/under. Still off: RB rec yds 45/51, TE rec yds 52/45 (corrections flip).
- Over/under calibration: yards a=-0.043 b=0.706, counts a=-0.026 b=0.821 (raw 60% yardage ~= 56% real).

## Game-to-game role variation (Dec 8) — KEPT, ROLE_K = 6

Problem: RB and TE receiving-yard medians leaned under (RB 43.5% over / 51.9% under) even though the
average yards matched reality. Real usage swings more from game to game than the sim allowed, so real
outcomes are more extreme (more zero games and more big games).
Change: at the start of each simulated game every player's carry and target share gets a random
multiplier from a Gamma(6, 1/6) distribution (mean 1, about ±40%), then the shares are renormalized.
Red-zone shares get the same multiplier. Also in this run: interceptions caught in the end zone are
now touchbacks at the 20 (previously placed at a wrong spot).

Fast backtest, 335 games, vs the fast red-zone baseline (fe):
- Median over/under (snap-based "played"): RB rec yds 43.5/51.9 -> 45.2/49.1; TE rec yds 44.2/47.3 -> 46.8/45.0;
  WR rec yds 45.0/49.1 -> 46.6/46.8; RB rush yds 48.4/51.4 -> 49.6/50.4; QB pass yds 50.7/48.7 -> 49.9/49.9.
- Prop probabilities are honest without as much correction: calibration slope counts 0.82 -> 0.96,
  yards 0.70 -> 0.77; raw Brier counts 0.2192 -> 0.2180, yards 0.2413 -> 0.2396.
- 80% ranges: RB carries 70.7% -> 76.7%, RB rec yds 81.3% -> 84.5%, WR targets 78.6% -> 85.0% (counts now slightly wide).
- Player MAE essentially unchanged (RB rec yds 9.57 -> 9.64, WR rec yds 21.63 -> 21.67, TE 14.63 -> 14.64).
- Anytime-TD Brier unchanged (0.1309); QB 2+ pass TD Brier 0.2356 -> 0.2371.
- Game level: total MAE 10.183 -> 10.347, margin 10.085 -> 10.125, Brier 0.224 -> 0.222, winners 63.5% -> 64.7%.
  Mixed and within fast-mode noise; the end-zone interception fix is also in this run.
Refits (both-seasons rule): median corrections now fit on snap-based grading (the old fitting script still used
"touched the ball"): QB cmp x0.96, QB rush yds x0.81, RB rush yds x0.94, and new RB rec yds x0.95. With them every
yardage median is within 2 points of 50/50 (RB rec yds 48.2/48.4, RB rush 50.0/50.0, QB rush 49.9/49.8, TE rec yds
46.8/45.0, WR rec yds 46.6/46.8); count stats show 10-25% landing exactly on the median, which half-point lines handle; over/under calibration yards a=0.002 b=0.769, counts a=-0.024 b=0.960; TD shifts WR -0.17,
QB 2+ pass TD -0.15 (unchanged). Saved in results/backtest_v12_fast_rolevar.

## Coaching logic audit (Dec 8)

Method: 900 simulated Week 14 games (60 per matchup) with play logs, compared with every real 2023-2025
decision in the same situation (score before the snap, time left, down, distance, field position).

1. Two-point tries. Old rule: 4% of all TDs at random plus a fixed 4th-quarter chart, so the sim went for 2
   after the first TD of a game about 13 times as often as real teams (real: 2 of 608 first TDs, 0.3%).
   New: a table of real 2-point rates by game time (1st half, 3rd qtr, 4th >10 min, 10-5 min, <5 min/OT) and
   margin after the TD, built from the 4 prior seasons with shrinkage. Result: 9.9% of TDs (real 9.4%); first-half
   tries about one every 20 games (real about one every 18).
2. Late-game play calling. Time buckets were 1st half / end of either half / 3rd qtr + 4th until 5:00 / last 5 min,
   and score buckets lumped down 3 through up 3. A team up 10 with 8 minutes left called plays like the 3rd quarter.
   New buckets: 1st half; last 2 min of 1st half; 3rd qtr + 4th >10 min; 4th 10-5; 5-2; last 2 min. Score: <=-17,
   -16..-9, -8..-4, -3..-1, tied, 1..3, 4..8, 9..16, 17+. Sparse late-game cells now borrow from the same
   score/time situation (adjusted for distance) instead of the all-game pass rate.
   Pass rate, 4th quarter, real vs sim (old -> new): up 9+ 2-5 min 18% (44% -> 19%); up 9+ 5-10 min 33% (50% -> 34%);
   up 1-8 2-5 min 34% (49% -> 35%); up 9+ last 2 min 3% (18% -> 4%). Trailing teams within 3-9 points of real.
3. Kneel-downs. Old rule kneeled whenever the clock could run out with no opposing timeouts (91-98% of snaps when
   leading in the last 2 min; real 49-65%). Now timeouts are tracked: 3 per half (2 in OT), with each team's
   timeouts at the two-minute warning drawn from a realistic spread (35% three, 35% two, 20% one, 10% none); a team
   down 17+ is treated as having stopped using them. Kneel share up 1-8 last 2 min 51% (real 49%), up 9+ 66% (65%).
   Timeouts do not stop the clock on ordinary plays, because the real time-between-snaps tables already include
   them (adding them explicitly gave ~3 extra 4th-quarter snaps per team). Snaps per team-game 62.5 (real 62.5).
   End-of-first-half kneel now requires being at your own 30 or deeper: 5.5% of last-2-minute snaps (real 3.7%).
4. Fourth downs. Sparse cells of the go/punt/FG table now borrow from normal game situations instead of an
   all-situation average that included late desperation. Go rate in normal game states now within 0-6 points of
   real in every zone and distance (4th-and-7+ in FG range 6% -> 2%, real 1%; 4th-and-1 in FG range 78% -> 87%, real 88%).

Fast backtest after the coaching fixes (335 games, role variation on), vs the role-variation run before them:
team points MAE 7.363 (fast red-zone baseline 7.401), margin 10.125 -> 10.020, total 10.347 -> 10.305 (Vegas 10.213),
Brier 0.222 -> 0.222, winners 64.7% -> 65.0% (Vegas 65.6%); 80% ranges 79-84%. Player MAE within about 1% of before
(QB pass yds 61.45 -> 61.69, RB rec yds 9.64 -> 9.70, WR rec yds 21.67 -> 21.77). Anytime-TD Brier 0.1309 -> 0.1305.
QB pass attempts leaned under (44.6/52.2) after the change; the refit adds a QB pass-attempt median correction.
Refits (both-seasons rule): median corrections QB cmp x0.95, QB pass att x0.97 (new), QB rush yds x0.80,
RB rush yds x0.93, RB rec yds x0.91; over/under calibration yards a=-0.002 b=0.770, counts a=-0.080 b=0.963;
TD shifts WR -0.15, QB 2+ pass TD -0.10. Saved in results/backtest_v13_fast_coaching.

## 10,000 sims and tighter calibration (Dec 8)

- Weekly runs, matchup and run_week now default to 10,000 simulated games (was 3,000). Same model, two runs:
  win chances moved by up to 1.5 points between 3,000-sim runs; 10,000 roughly halves that noise.
- The "median game" (play-by-play, SimCast) was picked only from the first 250 games because only those kept
  logs. Each game now has its own seed; the median game is picked from all 10,000 and replayed with its log
  (the replay is checked to reproduce the same final score).
- Score calibration: the last two calibration steps now use 2,000 games (was 400). Recalibrating one game with
  three seeds moved team strength by about 1 point at 400 and 0.3-0.5 points at 2,000. Rerunning Week 14 moved
  team scores by up to 1 point and win chances by up to 4.6 points (PIT@JAX 61.6% -> 57.0%), i.e. the old
  calibration left some games up to a point off their projected scores. Backtests keep 400 (GRID_CAL_FINAL) so
  they stay comparable and fast.
- SimCast live win / prop chances: 1,000 sims from every snap recommended (was 400).

## Gap tests and fixes (Dec 8, afternoon)

4. Weather. The forecast service is blocked from the build workspace, so the code was tested with realistic fake
   responses: game-window averaging, freezing temperatures turning rain off, URL and date all correct. Bug fixed:
   a response without the precipitation field discarded the wind too. Effect on MIN@NE (score model): calm 36.3
   total, 15 mph 33.6, 22 mph 31.0, rain certain 30.5, 22 mph + rain 25.2. The weekly report now records which
   weather each game used ("dome", the forecast, an override, or average conditions).
5. Midweek injury rerun. Data download works; tested overrides on MIN@NE (Jefferson out, Addison questionable-ok,
   Maye starting, 18 mph / 50% rain): Jefferson's 12.7 targets went to Hockenson 5.3->8.8, Felton 3.7->6.6,
   Addison 2.6->4.6; Maye took all NE passing. Bugs fixed: a single-game rerun (--games) rewrote the report files
   with only that game (now merges into the week); the slate showed the schedule's QB instead of the override and
   the weather label said "override or recorded conditions" instead of the numbers.
6. Rare plays (real 2023-25 rates): onside kicks (by margin and time, 7% recovered) 0.20/game (real 0.18);
   spikes 0.24/game (0.27); last snap of a half from 41-70 yards out now follows the real mix (long FG try from
   41-48 in the 2nd quarter about 60%, kneel from your own 30-40 about 75%, otherwise a heave: 1.7% TD, 9.7% INT,
   35% caught short). The two-minute offense already matched once scrambles count as passes on both sides and
   spikes are left out (the earlier "over-passing" was a measuring error).
7. Weak stats. 80% ranges for counts are not too wide: integer stats often land exactly on a range end; splitting
   those fairly gives 72-79% inside for every stat (slightly narrow). QB rushing yards ran high for every type of
   QB (pocket 12.5 sim vs 9.9 real); kneel-downs now count as QB carries for -1 yard as in real stats (0.8 per
   team-game). Interceptions run 6% high and receiver TDs 13% high (the TD correction already lowers receiver TD
   chances); both are mostly luck and stay near the recent-average baseline.
8. Defensive players (new): tackles (solo + assisted), sacks and interceptions. Each defender's rate per unit of
   defensive snap share (last 10 games, half-life 4, shrunk toward his position group) times his recent snap share;
   inactive / injured / IR players removed. Each simulated game's opponent runs, completions and sacks set team
   tackles; the sim's sacks and interceptions are split among defenders. Tested on the 335 backtest games (12,459
   defender-games, everyone who took a defensive snap) vs each defender's recent average: tackles +4.6% better
   (DL +6.9, LB +2.9, DB +4.7), sacks +9.5%, interceptions +9.5%. Projections run ~18% below the mean because some
   share goes to depth players who end up not playing, but scaling them up made errors worse (skewed stats), so no
   scaling. Tackle over/under chances are raw (not yet calibrated against real lines).
10. Team 2-point tendency (new): actual vs expected 2-point tries per team (expected from the league table at that
   game time and margin), shrunk with 3 expected tries, as a log-odds shift (at most about +/-0.3 this season;
   DAL, CAR, GB lean to going for 2; ARI, DET, TEN to kicking).

Two bugs found while validating (Dec 8 evening):
- Shared random streams: every game's calibration used the same seed, and (since the per-game seeds) every game's
  sims started from the same seeds too, so calibration error repeated in every game instead of averaging out.
  One run showed simulated scores off target by home +0.50 / away -0.31 on average across all 335 games
  (winners picked dropped to 62%). Each game now gets its own streams derived from the matchup: home -0.05 /
  away +0.01. This also affected weekly runs (all games nudged the same way).
- Grading: the backtest's "actual" stats skipped kneel-downs and spikes, but official stats (what books settle on)
  count kneels as QB rushes and spikes as passes. The grader now uses official stats; stored backtests regraded.
  (So kneels were not the cause of the QB rushing over-projection; the median correction handles it.)

Fast backtest with all of today's changes and both fixes (335 games), vs the coaching run: team points 7.363 -> 7.403,
margin 10.020 -> 10.067, total 10.305 -> 10.253 (Vegas 10.213), Brier 0.222 -> 0.222, winners 65.0% -> 65.0%
(Vegas 65.6%). Player MAE within ~1%; QB rush yds vs recent average -4.4% -> -2.7% on official stats.
Refits (both-seasons rule, official stats): medians QB carries x0.80, QB cmp x0.95, QB pass att x0.97,
QB rush yds x0.80, RB rush yds x0.93, RB rec yds x0.92 (every QB stat now within 2 points of 50/50);
over/under calibration yards a=0.014 b=0.758, counts a=-0.049 b=0.952; TD shift WR -0.14 (QB 2+ pass TD
correction retired). Saved in results/backtest_v14_fast_gaps.

## Dec 8: 2024 holdout vs 2025-26 under identical settings
Settings: fast mode (250 sims), expected-QB mode (most recent starter unless Out/Doubtful/IR; wrong in 15% of 2024 team-games), Q2 kneel fix.
Files: results/holdout_2024, results/backtest_v15_fast_expectedqb.

| | 2024 holdout sim / Vegas | 2025-26 dev sim / Vegas |
|---|---|---|
| Margin MAE | 9.61 / 9.29 (gap 0.32) | 10.22 / 9.66 (gap 0.56) |
| Total MAE | 10.11 / 9.78 (gap 0.32) | 10.29 / 10.21 (gap 0.08) |
| Win Brier | 0.193 / 0.188 | 0.227 / 0.212 |
| Winners | 75.0% / 75.5% | 63.8% / 65.6% |
| TD Brier (sim vs recent rate) | 0.135 vs 0.151 | 0.131 vs 0.150 |

No sign the tuning overfit 2025-26: the holdout is as close to Vegas as the development seasons, or closer. Expected-QB mode costs the dev seasons about 0.15 of margin MAE and turns the QB player edge from about 14% into 2-4% (the old edge depended largely on knowing the actual starter).
Medians: QB cmp goes over the median 59.5% of the time in 2024 (raw, without the 0.95 fix: 50/43), so the QB passing fixes look specific to 2025-26. In 2025-26, players overall land under the median slightly more often than over (42/47), and props there run about 3 points below their predicted probability, which suggests the scoring and volume environment drifted lower that season. In 2024 props match the frozen calibration.

## Dec 8: Gridiron vs real sportsbook lines (V3 FROZEN_WEEK, 2026 weeks 5-13)
72k of 79k V3 lines matched to the v15 backtest (250 sims, 19 quantiles, expected QB). Players who didn't play are voided.
- Main-line side from the median: 50.3% (V3 52.1%). Confident picks (60%+) were no better: 51.0%.
- Brier where both sides were posted: Gridiron 0.2614 raw / 0.2555 with frozen calibration, V3 0.2446, book no-vig 0.2450. The best blend gives Gridiron only 10% weight (0.2449).
- Overconfident: when Gridiron disagrees with the book, the result lands between the two. Its tails are too thin (long-odds alt overs lose most: receptions alts -23% ROI).
- When Gridiron and the book favor different sides of a main line, Gridiron is right 50.6% of the time.
- Paper betting at a 5% edge: -7.7% ROI overall. Exceptions: Anytime TD YES +22.5% (477 bets, lumpy) and passing-yards alts +9.8%.
- V3's own 5% edges: +8.7% (1066 bets). Gridiron and V3 both at 5% or more: +12.8% (431 bets).
Lesson: the synthetic-line prop calibration couldn't see this, because those lines were set at Gridiron's own median.

## Dec 8 (later): player-prop fixes, graded against the real lines
Diagnosis on the baseline:
- Gridiron's main-line median error was 3-8% worse than the book line's.
- On receivers, Gridiron's disagreements with the book carried no information (slope -0.02).
- Target share was the weak link. Gridiron's shares were worse than a plain average of the player's target share in the games he played.

Changes:
1. USE_SWP / USE_SWP_RUSH (forecast.usage): target and carry share is now the share in games the player was on the field (snap counts or a touch), with a half-life of 8 games and K=0.5 toward the old share. Target error fell 4.5% (2026) and 4.1% (2024 holdout); carry error fell 8.4% and 2.5%.
2. PULL_QB (sim): starters are benched in 4th-quarter blowouts at real 2023-25 rates. With a 21-27 point margin and under 7 minutes left, the backup throws 26% of passes.
3. Per-game swings: GAME_PACE_SD 0.04, GAME_PASS_SD 0.15, EFF_SD 0.08. EFF_SD 0.13 was tested and was worse, so it was reverted.
4. median_fix: dropped QB|cmp and QB|pass_att. They over-corrected in both the 2024 holdout and against the real lines.
5. prop_calibration refit on real lines: yards b 0.86, counts b 0.92.
6. Backtest stores each player's exact sim distribution ("dist").

Results (2026 weeks 5-13 vs V3 frozen lines; baseline -> new):
- Main-line side: 50.4% -> 52.5%.
- 5%+ edges: -7.7% -> about 0% ROI. 10%+ edges: -3.1% -> +1.8 to +3.2%; main lines +4.6%.
- Brier both-sides: 0.2620 -> 0.2529 (book 0.2450). Anytime TD Brier 0.1770 is now level with or better than the book (0.1773).
- Receivers' disagreement slope: -0.02 -> +0.21, so it now carries information.
- 2024 holdout: player edges up (WR targets 5.7% -> 8.9%, WR rec yds 6.0% -> 8.2%). Game-level difference is within 250-sim noise (mean |dp| 0.043, matching what pure noise would give).

Edge tests:
- Anytime TD edges: not proven. The 5%+ filter went +46% in weeks 5-9 but -12% in weeks 10-13, and backing every TD YES was +7% anyway.
- Passing yards: noise. The halves went -19% then +54%; main lines alone +2% / +11%.
- Track both in the forward ledger.

Remaining gap to the book: rushing yards (worst; 8-13-carry committee backs), QB volume (its disagreements carry no information) and receptions.

## Dec 8 (evening): items 1-5
1. Rushing. Recent snap or carry trends add nothing over share-when-playing (week split: 3.24 -> 3.24, 3.33 -> 3.34). Sim YPC differences are about 60% informative, and shrinking them doesn't lower MAE. Level bias (sim YPC 4.51 vs actual 4.23) is already handled by RB|rush_yds 0.93. No model change.
2. QB/team volume. Sim pass attempts already beat the team average (MAE 5.98 vs 6.35). Team PROE, last-3 games, spread and an in-season drift intercept each gain under 0.5% or fail the split. Sim pass rate picks up about 30% of a team's PROE, and the residual slope is about 0, so that's right. Change: wider per-game volume swings (GAME_PACE_SD 0.07, GAME_PASS_SD 0.25). QB 80% coverage went 0.70 -> 0.72 in the 2024 holdout.
3. Catch rate. A blend of sim, own shrunk catch rate and aDOT is about 1% better in the split (0.1587 -> 0.1571, 0.1599 -> 0.1584). Not built: the sim draws completion and yards together from templates, so it needs a separate catch tilt (future).
4. Tails. The data contradicted the low-volume-spike idea: the upper tails were fine. Receivers' LOWER tails were too fat (WR targets: only 12% of results landed in the sim's bottom 20%). Fix: ROLE_K_T = 12 for targets (carries stay at 6). 2024 holdout WR rec bottom-20% went 0.153 -> 0.187 and mid-50% 0.563 -> 0.510; WR rec_yds and TE moved toward ideal too.
5. scripts/run_week.py --changed: refreshes data, fingerprints each game's lineup (QB, usage shares, overrides), reruns only changed games, and prints what changed ("NE lost X (targets)", "QB changed"...).
- prop_calibration: yards a 0.0137, b 0.8317 (helped both week splits); counts left uncalibrated (mixed).
- Real lines, s3 vs s1: about even. Side 51.8% vs 52.5%, 10%+ edges +3.5% vs +3.2% (main +4.3% vs +3.4%), Brier 0.2548 vs 0.2539. Within 250-sim noise.
- Read: projections are near what our data supports. The rest of the book's edge is information we don't have (news, depth charts, routes run).

## Dec 8 (night): routes run, free data check
- nflverse pbp_participation (every play's 11 offensive players) exists for 2024 and 2025. 2026 returns 404; it's usually posted after the season. FTN charting 2026 exists but has no player-level data. Free 2026 routes appear only as season totals on public sites (NGS via articles, SumerSports). No free per-game feed found.
- Tested with actual team totals, fit one season / test the other:
  - Targets: routes x TPRR alone ties share-when-playing (1.483 vs 1.476). A recent route-share trend blend is 1.3-1.4% better. A recent SNAP-share trend (free) gets 1.0-1.2%; adding routes on top gets only +0.1-0.2%.
  - RB carries: run-snap trend 1.8-1.9%; free snap trend 1.1-1.3%.
- Added USE_SNAP_TREND: share x clip(snap share HL2 / snap share HL8, 0.5, 1.6). In-model check, targets/carries MAE: 2024 1.435 -> 1.424 / 3.093 -> 3.082; 2025 1.428 -> 1.417 / 2.860 -> 2.848; 2026 1.422 -> 1.420 / 3.248 -> 3.209.
- Real lines (s3 -> s4): Brier both-sides 0.2550 -> 0.2538; better in every market but receiving yards (flat). Anytime TD 0.1749 and pass attempts 0.2501 now beat the book's no-vig (0.1767 / 0.2504). ROI moves are within noise.
- Verdict: paid routes data would add about 0.2% on targets and 0.6% on carries beyond free snaps. Not worth buying.
- Man/zone test (2024-25 participation, coverage on each play): receiver targets/yards per route split vs man and vs zone, applied to the opponent's man rate. Targets 1.5474 -> 1.5462 (2024), 1.4961 -> 1.4980 (2025). Rec yds slightly worse both years. Even with HINDSIGHT of the game's actual coverage mix there was no gain. Dropped.
- Substack sheet: Drive revision history isn't visible to us (viewer). Season-to-date route totals equal what the 2024-25 test showed: season routes x TPRR tied the current method. Not added.

## Dec 8 (late): 500-sim backtest, everything on (v16)
Files: results/backtest_v16_500 (2025-26, 335 games), results/holdout_2024_v16_500 (208).
Bug fixed: PULL_QB used secs_left before it was set on some first snaps. Now uses clock. One game had crashed and was rerun.
2025-26 vs v15 fast:
- Margin MAE 10.28 (10.22), total 10.26 (10.29), Brier 0.229 (0.227), winners 61.6% (63.8%). Game level unchanged within noise.
- Players improved everywhere: WR targets edge 3.8% -> 7.5%, TE targets 2.7% -> 8.0%, RB carries 6.3% -> 8.8%, WR rec yds 5.4% -> 7.1%. QB 80% coverage 0.70 -> 0.73.
2024 holdout vs the original holdout:
- Margin 9.53 (9.61), total 9.93 (10.11), winners 76.0% (75.0%; Vegas 75.5%).
- WR targets edge 5.7% -> 9.7%, WR rec yds 6.0% -> 8.7%, TE rec 10.9% -> 12.4%. TD Brier 0.1316 vs recent rate 0.1488.
Real lines (2026 wk5-13, with the yards calibration):
- Brier both-sides 0.2513 (book 0.2450). Beats the book on anytime TD, pass attempts and completions.
- Main-line side 51.8%, the same for overs and unders. Rushing unders 55.1%, overs 47.4%.
- ROI at 10%+ edges: 0.0% overall, main +3.1%. At 15%+: main +11.0% on 825 bets, but split by half +6.5% / -1.4%, so unproven.

## Dec 8 (night): opponent/own injuries + early-line tools
Injury test (v16 500-sim residuals, 2024-26, 1,086 team-games). Missing starters = Out/Doubtful players x last-4-game snap share x availability.
- Opponent CB/S/LB/EDGE/DL out: inconsistent sign across seasons for receiving and passing. Points mixed. Dropped.
- OWN offensive line out, leave-one-season-out:
  - Rush yards about -9% per full-time starter. Improved all 3 held-out seasons; in games with a starter out: 44.9 -> 43.1, 40.6 -> 40.2, 41.8 -> 39.8.
  - Receiving -5%: residuals improved, but real lines were flat. Passing -5%: worse vs real lines (0.2542 -> 0.2564), the books already price it.
- Kept: USE_OL_INJ, rush yards only (OL_RUSH_PER 0.09, floor 0.70). Applied in summarize() to player and team rush yards in every sim. Gamebook replays stay unscaled.
New gridiron/odds.py:
- snap: The Odds API snapshot. Key from data/odds_api_key.txt or ODDS_API_KEY; file is git-ignored.
- import-csv: V3 export.
- edges: freezes picks against a snapshot. Median-priced book, one per player/stat/side.
- clv: price taken vs closing no-vig, plus line movement vs the same book.
Tested end to end with V3 week-13 lines as the snapshot (mechanics only).
Why it matters: V3 lines are captured a median 1.1 h before kickoff (near-closing, the sharpest test).

## Dec 8 (late night): weekly ledger + expected-QB fix
- expected_qb: QBs only (the old rule picked WR Jordyn Tyson for NO). A regular starter coming back from injury is picked once he's off the Out/Doubtful/IR list. Misses across 2024-26: 128 -> 124.
- Week 13 graded at 10k sims:
  - Games: winners 9/14 (Vegas 8). Margin miss 10.4 (Vegas 9.5).
  - Props: one main line per player, sides 239-229. Calls at 70%+ went 28-18. Main-line 15%+ edges 41-32 (+6.9%).
  - DAL@SEA: SEA by 26+ in 4.8% of sims. In SEA-by-20+ sims, Prescott <=193 45%, 2+ INT 43%.
- Bug noted: summarize() P arrays pad absent games at the END. They're fine for single-player marginals but NOT aligned across players or with team stats. Use fc['games'] for joint questions.
- scripts/ledger_week.py: early / final --slate thu|sun|mon / grade / summary.
  - RULES.json is frozen on first run. Official card = main lines + ATD; shadow card = alt lines.
  - Writes predictions/ledger/picks.csv and games.csv.
- odds.py: --slate filter; clv accepts several labels joined with '+'.
- Mac package: Gridiron_update_Dec8_ledger.zip. Code only; no .gitignore, so it won't overwrite the user's.


## Dec 9: E1 depth charts (research/e1_depth_charts.py, results/e1_depth_charts.json)
Features per RB/WR/TE from the latest chart before the game date: starter (RB1, TE1, WR1-3), backup, unlisted,
promoted / demoted vs a week earlier. Share multiplier exp(b . x), renormalized per team (team totals unchanged);
b from a Poisson fit with offset log(sim mean) on the v16 backtests.
- Daily-chart seasons (2025, 2026): fit 2025 -> test 2026 targets MAE 1.5715 -> 1.5695, carries 1.0069 -> 0.9952
  (played only: -0.19% / -0.63%); fit 2026 -> test 2025 targets -0.03%, carries -0.49%.
- The 2024 weekly chart (NFL format, different starter semantics) disagrees (worse when used); not the live feed, so it is
  left out: the feature applies only where a daily chart exists.
- Usage the model never projected (<0.25): 3.3% of targets, 4.1% of carries; chart starters among them are rare
  (26 target cases, 164 carry cases at ~1.3 carries), so most of that is out of reach for any depth-chart rule.
- Real 2026 lines (fit on 2025 only, dists scaled by the share ratio, played + both sides posted, n=6,908):
  Brier receptions 0.24463 -> 0.24379, rec yds 0.26045 -> 0.25957, rush yds 0.26444 -> 0.26367 (book 0.24934 overall);
  main-line side 51.57% -> 51.88%. Team-week bootstrap: 96.7% of resamples better (95% CI -0.0019 to +0.00004).
- Kept: USE_DEPTH, coefficients fit on 2025+2026 (data/depth_coef.json): targets starter -0.06, backup -0.02,
  unlisted -0.38, promoted +0.14, demoted -0.16; carries starter -0.01, backup -0.03, unlisted -0.47, promoted +0.16,
  demoted -0.47. Depth-chart role changes (RB/WR/TE listed / starting) are now part of the automatic rerun trigger.

## Dec 9: E2 rushing (research/e2_rushing.py, results/e2_rushing.json)
Player rushing-yards MAE (played; RB3+ = 3+ projected carries), multiplier exp(b . x) on the sim mean, fit one season / test the others.
- Box (def_box, off_box): fit 2024 -> 2025 +0.30%, 2026 -0.33%; fit 2025 -> 2024 -0.09%, 2026 +0.26%; fit 2026 -> 2024 -0.26%, 2025 +0.95%. Rejected.
- Gaps (gap_def, gap_int): all within +/-0.25%, gap_int coefficient sign unstable. Rejected.
- Rusher (PFR ybc, yac): coefficients +0.17..+0.35 / +0.11..+0.16 every fit; RB3+ MAE fit 2024 -> 2025 +0.71%, 2026 -0.94%;
  fit 2025 -> 2024 -1.41%, 2026 -0.77%; fit 2026 -> 2024 -1.76%, 2025 +0.13%.
- Real 2026 rushing lines (played, both sides, n=1,984): rusher fit 2025 Brier 0.26444 -> 0.26380 (66% of resamples better),
  fit 2024 -> 0.26475, fit 2024+25 -> 0.26393 (59%); all-features 0.26436; box 0.26438. Book 0.24971.
- Verdict: nothing kept. The rushing gap to the book is not explained by box count, gaps or contact yards at the game level.

## Dec 9: E3 pass pressure (research/e3_pressure.py, results/e3_pressure.json)
Features (prior 17 games, shrunk with 150 dropbacks): offense pressure rate allowed, defense pressure rate generated, their
product, defense blitz rate (all minus league). QB games 1,009 (played starters with 10+ projected attempts).
- QB pass yds MAE: fit 2024 -> 2025 +0.94%, 2026 +0.26%; fit 2025 -> 2024 +0.62%, 2026 +1.10%; fit 2026 -> 2024 +1.54%.
  Completions, attempts and INTs: same picture (one small gain out of 12 tests, cmp fit 2026 -> 2025 -0.57%).
- Sacks (all team-games, weeks 5+): versus a Poisson base fitted on each side's prior sack rate, adding pressure is flat
  or worse in all 6 tests (e.g. fit 2025 -> 2026 MAE 1.3829 -> 1.3862). A first crude base (product of rates, unfitted)
  had made pressure look 2% better; that was the base's misfit, not pressure.
- Verdict: rejected. Lead for later: fitted weights on prior sack rates are small (offense ~0.2, defense ~0.1, log scale).

## Dec 9: E4 / E4b receiver efficiency and targeted-route profiles (research/e4_receivers.py, results/e4_receivers.json)
7,335 played receiver-games (1+ projected target). Features from the prior 17 games (route profiles from earlier seasons only).
- Season splits on totals (rec, rec_yds): mostly within +/-0.5%, signs unstable for drops/route sets.
- Actual targets held fixed: catch log loss per target, eff set (cr_oe +0.33..+0.54, aDOT -0.13..-0.21) better in all 6 tests
  (e.g. 2025 0.6225 -> 0.6210); catchable share (+0.64..+0.74) 6/6; route profiles 5/6, smaller; yards per target: no
  consistent gain.
- Real 2026 receptions lines (fit 2025; receptions rebuilt as simulated targets x Binomial(catch rate) for BOTH base and
  adjusted; scaling count distributions directly doesn't move half-point lines): all played rows n=11,917 Brier
  0.15836 -> 0.15900 (worse in 97% of resamples), main-line side 53.27% -> 52.81%; fit 2024+25 similar.
- Verdict: rejected. Lesson: per-target backtest gains need the real-line check; here the books already price it.

## Dec 9: E5 kicking (research/e5_kicking.py, results/e5_kicking.json)
Baseline: league make curve by distance from the prior three seasons (as the sim). Logistic shifts fit on one season, tested on
each other season 2022-26 (20 pairs), log loss per kick (FG ~1,100 a season, XP ~1,250).
- Kicker skill (10 x makes over curve on his previous 60 kicks / (n + 40)): FG better in 19/20 (coef 0.35-0.88), XP 18/20.
- Wind (mph above 5 x distance / 40, schedule wind) + cold (below 40 F): FG 7/20, XP 4/20. Rejected.
- Kept: USE_KICKER; pooled 2022-26 coefficients FG 0.634, XP 1.165 (data/kicker_coef.json). 2026 week 14 FG shifts range
  -0.31 (SF) to +0.25 (LV) logits (sd 0.14), i.e. a 45-yarder at ~0.82 league becomes ~0.77 to ~0.85.

## Dec 9: E6 travel and venue (research/e6_travel.py, results/e6_travel.json)
Walk-forward score model (current: + dome/wind/rain + injuries), margin / total / team points MAE:
- current: 2020-24 10.067 / 10.353 / 7.368; 2025-26 9.855 / 10.525 / 7.375
- + tz_shift 10.063 / 10.359 / 7.367; 9.851 / 10.537 / 7.372
- + early_west 10.066 / 10.355; 9.852 / 10.528
- + altitude 10.066 / 10.356; 9.835 / 10.529
- + turf 10.067 / 10.394; 9.855 / 10.535
- + intl 10.065 / 10.366; 9.854 / 10.523
- + all 10.053 / 10.412 / 7.382; 9.825 / 10.557 / 7.376
Verdict: rejected; margin moves of 0.004-0.03 with totals worse are noise on this sample.

## Dec 9: E7 Questionable players (data/questionable_play.json, research/e7_questionable_grade.py)
Who plays (took any snap), Questionable RB/WR/TE, regular seasons 2018-2025, by role (offense snap % previous 4 weeks) x final practice:
  none: DNP .36 / Limited .51 / Full .64; <30%: .38 / .61 / .75; 30-60%: .40 / .69 / .86; 60%+: .55 / .81 / .94.
Old rule: every Questionable player at 80% of his share. New: he plays or sits per sim with those odds (teammates absorb the
work when he sits); his own distribution uses only the sims he plays (props are voided if he doesn't).
A/B (current model, 250 sims, 101 games in 2026 wks 5-13 with a Questionable skill player), real lines, played players:
- v1 practice-only odds: own Brier 0.17121 -> 0.16779 (73%) but main side 52.6% -> 48.7%; teammates 0.16314 -> 0.16359 (19%).
- v2 practice x role: own 0.17121 -> 0.16707 (78%), main side 52.6% -> 52.9%; teammates 0.16314 -> 0.16288 (70%);
  all 0.16391 -> 0.16328 (83%), main side 56.03% -> 56.17%. By market: rec yds 0.16639 -> 0.16519 (92%), ATD 0.16073 ->
  0.15956 (88%), rush yds 0.16151 -> 0.16089 (70%), receptions 0.16160 -> 0.16244 (16%).
Kept (v2).

## Dec 9: E8 first game back (research/e8_return.py, research/e8_return_grade.py, results/e8_return.json)
Returner: RB/WR/TE who missed his team's last 2+ games (no offensive snaps) after a 30%+ snap role. 165 played games in the
v16 backtests: actual/projected targets 1.24 (back after 2-3) and 1.57 (4+), carries 1.21 / 1.70; every season over 1.
Not explained by the Questionable rule alone (unlisted returners 1.15-1.29).
Diagnosis (40 cases, 2026): projected target share 0.108 / carry share 0.111; his share in the games before the absence
0.128 / 0.149; actual 0.153 / 0.148. Dropping the smoothing prior (which counts missed games as zeros) moved it most;
depth chart and snap trend barely mattered.
Fix v2: returner share = his average share in his last 4 games for this team (this season, then last), skipping the
injury-shortened game (snaps < 60% of his usual); no snap-trend penalty.
A/B, 49 2026 games, real lines (played): returners 0.15988 -> 0.14458 (99%), main side 53.2% -> 53.4%; teammates
0.16288 -> 0.16279 (58%), main side 55.3% -> 55.8%; all 0.16254 -> 0.16070 (96%). Returner actual/projected: targets
1.42 -> 1.13, carries 1.35 -> 1.17, rec yds 1.21 -> 0.99, rush yds 1.31 -> 1.13.
2025 A/B (54 games, MAE): returners targets 2.24 -> 2.11, carries 0.85 -> 0.75, rec 1.70 -> 1.66, rec yds 24.7 -> 24.4,
rush yds 3.87 -> 3.49; others within +/-0.7%. Kept.

## Dec 9 (night): v17 full backtest, everything on (results/backtest_v17_fast/score.txt)
Fast mode (250 sims, 250-game calibration), all of today's kept changes on (E1 depth charts, E5 kicker skill, E7
Questionable play-or-sit, E8 returners; E9 inactives has no past data). 543 games (2025-26 dev 335, 2024 holdout 208).
- Dev vs v16 (500 sims): margin 10.296 -> 10.132, win Brier 0.229 -> 0.225, winners 61.7% -> 62.6%, team points 7.428 -> 7.453,
  total 10.285 -> 10.438.
- 2024 holdout, same fast settings with today's flags off vs on: margin 9.776 -> 9.632, Brier 0.204 -> 0.200, winners
  68.8% -> 71.6%, team points 7.168 -> 7.152, total 9.969 -> 9.973. (Against the old 500-sim holdout run the fast run looks
  worse; that gap is fast-mode noise plus pre-today changes, not today's features.) Player MAE in 2024 within ~1% (slightly
  worse for RB carries / TE targets; 2024 has no daily depth charts).
- Real 2026 lines (wks 5-13, played, raw probabilities with the existing median fix), v16 -> v17: all markets Brier
  0.16358 -> 0.16274 (better in 95% of resamples), main-line side 55.62% -> 56.38%. Receiving yards 0.16290 -> 0.16156 (98%),
  side 50.6% -> 52.3%; rushing yards 0.15975 -> 0.15828 (89%), side 51.6% -> 52.7%; receptions 0.15838 -> 0.15766 (84%);
  anytime TD 0.16498 -> 0.16330 (99%). QB passing markets slightly worse (pass yds 0.16835 -> 0.16935, side 51.3% -> 49.7%;
  attempts and completions flat to slightly worse): to watch.
- Median corrections refit: raw RB rushing medians now balanced (0.487/0.463 over/under) and RB rec yds / QB rush still lean
  high, but season fits are unstable. On the real lines the existing corrections beat both none and a 2024-25 refit
  (QB rush Brier 0.14591 vs 0.15038 none; RB rush 0.16471 vs 0.16534), so data/median_fix.json is unchanged.
- Over/under calibration: the current yards calibration still beats a refit on both week splits; counts stay uncalibrated.
  data/prop_calibration.json unchanged.
