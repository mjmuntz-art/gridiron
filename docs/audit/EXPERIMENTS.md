# Experiment registry

One line per experiment: hypothesis, method, result, decision. Full numbers are in
`results/CONTEXT_FEATURES_TEST.md` (same dates). New experiments get added here before they are run, and
their result goes in afterwards, whatever it is.

| Date | Hypothesis | Method | Result | Decision |
|---|---|---|---|---|
| Dec 6 | Prior project's 13 engines beat a league-average baseline | Same 45 games, earlier-week data only | Within noise of the constant (-0.14 pts, CI crosses 0) | Prior engine retired; fresh build |
| Dec 7 | Weather/roof/rest improve the score model | Walk-forward 2018+ | Dome and wind help; cold and rest don't | Kept dome + wind; dropped cold, rest |
| Dec 7 | Injuries by position group matter | Walk-forward | Small, consistent gain | Kept |
| Dec 7 | Rain/snow | Outdoor games 2019-26 | Rain -6.4 pts total; snow ~0 | Kept rain, dropped snow |
| Dec 7 | TD probabilities need recalibration | Fit 2025/test 2026 and reverse | Full recalibration failed the split; RB / QB-rush level shifts passed | Level shifts kept (later retired after structural fixes) |
| Dec 7 | Rushing efficiency tilt per rusher | Backtest vs recent average | RB/QB rush yds worse | Off |
| Dec 7 | Receiving efficiency tilt | Backtest | WR/TE/RB rec yds better | Kept |
| Dec 7 | Run/pass tendencies (PROE) + 4th-down aggressiveness | Backtest | Winners 65.3%, volumes better | Kept |
| Dec 7 | Matchup defense (pass/run split, share allowed by position) | Backtest | Game and most player results worse | Rejected |
| Dec 7 | Narrow goal-line field bands + TD anchor | Backtest | TD rates match real by zone; total MAE 10.39 to 10.18 | Kept |
| Dec 8 | Game-to-game role variation (Gamma k=6) | Backtest + real lines | Medians centred, calibration slope 0.82 to 0.96 | Kept |
| Dec 8 | Coaching logic (2-pt, late calls, kneels, timeouts, 4th downs) | 900 sims vs 2023-25 decisions | Each rate within a few points of real | Kept |
| Dec 8 | Share-when-on-field usage (SWP) | Real lines wk 5-13 + 2024 holdout | Target error -4.5%, carries -8.4% | Kept |
| Dec 8 | Recent snap/carry trends for rushing | Week split | No gain | Rejected |
| Dec 8 | Team PROE / last-3 / spread for QB volume | Split | Under 0.5%, fails split | Rejected |
| Dec 8 | Catch-rate blend (sim + own rate + aDOT) | Split | ~1% better | Not built (needs a separate catch tilt). Roadmap #4 |
| Dec 8 | Tails: low-volume spikes | Coverage of quantiles | Lower tails too fat, not upper | ROLE_K_T = 12 for targets |
| Dec 8 | Paid routes data (routes x TPRR) | Season 2024/25 swap | +0.2% targets over free snap trend | Not worth buying |
| Dec 8 | Snap-share trend (USE_SNAP_TREND) | In-model + real lines | Targets/carries MAE better in all 3 seasons | Kept |
| Dec 8 | Man/zone receiver splits x opponent man rate | 2024-25 participation | No gain even with hindsight | Rejected |
| Dec 8 | Opponent defensive injuries | Residuals 2024-26 | Sign flips across seasons | Rejected |
| Dec 8 | Own OL injuries | Leave-one-season-out | Rush yds -9%/starter, all 3 seasons | Kept (rush only) |
| Dec 9 | Thin-data flag (keep off official card) | Weeks 5-13 paper bets | Flagged -4.4% ROI vs unflagged -0.8% | Kept (flagged card) |
| Dec 9 | **E1** Depth charts (starter/backup/unlisted/promoted/demoted) improve target/carry shares | Poisson fit with offset on v16 backtests; fit one season, test others; then fit 2025 -> graded on real 2026 lines | Daily-chart seasons agree: 2025->2026 targets MAE -0.12% (played -0.19%), carries -1.16% (-0.63%); 2026->2025 small gains. Weekly 2024 file (different source) disagrees. Real 2026 lines (6,908 both-sides, played): Brier 0.26098 -> 0.26014, better in receptions, rec yds and rush yds; main-line side 51.57% -> 51.88%; 96.7% of bootstrap resamples better | **Kept** (USE_DEPTH, coefficients in data/depth_coef.json, fit on 2025+26). Applies only where a daily chart exists |
| Dec 9 | **E2** Box count (defense's box vs runs, box the offense faces), run-gap matchup (offense gap mix x defense yards allowed by gap) and rusher contact yards (PFR yards before / after contact) improve rushing yards | Prior-17-game features, shrunk; Poisson fit with offset on v16 backtests, fit one season / test the other two; then fit 2025 -> real 2026 rushing lines | Box: signs flip between seasons, mixed MAE (+0.96% to -0.33%). Gaps: ~0 (gap interaction sd only 0.04 ypc). Rusher contact yards: consistent positive signs, better in 4 of 6 season tests (-0.7% to -1.8%) but worse on 2025 from both other fits; real 2026 lines Brier 0.26444 -> 0.26380 (fit 2025, better in 66% of resamples) and 0.26475 (fit 2024, worse) | **Rejected** (box, gaps). Rusher contact yards **not proven**: fails the both-directions rule and isn't significant on real lines; left off. Revisit only with more seasons of PFR data |
| Dec 9 | **E3** Pass pressure (offense pressure allowed, defense pressure generated, their product, defense blitz rate; PFR + FTN, prior 17 games, shrunk) improves QB passing yards / completions / attempts / INTs and team sacks | Multiplier on sim means, fit one season / test the other two; sacks: Poisson on real dropbacks vs a fitted base of each side's prior sack rate | QB stats worse in 11 of 12 season tests (pass yds +0.3% to +1.5%). Sacks: an early crude base made pressure look -2% better; against a properly fitted base, pressure is flat to worse in all 6 tests | **Rejected**; no sim change needed. Side note: fitted base weights on prior sack rates are small (offense ~0.2, defense ~0.1 in log terms), so sack rates regress hard to the league; possible check of the sim's QB sack rates later |
| Dec 9 | **E4 / E4b** Receiver efficiency (catch rate over expected for depth, aDOT, YAC; PFR drops; FTN catchable share) and targeted-route profiles (route mix when targeted, catch / yards by route vs league, prior seasons only) improve receptions and receiving yards | Multiplier on sim means, fit one season / test the other two; then with actual targets held fixed (per-target catch log loss, yards per target); then fit 2025 -> real 2026 receptions lines, receptions rebuilt from simulated targets x catch rate for both base and adjusted | Totals: mixed, mostly within +/-0.5%. Per target: catch-rate set (cr_oe +, aDOT -) and catchable share better in all 6 season tests (~0.2% log loss); route profiles 5 of 6, smaller; yards per target nothing reliable. Real 2026 receptions lines: **worse** (Brier 0.15836 -> 0.15900, worse in 97% of resamples; main-line side 53.3% -> 52.8%) | **Rejected**: the backtest per-target gain doesn't survive the real lines (the books already price catch rate, and the sim's receiving tilt already carries most of it). Route profiles rejected with it |
| Dec 9 | **E5** Kicker skill (makes over the league distance curve on his previous 60 kicks, shrunk), wind x distance and cold improve FG / XP make probabilities | Logistic on top of the league curve (prior 3 seasons), fit one season / test each other season 2022-26 (20 pairs), log loss per kick | Skill: FG better in 19/20, XP 18/20 (e.g. 2024 FG 0.3791 -> 0.3771). Wind + cold beyond the curve: FG 7/20, XP 4/20 | **Kept skill** (USE_KICKER, data/kicker_coef.json: FG 0.63, XP 1.17 per skill unit; team's most recent kicker). Wind/cold rejected (schedule wind is coarse). Note: the score calibration still anchors team points, so this mainly changes FG/XP outcomes, kicker scoring and close finishes |
| Dec 9 | **E6** Time-zone shift, early 1 pm ET kickoff for western teams, visitors at Denver altitude, artificial turf, international games improve the score model | Same walk-forward as the weather/injury tests (2020-24 and 2025-26) | All within noise: best single (altitude) margin 9.855 -> 9.835 in 2025-26 but 10.067 -> 10.066 in 2020-24 and totals slightly worse in both; all together margin -0.01/-0.03, total +0.06/+0.03 | **Rejected** (no meaningful gain on ~1,600 games) |
| Dec 9 | CLOCK_SCALE retune after throwaway fix | Snap counts vs real | 1.055 matches real snaps | Kept; recheck after Week 14 |

## Queued (from ROADMAP.md, not yet run)
| ID | Hypothesis | Data | Planned test |
|---|---|---|---|
