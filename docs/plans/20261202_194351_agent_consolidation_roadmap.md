# Agent roadmap: single-player consolidation

Created: 2026-12-02 19:43:51. Handoff requested by the owner for another agent.

This file records the current checkpoint, priorities and remaining work. Read the actual Git/filesystem state before acting: paths, revisions, processes and hashes are observations, not permission to overwrite newer work.

## 1. Owner decisions: governing constraints

1. Screamer 1995 single-player comes first. World, Screamer 2 and Rally remain frozen. Preserve their existing work; shared-engine changes needed for S1 are not permission to resume those projects.
2. ALL MULTIPLAYER is frozen, including LAN and online. No multiplayer-specific development, integration/tests, network sessions, service startup, deployment or activation. Preserve already-integrated code and the distinct online branch. A normal whole-engine build does not itself resume multiplayer work.
3. Consolidate through dependency-complete, tested increments in main. Every promoted increment must be runnable. No new tags, no tag deletion, no pushes, no history rewrite, no reset/stash/clean operations. Do not use blanket ours-merges to hide unique changes.
4. The eventual goal is main as the only permanent development branch. This does NOT override the freeze: do not integrate or delete online merely to reach a branch count. Record the unresolved frozen work honestly.
5. Once source is genuinely accounted for in main, remove redundant feature branches/worktrees where safe. Before directory removal, preserve unique ignored/local files, verify hashes, and check active dependencies. Remove shared junctions only, never their targets. Do not retain permanent duplicate source checkouts as a substitute for consolidation.
6. Project Workshop is a SEPARATE DEVELOPMENT TOOL. Its application/server/UI/launcher/tests/caches/backups do not belong in Screamer installers, updates or releases. Screamer roadmap data is project-owned development data, not game runtime content.
7. One evolving product, executable tse.exe. Do not describe increments as separate demo editions. Users launch the executable or installed shortcut; batch/Python scripts are developer tools.
8. Real-ESRGAN remains the default quality method. CPU bicubic is explicit opt-in only, never a fallback for GPU HOLD, missing resources, inference failure or bad output.
9. Original-game files, derived assets, models and videos remain local. Users supply supported originals; generation is local. No publication/upload is authorized. Hashes establish identity, not ownership or legal clearance.
10. Preserve unrelated/user changes. If unexpected changes appear, stop and ask. Do not commit credentials, private settings, .claude configuration, generated game assets or binaries.

For significant work, maintain a timestamped plan under docs/plans. Obtain the timestamp from PowerShell Get-Date -Format 'yyyyMMdd_HHmmss'. Never create empty files. Responses are English unless explicitly requested otherwise; no emojis. Python is at C:/Python312; Maven, if relevant, must use mvnw.

## 2. Verified checkpoint

Verified immediately before writing this handoff:

- Main HEAD: 966be20, Integrate bounded single-player waterfalls and scenery animation.
- Clean main checkout: <worktrees>/main-current.
- Clean detached validation checkout: <worktrees>/consolidation-stage, also 966be20.
- Neither clean checkout has a pending merge or working-tree changes.
- Primary checkout <repository> remains dirty on feat/local-install-updates at b71084b.
- <worktrees>/experience remains dirty on feat/experience-2027 at 2dfa7fd.
- Frozen online checkout: <worktrees>/online, feat/online at 7c0552c.
- Four branch heads remain: main, feat/local-install-updates, feat/experience-2027, feat/online.
- Forty-three of the original 47 branch refs were retired; 41 duplicate worktree directories were removed after preservation gates. Existing tags were verified unchanged. Nothing was pushed.

CRITICAL: primary sc is NOT the current main source. It contains older prototypes and accumulated edits. Do not copy it over main wholesale or build it assuming it contains the latest fixes. It also owns shared data and Git metadata: do not delete primary sc.

This handoff is a new local file in the preserved primary checkout. It is not automatically committed to main.

## 3. Installed product versus tested source

User-facing entry:

<projects>/TSE/tse.exe

