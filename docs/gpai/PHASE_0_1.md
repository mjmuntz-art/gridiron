# Gridiron Player AI — Phase 0.1 research freeze

Status: Phase 0.1 qualified for pinned audit scope; Phase 1 research authorized. Research-only branch. No production model or workflow changes.

## Charter
GPAI must forecast individual performance under the actual pregame circumstances of each game and produce calibrated probabilities of exceeding, falling below, or pushing a verified market line. Primary objectives are statistical accuracy, workload accuracy, full distribution quality and market probability accuracy relative to Gridiron and timestamp-matched no-vig market benchmarks. No guarantee of profitability. New required data/API budget: $0.

Approved architecture: Option D, independent player intelligence plus shared game scenarios and eventual play-level reconciliation, staged through isolated shadow forecasts. Existing Gridiron production remains authoritative. New models require owner approval and prospective qualification before promotion.

## Baseline provenance
- Reference commit: 62518820b87d40e5f84dfda37dd15faf71db95ae.
- First committed Week 14 ledger: 6cf2306cc2c4ab4328e8cd68f106dfcde6a9073e (2026-12-09 19:30:58 UTC).
- Official/flagged classification committed before kickoff: 77db2f5af4cc6d982453768f65dd39062503e88c.
- Frozen card odds capture: 2026-12-09 14:26:01.504445 UTC.
- Audited ledger: 191 picks, 115 official, 76 flagged, no recorded results at reference commit.
- 14 of 15 games complete at reference commit. Early card: winner 9-5; ATS 11-2 with one no selection; totals 4-10. Margin MAE 9.3286 (market 10.4286); total MAE 14.5286 (market 12.8571). Based on recorded game scores, not independent gamebook verification.
- Earliest committed full props report at first ledger commit: generated 19:16:30 UTC, 1,670 prop rows, 49 percentile entries per row. All 189 non-ATD ledger rows match game/player/stat keys, but only 140 match the frozen median exactly; 49 differ. Therefore do not use that report as the exact original distribution for the 14:26 card. It is a separately labeled pregame vintage. P25 is not directly exported (2-point quantile grid); interpolation must be labeled. Never reconstruct unavailable original joint outcomes.
- BUF-GB final checkpoint: 7170f05468b104f4514da1d4bf14006bbf75fc81 / predictions/checkpoints/2026_14_BUF_GB/20261213T220340793071Z. Generated 22:03:40 UTC, scheduled kickoff 01:20 UTC next day; 10,000 simulations.

## Permanent diagnostic registry
| ID | Risk | Evidence / required gate |
|---|---|---|
| D001 | Unavailable-player fallback | sim.py pick_rusher/pick_target retry six times then can select unavailable player; mask and normalize; zero violations |
| D002 | Lossy quantile probabilities | props.py p_over approximates empirical outcomes; retain empirical distribution |
| D003 | Joint probability preservation | report.py _aligned can preserve indices internally; archive explicit scenario identifiers |
| D004 | Missing participation treated as void | ledger_week.py _grade_file; missing and ambiguous data must remain unresolved |
| D005 | Incomplete player pools | forecast.py usage builds pools from historical touches; independently enumerate eligible players |
| D006 | Report-level correction | report.py MEDIAN_FIX scales some counts and yards after simulation; distinguish raw and calibrated outputs; reconcile |
| D007 | Fixed role uncertainty | sim.py ROLE_K/ROLE_K_T/P_EXIT; benchmark conditional uncertainty |
| D008 | Historical data availability | audit each source, event time, publish time, retrieval time and decision cutoff |
| D009 | Push probability | odds.py prob_side computes under as 1-over; synthetic all-five-receptions at line five gives raw under 100% instead of push 100% |
| D010 | Future roster fallback | forecast.py usage fallback takes team maximum roster week; synthetic missing week 6 with weeks 5 and 7 picks 7 |
| D011 | Aggregation loses alignment | forecast.py summarize appends missing rows as trailing zeros; synthetic [1,missing,4] becomes [1,4,0], rather than [1,0,4] |

