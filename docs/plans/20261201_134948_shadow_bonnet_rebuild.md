# Shadow bonnet surface rebuild

Created 2026-12-01 13:49:48.

## Request and acceptance

The user rejected the flat-red bonnet repairs as visible patches and asked for a proper reconstruction followed by a rotating preview. Continue from the existing dirty experience worktree without discarding unrelated changes. The rejected material-only candidate is `work/agent_shadow_bonnet/paint_MAP1.scrm`; installed `work/MAP1.scrm` remains revision 2.

The result must have continuous, coherent bonnet surfaces, UV/texture detail and shading across both repaired areas, not uniform-colour cover polygons. Preserve the recognizable model, legitimate openings, glazing, tyre steering/suspension clearance and unrelated assets. Zero GPU holes alone is insufficient acceptance.

## Steps

1. [x] Diagnose the actual source panel, wheelhouse/exterior intersection and original/HD texture mapping; preserve baseline evidence.
2. [x] Replace the local patch approach with coherent surface reconstruction and regression coverage. Keep the repair integrated with fresh exports and revisioned upgrades.
3. [x] Generate a new candidate from the installed baseline in a fresh output directory; run CPU geometry/payload-preservation and material continuity checks (posed visibility check still running under step 4).
4. [x] Run serial real-engine front/quarter/top and body coverage tests; inspect both sides and sample steering/suspension/spin poses. Iterate if any repair boundary remains visible.
5. [x] Record and inspect a 15-second 1080p60 full rotation and open it for the user. Report what is actually validated and whether installation occurred.

## Safety and scope

- Generated data: `sc/work/agent_shadow_bonnet/rebuild_20261201_134948/`.
- One GPU job at a time, fresh GPU/RAM guard, BelowNormal CPU jobs, at most four worker threads/logical processors. No threshold bypasses and no unrelated process changes.
- Keep existing diagnostic runs, source backups and production assets intact. Do not silently deploy the 46-file inventory: first satisfy visual/geometry gates and obtain installation authorization if required.
- No commits, merges or uploads. Game-derived evidence stays local.
- Final previews must be actual GPU rendering, not software stand-ins or edited screenshots.

## Progress

- Baseline confirmed at 13:49. Prior runtime and rejected-candidate evidence are in `work/agent_shadow_bonnet/gpu_20261201_131820/`.
- The original `shadow_bonnet.py` collapsed all UVs within rectangular bounds to one red texel and copied one face normal. The earlier tests asserted redness and zero holes, but did not protect texture gradients or coherent surface shading.
- Diagnosis: both original bonnet wings share the same 65x35 texture tile. Only Shadow's active body references it; no other active material aliases the repaired texels. The unwanted right-hand painted recess also crosses the adjoining source faces 82/111, so cleaning only one face or assigning a different material there would leave a seam. The source/HD masks preserve the main bonnet bevel, number, headlights, upper seam and all other texels. Evidence: `texture_diag/cleanup_evidence.json`.
- Replaced constant-texel rectangles with complete-panel spatial UV mapping fitted to the surviving original panel. Reuse the real, clearance-safe exterior skin instead of adding cover polygons; smooth its shared vertex normals. Preserve inner wheelhouse walls and physical shape. Added `shadow_bonnet_texture.py`: bounded harmonic continuation of neighbouring paint gradients in the original and HD tile, alpha and all other pixels unchanged. Original material IDs and HD metadata remain unchanged. Revision is now -4.
- Repair/export integration stages SCRM plus HD sidecars before replacement, with rollback on failed bundle installation. Updated the explicit inventory upgrader to back up HD sidecars and verify the precise allowed atlas edits plus unchanged trailing chunks. No inventory upgrade has been executed. Rejected revision-3 candidates are not used as input; start from production revision 2 or source exports.
- 38 synthetic tests passed (8 bonnet / 16 texture-sidecar / 14 vehicle geometry). The first real candidate additionally exposed interpolated normals on unnecessarily split lower surfaces; tightened spatial selection and normalized generated normals, preserving this failed attempt as `surface_r1_MAP1.scrm`.
- Accepted CPU candidate: `surface_r2_MAP1.scrm`, SHA-256 `1957e3e4dce23846a19dab1abb58acd70494361abb312a243f35c53fdaccc415`. Bounds unchanged, all original mesh buffers/unrelated parts/wheels unchanged; body area 112.06462999 -> 112.06463111 m2 (partition rounding only). 139 allowed source texels and 2310 allowed HD pixels change; alpha, other pixels, HD binary and trailing chunks are unchanged. Source SCRM/HD hashes are unchanged; candidate idempotence passes. Details: `surface_r2_MAP1_validation.json`.
- Real RTX 4070 / existing release: front, both quarters and overhead 1080p captures inspected; the previous flat red rectangular borders are absent. Original-texture and night-lighting captures also inspected. The strict body coverage sweep passes: 792 frames, zero holes, zero hole pixels (`surface_r2_coverage.log`). This is still a candidate, not an installed asset.
- The additional 528-view CPU visibility check at 544x320 initially FAILED on `surface_r2_MAP1.scrm`: exactly one new back-only pixel at (y138,x321), elevation 8 / azimuth 270 / radius 5.8, in all three wheel poses. A targeted baseline comparison confirmed zero such pixels in installed revision 2. Did not weaken thresholds or accept that candidate. Stitched the new attribute cuts into neighbouring faces with local conforming seams, then re-normalized the interpolated normals.
- Final candidate: `surface_r3_MAP1.scrm` (repair revision -4), SHA-256 `35e003a61b39eb9fb1fa75c433738d25ea96861bd605403d3a8c91b5c4daf785`. Its 528-view CPU sweep passes with zero findings for neutral, steering/bump/spin and opposite-steering/droop/spin poses. Intentional assembly-clearance pixels remain recorded separately, not discarded. The exact previously failing views now match baseline coverage pixel counts (`failed_view_comparison.json`).
- Final GPU sweep: 792 frames, zero holes, zero hole pixels (`surface_r3_coverage.log`). Final synthetic tests: 42 pass (9 bonnet / 16 texture-sidecar / 17 geometry/integration/rollback). Final SCRM and HD sidecars remain byte-identical after an idempotent repair. The current-revision path also refreshes HD packs copied/generated later instead of skipping them solely on the body revision.
- Final rotation recorded and opened: `sc/docs/videos/20261201_1433_shadow_bonnet_rebuilt_360.mp4`. Verified H.264, 1920x1080, 60 fps, 900 frames, exactly 15 seconds. Inspected frames at 1, 7 and 13 seconds: front quarters/rear, full car visible, former rectangular bonnet patches absent. Existing orbit camera, 5.8 m radius / 2.6 m height, no opponents, scenery/HUD hidden for inspection. No engine rebuild or renderer code change was required. GPU watchdog stopped after the last render.
- Scope/remaining deployment gates: source tools and a separate candidate bundle are updated; production revision-2 assets and HD pair are untouched. No 46-file inventory installation, fresh real-game export sweep, night-asset inventory sweep or new dynamic contact scenarios were performed. The repair preserves wheel buffers, clearance geometry and unrelated physics code; pose coverage is sampled, not proof of every possible collision. Existing HD helper explicitly supports SCHD v1 and fails safely on unsupported pack formats. Before a batch deployment, validate the actual inventory/formats and use verified backups.
