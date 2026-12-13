# Pregame workflow recovery
The 2026-12-13 final-sun run completed 14 simulations but failed in CLV because the early-picks pointer did not exist. No artifacts survived. Do not reconstruct a frozen early card from later data.

- Closing odds are captured before simulation, with alternates requested and started events excluded. Existing valid closing rows for other events are retained.
- Game-day simulations are limited to the requested slate and upcoming kickoffs. A simulation that completes after kickoff is discarded. Empty selections never mean all games.
- Each completed game writes an immutable, game-specific checkpoint and a per-game UTC timestamp, then pushes the report/checkpoint to main when running in the production workflow. The website is still deployed after the whole workflow.
- A checkpoint's generation timestamp is not a substitute for a pre-kickoff Git commit. For official prospective grading use only evidence committed before kickoff, and never reinterpret later snapshots as pregame.
- The frozen ledger is authoritative for CLV, including when the separate early-pick pointer is missing. In-play/undated closing prices are excluded. Missing odds/CLV are logged; no fake values or reconstructed early picks. Early reruns cannot overwrite a frozen week. If alternate prices are unavailable, the final runner attempts main lines.
- Failure-recovery artifacts contain reports, checkpoints, odds, and ledger data, not API keys. They do not guarantee recovery from runner loss or forced cancellation.

Smoke test: use the site job (no forecasts). Regression workflow uses synthetic timestamps and mocked odds; it does not run the live model or spend API credits. The original Dec 13 lost player-level outputs are not recoverable from these changes.
