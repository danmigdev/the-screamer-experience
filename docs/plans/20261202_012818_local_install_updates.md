# Local installation and incremental updates

Created 2026-12-02 01:28:18. Owner approved installation/update infrastructure under S1-039, then required direct executable/shortcut startup instead of a batch-driven user experience.

## Goal and boundaries

One evolving TSE product, with versioned local runtime/assets, validation before activation, rollback and persistent profiles. No network updater, uploads, original-game redistribution, DRM bypass, automatic production migration, unrequested commit or frozen-game development. Original inputs and prior working installs remain unchanged.

## Completed first increment

1. [x] Inspect native startup and S1 generation/index contracts; identify safe first scope and recipe gaps.
2. [x] Implement native package/content manifests, path/hash/header checks, immutable staging, explicit activation/rollback and persistent profiles.
3. [x] Connect installed-root tse.exe to the selected runtime, generated S1 index and profile without a batch/Python launcher.
4. [x] Add and run synthetic native transaction/failure/recovery tests and isolated real-content CPU smoke checks.
5. [x] Finish documentation/status update and stop the task-scoped resource observer. S1-039 remains In Progress / partial / candidate at Kanban revision 46; all other cards are unchanged. The observer was stopped successfully, and scoped diff whitespace checks pass. S1-039 as a whole remains incomplete.

## Scope and implementation

- Branch `feat/local-install-updates` preserves all earlier uncommitted naming/launcher/documentation changes; main ref remains b71084b.
- Native backend: `src/Installation.cpp`, `src/Installation.h`, early main.cpp dispatch. Normal installed startup opens the existing menu; native maintenance commands stage/activate/check/status/rollback. Development runtimes without installation metadata retain prior behaviour.
- Runtime/tool package and locally generated content use separate manifests. Input identities and recipe metadata are required, but neither proves ownership or original-input generation. Generated content stays local.
- Copies are allowlisted, size/SHA256-checked and staged out of place. Required SCRM/cockpit/HD headers and sidecar names are checked; this is not complete semantic geometry/image validation.
- Source/output overlap checks resolve existing ancestors via filesystem handles, including 8.3 aliases. Reparse paths, traversal, reserved device names, duplicates and incompatible profile schemas fail closed.
- Version IDs are immutable. Staged receipts pin manifest hashes before activation. Current/previous references are one atomic document; profile data is outside replaceable versions. Incomplete staging is never selected.
- Interrupted root initialization and receipt publication can resume only against validated owned state/matching inputs. Activation of the same ID repairs a damaged reference without losing the previous rollback target.
- The first generated menu index exposes the selected S1 circuit and owner-zero Shadow. No six-track deployment or new frozen-mode functionality is claimed.
- Documentation: `docs/INSTALLATION.md`. Public setup GUI, dependency provisioning, original-file extraction/generation, bootstrap self-updating and signed online delivery are not implemented.

## Validation and fixes

- First build succeeded but the first 35-test run had 12 failures: this project's Json::Set returns the child value, so chaining writes produced invalid metadata. Replaced the chains; no global JSON semantics changed. The original failing log is preserved.
- Round 2: 36 tests passed. Independent direct read-only review found four edge cases: same-ID bad active reference, 8.3 overlap, interrupted receipt publication and pending initialization recovery. Added fixes and regressions for all four.
- Final round 3 build PASS: `build/install_v1_20261202_013522_round3/bin/tse.exe`.
- SHA256: `11b825b4031731dc3ffce73b7a6250540fcdffb8768b2b84e50d2e48a2558980`.
- Final native/launcher suite: **42 tests, 0 failures, 0 errors, 0 skips** (34 native installer cases plus 8 launcher tests). Includes real filesystem locking, pointer-write obstruction, symlink rejection and short-name alias coverage on this host.
- Isolated local smoke PASS: stage r1 without activation, activate, check, native root menu (5 assertions), complete 130-s headless player race, stage r2 while r1 remains current, activate r2, rollback to r1, validate again.
- Race completed at 40.44 s; summary records zero wall hits, resets and car contacts for the player.
- Profile files preserved. Nine protected original/current-runtime/manifest/asset files retain their hashes. Only the scratch installation was activated; the owner's existing working installation was not changed.
- Build warning C4456 in PhysicsTrace.cpp is pre-existing and outside this change. No new GPU run or visual acceptance/video is claimed: this increment changes native installation/dispatch, not scene content.
- CPU jobs ran sequentially, BelowNormal, affinity F0, MSVC /MP4. A scoped observer constrained only this task/children and sampled resources; no game/GPU generation was run.
- Exploration/review used read-only agents. The review helper accidentally invoked an extra review skill, then requested its stop; it confirmed no commands/tests/modifications/subagents. No denied operation was retried or bypassed.

## Local evidence

All under `work/agent_install/20261202_013522/`:

- Initial `build.log`, `native_tests.log`, `native_tests.json` retain first-attempt failures.
- `round2/native_tests.json`: intermediate 36-test pass.
- `round3/build.json`, `round3/build.log`: final native candidate.
- `round3/native_tests.json`, `round3/native_tests.log`: final 42-test pass.
- `round3/local_smoke/results.json`: native stage/activate/menu/race/update/rollback plus preservation checks.
- `round3/local_smoke/installation/`: isolated test installation; not the selected working version.

The local smoke deliberately copied the already validated local body/HD/cockpit bundle and recorded current original DAT identities. Its generation receipt explicitly says the original-input conversion was NOT replayed or proved. This is transaction/launch evidence, not completion of the full importer.

## Next S1-039 gates

1. Harden DAT extraction (member-path confinement, range checks, collision/no-clobber rules).
2. Pin conversion dependencies/flags and close ambient-cache inputs; resolve HD-v2/repair-v1 ordering explicitly.
3. Implement and verify the full local original-input recipe, including required scene sidecars and managed conversion dependencies. Fresh export is wired to pre-pod body revision -5, but equivalence to accepted assets remains unproven.
4. Connect a native graphical setup/update flow (S1-045), including consent and progress/error recovery, without asking users to install Python or run scripts.
5. Validate a real installed graphics/menu session, then obtain explicit S1-005 activation approval for the actual working version. M1 and release/legal clearance remain separate gates.
