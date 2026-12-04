# Lamborghini body geometry repair

Created 2026-11-30 18:43:50. User task 9: remove the Lamborghini's visible body holes from every viewing direction; focus on this single defect until verified.

## Scope and safeguards

- Work in the current `feat/experience-2027` checkout, not the older main checkout.
- Preserve all pre-existing tracked and untracked edits. In particular, inspect the existing `tools/repair_shadow.py` before changing anything related to it.
- No commits, branch merges, publication or distribution of game-derived assets.
- Generated diagnostics and candidate exports: `sc/work/agent_lamborghini/` only. Preserve existing production exports until a candidate passes validation.
- One GPU job at a time, gated by the existing GPU guard. CPU-heavy jobs use at most four threads and BelowNormal priority. Both guards were already active at session start.

## Plan

1. [x] Identify the model, current export/runtime path, and exact cause of missing surfaces. Preserve before-state evidence.
2. [x] Preserve the existing geometry repair; add focused regression tests and full-sphere inspection support without changing unrelated scenery, physics or art.
3. [x] Regenerate candidate assets and validate the actual engine from front/back/sides/top/bottom and oblique angles, with relevant material/rendering settings.
4. [x] Install the verified fix into the assets used by the current game, capture 15-second validation videos, inspect three frames per clip, and record results and limitations.

## Acceptance criteria

- No unintended see-through body gaps in the inspected views; intended glass, wheel arches and vents are backed by appropriate physical surfaces rather than blindly painted over.
- No dropped valid model faces, degenerate repair triangles, or introduced exterior spikes; winding/culling and opaque/transparent materials handled consistently.
- Automated tests exercise the actual defect and reject regressions.
- Real-engine screenshots and a 15-second video show the repaired car, not just a separate mesh preview.

## Progress

- 18:43: Established initial git state. Main has only pre-existing planning edits; current development is the dirty `experience` checkout at 2dfa7fd. Read savepoint handoff and current development plans.
- 18:45: Read-only exploration agent tracing car identity and pipeline. Existing CPU/GPU guards confirmed active. GPU guard reports HOLD because free RAM is below 8 GB; no GPU process launched.
- 18:50: Discovered today's pre-existing complete Shadow repair and evidence under `work/agent_experience/lamborghini/`. Existing `repair_shadow.py` seals wheelhouses, welds small seams, closes tyres and backs hub discs; the exporter already invokes it. Original exports are preserved there. Do not claim authorship of or overwrite that prior work. Historical id()-cache corruption is already fixed in current source and is not this car's current diagnosis.
- 18:55: Added asset-free repair tests (payload preservation, v4/v5, idempotence, identity guard, glass, winding and closed tyre topology) and reproducible CPU full-sphere checks including wheel steering/suspension. Added optional 8-connected background labeling to distinguish diagonal silhouette edges from holes, preserving existing default behavior.
- 18:56: Built `build/shadow-check/bin/TheScreamerExperience.exe` successfully, no compiler warnings/errors. New `--hole-check cars --hole-check-car 0` covers 792 camera views including underside and roof. Original GPU inspection only covered above-road cameras. Original saved MAP1 fails 436 of 528 neutral CPU views, establishing that the new test detects the reported defect.
- CPU installed-assets result: MAP1, MAP4 and Europe 1-1 each pass 1,584 views (4,752 total), including +/-0.55 rad front-wheel steering and +/-4 cm suspension offsets. SHA-256 asset hashes and full results are in `work/agent_lamborghini/installed_views.json`.
- Fresh MAP1 exported from original extracted data with scenery-heavy options disabled, without altering the car pipeline. Automatic repair applied and all 1,584 views passed (`fresh_views.json`); this brings successful repaired CPU views to 6,336.
- Initial GPU command rejected the unsupported `--no-music` option before rendering; corrected to `--music off`. Initial actual GPU sweep: 792 views, eight frames with one or two reported pixels. Inspected worst-case frame 88 and its pixel crop: both pixels connect diagonally to the exterior at the silhouette, not through the body. CPU eight-neighbour labeling of that actual GPU image reports zero holes. GPU flood fill now uses the same eight-neighbour definition; no pixels or small components are discarded by size. Rebuilt successfully. Final GPU day/night/fresh checks and six-angle screenshots/video are running sequentially through the resource guard.
- Six asset-free regression tests and the existing rasterizer selftest pass. `git diff --check` passes. Existing production exports and original backups remain untouched; the existing repair is already deployed, so no redundant destructive installation is needed.
- Re-read the headers of all 46 assets in the earlier installation inventory (`work/agent_experience/lamborghini/install.log`): all contain the correct Shadow hub signature and repair revision -1.0. This is an installation/identity check, not a claim that all 46 received the full visual sweep.