D009–D011 reproduced with isolated extracted logic in Python; not whole-engine regression execution. Source-level risks are not claims of measured live-game impact.

## Phase 0.1 remaining gates
1. Run pinned regression suite in isolated checkout; record environment and results.
2. Grade original card against independent player stats and snap data; retain unresolved records and reconcile disputed outcomes with official gamebooks. Frozen source never rewritten.
3. Grade separate, timestamp-qualified percentile vintage, identify zero floors, ties and missing participation. Original card percentile attainment remains unavailable unless exact contemporaneous archive is found.
4. Pair early market quotes by event, player identity, book, stat, line, timestamp and opposing side, excluding ambiguous matches. Evaluate both model and no-vig market on identical resolved rows; push and void treatment explicit. Selected card is not a representative full market universe.
5. Freeze benchmark and research plan; no new forecasting model until Phase 1 approval.

## Roadmap
1 data/identity; 2 evaluation; 3 availability and roles; 4 QB; 5 RB; 6 WR/TE; 7 matchup research; 8 distributions; 9 reconciliation; 10 prospective shadow; 11 site; 12 qualification. Preserve chronological data partitions, registered experiments, same-cutoff comparisons, and game-clustered uncertainty. Proposed promotion gates: workload MAE >=3% improvement, production MAE >=2% improvement, better proper probability/distribution scores, no accounting/timing violations; minimum prospective pilot qualification proposal 8 weeks, 100 games, 5,000 player-stat observations subject to power analysis. No thresholds adjusted after observing results.

## Verified run 49309410360 — 2026-12-14 14:29 UTC

Source: https://github.com/mjmuntz-art/gridiron/actions/runs/49309410360/job/151722600658

14 original regression tests passed; 8 grading self-checks passed. 191 frozen rows, 175 resolved (78 wins, 97 losses), 8 unresolved participation, 1 unresolved stats, 7 pending at pinned cutoff. Official 41–62 (39.81%), flagged 37–35 (51.39%). No resolved pushes or voids. These are selected-card results, not all player forecasts. Official Brier 0.28843, binary log loss 0.77216. Market comparison not yet calculated. Missing participation remains unresolved, not a loss or void. Source hashes, category-level metrics and limitations preserved in BASELINE_RUN_49309410360.json. Phase 0.1 still open.

## Verified comparison run 49310491087

Source: https://github.com/mjmuntz-art/gridiron/actions/runs/49310491087/job/151726417350

14 regression, 8 grading and 5 market checks passed. 181 matched quotes, 8 missing opposite quotes, 2 ATD exclusions; 165 resolved matched rows. Model Brier 0.28547346 vs market 0.23998720; log loss 0.77208161 vs 0.67285288. Official matched n=98, Brier 0.29326437 vs 0.23814848. Separate vintage results including ties, zero floors, exclusions and source hashes preserved in COMPARISON_RUN_49310491087.json. P25 interpolated; no claim about original card quantiles. CLV warning (missing early pointer) is distinct from exact archived early-price comparison. Remaining gate: reconcile nine unresolved original rows against independent gamebooks, review matching identity and cutoff integrity, then freeze benchmark. No phase advancement yet.

## Phase 0.1H — independent adjudication and integrity checks (2026-12-15)

Inspected artifact https://github.com/mjmuntz-art/gridiron/actions/runs/49310491087/artifacts/16764090485, specifically results/graded_picks.csv and results/market_matched.csv. Nine outstanding picks resolved by independent postgame evidence under the frozen ledger rules, subject to conflict checks in the new grader:

