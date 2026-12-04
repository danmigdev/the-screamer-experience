# Incremental main consolidation, no tags

Created 2026-12-02 12:43:52. Owner approved consolidation and stepwise merges into main, with an explicit requirement: NO TAGS; every promoted step must remain runnable.

## Authorization and boundaries

Preserve all pending tracked/untracked work and local derived assets before consolidation. The owner clarified the end state: main is the only permanent branch; milestone/project state belongs in source and the Kanban, not long-lived feature branches. Consolidate existing work across projects without automatically starting new frozen-project development or declaring incomplete features finished.

Use clean integration worktrees so dirty checkouts are not overwritten. Use detached staging rather than adding permanent feature branches. Curated source commits and sequential tested merges into main are approved; no push, new/deleted tags, history rewrite, reset, stash or clean. Branch/worktree retirement is permitted only after unique work is integrated or demonstrably superseded, reachable history is preserved, and all local files/outputs are accounted for in verified local backups. The owner further clarified: only work actually merged into main may be removed elsewhere, and redundant source copies should be removed where safe. Before removing a merged source worktree, relocate any unique ignored/local outputs into a central local archive; never delete shared junction targets, the active TSE installation or unmerged work. Keep the recovery snapshot until the final integrity check. Do not use blanket ours-merges or cosmetic deletion to pretend unique work was integrated. If main changes unexpectedly or a gate fails, stop that promotion.

The first runnable local version remains bounded to the tested MAP1/Shadow content and existing integrated engine features. Do not start mirrors, frozen projects, broad physics work or a new setup-GUI project. Stage a stable native tse.exe installation, preserve old runtime/assets/saves, and close only genuine packaging/launch gaps.

## Steps

1. [x] Verified local snapshot at backups/consolidation_20261202_124352: Git history bundle, 44 original worktrees, 204 changed/untracked files from the two dirty trees, exact 33-file source-lock closure and working/tested runtime copies. No refs/tags changed.
2. [x] Created detached wt/consolidation-stage and clean main worktree wt/main-current, with shared data/SDK junctions. Batch 1 source allowlist prepared. Python/JSON LF attributes added in staging; batch 2 will rebind source locks only after proving line-ending-only equivalence.
3. [x] Batch 1: native runnable baseline. Commit on staging, build/test and prepare a versioned stable installation; validate direct native menu/race/exit/relaunch and rollback. Then fast-forward main to this commit.
4. [x] Batch 2: safe extraction and Real-ESRGAN-default generation tooling. Commit, verify source/dependency locks and regressions, confirm the runtime remains runnable, then fast-forward main to this commit.
5. [ ] Verify preservation, publish the stable local launch path and inventory all remaining branch work by project/milestone.
6. [ ] Consolidate the remaining distinct branches/dirty experiments sequentially, with build/run gates and explicit inactive/frozen status where appropriate; no blanket overwrite of current code.
7. [ ] Retire only fully accounted-for branch refs and worktrees after preserving local/ignored outputs; final target is main only. Update status only as permitted. No tags.

## Latest checkpoint (supersedes initial execution notes)

- Main and detached staging reached c9aeae2. C1 (23f85a3) passed the corrected clean build, 45 tests and real menu/race/relaunch acceptance. C2 (6bb4df1) passed a clean build and 210 tests; source-lock line endings were normalized with equivalence checks. Stable installation: ../TSE/tse.exe, desktop TSE.lnk, version runnable-c1-20261202. No batch launcher is needed.
- Native C1r2 runtime remains selected because later generation/history/document steps do not change its native source. Original HUD is included with historical provenance, not falsely described as freshly generated. The failed first installation remains in the verified recovery snapshot.
- Ordinary merges accounted for linear-tour (a888a44), relief (a84b61d), historical savepoint documentation (beddcd5), assets (e21fcb1), retro exports (0d7d07e), variety (1060c00), and driver (c9aeae2). Savepoint adds historical documents only; all other reconciliations preserve the exact preceding tree. Conflicts were inspected individually, not bypassed with a blanket ours strategy.
- Retro exports were explicitly retired by earlier commit 369de96; their history is retained without reintroducing a second graphics edition. Assets retain current candidate selection and executable spelling; variety retains the later audit; driver retains its integrated implementation and later validation.
- 40 fully contained branch refs retired (35 + 5). Seven heads remain: main, feat/local-install-updates, feat/experience-2027, feat/online, feat/physics-data, feat/terrain-blend, feat/waterfalls. The two dirty working copies remain a separate integration obligation.
- Owner explicitly approved the exact first 34 directory targets after a read-only audit confirmed their heads were in main and their source was clean. All 34 duplicate source worktrees were removed. Ignored local files were moved under work/preserved_local_runs/20261202_124352 and verified by SHA256 before deletion; 97 shared junctions were removed without deleting their targets. Cleanup ledger confirms every preservation operation completed and all 34 old directories are absent.
- Four newly reconciled detached directories (savepoint, experience-assets, experience-retro-exports, experience-variety) are pending their own approved directory cleanup. Do not silently extend the previous 34-target approval. Their branch refs are retired; unique ignored files must still be preserved before removal.
- No tags created/deleted, no pushes, no original dirty checkouts overwritten. Kanban remains running from wt/experience; do not retire that worktree before migrating the board and accounting for its pending work. Native --install-check passed after cleanup. Main-only consolidation is not complete.
- Evidence: work/agent_consolidation/20261202_124352/{contained_retirement.json,contained_retirement_round2.json,cleanup_readonly_audit.json,merged_worktree_cleanup.json}; c1r2/c2 build and acceptance subdirectories; docs/videos/20261202_142245_consolidation_c1.mp4.

