# Research roadmap (Dec 9, 2026)

Ranked by: expected predictive value, where the model is weakest against the books, whether the data is live
for 2026, cost to build, and what was already tested. Rule for every item (same as since Dec 7): baseline
first; one feature at a time; fit on one season and test on another (2024 holdout, 2025, 2026); check against
real prop lines where possible; keep it only if it improves both directions; log it in `EXPERIMENTS.md`
either way. Production (`predictions/`, the frozen ledger rules) is never touched by experiments; each
experiment runs behind its own switch, off by default.

Where the model is weakest (from the Dec 8 real-line tests): **rushing yards** (worst; committee backs), **QB
volume**, **receptions**, and **role changes / news**. Gridiron already beats the book's no-vig on anytime TD,
pass attempts and completions.

## Tier 1: live data aimed straight at known weaknesses
1. **Depth charts for roles and availability.** Daily timestamped 2026 depth charts. Hypothesis: depth
   rank and rank changes predict carry/target share and starter changes beyond snap trend, especially for
   thin-data players and committee backs. Test: share MAE and real-line Brier, weeks 5-13 (depth charts exist
   only for 2026, so the split is by week). Cost: low.
2. **Box count, run gaps and run defense for rushing.** FTN 2022-26 box count, NGS 8+ box rate, PFR yards before
   contact, and pbp run direction/gap (every season incl. live 2026: location 99% filled, gap 69%): each offense's
   gap mix x each defense's yards allowed by gap. Hypothesis: the opponent's light/heavy-box rate and the rusher's yards before contact explain some
   of the rushing-yards residual. Test: leave-one-season-out on 2023-26 residuals, then real lines. Cost: low-medium.
3. **Pressure matchup for QB play and sacks.** PFR pressures and FTN rushers/blitzers (2022-26, live).
   Hypothesis: offense pressure-allowed x defense pressure-generated predicts sack rate and QB yards beyond EPA
   ratings. (The Dec 7 "matchup defense" failure used EPA splits; pressure rates are more stable from week to
   week, which is why it's worth one more test.) Cost: medium (needs a sack/pressure tilt in the sim).
4. **Receiver efficiency priors.** NGS separation and YACOE, PFR drops, FTN catchable-target rate.
   Hypothesis: these sharpen catch rate and yards per target (a simple catch-rate blend already showed +1% on
   Dec 8). Needs a catch tilt separate from the yardage tilt in the sim. Cost: medium.
   **4b. Targeted-route profiles (owner, Dec 9: only the routes he was targeted on matter).** Participation
   2023-25 records the route of every targeted receiver, with coverage on most of them. Use it for what happens
   *given a target*: each receiver's route mix when targeted, and catch rate / air yards / YAC by route (and by
   coverage, shrunk to league). This feeds catch rate and yards per target, not who gets the target (target share
   stays with the usage model; the man/zone target test already failed). Limit: no 2026 route data, so profiles
   come from 2023-25 and need shrinkage for role changes and rookies.

## Tier 2: real but smaller or slower
5. **Kicker skill + wind on kicks.** Kicker FG accuracy over expected (shrunk) + wind/cold effect on make
   rates. Cheap; helps FG props and late-game decisions.
6. **Travel, time zones, altitude, international games, surface.** Score-model walk-forward, same method as
   the weather test. Cheap.
7. **Play-design tendencies (PA, screen, RPO, motion, no-huddle).** Team rates from FTN. Test whether they
   explain team pass yards / YPA or player efficiency residuals. Likely small (outcome templates already
   reflect league mixes).
8. **Officiating crews.** Penalty and flag rates by crew with heavy shrinkage; test on penalty yards and
   totals. Expect little; the directive itself warns about overfitting.
9. **Rookie / thin-data priors from the combine and draft slot.** For players with under ~4 games. Feeds the
   thin-data flag logic before it feeds projections.
10. **Longest-play outputs, snaps, returns, pressures/TFL props.** Mostly summarizing what the sim already
    logs. Do when a market needs it.

## Tier 3: architecture (only if Tier 1 finds signal)
11. **Personnel + formation layer in the sim.** Each snap picks offensive personnel and formation from team
    tendencies by situation (2025 participation priors, updated by FTN 2026 backfield/QB alignment), and the
    defense picks personnel, box and shell in response. Outcome templates are then drawn conditioned on box /
    personnel where the sample allows. This is the directive's "22-player configuration". It's a big change,
    so it's justified only if items 2-4 show that these variables move outcomes beyond what we already have.
    Includes "defensive coverage by opposing personnel": real 2023-25 tables exist (e.g. 2025 league: Cover 1
    on 28% of coverage-charted snaps vs 10 personnel, 16% vs 13 personnel).
12. **Coverage-aware passing.** Team coverage tendencies (2025 priors) x QB/receiver splits. The man/zone
    receiver test already failed; revisit only through item 11 and QB-level splits.

## SimCast realism (LAST, after the model work, per owner Dec 9)
The video's formations and defensive looks should come from each team's real tendencies, not a generic table:
- 2025 participation for personnel (MIN: 11 personnel 56%, 12 21%, 21 7%; NE: 11 45%, 21 15%, 12 16%) and
  coverage (MIN D: Cover 2 37%, man 19%; NE D: Cover 1 26%, man 32%).
- FTN 2026 for QB alignment, motion and blitz (MIN O under center 41%; MIN D blitzes 70% of dropbacks vs 32% league).
Presentation only. Scheduled after roadmap items 1-6 are tested.

## Deferred / not planned
Run-concept efficiency (inside zone, power...; paid). Paid data (see `DATA_SOURCES.md`), coordinator profiles (no data source; would be hand-built), tracking-frame
models from the Big Data Bowl (research value, no weekly features to drive them), and halftime / opening-script
effects (low expected value).