## Expanded scope from live user feedback

The user observed window defects, a horizontal body/floor line across the wheel, squared wheels and eccentric rim artwork while watching the validation. They explicitly requested revisiting the entire Shadow as a coherent modern model, including contacts with cars and the environment, rather than preserving polygon-count shortcuts.

- [x] Replace square alpha-masked hub quads with round, concentric wheel geometry and correctly centred rim UVs; rotation-axis tests pass (installed-game video remains a final gate).
- [x] Cut actual wheel openings out of intersecting body/floor panels and build bounded wheelhouse walls rather than overlapping transparent body rectangles.
- [x] Remove degenerate/duplicate faces, harmonize window surfaces/normals and verify interior/exterior glass coverage.
- [x] Verify visual dimensions against collision shapes and run car/car and car/environment contact checks. Independent assessment led to corrected pose-aware bounds and trace measurements; all five final-profile scenarios pass.
- [x] Version the geometry repair and upgrade already-patched assets safely, with backups and payload-preservation checks; then repeat GPU/CPU/video validation.

Important diagnostic correction: the apparent fresh-export GPU gap (388 pixels at view 156) is NOT missing geometry. A matching depth capture shows all 388 pixels have foreground depth (95..97 in the log-depth view), with zero enclosed missing-depth pixels. Paint/glass reflect the magenta diagnostic sky. Added a dedicated depth-derived Coverage debug mode in Blit.hlsl/Renderer/main (not yet rebuilt) so future automated GPU checks are independent of surface colour. Initial day/night counters also need rechecking with coverage. This does not dismiss the user's separate visible wheel/window defects; those require reconstruction.

All first-pass GPU jobs finished. The preliminary video is `docs/videos/20261130_1910_shadow_closed_body.mp4`; it is NOT final approval and still shows the defects the user identified. Six GPU screenshots are in `work/agent_lamborghini/`. The latest diagnostic source has not been rebuilt after adding coverage mode.

### Reconstruction progress (not yet accepted)

- Added `tools/shadow_mesh.py`: convex cylindrical subtraction for real wheel openings, UV-preserving clipping, conforming T-junctions, physical panel/glass thickness, circle-fit rim UVs and 64-segment profiled rims. `repair_shadow.py` now targets revision -2, can upgrade -1 exports, and reads the original atlas to centre the artwork. Tyres are now 64-segment closed rubber volumes with a real rim aperture. Installed assets remain revision -1 and untouched.
- Original wheel hubs are rectangular quads. Front hub geometry spans Z -98..91 source units (not centred on the axle); the original 0..251 / 1..254 UV rectangle is also asymmetric. These explain the rotating sprite wobble. Source rim texture is 51x51, shared by all four wheels.
- Original body pattern-6 materials include BOTH fenders and window-frame masks. Do not blanket-make them opaque: this blacks out the glazing. Current reconstruction converts fenders to solid panels before circular subtraction, and vectorizes window trim masks into actual UV-mapped polygons (`alpha_to_geometry`).
- Candidate sequence under `work/agent_lamborghini/`: reconstructed_v2, v2b, v2c, v2d, v2e, v2f, v2g. None is approved. Latest completed v2g neutral coarse CPU sweep: 14 failing views of 264 (small seams), prior v2f 24 and v2e 26; v2d had a boundary-clipping regression corrected in v2e. Latest source ALSO includes window-mask vectorization and oriented boundary balancing, not yet tested after v2g. Run from unchanged `fresh_MAP1.scrm` (-1) into a NEW candidate filename to avoid revision skipping.
- Helpers `inspect_mesh.py` and `diagnose_views.py` in the diagnostic folder report texture/pivot data and the exact back-facing triangles behind remaining holes. `diagnose_views.py reconstructed_v2g` reads that candidate's *_views.json and emits issue images.
- Collision agent completed six headless runs. Found a real pre-existing model-swap bug: PutModelFirst swapped models but left suspension caches indexed to old slots, giving 55..90 mm wheel height errors. Parent updated `src/ScreamerScene.cpp::PutModelFirst` to rebuild suspension, clear dynamic suspension/lean state, and remeasure affected line clearances. NOT yet rebuilt/tested. Baseline traces and scripts: `work/agent_lamborghini_collision/`; preserve originals before rerunning scripts (they overwrite baseline filenames).
- Collision baseline also reports a reproducible 10.743 mm Shadow tread penetration on MAP1's bank/step at t=28.533 s. No measured body/car/wall residual in default Shadow rear-end crash, but that is not proof of all rendered contacts. Check this road case after rebuilding wheels; do not shift the entire car upward to hide it. Agent report points to PhysicsTrace.cpp's simplified drawn-wheel/undeformed-wall outlines as coverage limitations.
- Coverage debug mode and model-swap fix still need a rebuild of `build/shadow-check`; its current binary only includes the earlier 8-connected RGB checker. First geometry candidate GPU shot `v2_wheels.png` showed the floor line removed, but a recessed rim hidden by the old solid tyre caps; corrected with the toroidal rim aperture afterwards. A new GPU visual inspection is required before accepting the model.

