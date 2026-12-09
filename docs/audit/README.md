# Gridiron audit against the Football Intelligence Directive (started Dec 9, 2026)

Read in this order. Another session or coding agent can continue from these files without redoing the research.

| File | Directive deliverable |
|---|---|
| `CAPABILITY_MATRIX.md` | A (capability audit) + C (feature inventory): every directive item with a status and evidence |
| `DATA_SOURCES.md` | B (source registry) + D (gap analysis), including paid-provider prices and leakage notes |
| `data_inventory.json` | Machine-readable inventory (row counts, columns, missing rates) |
| `ROADMAP.md` | E: ranked, non-redundant plan |
| `EXPERIMENTS.md` | F: every test run since Dec 6 plus the queued ones |
| `DECISIONS.md` | J: decision log |
| `../../scripts/fetch_research.py` | G: reproducible download of the new free datasets (research copies) |
| `../../results/CONTEXT_FEATURES_TEST.md` | H: validation reports (full numbers) |
| `../../README.md` | I: architecture and how the pieces fit |
| `../../AUDIT_OF_PRIOR_PROJECT.md` | Why the prior project was retired |

**Ground rules** (from the directive and the project's own history): never fabricate data; only use information
available before the forecast cutoff; one feature at a time; both-seasons rule; keep failed experiments on
record; never touch frozen ledger artifacts; no paid data without the owner's OK; credentials only in GitHub
secrets / git-ignored files.
