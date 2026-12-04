# S1 demo merge assessment

Created 2026-12-01 22:38:25.

## Request and constraints

Determine which advances should reach the main branch for a demo showcasing the best current Screamer 1995 work. This is assessment/planning only: no merges, commits, branch switches, installations or feature implementation. The repository currently has `main`, not a local `master` branch. Preserve all dirty worktrees and local game-derived assets. Screamer World, Screamer 2 and Rally remain frozen. Network/menu restriction S1-062 remains Backlog, not authorized for implementation by this assessment.

## Steps

1. [x] Inventory branch ancestry, worktree state and already-integrated feature branches.
2. [x] Reconcile committed integration/experience advances, current uncommitted changes, local asset candidates and verification evidence.
3. [x] Recommend a demo scope and dependency-ordered merge/preparation set, distinguishing ready, conditional and excluded work.
4. [x] Record precise blockers and a non-destructive integration/acceptance procedure; report findings without executing it.

## Initial observations

- `main` is at `babfadf`; `integration` at `84170b7`; `feat/experience-2027` at `2dfa7fd`.
- Many feature worktrees remain checked out. Their mere existence does not imply they need separate merges; verify ancestry first.
- Latest Shadow bonnet/cabin/mirror generators and local candidate assets have not been committed/installed. The mirror cards are Verification, not Done. Their tested runtime differs from the working release.
- The current `sc` checkout has pre-existing modified/untracked documents and `.claude/`; leave them intact.

## Recommendation

Use committed `feat/experience-2027` as the consolidated integration base, then add a deliberately selected S1/Shadow dependency closure on a NEW demo staging branch/worktree. Do not merge every old feature branch, do not import the whole dirty experience worktree, and do not update main until the resulting source/build/asset bundle passes S1 acceptance.

This base already contains historical World/S2/Rally and LAN code. Retaining that existing code is not an authorization to develop or expose those projects. Do not merge their further experiments. For an interactive S1-only menu demo, S1-062 will be a separate prerequisite when the user explicitly activates it; it remains Backlog now. A direct, explicitly selected S1 launch avoids depending on that unfinished menu gate for an initial local showcase.

## Git facts

- `main` -> `integration`: 0 commits unique to main, 283 unique to integration.
- `integration` -> `feat/experience-2027`: 0 commits unique to integration, 75 unique to experience. Thus main is an ancestor of the consolidated experience head, 358 reachable commits behind it.
- These are local branches; no Git remote is configured in this checkout. No local `master` branch exists.
- Only `main` and `feat/experience-2027` have dirty worktrees in this inventory. Experience has 44 modified tracked files plus untracked tools/docs/assets (75 status entries). None are staged.
- `main` already had unrelated document/skill changes. This assessment adds only its own plan and ignored local inventory scripts/results; it does not clean or alter those earlier changes.
- Exact inventory: `work/demo_merge_assessment/20261201_223825/git_inventory.json`.

### Already consolidated: no separate feature merge needed

`integration` and the heads for physics, original HUD, RT reflections, props3d, damage, content pipeline, multiplayer, track variants, photoreal textures, vegetation, effects, lighting/weather/tuning, cockpit/r2, postfx, jet scorch, environmental damage, far grass, street lamps, soundtrack and glitch fixes are ancestors of experience. Frontend and route maps are also ancestors. The frozen World/S2/Rally/regional work already in this history is not new work to activate for the demo.

Some feature refs look unmerged by ancestry but have already been copied:

| Feature ref | Evidence in experience | Action |
| --- | --- | --- |
| experience-relief `0383ac7` | Patch-equivalent to `86551fc` | Do not merge again |
| experience-linear-tour `12a9287` | Patch-equivalent to `8c661c4` | Do not merge again; World remains frozen |
| experience-retro-exports `8d39a3d`, `5e2bef2` | Both patch-equivalent to experience history | Do not merge again |
| experience-variety, three commits | All patch-equivalent to experience history | Do not merge again; World remains frozen |
| experience-assets `36c76e1` | Same `tools/content_index.py` tree as integrated `d75ed10`; remaining distinction is documentation/context | No extra feature merge justified |
| experience-driver `011049d` | Integrated counterpart `3b8809b` with subsequent/contextual differences, not patch-identical | Do not blindly merge the older World variant |

### Genuinely separate branches

| Branch | Value to S1 demo | Recommendation |
| --- | --- | --- |
| `feat/waterfalls` (`8d0bdf6`, 9 unique commits) | MAP2 water/mist and original animated scenery/flags/signs/sea | Best next optional visual/fidelity addition, but conditional: source builds/CPU traces/previews documented, GPU turn still deferred. Needs current-runtime integration, regenerated S1 exports, animated HD packs, RT/shadow checks and performance evidence before promotion. |
| `feat/terrain-blend` (`4647760`, 2 unique commits) | Soft asphalt/grass/dirt transitions | Not plug-and-play. GPU turn pending and material-bit encoding conflicts with the current Shadow tags; resolve the format contract first, then validate S1 only. |
| `feat/physics-data` (`3c301f9`, 2 unique commits) | Original S1 car/reference data and surface metadata | Reference/tooling input for S1-023/024, not proof of original-faithful handling. Do not bundle a physics retune into this visual demo merge. If later selected, extract S1/shared pieces without resuming S2/Rally adapters. |
| `feat/online` (`7c0552c`, 5 unique commits) | Lobby/ICE/TURN/online services | Exclude; Network Play is not this demo's scope. |
| `docs/savepoint-20261129` (`2783641`) | Handoff and resource guard scripts | Optional development tooling/documentation only. Reconcile selected files rather than importing a stale roadmap wholesale. |