An ordinary desktop TSE.lnk points there. The selected installation is still runnable-c1-20261202. Its current.json reference SHA256 is 1ab7df7d551e75a2450d092a819aa7f06c5af7296cf234e19ca8ce2e16b999f7; this is a version reference, not the executable hash. The selected C1 runtime SHA256 is df1ebcab778b346448741e8903999c9d570518b0508c0ef5d2998699c42697bd.

Newer source increments were built and exercised in isolated installations. They were NOT silently selected over the user's working version. Stage/activation, source integration, milestone acceptance and release clearance are separate decisions. The installation's current.json currently has previous: null; do not claim a selected rollback version exists merely because the backend supports rollback. Historical runtime copies are separately preserved.

Latest C5 tested runtime SHA256:
796505e74ac4c434ce78729541f137bb93087c6b9dcc03a9ff720cc66f42dcbf

Latest gates:
- Clean native build and final 277 single-player regression tests: zero failures/errors/skips.
- Twenty standalone native animation-contract checks passed.
- Fresh Real-ESRGAN v4 generation matched all ten accepted payload files byte-for-byte; originals unchanged. Provenance receipts intentionally changed.
- Isolated native menu, full race, relaunch and integrity checks passed.
- Three 15-second recordings inspected at 1/7/13 seconds: accepted MAP1/Shadow, historical S1 MAP2 waterfall, and animated flag.
- No multiplayer sessions/tests or frozen-game asset regeneration were performed.

Current supported source locks:
- Default tools/recipes/s1_map1_realesrgan_v4.json: a5c42b9a77fd116a3b913536a20bd6f7a8e002c79512eb808b87459217e26a44.
- Explicit CPU tools/recipes/s1_map1_cpu_v5.json: 3b7401d0c0e4d3fb0163be2fa56668c1edbf078b909184327ec5eb356f60da46.
- Each pins 39 source files. Historical recipes remain unchanged.
- Stable S1 export explicitly uses --no-surfaces, --no-terrain-blend, --no-waterfalls and --no-anim. New metadata/rendering code is integrated, but new content defaults require separate acceptance. These flags do not replace Real-ESRGAN with a lower-quality method.

## 4. Project Workshop: already separated, data not yet relocated

Standalone application:
<board>

Current live URL: http://127.0.0.1:8765/
Current board revision verified at handoff: 52.

The running app is the standalone server, not the legacy in-repository server. Its explicit configuration still points to:
- Project root: <worktrees>/experience.
- Data root: <worktrees>/experience/docs/roadmap.
- Extra evidence root: docs.

features.json SHA256 at relocation and this checkpoint:
c48ae10e25de24eca03a9fcf0df4660cb6a9fc99d3ca2f76ea143459203af7c0

The standalone tool passed 31 backend tests and JS syntax checks. UI files were preserved byte-for-byte; a temporary 8766 instance served identical board/UI content before the switch. Live data was unchanged. No fresh full browser/accessibility certification is claimed.

Current launch command, only if a restart is actually needed:

```powershell
& '<board>\start_board.bat' --project-root '<worktrees>/experience' --data-root '<worktrees>/experience\docs\roadmap' --evidence-root 'docs' --port 8765
```

Do NOT start a duplicate server. In the previous session the current task is bu9ki3mmp; old server b12g6cqw7 and preview bq00g6eo7 were stopped. Task IDs may not be usable from another session: verify ownership/state, do not kill processes speculatively.

Preserve features.json, ROADMAP.md, board_validation.json, shadow-mirrors-verification.md and .board-backups. Do not delete the lock sidecar while a server is running. Use revision-checked API mutations for live edits:
- GET /api/board
- POST /api/cards/update with revision and complete card

Do not overwrite live JSON from an old snapshot. Before migrating project-owned data, coordinate server shutdown/restart, preserve backups/revisions and evidence-root confinement, and check both API and file identities. Do not copy Workshop application code into Screamer main. The legacy tools/project_board copy remains untouched in experience pending preservation/cleanup accounting.

## 5. Next roadmap: ordered work with exit gates

### Phase A - Reconfirm and inventory, without modifying frozen work