### Latest validation checkpoint

- `reconstructed_v2h.scrm` passed 1,584 CPU views with steering, suspension offsets and spinning rims. Raw assembly silhouette pixels at the wheel/floor clearance are retained in `assembly_clearances`; each involved body/wheel component is checked separately. Magnified `reconstructed_v2h_gap0_0.png` shows these are legitimate separation between moving solids, not body holes. No pixels are discarded by a size threshold. `--hole-check-body` now isolates the actual body/glass for strict GPU depth coverage.
- Steering pivots are now centred on each tread (offset changes are compensated in local vertices, so neutral wheel positions stay fixed). The Shadow signature checker recognizes the tagged rebuilt pivots. CarBox now includes the steering-dependent wheel envelope instead of a permanently enlarged collision rectangle.
- Added `CollisionWorld::TyreSupport`: analytic lower-cylinder contact against clipped local road triangles, rather than only 21 tread samples. Six standalone C++ tests cover flat road, analytic incline, a narrow kerb between the old samples, banked road, overhead bridge exclusion and invalid radius. All passed. In a 130-second Shadow race, measured maximum tread penetration fell from 10.743 mm to 0.028 mm; body/car/wall residuals were zero. That run was NOT an overall pass because retessellation exposed headlight sampling errors.
- Added matte material tag 7 (top three pattern bits) for underbody and liners; otherwise the entire body draw's clear coat made the underside reflect the background and appear transparent. New shader handling is built. Window masks are vectorized into geometry, while the actual glazing keeps its glass material.
- Final candidate files (not installed): `final_MAP1.scrm`, `final_MAP4.scrm`, `final_EU1.scrm`, `final_fresh.scrm` under `work/agent_lamborghini/`. These include corrected pivots, tighter physical arch clearances and matte tags. All were generated successfully; the ten geometry unit tests and six C++ support tests passed in task bxeui6phe, and the diagnostic build succeeded with no warnings/errors.
- Headlight sampling: retessellated white bonnet lettering initially pulled one Shadow headlight inward. Ignoring matte surfaces and requiring a more forward-facing face corrected Shadow but changed the Bullet's legacy light placement. Source now uses the stricter rule only for reconstructed material-tagged shells, leaving legacy models unchanged. This LAST change to FindLamps has NOT yet been rebuilt/tested. `contacts_v2/` and `contacts_final/` preserve failed headless lighting runs and full race traces; do not overwrite them. `check_shadow_contacts.py` stops on engine failures and expects a fresh output directory.
- Current GPU job: bu5t0kydp, 792 HD depth-coverage views of `final_MAP1.scrm` with `--hole-check-body`. Its log is `body_depth_final.log`; wait for its completion before another engine or build. Candidate HD sidecars were hardlinked from original assets (MAP1, MAP4, Europe where present), so the test uses real HD materials. The car-0 headlight rule in the built executable already matches the pending source rule; only legacy models still need the rebuild.
- `upgrade_shadow_assets.py` is written but NOT run with --apply. It uses an explicit inventory, backs up originals, validates unchanged mesh-buffer prefixes/non-car part headers/atlas/path/chunk payloads, and atomically installs only after validation. Intended inventory: earlier `work/agent_experience/lamborghini/install.log` (46 files). All production assets and the existing release executable remain untouched.
- User asked for the three original games' car rosters; answered in chat with IGCD sources. Reconstruction remains focused on Shadow. No publication, commits or merges.