## Physics-data increment promoted

Main and detached staging reached 587239cd356e3626f044684c597fd7cb57991116 after a gated merge of feat/physics-data. This integrates existing metadata/reference tooling, not a new driving-model or frozen-project milestone. The branch ref was retired after ancestry/clean-worktree checks; six heads remain including main.

- Resolved additive README/header/exporter conflicts while preserving current lamps, ghost and camera fields.
- Found and am fixing malformed SURF allocation/bounds and zero-progress walker problems before promotion. Native parser now bounds expanded faces at 10,000,000, validates run totals before allocation, rejects invalid metadata and publishes no partial result. Asset-free C++ checks pass 132 cases (c3_native_r2); initial compiler quoting failure is retained in c3_native.
- Agent a10a81d4c9f34842f completed Python surfaces.py/scrm_io.py hardening and 26 passing asset-free regressions. Parent aligned the native parser, which passes 133 final checks (c3_native_r3), plus real native valid/malformed scene-loading checks (c3_surface_scene_r2). Initial harness quoting and synthetic constructor mistakes are retained; they did not change product source.
- Current S1 generation does not read ambient work/agent_physdata tables or decode frozen games: its export arguments explicitly include --no-surfaces. New Real-ESRGAN v2 / explicit CPU v3 profiles pin 36 source files; historical recipe files remain unchanged. Recipe SHA256: Real c0d844fc1a165f5bfa9bdea22554c8c6d47573720ba92944cb7176f42a7f4fd9; CPU 29e5cd887be47159d068062107d2e46023f30c9bd38e2eb28021a55f30d21101.
- Gates passed: clean C3r2 native build and 236 tests, no failures/errors/skips; fresh approved Real-ESRGAN generation with all ten payload files identical to accepted output, originals unchanged; isolated installed-root menu/full race/relaunch/integrity and 15-second recording inspected at 1/7/13 seconds. Clip: docs/videos/20261202_171330_consolidation_c3r2.mp4. Candidate runtime SHA256 fac5433e0acd580e48bea8270836f62da031d5d90d7855914e9a3ec5e9a1c7d8. Active TSE remains the earlier C1 version; no owner profile/deployment change.
- Upscayl execution was initially blocked because prior consent was only in the compacted context. The owner explicitly approved the exact hash-checked local Upscayl 2.15.0 executable/model and staged copies again; only then did generation run. No fallback or permission bypass.
- Owner then explicitly approved the five additional exact directory targets: wt/savepoint, wt/experience-assets, wt/experience-retro-exports, wt/experience-variety, wt/physics-data. Their preservation-first cleanup completed with exit 0; ledger merged_worktree_cleanup_next_five.json. Total removed duplicate worktrees: 39; retired branch refs: 41. Remaining genuine integrations: online, terrain-blend, waterfalls, plus both original dirty worktrees and the live board migration.

## Owner-requested pause after terrain cleanup

The owner explicitly requested stopping after the current removal to take stock. Work is paused, not complete. Main and detached staging are clean at ebc3915 (terrain integration). The just-started waterfall merge was aborted before edits/commit/promotion; its source branch and worktree remain untouched. No further integration or cleanup is authorized to continue automatically past this pause.