- [ ] Read current plans/policy and run git status, log and worktree list for each relevant checkout.
- [ ] Verify the latest main/staging checkpoint and any changes after this handoff.
- [ ] Re-read the live board revision; do not assume 52 remains current.
- [ ] Inventory tracked AND untracked source in primary sc and experience. A diff against main ignores older-tree untracked files and can misleadingly show apparent deletions.
- [ ] Classify each pending path/hunk as S1-specific, already represented/superseded, frozen work, Workshop application, project data/documentation, or private/local-only material.

Exit gate: every source family has an explicit disposition. Matching filenames or ancestral HEADs are not sufficient proof that dirty working-copy content is integrated.

### Phase B - Reconcile only the remaining S1 work

- [ ] Compare actual contents against current main, including untracked installation/generation/Shadow tool families. Prefer current tested interfaces over older prototype versions.
- [ ] Inspect experience/tools/upgrade_shadow_assets.py, which lacks a same-path main counterpart. Do not execute it against working assets; determine its dependencies, purpose and whether it is superseded.
- [ ] Reconcile S1 acceptance/history documents from primary sc, including docs/S1_008_ACCEPTANCE.md and docs/S1_063_ACCEPTANCE.md. Preserve historical dates and evidence; add current-context notes rather than rewriting old results as current acceptance.
- [ ] Extract only independently bounded S1 changes from mixed shared runtime/exporter files. Do not import World traffic/drift/routes or multiplayer changes under a single-player label.
- [ ] Use explicit source allowlists. No blanket git add, recursive copying, source rollback or checksum weakening.
- [ ] For each real code increment: build under limits, run relevant synthetic and single-player regressions, preserve source/recipe closure, perform native acceptance, then promote main. Keep prior runnable output intact.

Exit gate: source is accounted for and a tested main successor exists. If a change cannot be separated from frozen work without resuming it, preserve it and report the blocker instead of forcing integration.

### Phase C - Move project-owned roadmap/evidence references safely

- [ ] Read and review the roadmap/documents intended for main; do not include Workshop app code, lock files, caches or .board-backups in source/release payloads.
- [ ] Choose a canonical project-data location compatible with the final checkout arrangement. Main-current is the present main checkout, not necessarily the final permanent location.
- [ ] Preserve the current live data and full backup chain before any switch. Avoid two independently writable canonical copies.
- [ ] Rebind standalone Workshop --project-root, --data-root and --evidence-root explicitly. Verify revision/card preservation, missing-link behavior and API responses; keep the local URL stable where practical.
- [ ] Update roadmap statuses honestly: source integration is not installed/deployed/Done. Record the all-multiplayer freeze without marking unverified features completed. Do not silently overwrite owner edits.

Exit gate: the board no longer depends on a worktree proposed for retirement; its data, backups, revision protocol and evidence access remain intact.

### Phase D - Canonical checkout and eligible cleanup

- [ ] Do not remove primary sc: it hosts shared game/work/third_party data and common Git metadata.
- [ ] Reconcile every pending tracked/untracked family before changing primary checkout ownership or branch. Do not use reset/stash/clean to make it appear clean.
- [ ] Retire only actually contained, fully accounted-for source refs/worktrees. Preserve ignored files separately and verify contents before directory removal. Check for active processes and dependencies.
- [ ] Keep frozen online work intact. Earlier conditional cleanup approval for that directory does not override the later multiplayer freeze.
- [ ] Temporary detached staging may be retired only after its unique build/evidence files and current dependencies are accounted for. It is not a permanent feature branch.
- [ ] Recheck historical tags, preserved source, original inputs, active installation and board after cleanup.

Exit gate: only justified active/preserved locations remain. Report any frozen exception or unresolved dirty work rather than claiming main-only completion.

## 6. Dirty-source inventory: leads, not merge/delete approvals

A read-only path inventory found 23 tracked dirty source/doc paths in primary sc and 44 in experience, plus substantial untracked source/docs. Counts can change; verify them.

Primary sc:
- Most older tracked launcher/extractor/Shadow-tool changes appear already represented in main's path-level diff. This is NOT a semantic-equivalence or disposal approval.
- Residual candidates include src/main.cpp, README.md, docs/S1_DEMO.md, untracked Installation/generation/test/recipe families, S1 acceptance docs, TODO.md and execution plans.
- Do not sweep .claude or private settings into commits. Do not run dirty net_test.py or frozen-game helpers simply because they are present.

