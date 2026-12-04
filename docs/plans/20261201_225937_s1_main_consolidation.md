# S1 main consolidation

Started 2026-12-01 22:59:37. User activated S1-063 after the read-only merge assessment. Scope: establish a stable main baseline and integrate S1 features in bounded, tested batches. No push or redistribution; no production asset overwrite.

## Boundaries

- Preserve all existing dirty worktrees and refs. Use a new staging worktree, not a blanket copy of experience's working tree.
- Consolidated committed base: feat/experience-2027 at 2dfa7fd (includes integration); main currently babfadf. Keep existing frozen-project code dormant; do not extend World, S2, Rally or networking.
- S1-062 (menu restrictions) remains Backlog. S1-064 (streamlined exterior mirror redesign) remains Backlog. The current exterior mirror shape is explicitly NOT owner-approved; do not silently make it an accepted default/demo asset under S1-063.
- Include shared material and reconstructed-Shadow runtime dependencies together. Exclude new PlayerCar drift tuning, World traffic/routes and S2/Rally-only surface changes.
- Local generated data stays under a new work/agent_main_integration output directory. No game-derived binaries, images, videos, local settings or private files in commits.
- CPU: BelowNormal, four threads/logical processors, one heavy job at a time. GPU: one engine instance, fresh OK guard, strict thresholds. Guarded videos and inspected frames for significant visual checkpoints.

## Batches and checks

1. [x] Snapshot refs, dirty diffs and source-file hashes; activate only S1-063 and create isolated staging branch/worktree from committed experience.
2. [x] Establish a reproducible clean-source build and baseline S1 smoke/menu checks; retain exact build identity. The first material/lamp batch resolves the baseline lighting failures without changing six-track physics traces.
3. [x] Select the S1 dependency closure: material tags; guarded body/glazing/cockpit tools and tests; required contact/suspension corrections; coverage diagnostics. Keep optional unapproved mirror geometry as an explicit tool/candidate, not an accepted installed default.
4. [x] Validate the selected combination: asset-free tests, tyre/contact regressions, deterministic S1/menu runs, guarded real-engine body/cockpit/day/night checks and sustained demo video. Functional checks pass; performance hitches/warnings remain explicitly open under S1-042.
5. [x] Prepare explicit local demo manifest/launcher with matching assets and isolated settings. Choose a bounded accepted baseline rather than silently promoting the rejected exterior-mirror shape. Keep production unchanged.
6. [x] Review and commit logical batches on staging, verify exclusion of frozen changes/private/derived files, then promote tested source to main without disturbing its unrelated working files. Recheck hashes and the actual main launch path.
7. [x] Update card/evidence and record the next incremental integration batch. Do not equate source promotion with completion of M1, S1-005 deployment or S1-064 aesthetic acceptance.

## Initial checks

- main's modified phase-4 plan has no committed diff between main and experience; known untracked main files likewise do not collide in that comparison. Full promotion safety will be rechecked immediately before any merge.
- Board revision 34 before activation; S1-063 Backlog/P0, S1-064 Backlog/P1. No GPU job is active from this session; the local Kanban remains running.
- Assessment reference: sc/docs/plans/20261201_223825_s1_demo_merge_assessment.md.

## Progress

- Protected main/experience refs, dirty patches and 10/123 changed or untracked file snapshots under `work/agent_main_integration/20261201_225937/snapshot/`; no original source changes made for staging. Branch `demo/s1-main-20261201`, worktree `wt/s1-main`, starts at committed 2dfa7fd with shared game/work/third_party junctions. The attempted `integration/...` ref name was rejected because branch `integration` already exists; no ref was overwritten.
- Clean-source build `s1_committed_baseline` PASS, exe SHA256 a5a9995ad734014c7b4991ac755f2a8b7982283399b58c5cd2dbdfbe407e7ccc. Source hashes are retained in its build JSON.
- Baseline CPU suite: all three S1/shared menu scripts and the MAP1 player race PASS (player finished in 40.44 s, zero wall hits/resets). MAP4 AI PASS; MAP1/2/3/5/6 AI FAIL the existing left/right-headlight symmetry check for Shadow slots 0/7 (sides -0.78 and +0.35 m). Body-offset checks pass. This isolates the first integration need to reconstructed-material/lamp handling; do not weaken the lighting check.
- Batch A is committed on staging as `5cfd985`: preserved material tags/HD masks, matte/mirror shading, reconstructed lamp extraction and the optional mirror chassis exclusion. All 10 unchanged headless S1 checks PASS, and each of the six physics traces is byte-identical to the committed baseline. No main promotion yet.
- Selected B/C patches and 20 source/test files are applied only in staging. No PlayerCar, World traffic/routes, S2/Rally adapters, Effects surface classification or traffic build-copy changes imported. New standalone demo launcher/preflight + five asset-free tests added separately; documentation at `wt/s1-main/docs/S1_DEMO.md`.
- First combined `s1_shadow_candidate` build PASS; 92 synthetic tests and six native tyre checks PASS. All built-in six-track/menu/player checks pass, but supplemental inspection found a regression: Bullet hits walls repeatedly on MAP1/4 (5/4 impacts), unlike the baseline. This batch is NOT approved for main on those results alone.
- A pre-exterior-mirror local bundle is staged at `work/s1-demo/20261201_225937/`, with accepted revision-5 body/HD pair and cockpit regenerated by staging tools. It intentionally excludes the rejected exterior pods; no production files changed. The provisional `work/s1-demo/manifest.json` currently identifies the first combined runtime, not the eventual final accepted build. Update via a preserved version only after final-runtime acceptance.
- Dedicated first-candidate Shadow contact suite PASS (race, rear, wall, T-bone, side; no penetration threshold relaxed). Its verbose race log identifies the repeated MAP1 wall crashes as legacy Bullet slot 6, not Shadow. Broader runtime behavior still needs correction.
- Scoped reconstructed-body bounds, steered-tyre bounds and analytic tyre support to models marked reconstructed. `s1_shadow_scoped` removes the Bullet impacts, but strict zero-AI-wall supplementary check still finds one MAP3 Shadow impact after car0/car7 contact at 71.41 s. The AI was planning with neutral dimensions while collision used larger posed dimensions.
- Latest staged fix makes reconstructed-car avoidance use the same CarBox width/length (traffic and wall reach); legacy dimensions and all steering/grip/drift tuning remain unchanged. Background task `bdo700nxu` builds `s1_shadow_avoidance` and runs strengthened six-track checks (130 s each, zero AI wall impacts/scrapes required, without expensive per-frame traces). Await actual result. Future contact and GPU validation must use this final selected binary, not an earlier candidate.
- Five demo-launcher tests PASS: explicit S1 command, hashes, bounded paths, required sidecars, malformed bundle rejection. No GUI/GPU runs have started yet. Resource watchdogs: CPU `bal8to6ye` (this integration only, affinity F0), GPU `bwicb3y6u`; board `bisfyxctj` remains running.
- User side request completed: private GitHub repository `danmigdev/the-screamer-experience` created and privacy verified. It remains empty; no code/history/assets pushed and no Git remote configured yet.
- User board correction completed separately in experience's board tooling: removed erroneous M1-foundation label from S1-062 (now canonical M3 menu scope), added unique-number/name validation and three tests (24 total PASS). Board restarted as task bisfyxctj, revision 36; S1-063 In Progress, S1-062/064 Backlog. These known board-tool/JSON changes are additional authorized differences from the protected experience snapshot, not staging runtime changes.
