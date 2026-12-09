# Audit of the prior project (V2.4F.7.32 / Phase 8N), December 6, 2026

Done before starting Gridiron. The prior archives are preserved unchanged; nothing in
them was modified.

## What was verified
- Continuation bundle: 58/58 manifest hashes match. Historical archive: 19/19 match, and
  its own SHA-256 (`17e08246…8820`) matches the transfer record.
- Phase 8N code: 294/294 tests pass (run in Anthropic's cloud workspace against a host
  tree rebuilt from the archived F731 launch package; `unsigned_request.json` was a
  byte copy of the registered request, hash `cbf38b43…0ebf`). Not a Mac rerun.
- `reports/phase8n_research/matched_metrics.csv` matches the handoff's numbers.

## The deciding test
Same 45 games (2026 weeks 4–6) the engines were graded on, earlier-week data only.

| MAE | League average from earlier weeks | Best of 13 engines | Vegas line (yardstick) |
|---|---|---|---|
| Team points | 6.54 | 6.40–6.79 | 6.01 |
| Game total | 11.33 | 11.08–11.38 | 9.77 |
| Home margin | 7.87 | 7.63–8.06 | 7.80 |

TerminalState vs. the league-average constant on team points: −0.14, 95% bootstrap
range −0.28 to +0.01. Player level (F728): receiving-yards MAE 14.92 for the model vs.
14.86 for each player's recent average.

## Why it stalled
1. Engines learned from 2026 weeks 1–6 only (~93 games) and were hard-coded to those weeks,
   while 2025 play-by-play and every score since 1999 were already in the archive.
2. No direct offense-vs-defense strength model; league templates were reshuffled instead.
3. Model differences of 0.2–0.5 points were judged on 45 games: noise.
4. ~2,300 lines of qualification machinery vs ~860 lines of simulation; 13 of 23 test
   files test the machinery. Passing tests never measured accuracy.
5. 80% intervals covered roughly 50–78% of outcomes (overconfident).

## Kept from it
Leakage discipline, preserving failures, downstream-only market benchmarking,
player-to-team reconciliation, box-score stat definitions.

## Dec 9 registered commitment
The user chose to let it lapse. The registration is unchanged and its status remains
blocked / not qualified, as the original rules require.
