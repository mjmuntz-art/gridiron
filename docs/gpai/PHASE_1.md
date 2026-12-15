# GPAI Phase 1 — data foundation and player identity

Status: initiated; no Phase 1 acceptance or model training yet. Phase 0.1 frozen reference: a45670eccade9faacd3883bd9da7ff92ecbda655; INTEGRITY_RUN_49544426084.json. Research only, no new required paid data, no production writes.

## 1A — identity and provenance
- Build canonical GSIS identity index and time-scoped source-specific aliases. Normalize spelling/punctuation but retain original labels; collision or missing evidence fails closed. Never infer identity solely from a name or current team. Crosswalk provider event/player keys, PFR IDs, GSIS IDs, roster season/week, and team at event time. Preserve unresolved and ambiguous records, including 11 excluded early-market selections in Phase 0.1. Do not retroactively change frozen metrics.
- Input manifest records source URL, hash, retrieval UTC, event/effective time, publish/availability time when known, schema version, transformation version. Unknown availability is not proof of pregame availability.
- Tests: name collision, suffix variants with explicit evidence, traded player, same-name players, missing ID, duplicate mapping, conflicting team, unknown effective/availability dates; exact deterministic join cardinality and no silent drops.

## 1B — historical player-game schema
- Separate immutable raw source snapshots from normalized player-game records. Use canonical game ID, season/week, kickoff UTC, player ID, team at game, position, participation status, official outcome/stat fields and provenance. Distinguish known zero, missing, inactive, active without recorded snaps, active with snaps, disputed. Never join outcome columns into a pregame feature table.
- Initially inspect free nflverse schedules, players, weekly stats, snap counts and weekly roster sources; confirm fields and availability rather than assume archived snapshots exist. Historical outcome feeds are not timestamp-qualified pregame features merely because their event occurred earlier.
- Validate unique keys, team/game consistency, nonnegative count stats, documented corrections, missingness/coverage by position/season. Log exclusions.

## 1C — as-of access and partitions
- Enforce explicit cutoff; source availability and effective time must be known and no later than decision time for predictive inputs. For outcome evaluation use a separate cutoff. No future roster fallback, final injury status, revised odds, or retrospective depth chart in historical feature rows. Build leakage tests with synthetic future records.
- Register chronological development partitions before modeling: 2018–22 train; 2023–24 rolling validation; 2025 historical benchmark (not untouched); 2026 pilot; 2027 prospective untouched qualification subject to the predeclared sample/power gate. Verify source coverage; any changes to partitions must be documented before evaluating candidates.
- Acceptance: reproducible hashed manifests, tested identity and as-of contracts, coverage report with exclusions, no accounting/cutoff violations. If historical timestamp evidence is unavailable, mark the affected feature unavailable and do not manufacture a vintage. Only then approve Phase 1 and open Phase 2.

## First implementation
Build deterministic identity resolution and fail-closed temporal eligibility contracts with synthetic fixtures, then run a bounded research-only CI. Audit 11 excluded Phase 0.1 market rows separately using actual artifacts. No forecasts generated, no performance tuning. Full-week outcome evaluation may be recorded separately from the frozen 14-game benchmark.
