# Local asset distribution architecture

Created 2026-12-02 00:49:43.

## Decision and scope

The owner adopted distribution of the independently written engine and conversion tools, with approved independently authored/licensed assets, and local generation of original-game-derived content from the user's own supported copy. This is a project-wide architecture constraint, not a declaration of legal clearance. Implement it for Screamer 1995 first; World, S2 and Rally remain frozen.

This task records the policy and its implementation gates. It does not implement an importer, packaging enforcement, ownership verification or a first-run GUI; it does not install assets, change game behavior, commit, push or publish anything.

## Steps

1. [x] Check existing distribution guidance, release decisions and roadmap access.
2. [x] Record the distribution contract and link existing development documentation.
3. [x] Record the roadmap constraint and durable owner decision without claiming implementation completion.
4. [x] Inspect the documentation diff and identify outstanding enforcement work for the final report.

## Result

- Added `docs/DISTRIBUTION_POLICY.md`, linked from S1 demo and content-contribution guidance.
- Added the architectural constraint to the existing experience roadmap and durable release-decision memory. Live board cards remain unchanged because the API was unreachable.
- Inspected the tracked documentation diff; `git diff --check` passed (Git emitted a line-ending notice for a pre-existing plan). New policy/plan content was reviewed at authoring time.
- No executable behavior, assets, licence selection or release permissions changed. No commits or publication. Import/conversion reproducibility, provenance inventory, packaging enforcement and final legal review remain future work.

## Implementation sequence for subsequent tasks

1. Audit code, embedded data, assets, dependencies and history; classify provenance and identify release blockers.
2. Define supported S1 input manifests and a local-only, non-destructive import/conversion contract with versioned recipes and output manifests.
3. Add a release allowlist and provenance checks; test that unclassified and original-game-derived payloads cannot enter release packages.
4. Add clean-input conversion and upgrade/rollback tests, plus synthetic fixtures for public CI.
5. Review the final package, licences, reverse-engineering basis, branding and promotional material with qualified counsel before publication.

## Progress

- Current main baseline is b71084b; existing dirty files are preserved.
- Existing content-pack guidance already separates original packs from game-derived content, but format checks and self-declared originality are not provenance proof.
- Local Kanban API at 127.0.0.1:8765 was unreachable. Do not edit the live JSON outside its revision/lock protocol or mark cards complete. Record the policy in roadmap documentation; leave card reconciliation pending until the server is available.
- No engine run, GPU job or asset generation is needed for this policy-only change; no milestone video is applicable.