Evidence for terrain incompatibility is concrete: its branch puts terrain blend in pattern bit 31 and HD IDs in bits 16..30, whereas current `src/Scene.h` reserves bits 29..31 for surface/accessory tags and masks HD IDs to 13 bits (`0x1FFF`). The terrain shader decodes `0x7FFF`. A clean textual merge would not prove semantic compatibility with Shadow tag6/tag7 materials.

## Uncommitted S1 packages to preserve together

### A. Tagged-material compatibility

Take the coordinated S1-required material-layout changes in `src/Scene.h`, the HD masks/material behavior in `shaders/Scene.hlsl`, and the corresponding load/KeepCarsOnly handling in `src/ScreamerScene.cpp`. Retain the narrow tag-preserving HD-assignment compatibility hunk in `src/CourseScene.cpp` without its unrelated traffic changes. This is a shared contract, not independent whole-file picks.

### B. Shadow body, cabin and mirrors

Include the guarded tools and their tests: `repair_shadow.py`, `shadow_mesh.py`, `shadow_bonnet.py`, `shadow_bonnet_texture.py`, `shadow_glazing.py`, `shadow_interior.py`, `shadow_mirrors.py`, `mirror_optics.py`, `add_shadow_mirrors.py`, and the corresponding `cockpit3d.py` and S1 exporter hooks. The cockpit module already imports the Shadow interior/mirror dependencies; taking the caller without the untracked modules breaks generation.

Pair exterior assets with the tag6 chassis exclusion in `src/ScreamerCollision.cpp`, pattern8 clearcoat suppression in `shaders/Scene.hlsl`, and cockpit paint/lining exclusions. Keep both exterior mirrors and the accepted thin interior design, with its documented 68.99% optical coverage limit. Do not claim new breakaway physics.

The exterior mirror stage remains explicit after revision-5 body generation. A fresh export alone does not recreate the revision-6 mirrors. Latest complete local evidence: `work/agent_shadow_mirrors/20261201_194926/candidate_manifest.json`; notes in `wt/experience/docs/roadmap/shadow-mirrors-verification.md`.

### C. Contact/suspension corrections: separate validation gate

The dirty contact work spans `CollisionWorld.*`, `ScreamerSuspension.cpp`, `ScreamerCollision.cpp`, `ScreamerScene.*` and `PhysicsTrace.cpp`, including analytic tyre support, BodyLocal, reconstructed-body lean, actual body/steered-wheel bounds, cache/model-swap handling and settling. Preserve its dependency closure if included. The narrow mirror tag6 exclusion is separable from the larger rewrite.

Run tyre fixtures, kerbs/banking/full steering, legacy and reconstructed car selection, wall/rear/T-bone contacts and frame-time checks on the final staged combination. Mirror baseline-vs-candidate trace equality uses the SAME runtime on both assets; it does not validate every unrelated dirty physics change against main or the original game.

### D. Coverage diagnostics and developer tooling

Keep the depth coverage and selected-car/body sweep unit together: `HoleCheck.*`, relevant `Renderer.*`, `Blit.hlsl`, `main.cpp` and `hole_finder.py` hunks, plus Shadow view/contact checks. The newest `--hole-check-png-all` option is evidence selection only. Retain the raw combined-mirror failure and its component-clearance qualification; do not turn it into a false zero-hole pass.

The local board and `.claude` skill definitions are a separate management/developer package, not required to render the demo. No local settings, private memory, extracted data, binaries or videos should be swept into a source commit. The bulk upgrade utility may be preserved as tooling without running it.

## Explicitly exclude from a wholesale dirty-tree import

- World traffic models/assets and the traffic hunks in `CourseScene.*`; `build.bat` currently unconditionally copies untracked `content/traffic/world_traffic.bin` and credits, so taking that build change without those assets breaks a clean build. Keep the S1 build free of that unnecessary dependency.
- World route topology, variable stage counts, route maps/layouts/scenery and open-tour changes in `Course.*`, `RouteMap.cpp`, `tools/route_*`, `tools/scenery_kits/`, `tools/content/open_tour.py` and associated builders.
- S2/Rally-only road-kind/export changes and their World propagation. Keep common ABI support only where the S1 package requires it.
- Uncommitted `PlayerCar.*` drift tuning (including a much larger chassis drift allowance). It affects ordinary races too, not only World, and is not part of a bonnet/mirror repair. Original-faithful drift remains S1-024, not verified by visual polish.
- Broad `Effects.*` surface-classification changes until S1 asphalt/tunnel/off-road dust/skid behavior is checked. These are mixed with small shared fixes and are not safe whole-file picks by default.