Experience:
- Mixed shared files include src/Course*, CourseScene*, Effects*, PlayerCar*, RouteMap.cpp, ScreamerCollision.cpp, ScreamerSuspension.cpp, main.cpp, build.bat and tools/export_track.py. These are not a safe blanket-copy set.
- Untracked Shadow tools/tests have main counterparts but still need actual content comparison. upgrade_shadow_assets.py is a specific missing-path lead.
- Frozen families include route_art/route_builder/route_map/route_rules/route_select, route layouts, world_sources/track_builder changes, content/open_tour.py, content/traffic_models.py, scenery kits, S2/Rally exporters and traffic credits/local data.
- Workshop app is separate; roadmap and historical S1 plans are project-owned development records. Both require preservation, but not the same destination.

Do not infer file absence or disposability from git diff main when the older checkout has untracked copies.

## 7. Resource, execution and validation rules

- One GPU job at a time. Fresh gates: VRAM <=10000 MiB, temperature <=82 C, free RAM >=8 GiB; power >185 W sustained for 15 seconds blocks/stops work.
- CPU-heavy work sequential, BelowNormal, maximum four effective cores/threads. Existing controllers use affinity 0xF0; numerical-library threads normally one. Native builds use _CL_=/MP4.
- Run Python readers with -I -B, trusted script directories and absolute input paths. Do not execute original-game media. No dependencies/models are downloaded implicitly.
- Numerical environment already used: work/agent_rally/venv/Scripts/python.exe. Using it does not resume Rally development. System Python lacks the full numerical stack.
- Significant visual results need local 15-second recordings under sc/docs/videos and inspection of samples. Encoded 60 fps is not proof of real-time performance.
- Source recipe locks are real gates. Historical JSON files are immutable evidence; use a new reviewed revision for changed source. LF normalization must be proven, not used to conceal semantic changes.
- Json::Set in this codebase returns the CHILD value, not the parent. Never chain Set calls when writing siblings.
- Keep HD material bits 16..28 and surface tags 29..31 distinct. Terrain is exact tag 4; car tags 6/7 are not terrain merely because bit 31 is set.

The exact local Upscayl 2.15.0 backend/model and isolated copies were explicitly approved earlier. Resources are pinned under work/agent_realesrgan/20261202_100401/identified_resources. If the current permission system requires renewed approval, obtain it; do not route execution through a different tool/agent to bypass a denial.

The owner also explicitly approved classifying the exact installed RustDesk image as a desktop context after signature verification:
- Path: C:/Program Files/RustDesk/RustDesk.exe
- Signer verified locally: PURSLANE
- SHA256: 34170d41670e8c3f8824d8c3cd7de5388cc547205fe696021bde528933b3c21d

This is an exact path/hash exception in the guarded source, not a basename-wide allowance or permission to stop RustDesk. Changed binaries/paths and other compute jobs remain blocked; every resource limit still applies.

## 8. Preservation and evidence locations

Workspace root: <projects>

Verified recovery snapshot:
backups/consolidation_20261202_124352
- history.bundle and snapshot.json
- original refs/worktrees, raw source identities and dirty-file snapshots
- initial working/tested runtimes and retained failed first installation

Relocated unique local outputs:
sc/work/preserved_local_runs/20261202_124352

Execution evidence/controller scripts:
sc/work/agent_consolidation/20261202_124352

Useful records:
- branch_inventory.json; contained_retirement.json; contained_retirement_round2.json
- merged_worktree_cleanup.json
- merged_worktree_cleanup_next_five.json
- merged_worktree_cleanup_terrain-blend.json
- merged_worktree_cleanup_waterfalls.json
- workshop_separation.json
- c5r3/results.json; c5_final_tests/results.json; c5_native/results.json
- c5r4_generation/results.json
- c5r3_acceptance/results.json; c5_water_acceptance/results.json; c5_flag_acceptance/results.json
- c5_visual_inspection.json; c5_visual_contact_sheet.png