- Terrain increment passed clean build + 251 regressions, 223 native checks, fresh Real-ESRGAN v3 generation with all ten payload files unchanged, installed-root acceptance, and sampled default/daylight rendering. Runtime SHA256 e7406122196fbed0ffafe4d672caeec7baea3a278c8871ca22440e63fc737c2f. Profiles: Real v3 (37 sources, SHA256 1e82d27aa9f0d4e1aca2add8b0be43bc51c5ab2c4fd57249c096f2ec33a97c44), CPU v4 (4a65600606e976ae5458a36380fbfb3f5891d7782efaed663e01cdbc1b30bea3). Previous recipes remain unchanged.
- Forty duplicate worktree directories removed; every relocation/hash-verification checkpoint completed, and those directories are absent. Forty-two contained branch refs retired; five heads remain: main, feat/local-install-updates, feat/experience-2027, feat/online, feat/waterfalls. Existing tags verified unchanged. Original dirty sc and experience copies are preserved.
- Six worktrees remain: sc, experience, online, waterfalls, main-current, and temporary detached consolidation-stage. The two clean integration directories are active validation/canonical checkouts, not retired historical feature duplicates. Primary sc still hosts shared data and Git metadata; do not delete it.
- Owner approved gated cleanup of exact terrain-blend/waterfalls/online directories, but only terrain met the gates and was removed. The other two remain unmerged; the latest stop instruction takes precedence over that conditional permission until work resumes.
- Selected user installation remains ../TSE/tse.exe, runnable-c1-20261202. Newer source increments have isolated runnable acceptance installations; no silent working-version replacement occurred. No M1 completion, deployment, full terrain seam-quality acceptance or frozen-project progress is implied.
- Consolidation observer bnwvzyzxl stopped. No build/GPU/agent task is pending. Local Kanban b12g6cqw7 remains running from wt/experience; do not restart or stop it unnecessarily.
- Remaining work after a future resume: waterfalls/animation and online integration, both dirty working-copy reconciliations, live board migration, final canonical-checkout arrangement and preservation/cleanup audit. The original task is not yet main-only.

## Rendering-integration gate (completed for terrain)

Before promoting terrain-blend, reconcile its legacy bit-31 convention with current Shadow surface tags 6/7 and the 13-bit HD material index. Do not overwrite those tags or expand the HD mask back to 0x7FFF. Investigate reserving surface-tag value 4 for terrain (same legacy on-disk bit pattern), with exact-tag checks rather than broad bit-31 checks. Preserve current S1 recipe output until terrain inputs and visual acceptance are explicitly covered; a new source-lock revision must retain Real-ESRGAN and fail-closed provenance. Extend strict trailing-chunk parsing for valid BLND without weakening SURF protections. Require asset-free tag/codec checks, clean build/regressions and native rendering acceptance before main promotion. Waterfalls and online remain distinct pending integrations; no services are deployed or frozen-game assets regenerated.

## Initial execution notes (historical)

- Branch inventory found 47 local heads: 36 already contained by main and 11 not contained. Several of the latter have patch-equivalent commits; others require real integration. Dirty working-copy changes remain a separate accounting obligation. No branch or tag has been deleted.
- Batch-1 first clean build passed 42 tests. Existing HUD pair passed structural/image checks (v2, x4, 78 elements, 4096x1128, 486 MAP1 radar walls); it is composed as a historical local component with explicit provenance limits, not falsely marked freshly generated.
- The first real menu-to-race recording exposed two launch/persistence blockers before promotion: the generated index omitted racing-line/grid/length metadata (Start Race disabled), and frontend session arguments dropped explicit records/ghost paths. Fixes are confined to clean staging; original dirty checkouts remain untouched. Tests now require a launchable menu and actual track metadata, not just displayed labels.
- The smoke harness also needed its own menu-test settings path because RunMenuTest deliberately deletes its supplied settings fixture. The corrected harness no longer points that diagnostic at the live profile.
- First failed installation is being preserved intact before a fresh retry. Main remains b71084b until corrected real-launch acceptance passes. No tags or commits yet.

## Initial state

- sc: feat/local-install-updates at b71084b, with the accumulated uncommitted work. main is also b71084b.
- wt/experience: feat/experience-2027 at 2dfa7fd, dirty. Its committed history is already in main; its remaining dirty experiments must not be blindly imported.
- Existing native test installation: work/agent_realesrgan/20261202_100401/attempt2/acceptance/installation.
- Existing validated content: the same attempt's build1, with exact Real-ESRGAN receipt and retained tests/video.
- Known packaging gap: original HUD pair missing from the installed content directory. Audit the existing local pair before deciding the smallest safe correction; do not claim new generation/provenance merely by copying it.
- Build outputs, original/derived game data, model binaries, videos, local settings, .claude and unrelated pre-existing documents stay outside source commits.

## Implementation strategy

Create a detached staging worktree from main and a dedicated clean main worktree; keep original dirty checkouts untouched during initial integration. Each batch is independently committed and tested before its main merge. Existing historical merge structure need not be rewritten; the forward workflow is one serial main line. Normalise source text in the clean integration path with explicit attributes if necessary; preserve the raw original snapshots and existing generation receipts, and record any source-lock line-ending-only changes honestly.

Use the already verified runtime/assets when dependencies are unchanged, but build the first native source batch in isolation and bind the chosen executable to its actual package inventory. Test from outside the repository to catch path assumptions. Only the new stable installation is selected; the previous working version remains available for rollback.