| Game | GSIS ID | Player | Rows | Adjudication | Evidence |
|---|---|---|---:|---|---|
| 2026_14_CHI_MIA | 00-0036275 | D'Andre Swift | 3 | Void | [NFL inactive list](https://fantasy-www.nfl.com/news/nfl-week-14-inactives-players-ruled-out-sunday-2026-season) |
| 2026_14_TB_BAL | 00-0033921 | Chris Godwin Jr. | 2 | Void | [Buccaneers inactive report](https://www.buccaneers.com/news/bucs-ravens-inactives-chris-godwin-jr-sidelined-sundays-game) |
| 2026_14_TEN_DET | 00-0039139 | Jahmyr Gibbs | 2 | Void | [Lions inactive report](https://www.detroitlions.com/news/inactives-lions-vs-titans-moore-gibbs-wagner) |
| 2026_14_HOU_WAS | 00-0035685 | David Montgomery | 1 | Void | [Texans December 9 reserve/injured transaction](https://www.houstontexans.com/news/houston-texans-transactions-12-09-2026); absence in snap feed |
| 2026_14_KC_CIN | 00-0038619 | Andrei Iosivas | 1 | Loss, 0 receptions | [NFL gamebook](https://static.www.nfl.com/image/upload/v1797247466/gamecenter/ac412c64-4feb-11f1-abca-2c54536568a9.pdf), pp. 3,18 (15 offensive snaps; no credited receptions) |

Recalculated from the second-run artifact with these nine changes only (not final stricter market matching): official 41–62, 8 void, 4 pending; flagged 37–36, 3 pending; total 78–98, 8 void, 7 pending. 166 matched resolved binary rows, model Brier 0.28648629 vs market 0.24053434. The pinned 14-game cutoff is preserved; Monday game remains pending in this particular audit even after the real game finishes. A separate later actuals vintage may be evaluated without changing the original ledger. Postgame adjudications never become forecast inputs.

Research commit 61597e2ee7b18f46d9c6cc4042947c5668829dd9 adds identity checks against GSIS names, schedule verification, per-game forecast archive/capture cutoff, provider schedule matching, and source-linked adjudication with disagreement detection. Research run https://github.com/mjmuntz-art/gridiron/actions/runs/49544426084 started; results not yet verified at time of this entry. No changes to main or production. Hourly automation remains paused. Phase 0.1 remains open until the run is inspected and final gates are met; no final qualification based on a green run alone.

## Verified integrity run 49544426084 — 2026-12-15

Logs: https://github.com/mjmuntz-art/gridiron/actions/runs/49544426084/job/152541824195 ; artifact: https://github.com/mjmuntz-art/gridiron/actions/runs/49544426084/artifacts/16880744023 . Complete machine-readable results and hashes: INTEGRITY_RUN_49544426084.json.

14 original tests, 8 grading checks, 11 market/chronology checks, 2 adjudication checks passed. Frozen audit: 191 rows, 78 wins, 98 losses, 8 voids, 7 pending at the pinned 14-game cutoff, zero unresolved card rows. Eight independent inactive adjudications and one zero-reception loss applied without conflict. 171 price pairs meet stricter identity and time checks; 11 canonical identity exclusions, 7 missing opposing quotes, 2 ATD exclusions. 156 identical binary resolved rows: model Brier 0.2850766434615385, market 0.2397587051020868; log loss 0.7707408741826816 vs 0.6723881022005693. Official subset n=92: Brier 0.28920893880434784 vs 0.23760927913232716. No schedule-cutoff exclusions reported in vintage or market audit. Separate later-vintage quantile evaluation preserved with explicit zero-floor, missing participation/stat and pending exclusions; no claim about missing original percentiles. New data source hashes differ from prior retrieval; original frozen ledger unchanged.

Phase 0.1 baseline qualification: PASS for the explicitly scoped frozen 14-game audit and conservative matched subset, not a model promotion or proof of future skill. Gate 1 regression passed; gate 2 frozen completed-game card reconciled; gate 3 timestamp-qualified separate vintage documented; gate 4 conservative matched sample and all exclusions recorded; gate 5 freeze these exact results and roadmap without retuning. Seven Monday rows excluded by historical cutoff, 11 canonical market identity failures and missing vintage records remain excluded, not imputed. Full-week later actuals audit and identity coverage improvements are follow-up work, not retroactive modifications to benchmark. Original quantiles unavailable. Proceed to Phase 1 research data foundation only; no production changes or forecasting promotion authorized.