Videos, all local:
- sc/docs/videos/20261202_191946_consolidation_c5r3.mp4
- sc/docs/videos/20261202_192110_consolidation_c5_water.mp4
- sc/docs/videos/20261202_192146_consolidation_c5_flag.mp4

Plans to read for detailed history:
- primary sc/docs/plans/20261202_124352_incremental_main_no_tags.md
- primary sc/docs/plans/20261202_182038_workshop_boundary_resume.md
- main/docs/CONSOLIDATION.md
- main/docs/DISTRIBUTION_POLICY.md, INSTALLATION.md, LOCAL_GENERATION.md, REALESRGAN.md

Historical plans contain superseded branch/tag/queue instructions. They do not override the owner decisions at the top of this handoff.

## 9. Process/checkpoint state at handoff

- No build, GPU validation or subagent task is pending.
- Consolidation observer bwgxhu2na is stopped. Restart scoped monitoring only when work actually resumes; do not spawn duplicate guards.
- Standalone Workshop server bu9ki3mmp remains running on 127.0.0.1:8765. Leave it running unless an intentional migration/restart is required.
- Main and staging are clean, with no pending merge.
- User installation remains C1; original dirty checkouts are preserved.

## 10. Explicitly not complete

Main-only consolidation, dirty-source reconciliation and final canonical checkout arrangement are not complete. M1 is not signed off: S1-008 remains partial/candidate, full moving-wheel/clearance acceptance remains open, and S1-064 mirrors remain deferred. First-run GUI/setup, managed runtime/model provisioning, broader hardware/content profiles, performance and release/legal clearance remain separate gates.

Do not turn this handoff, a passing test count or source integration into owner acceptance or deployment authorization.

## 11. Resume log: 2026-12-02 20:13 (Phase A, read-only)

Nothing was modified, built, merged, deleted or started. Only this section was written.

### Reconfirmed state

- Worktrees, branch heads and dirty state match section 2 exactly: main/staging 966be20, clean, no MERGE_HEAD; sc b71084b dirty; experience 2dfa7fd dirty; online 7c0552c clean. 37 tags.
- b71084b and 2dfa7fd are both ancestors of main. Only their UNCOMMITTED content can be unintegrated. 7c0552c (frozen online) is not an ancestor.
- Workshop server is NOT running: nothing listens on 127.0.0.1:8765 (task bu9ki3mmp ended with its session). Data on disk is unchanged: features.json revision 52, SHA256 c48ae10e...af7c0. The lock sidecar (1 byte, 2026-12-01 16:40) is still present. The server was not restarted; that is an owner choice (command in section 4).

### Method

For every `git status --porcelain -uall` entry: the CRLF-filtered blob of the working file was compared with `main:<path>` and with every historical main blob at that path. For tracked deltas, `git diff HEAD` was checked against main through a throwaway index (`git apply --cached --check`, forward/reverse/3-way). The real index and worktrees were not touched. Scratch evidence was kept outside the repo.

### Primary sc: 66 entries

| Disposition | Paths |
|---|---|
| Byte-identical to main (40) | build.bat, demo*.bat, CONTRIBUTING_CONTENT.md, phase4 plan, lzw/menu_tests/music_check/net_test/cpu_checks/repair_shadow/route_runs/run_s1_demo/s2_verify/scrdat/test_repair_shadow/test_run_s1_demo/track_check, INSTALLATION.md, Installation.h, run_tse.py, s1_generation_worker.py, safe_scrdat.py, test_safe_scrdat.py, tse.bat, recipes/s1_map1_cpu_v1.json, 5 plans |
| Older main version, superseded (10) | README.md, glass_textures.py, hd_textures.py, DISTRIBUTION_POLICY.md, LOCAL_GENERATION.md, REALESRGAN.md, s1_generate.py, s1_upscaler.py, test_s1_generate.py, test_s1_upscaler.py; src/main.cpp delta reverse-applies on main |
| Older variant, main is a superset | src/Installation.cpp (main adds SCRM track/racing-line validation), tools/test_installation.py (main adds synthetic-track tests), docs/S1_DEMO.md (2 link lines) |
| Superseded draft, preserved | docs/CURRENT_VERSION.md: main's rewrite covers the substance. The dated "Owner clarification, 2026-12-02" wording exists only here and in backups/.../dirty/0 |
| Rebound by design, originals preserved | recipes/s1_map1_cpu_v2.json, s1_map1_realesrgan_v1.json: main holds LF-rebound pins (CONSOLIDATION.md: proven line-ending-only). The CRLF-pinned originals (5da662e6..., c35a7112...) are verified in backups/consolidation_20261202_124352/dirty/0/files |
| S1 project records absent from main: Phase B candidates | docs/S1_008_ACCEPTANCE.md, docs/S1_063_ACCEPTANCE.md, docs/TODO.md, 11 plans (fix_car_skill, memory_reference_holders, s1_demo_merge_assessment, s1_063_acceptance_reconciliation, tse_executable_name, single_product_increments, s1_008_reconciliation, minimal_runnable_consolidation, incremental_main_no_tags, workshop_boundary_resume, this roadmap) |
| Private, never commit | .claude/skills/fix-car, .claude/skills/fix-mirrors |