### Current state: preserve the exterior silhouette

- The installer smoke test passed on an isolated copy (`install_smoke/`), verifying original vertex/index prefixes, non-car part headers and the entire atlas/path/chunk payload; its backup is `install_smoke_backup/`. Production files remain untouched.
- `motion_MAP1/MAP4/EU1/fresh.scrm` include the full bump/droop envelope. Twelve geometry tests passed, including opaque wheel artwork and motion clearance; a genuine fresh exporter run generated `motion_fresh.scrm` successfully.
- Collision iterations exposed, then fixed, remaining small discrepancies: post-contact racing-line reprojection could leave a 4.47 mm box residual; spring lean changed the drawn body after the contact solve. Rendering and collision bounds now share `BodyLocal`, bounds use unique actual shell points cached by pose, and a position-only stabilization follows spring updates without duplicate impulses. External callbacks that update the local pose are distinguished from remote cars. The trace now uses actual independent wheel transforms and covered texels for legacy masked rim quads, instead of rotating wheels with the body or counting invisible square corners.
- Task btu16o88h passed all five headless scenarios using `motion_MAP1.scrm`. Evidence: `contacts_pose/contacts.json`, logs and traces. 13,805 simulated frames total: zero measured Shadow body/car/wall and box overlap; maximum tread penetration 0.0282 mm; initial wheel error zero in all swaps. Intended rear/wall/T-bone/side contacts were independently confirmed in the logs. Builds were successful. The test script now also rejects non-finite traces and scenarios that never exercise their intended contact.
- GPU task b1hri9wjq passed four 792-view body/glass depth sweeps: day HD with default damage enabled, night HD, Europe HD, fresh non-HD/non-RT. `gpu_verified.json` records 3,168 zero-hole views. Seven normal-colour screenshots are `verified_*.png`.
- IMPORTANT: do NOT install the motion candidates yet. Reviewing those screenshots revealed that the uniform, enlarged circular opening removes bonnet corners (particularly clear in verified_front.png and verified_roof.png). Numeric coverage is not enough. This is being fixed by using directional 3D support planes for the wheel movement, tapering the outer opening while retaining the wider inner cavity. `shadow_mesh.py` now builds a swept profile and a piecewise radial liner that follows its plane-envelope breakpoints; `repair_shadow.py` uses the real tread centre for that profile. No physics changes are planned unless tests reveal another actual failure.
- Current CPU task bf316t15z builds/tests `profile_MAP1.scrm`, times reconstruction, and runs a coarse 264-view check (`profile_views.json`). Wait for its completion before another heavy job. Then inspect front/roof/wheel-detail GPU views to confirm the bonnet silhouette is restored before generating the other profile candidates or installing anything.
- One later Renderer.cpp change is not in the current diagnostic binary: coverage mode uses the opaque depth-writing PSO for glass overlays, so valid transparent panes cannot be mistaken for missing surfaces. Normal colour rendering is unchanged. Rebuild before final deployment.
- Main checkout/git branch remain unchanged; all source edits are in the experience worktree, all generated evidence is local. No commits, merges or publication.

### Final-profile validation in progress (2026-12-01)

