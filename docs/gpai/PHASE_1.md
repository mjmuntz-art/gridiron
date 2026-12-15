# GPAI Phase 1 — data foundation and player identity

Status: 1A synthetic identity/provenance contract implementation passed; real-data crosswalk and coverage validation pending. No Phase 1 acceptance or model training yet. Phase 0.1 frozen reference: a45670eccade9faacd3883bd9da7ff92ecbda655; INTEGRITY_RUN_49544426084.json. Research only, no new required paid data, no production writes.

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

## 1A implementation checkpoint — 2026-12-15

Isolated branch gpai/phase-1 from ff9e81c1200e6f4864d99facb146b0377371a27c; Phase 0.1 branch and frozen benchmark unchanged. Implementation commit 7c008d548c649a5b4232e6f7843f1de12c6a7d0b: research/gpai/phase1/identity.py, test_identity.py, and branch-only .github/workflows/gpai-phase1.yml. Pure standard-library implementation; no credentials, downloads, paid APIs, forecasting or production writes. One result per input, original order retained; explicit external ID + event scope + verified alias label + game-specific roster; duplicate exact records deduplicated, conflicting mappings excluded; no name-only fallback or inferred suffix removal. Immutable evidence records carry SHA-256, retrieval and availability timestamps, availability evidence, schema/transform versions, and effective intervals. Unknown availability is ineligible; kickoff cutoff strict, publication cutoff inclusive.

Verified execution (not inferred from green CI): https://github.com/mjmuntz-art/gridiron/actions/runs/49571985657/job/152639719476 — 35/35 distinct unittest cases passed (27 identity and 8 provenance); 0.002s reported test time. Evidence artifact https://github.com/mjmuntz-art/gridiron/actions/runs/49571985657/artifacts/16895488590 ; artifact ZIP SHA-256 365546e7eff5ce0c6d1fad5f198d5a9216995341373bbd4e2c4d50f3523797ae. This approves the synthetic contract checkpoint only, not 1A or Phase 1 as a whole.

### Real-data identity exclusion inventory
Read results/market_matched.csv directly from frozen integrity artifact 16880744023 (run 49544426084). Eleven canonical-identity exclusions concern seven distinct GSIS IDs. These are original ledger labels, NOT independent identity confirmations:

| Frozen ledger label | GSIS ID | Game ID | Excluded rows | Stats |
|---|---|---|---:|---|
| Anthony Richardson Sr. | 00-0039164 | 2026_14_IND_PHI | 4 | rush_yds, cmp, pass_yds, pass_att |
| DeVonta Smith | 00-0036912 | 2026_14_IND_PHI | 2 | rec, rec_yds |
| Travis Etienne Jr. | 00-0036973 | 2026_14_NO_CAR | 1 | rush_yds |
| Josh Allen | 00-0034857 | 2026_14_BUF_GB | 1 | rush_yds |
| Mike Washington | 00-0040878 | 2026_14_LAC_LV | 1 | rush_yds |
| Aaron Jones Sr. | 00-0033293 | 2026_14_MIN_NE | 1 | rec |
| James Cook III | 00-0037248 | 2026_14_BUF_GB | 1 | rush_yds |

Possible suffix/name collision/alias issues are hypotheses, not confirmed causes. All eleven remain excluded from the frozen benchmark. Next: inspect canonical identity, event/provider crosswalk and historical roster sources for these seven; require evidence for each alias and temporal qualification. Event-to-game map and query kickoff in current contract are trusted inputs, not yet independently provenance-qualified; build a validated event/schedule adapter before real-data predictive use. Provenance metadata assertions need source-specific evidence validation, not merely a nonempty string. Coverage on actual historical data, durable source snapshot/manifest pipeline, and real crosswalk ambiguity rates are still outstanding. No new model may train until Phase 1 gates pass.

## 1A.2 — retrospective source integration implementation

Commit 3ce48753bc8a0ff1d118294bff063b878c91f34e adds source_audit.py, three audit-specific synthetic tests, and bounded Phase 1 research CI. Confirmed weekly_rosters release offers historical parquet assets, including 2018, 2022, 2025, 2026; actual all-nine-season retrieval and schema/coverage still pending. Downloads catalog, 2018–2026 weekly roster files and schedules, records hashes, size, retrieval timestamps and schema/transform versions; current revised releases have unknown historical availability and are retrospective-only. Reads exact original ledger and early odds from pinned Git commits. The 11 exclusion pick IDs were independently checked against artifact 16880744023. Reports canonical ID/name conflicts, PFR collision count, roster team coverage, exact selected-quote/event checks, kickoff agreement and explicit nonqualification for missing historical publication evidence. No model inputs generated, no benchmark recomputation. Raw files retained in temporary CI workspace only; JSON manifest and evidence summaries retained as artifacts, not full raw source bytes. Durable immutable source storage remains an acceptance requirement. CI status/results not yet verified; no Phase 1A approval. Next inspect actual execution and archive source coverage, diagnose any source schema failure, then implement provenance-qualified event and roster adapters.

## 1A.2 verified results and 1A.3 implementation

Run 49573302552/job 152644420856 verified 38/38 tests and 413,937 weekly roster rows, 413,808 catalog identifier matches, 129 missing IDs; 26,513 distinct catalog ID strings (not all confirmed GSIS-format), 2,287 normalized name collision keys. Archived detailed results and source hashes in SOURCE_AUDIT_RUN_49573302552.json. Seven suffix-label exclusions, three duplicate-name exclusions, one conflicting legacy identifier; all 11 have retrospective team and event agreement, none historically pregame-qualified. Original benchmark remains frozen.

1A.3 adds a bounded, single-writer content-addressed byte store (256 MB default, hash-verified reads, no overwrites), canonical versus legacy ID classification, captured event payload verification and exact independent schedule/provider event reconciliation. Replay the frozen audit instead of repeatedly downloading mutable large assets; no claims of new historical provenance. The capture adapter must be trusted to establish source URLs and actual observation timestamps; receipts are not independently signed or time-attested by this module. Event agreement is necessary but not sufficient for player aliases. Actual provider-to-GSIS alias evidence and prospective capture adapter remain outstanding. No remote storage provisioned: CI tests local storage only; a durable persistent zero-cost destination and full raw-source retention still need verification. New CI pending; no phase acceptance.