No destructive cleanup or reversal of these excluded changes is proposed. They stay in their existing worktree/branch state.

## Asset and launcher gap

Read-only inventory of `sc/work/MAP1.scrm` through `MAP6.scrm`:

- All six exist and still have Shadow revision marker **-2**.
- All six have `_hd.bin` / `_hd.png` pairs.
- None has a default `<track>_cockpit.bin` or `<track>_skyhd.png` alongside those root exports.
- This says nothing about alternative explicit sidecars in agent output folders; it is not a claim that no cockpit/sky assets exist anywhere.
- The latest repaired/glazed/cockpit/mirror Shadow bundle is a separate **MAP1 candidate**, not installed across all tracks.

`ContentIndex::FindDefault` looks for `work/content_index.json`, then `work/agent_frontend/content_index.json`. The latter exists and points S1 MAP1 to `../MAP1.scrm`. CLI and saved settings can override the index (`main.cpp` RunFrontend), so the demo must use an explicit manifest/index/settings profile rather than assuming a double-click uses the newest assets. The historical launcher only exports missing files; existing stale files may remain stale.

A code merge is therefore insufficient. Stage a bounded local demo asset directory with paired SCRM/HD/cockpit/sky and an explicit content index. If the demo exposes all six tracks, refresh and check each; do not copy MAP1-indexed geometry or UVs blindly into different atlases. Do not overwrite the shared `work` junction's production files during preparation.

Exact header/presence inventory: `work/demo_merge_assessment/20261201_223825/asset_inventory.json`.

## Suggested demo scope

First coherent candidate: offline S1, Shadow as the polished hero car, quick race with AI, original HUD, cockpit/exterior cameras, HD/RT presentation, day/night and wet weather, vegetation/props/crowd, lights/effects/damage already present in the consolidated source. Start with the verified MAP1 bundle and add only base S1 circuits whose final assets pass acceptance. Other cars can retain their existing verified level; do not present them as equally rebuilt.

For a broader 'best advances' showcase, waterfalls/animated scenery are the first extra branch worth qualifying, followed by terrain blending after the bit-layout conflict is resolved. Neither is currently a ready-to-merge verified visual package.

Do not label the demo a complete original-fidelity S1 release: original drift handling, full modes/progression, sound-effects scope, all-car conversion, fresh-profile deployment and broad current-build acceptance have open board items. Historical variants also have documented lamp-placement freshness limitations; prefer base circuits initially.

## Proposed execution order (NOT executed)

1. Preserve exact refs, dirty diffs and untracked source inventory; create a new demo staging worktree from committed `2dfa7fd`. Do not stash/reset/clean the existing worktrees.
2. Add logical reviewed commits for A (shared material contract), B (Shadow dependency closure), C only after its dedicated acceptance, and D (tests/diagnostics). Exclude traffic/build dependencies, new drift tuning and frozen-project experiments. Inspect every staged diff; no blanket `git add .`.
3. Build from the clean staging checkout with a separate BUILD_NAME and four-thread BelowNormal limits. The existing successful dirty-worktree binary is not proof that this selected subset builds.
4. Generate/stage matching local S1 assets and explicit launch metadata/profile. Preserve production assets. Activate S1-062 only with separate authorization if the demo is to expose the full interactive menu; it remains Backlog during this assessment.
5. Run exact-candidate CPU/menu/race/contact regressions and guarded GPU checks: Shadow day/night/RT/fallback/clearance, representative S1 tracks, AI/race completion, weather, effects/damage, performance and a sustained run. Record inspected 15-second milestones and hash the final source/runtime/asset manifest.
6. Optionally qualify the separate waterfall/flipbook and terrain-blend packages in their own stages; rerun combined acceptance after each. Do not wait on original-physics redesign just to demonstrate the visual improvements, but document that fidelity is still pending.
7. Only then, on explicit implementation/merge authorization, promote the tested staging branch to `main`. Git ancestry currently allows a fast-forward if main stays unchanged; recompute at execution time. No push target is configured or assumed.

## Evidence limitations and completed assessment

Historical integration round 5 documents strong CPU coverage but deferred combined GPU checks. Later experience documentation records a 300-second/18,000-frame mixed-game demo; that is useful prior evidence, not an S1-only certification of the new selected source subset. Latest Shadow tests are stronger and specific (92 regressions, 1,200-frame same-runtime equality, 243 visibility samples, three inspected clips), but apply to their exact bundle/runtime, not all six root exports.

This assessment ran Git/header/API reads only plus local report generation. No merge/conflict simulation, build, GPU session, feature change, installation, commit, push or board-state update was performed. Two read-only agents supplied bounded documentation and dirty-diff assessments; their findings were reconciled with direct ancestry, material-layout and asset-header checks.