- `profile_MAP1.scrm` passed 264 coarse CPU views and front/roof/wheel-detail GPU inspection. The tapered 3D clearance restores the red bonnet/fender contour; the wheel no longer has the body/floor line across its disc. Windows are coherent, and the underside is matte. Evidence: `profile_front.png`, `profile_roof.png`, `profile_wheel.png`.
- Reconstruction took 30.62 s for MAP1. Added an optional per-batch content-addressed cache to avoid rebuilding identical cars for every track variant: SHA-256 covers selected car part definitions, canonical local vertex/topology data and atlas bytes; outputs rebase vertex/index offsets per file. It does NOT use object ids. The new regression checks shifted buffer layouts/different trailing payloads against an uncached result, and invalidation on texture changes. All 13 geometry tests passed.
- CPU task bu4vxkd66 is generating `profile_MAP4`, `profile_EU1`, `profile_fresh`, checking all four profile files (1,584 views each, four single-threaded low-priority workers), rebuilding the diagnostic binary including glass depth coverage, and running all five contact scenarios into `contacts_profile/`. Wait for completion before a new heavy/GPU job.
- Next GPU command: `C:/Python312/python.exe -I work/agent_lamborghini/verify_motion_gpu.py profile` (absolute script path in practice). The helper now takes motion/profile, uses unique prefixed logs/images, verifies exactly 792 zero-hole views per case and writes `profile_gpu_verified.json`.
- After both final-profile suites pass: check no engine is running; install the 46 explicit inventory targets with `upgrade_shadow_assets.py --apply` into a new backup folder, preserving hashes/payloads; update the experience Release build (back up the old binary first); capture a NEW 15-second video from the installed assets and inspect frames 1/7/13 s. The old 19:10 video is preliminary and not the final result.
- All production assets and the existing Release executable remain unchanged at this checkpoint. The latest source is not committed; main's initial edits are preserved.

### Last remaining validation detail

- The first four-file profile sweep passed MAP1, MAP4 and Europe (1,584 views each); fresh export reported one pixel. Investigation proved the assembled clearance pixel is at (245,270), while the component-only backface warning is at (133,398), fully occluded by another part. The classifier incorrectly associated two different pixels. It now restricts component warnings to pixels visible in the assembled car and retains the hidden warnings in the report. A dedicated regression tests this; no size threshold was introduced.
- Task bo23aky7w is running all 14 geometry tests, repeating the fresh-export 1,584-view sweep, hash-checking/merging it with the three already-passed profile results into `profile_all_views_final.json`, rebuilding, and running contacts into `contacts_profile/`. Source geometry is unchanged by that diagnostic correction.
- `deploy_verified.py` is prepared under the diagnostic directory, but NOT executed. It refuses to run unless final-profile CPU/GPU/contact reports pass and baseline production hashes match; checks no engine is running; backs up Release files; builds Release; upgrades the 46 explicit assets with per-file backups and unchanged-buffer/payload verification; then verifies the installed model and records two 15-second clips (inspection and driving), extracting frames at 1/7/13 s for final human/model review. It writes `deployment.json` only after successful installation/recording. Do not execute it before final-profile GPU verification.

### Ready for final GPU gate and deployment

- Final-profile CPU results: 6,336 views, zero visible-hole findings (`profile_all_views_final.json`). Final-profile contact results: five scenarios, zero measured body/car/wall or box overlap, maximum tyre penetration 0.05693 mm (`contacts_profile/contacts.json`). The slight numerical change from the earlier 0.028 mm result is recorded, not hidden.
- Fourteen geometry/checker regression tests passed in bo23aky7w. Python syntax checks and `git diff --check` pass (Git only notes a normal LF/CRLF conversion for ScreamerScene.h).
- Installer dry-run confirms all 46 intended production assets are still eligible. No production asset or Release binary has been updated yet; disk space is ample.
- GPU task bzlly12u5 is currently running `verify_motion_gpu.py profile`. Wait for its completion, confirm `profile_gpu_verified.json` contains four successful 792-view cases and inspect the profile-prefixed normal-colour captures.
- Then run the already-written `work/agent_lamborghini/deploy_verified.py` with C:/Python312/python.exe -I. It handles checked backups, Release build, installation, installed-asset coverage, and 15-second inspection/driving recordings. On success, read `deployment.json` and visually inspect all six extracted video frames; update this plan and report the actual video/backup/executable paths. Do not mark the task complete before that.

### Deployment running

- Final GPU profile verification completed: four sets of 792 views, 3,168 total, zero body/glass hole pixels (`profile_gpu_verified.json`). Inspected `profile_verified_front.png`, `profile_verified_wheel_detail.png` and `profile_verified_underside.png`; contour, glazing, wheel/floor separation and matte underside are correct.
- Deployment's first preflight stopped before any writes because PowerShell returned failure when no matching engine process existed. Corrected the read-only process check to enumerate/filter and explicitly return success for an empty result; no guard or permission was bypassed.
- Current deployment task: b89nuigpa (`deploy_verified.py`). It performs backups, Release build, 46 asset upgrades, installed coverage, then two 15-second recordings and frame extraction. Wait for its completion; read `deployment.json` on success and inspect all six frames before final approval. Do not start a parallel engine or heavy job.