### Experience: 140 entries

| Disposition | Paths |
|---|---|
| Identical or older main version (34) | shaders, CollisionWorld, HoleCheck, PhysicsTrace, Renderer, Scene.h, ScreamerScene, main.cpp, cockpit3d, hole_finder, all untracked Shadow tools/tests except the two below |
| S1, superseded by main's bounded version | src/ScreamerSuspension.cpp: main gates TyreSupport to reconstructed models, experience applies it to legacy cars too. src/ScreamerCollision.cpp: main adds reconstructed-only guards and reconstructed avoidance footprints. tools/add_shadow_mirrors.py: main adds the S1-064 "prototype" design_status label. README.md Shadow section: already in main |
| Frozen World (preserve, do not integrate) | build.bat (world_traffic copy), Course.cpp/.h, CourseScene.cpp/.h (TRF1 traffic meshes), RouteMap.cpp (stage count), content/traffic/*, tools/content/open_tour.py, traffic_models.py, route_*.py, route_layouts/europe.json, scenery_kits/*, track_builder.py, world_sources.py, README World section |
| Frozen S2/Rally | tools/s2/s2_export.py, tools/rally/export_rally.py |
| Shared but S1-AFFECTING: owner decision | src/PlayerCar.cpp/.h drift (driftYaw_, slip/steer outputs). The handoff lists drift as World, but S1 single-player drives the player car through RaceSession, which uses ArcadeDrivingModel (Race.cpp SetLocalSlot). Integrating it would change S1 handling, which main has kept unchanged so far (587239c) |
| Shared, semantically incompatible | src/Effects.cpp/.h and tools/export_track.py surface tags: experience uses tag 2=grass, 3=loose, 4=cobbles/bridge, but main reserves tag 4 for terrain blend (kTerrainBlendSurfaceTag). Tags are only populated by the frozen S2/World exporters. The skid-strip break at the pavement edge and the no-hit reset may be S1-useful, but they are entangled with that tag scheme and would have to be re-derived against main's semantics, not copied. The exporter's repair_shadow hook is already in main |
| S1 tool, never executed | tools/upgrade_shadow_assets.py: an in-place upgrader for an explicit 46-file inventory (dry-run default, backups, prefix/payload validation). Its dependencies resolve against main's repair_shadow (VERTEX_DTYPE via scrm_io). Linked to board card S1-005 (backlog). It overlaps the newer recipe-locked generation and staged-installation model, so it needs an owner decision: integrate as a dev tool for S1-005, or record it as superseded |
| Legacy Workshop copy, superseded | tools/project_board/*: UI files and .gitignore are byte-identical to the standalone app. In the standalone, server/tests/launcher/README replace the repo-coupled roots with explicit configuration. Removal waits for Phase D |
| Project data: Phase C | docs/roadmap/* (features.json r52, 51 backups, ROADMAP.md, board_validation.json, shadow-mirrors-verification.md, lock) |
| Project records: Phase B candidates | 7 experience plans (lamborghini_closed_body, shadow_bonnet_seams, shadow_bonnet_rebuild, shadow_diablo_interior, project_roadmap_kanban, shadow_mirrors, s1_main_consolidation) |

### Phase A outcome

Every source family now has a disposition. No uncommitted S1 RUNTIME source remains that can be integrated mechanically. Everything S1-relevant is either already in main (often in a stricter, gated form), frozen, S1-handling-changing (drift), or semantically incompatible (surface tags). Phase B is therefore mainly documentation and history: acceptance docs, TODO and plans. The open source items are upgrade_shadow_assets.py and the drift owner decision.

Open owner decisions:
1. Drift: keep preserved (recommended), or open a separate S1 handling-change acceptance.
2. upgrade_shadow_assets.py: integrate as an S1-005 development tool, or mark it superseded by generation/staging.
3. Workshop server: restart now with the section 4 command, or leave it stopped until Phase C rebinds its roots.
4. Phase B docs: add the S1 acceptance docs, TODO and plans to main under docs/ and docs/plans, unchanged plus current-context notes, in one documentation-only increment.

## 12. Owner decisions and actions: 2026-12-02 20:20

Owner answers to the section 11 questions:
1. Drift: open an S1 handling task. Plan: [20261202_202045_s1_drift_candidate.md](20261202_202045_s1_drift_candidate.md).
2. upgrade_shadow_assets.py: "bisogna capire cosa fa e se migliorativo" ("we need to understand what it does and whether it improves things"). Analysis below.
3. Workshop: restarted with the section 4 command. It answers at 127.0.0.1:8765, revision 52. It stops when the starting session ends.
4. Docs to main: done as commit 529a8cb (docs only; 21 files; originals unchanged; dated current-context notes appended to S1_008/S1_063). From here on, the canonical copy of this roadmap is main's docs/plans copy; the untracked sc copy is synced at the end of each session.

### upgrade_shadow_assets.py: what it does and whether it improves anything

What it does: a batch wrapper around `repair_shadow.repair()` that upgrades existing local .scrm exports (v4/v5) whose Shadow (`auto00`) body is at an older reconstruction revision. It is a dry run by default. With `--apply` it does the following for each inventory file: hash-verified backup of the .scrm and its `_hd.bin/_hd.png`; repair into a `.candidate`; strict invariants (header unchanged except vertex/index counts; unrelated parts unchanged; original vertex/index buffers kept as an exact prefix; atlas differs only by the bounded bonnet correction; racing lines and trailing chunks byte-identical; source unchanged during the run); atomic install; manifest.json. It skips non-Shadow and already-current files (REVISION -5 or the mirror stage -6). Its API matches main's repair_shadow (VERTEX_DTYPE resolves through scrm_io).

Compared with a manual in-place `repair_shadow.py` run, it IS safer: explicit inventory, verified backups and byte-level invariants.

Compared with main's product path, it is NOT an improvement:
- Main now builds content by recipe-locked generation from the originals (export already applies the current Shadow reconstruction) and installs immutable staged versions with rollback (S1-039). In-place mutation of exports bypasses generation receipts, so upgraded files no longer match any provenance record.
- S1-005's own acceptance needs SCRM, HD AND cockpit sidecars verified together, plus rollback. The upgrader does not touch or check `*_cockpit.json` and has no rollback command, only backups.
- It sets process affinity 0xFFF0 (12 logical CPUs), which violates the 4-core/0xF0 rule.
- It has no tests.
- Its historical 46-file inventory includes frozen World/route/open-tour exports and retired retro exports. S1-005 explicitly says that inventory is not authorization for another bulk deployment.

Recommendation: record it as superseded by S1-039 generation and staging; keep it preserved in experience and the backups; do not add it to main. If the owner later wants to refresh old local developer exports, fix it first (affinity 0xF0, S1-only path allowlist, cockpit sidecar check, synthetic-SCRM tests) and run it only on an approved S1-only inventory. Awaiting the owner's final word.

## 13. Superseded-work cleanup: 2026-12-02 (owner instruction)

Owner, 2026-12-02: "sicuramente si può cancellare come tutto quello che non è nel main e che è inferiore o obsoleto" ("it can certainly be deleted, like everything not in main that is inferior or obsolete"). upgrade_shadow_assets.py is confirmed superseded.

Done: 73 items in sc and experience. 36 untracked files were deleted; 37 superseded local edits to tracked files were discarded by restoring the branch HEAD version. Before acting, every item was verified to be either in main's history (identical or an older main version) or byte-identical to its copy in backups/consolidation_20261202_124352/dirty/{0,8}. Per-file manifest with removed SHA256 and backup path: sc/work/agent_consolidation/cleanup_20261202_superseded.json. No reset/stash/clean, no branch, tag or worktree removal; tags still 37. Board still at revision 52.

Deliberately kept:
- Frozen World/S2/Rally work (routes, scenery kits, traffic, Course/RouteMap, S2/Rally exporters).
- Pending decisions: PlayerCar drift (awaiting owner acceptance) and the Effects/export_track surface-tag changes.
- All docs, plus untracked files linked as board evidence: the board's project root is still experience and its evidence root is sc/docs, so deleting them would break card links. That includes upgrade_shadow_assets.py and the legacy tools/project_board copy. Delete them after Phase C rebinds the board to main.
- .claude private skills.

sc tools/lzw.py, tools/scrdat.py and experience src/ScreamerScene.h may still show "M" in git status, but their content hash equals the branch HEAD blob and `git diff` is empty.

## 14. General cleanup and final checkout layout: 2026-12-03

Owner: "fai una pulizia generale per eliminare tutti i file e branch obsoleti e non più necessari" ("do a general cleanup and delete every obsolete or no-longer-needed file and branch"). Approved choices: delete sc/work categories "old builds and integrations" and "historical S1 experiments"; reorganise branches and folders.

- sc/work: 44 folders deleted, 71.2 GB (manifest: sc/work/cleanup_20261203_manifest.json).
  - Kept by owner choice: frozen-game outputs, AI music, preserved_local_runs.
  - Kept because still needed: the numerical venv, the pinned Real-ESRGAN resources, the classic-mode material, OpenScreamer, DOSBox, extract, agent_consolidation, agent_generation, agent_physdata, reexport/s1-demo, and small acceptance/legal evidence.
  - No test or tool reads the deleted folders.
- Board cards: 39 links to deleted work evidence were removed from 9 cards, each with a note and the manifest path. The S1-043 legacy board link was replaced by a note.
  - 85 links to source files still return 403. This is pre-existing: Workshop serves only docs/work roots.
- Worktrees: wt/online, wt/main-current, wt/experience and wt/consolidation-stage were removed.
  - Each one's game/third_party/work junctions were removed first (targets verified intact).
  - Ignored build outputs (online 235 MB, experience build, 17 obsolete staging builds) were removed.
  - Everything untracked was either identical in main or preserved in backups/consolidation_20261202_124352/dirty.
  - The experience worktree's frozen World/S2/Rally working state was committed to feat/experience-2027 as 574c5d4. Its world_traffic.bin stays out of git and is preserved in backups.
- Branches: feat/local-install-updates was deleted (contained in main). Primary sc now checks out main.
  - Remaining branches: main, feat/experience-2027 (frozen), feat/online (frozen).
  - Tags are unchanged (37). Nothing was pushed.
- Workshop board data moved to sc/docs/roadmap (75 files copied with identical hashes; revision 72 preserved). It is tracked in main; .board-backups and the lock file are ignored.
  - Server restarted with --project-root sc, --data-root sc/docs/roadmap, --evidence-root sc/docs on port 8765.
- Final layout: <projects>/{sc (main), TSE (installed game, untouched), backups}.
- Correction, same day. Owner: "la board kanban vive in un progetto separato sul desktop" ("the kanban board lives in a separate project on the desktop"). The board data was moved out of the Screamer repository into the Workshop project: <board>/data/screamer (86 files copied with identical hashes; revision 83 and 73 cards preserved). The server runs with --project-root sc (for relative evidence paths), --data-root project-workshop/data/screamer, --evidence-root sc/docs. sc/docs/roadmap and its .gitignore entries were removed from main.