### User follow-ups during deployment

- User explicitly asked to see the video as soon as it is ready. Watcher task blbfpg8r6 (`open_finished_video.py`) waits on filesystem/writer completion, verifies 900 frames / 15 seconds, then opens `docs/videos/20261201_004737_shadow_inspection.mp4` with the default player. It writes `work/agent_lamborghini/video_opened.json` on success. Do not open the preliminary video or an incomplete MP4.
- User then requested a reusable skill AFTER the video, to fix another car. Agreed name: `/fix-car`, with game and car arguments. Create it only after the video is ready/opened. Make it a project skill discoverable from the main `sc` working directory, with model-specific diagnosis/reconstruction, resource guards, true geometry/UV/pose/collision checks, backups, active-asset installation and real-engine video validation. Never blindly apply Shadow dimensions/identity assumptions to another model. Preserve the existing worktree/dirty-state rules, and do not infer authorization to rebuild all cars.
- Deployment remains task b89nuigpa. Its backup stamp is 20261201_004737. Read its final `deployment.json` and all six video samples when it completes; watcher success only proves the first clip is ready, not that the whole deployment/second clip has finished.

## Completed deployment and video review - 2026-12-01

- Deployment task b89nuigpa completed successfully. All 46 inventory assets were upgraded to reconstruction revision -2 with verified backups, unchanged original mesh-buffer prefixes/non-target part headers, and byte-identical atlas/racing-line/trailing-chunk payloads.
- Backups: `sc/work/agent_lamborghini/backups_20261201_004737/` (`assets/manifest.json` plus `previous_release/`). Runtime: `wt/experience/build/release/bin/TheScreamerExperience.exe`; its SHA-256 matches `work/agent_lamborghini/deployment.json`. Deployed MAP1, MAP4 and Europe first-leg files match their validated profile candidates byte-for-byte.
- Validation: 14 geometry/checker tests and six C++ tyre-support tests; 6,336 final-profile CPU views; 3,168 candidate GPU views plus another 792 zero-hole body/glass views using the installed Release/assets. All five real-contact scenarios pass; no measured body/car/wall or box overlap, maximum tyre/road residual 0.05693 mm. These are finite undamaged-model/contact checks, not a proof of every possible camera position, damaged state or networked collision.
- Final videos in the user's requested `sc/docs/videos/` folder, each verified 15.000 seconds, 900 frames, 1920x1080 at 60 fps:
  - `20261201_004737_shadow_inspection.mp4` (scenery intentionally hidden to expose the model).
  - `20261201_004737_shadow_drive.mp4` (normal driving).
- Inspected all six extracted samples at 1, 7 and 13 seconds (`inspection_*s.png`, `drive_*s.png`). Body, windows, wheel placement and wheel/floor separation are coherent. The inspection clip was opened automatically at 01:00:05 at the user's request; marker `video_opened.json` confirms the completed-file launch.
- After the video was ready/opened, created the requested manual project skill `/fix-car` under the main checkout: `.claude/skills/fix-car/SKILL.md` and `references.md`. Its separate plan is `sc/docs/plans/20261201_010315_fix_car_skill.md`. It derives each selected vehicle's parameters rather than applying Shadow-specific assumptions blindly.
- No commits, merges or publication. Main's existing edits were preserved; only the explicitly requested skill and its plan were added there. Source implementation remains in the experience worktree.

## Reproduction

From this checkout, use the shared numpy-enabled environment `../../sc/tools/.venv/Scripts/python.exe`.

- Unit tests: `python -I tools/test_repair_shadow.py -v`.
- CPU view audit: `python -I tools/check_shadow_views.py work/MAP1.scrm --out work/agent_lamborghini/recheck.json`.
- GPU sweep (after the guard allows it): `build/shadow-check/bin/TheScreamerExperience.exe --track work/MAP1.scrm --hole-check cars --hole-check-car 0 --paused --mode off --no-streamline --width 1920 --height 1080 --no-damage --no-effects --music off`.
- Add `--hole-check-from N --hole-check-hold --frames 1 --screenshot FILE.png` for one view; `--hole-check-look` uses normal sky/lighting for inspection rather than the diagnostic magenta background.
- The diagnostic build is separate from the existing release executable; no main-branch changes or commits were made.
