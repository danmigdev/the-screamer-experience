# The Shadow's bonnet keeps its original texture

Created 2026-12-04 20:41:55. Issue #84 (part: audit entry E31). Branch `cleanroom/bonnet-original` from `main`
(`6f9372e`), worktree `wt/bonnet`. Evidence, scripts and logs: `sc/work/agent_bonnet/20261204/` (local only, never
committed); the frames for the owner: `sc/work/owner_review/20261204/bonnet/` (local only: pictures of game-derived
content, never committed or attached). A proposal for the owner's visual review: nothing is merged before the owner
has seen the before/after frames and approved.

## Goal

The owner's request (2026-12-04): the Shadow's bonnet texture has a vent painted on it in the original. The local
generation paints over that vent (`tools/shadow_bonnet_texture.py`: harmonic inpainting inside a hand-drawn outline on
the bonnet's texture tile, in the exported atlas and in any HD pair next to it). The owner finds the result ugly and
wants to see the bonnet with its original texture: no repaint, the original painted vent upscaled like the rest of the
car. The 3D bonnet rebuild (`tools/shadow_bonnet.py`: the bonnet panels over the front wheels with their complete
spatial mapping) stays.

Removing the repaint also settles audit entry E31 of #84: the outline and the tile size it is drawn in are per-car values
from the game's texture written in the code (`docs/plans/20261204_195013_shadow_values.md`, "Why E31 stays"). With the
repaint gone there is nothing left to replace.

## What the repaint was and what depends on it

- Introduced by the bonnet rebuild of 2026-12-01 (`docs/plans/20261201_134948_shadow_bonnet_rebuild.md`, revision -4):
  both bonnet wings map the same texture tile, and the painted vent on it shows on both; the owner had reported two dark
  breaks over the front wheels (`docs/plans/20261201_081617_shadow_bonnet_seams.md`), partly exposed wheelhouse liner,
  partly the vent's dark texels. The rebuild covered the liner with the panel's own mapped skin (geometry, kept) and
  inpainted the vent (texture, removed here).
- `tools/repair_shadow.py`: `prepare_bonnet_atlas()` found the bonnet's material through `shadow_bonnet.bonnet_reference`,
  refused a material aliasing the repainted texels and called `clean_atlas()` before the reconstruction; `repair()`
  called `repair_hd_sidecars()` on an HD pair next to the source (copied, repainted, to the destination), and for a
  current-revision car repainted an HD pair made later, in place.
- The geometry does not read the repainted texels: `restore_bonnet_paint()` takes the atlas but uses only the faces and
  the front tyres; `alpha_to_geometry()` reads alpha, which the repaint never changed; `round_hub()` reads the hubs' own
  material, which `prepare_bonnet_atlas()` proved distinct from the repainted texels. The reconstruction cache keys on
  the atlas within one run only. So the geometry, its UVs and every part are the same with or without the repaint; only
  the bonnet tile's texels in the atlas differ (checked on the owner's export below).
- The HD stage (`tools/hd_textures.py`) upscales the exported atlas: with the repaint gone it upscales the original
  tile, vent included, like every other texture. No other tool or the engine refers to the repaint.
- The recipes run the HD stage after the export, so the HD pair repair never ran in a generation; it served only manual
  re-exports next to an existing HD pair.

## Design

- `tools/repair_shadow.py`: `prepare_bonnet_atlas()` and both HD pair calls removed; the atlas is written as read
  (byte-identical, the bonnet's painted vent included); a current-revision car is left unchanged (nothing to refresh);
  the reconstruction writes only the SCRM, staged and installed by `install_files()` as before. Docstrings say so. The
  repair revision stays -5: the geometry is unchanged, and the content's recipe identifies the artwork.
- `tools/shadow_bonnet_texture.py` and `tools/test_shadow_bonnet_texture.py` removed (nothing else uses them);
  `tools/run_ci_tests.py` no longer lists the test.
- `tools/shadow_bonnet.py` unchanged.
- Documents: `docs/agents/car-rebuild.md` (the tool table and the HD sentence), `docs/LOCAL_GENERATION.md`,
  `docs/REALESRGAN.md`.

## Recipes

Pinned tools changed: `repair_shadow.py` and `s1_generate.py` (its defaults); `shadow_bonnet_texture.py` is no longer
pinned (no stage imports it). New revisions Real-ESRGAN v16 and CPU v17 that differ from v15 / CPU v16 only in id,
version, the two changed sources' hashes and the removed module's entry; v15 and CPU v16 byte-unchanged and no longer
selectable. Unlike #89 and #92, the payload changes on purpose (below).

## Tests (invented models and textures only)

- `tools/test_shadow_bonnet.py`: an invented tile size and an invented painted mark (no frame or region from the
  removed module); the exposed liners become the panel's paint while the painted mark stays where the panel's mapping
  puts it; every point of the rebuilt panels shows the tile's own texel there; the atlas is unchanged; the repair of an
  invented car (written as an SCRM) rebuilds its bonnet panels and keeps the atlas byte-identical, the mark included;
  every existing geometry case.
- `tools/test_repair_shadow.py`: a current-revision car and the HD pair next to it are left unchanged (replaces the test
  of the HD pair repaint).
- `tools/test_s1_generate.py`, `tools/test_s1_upscaler.py`: the v16 / CPU v17 contract (v15 / CPU v16 differ only by the
  two source hashes and the removed module's entry, kept and no longer selectable).
- `tools/run_ci_tests.py` in the pinned environment; `tools/test_no_local_paths.py`.

## Evidence

- CPU generation with CPU v16 (from `main`'s tools) and CPU v17 (this branch) on the owner's originals, in the pinned
  environment, BelowNormal, at most 4 cores, no GPU: which payload files differ and why; every other file byte-identical.
- Real-ESRGAN generation with v15 (from `main`'s tools) and v16 (this branch), one after the other; frames of the Shadow
  rendered with the same engine, camera, time of day and weather from each, for the owner's review.

## Steps

- [x] 1. Code: the repaint and its module removed; tests with invented data.
- [x] 2. Recipes Real-ESRGAN v16 / CPU v17 (`pin_bonnet_recipes.py` in the evidence folder, as #89's and #92's scripts,
      plus the removed entry), `s1_generate.py` defaults, contract tests, documents.
- [x] 3. CPU payload comparison (CPU v16 from `main`, CPU v17 from this branch).
- [ ] 4. Real-ESRGAN generations (v15 from `main`, v16 from this branch) and their frames: refused so far by the
      generation's own GPU guard (below); frames rendered from the CPU contents meanwhile.
- [x] 5. Python suite (pinned environment), `test_no_local_paths`.
- [ ] 6. Signed-off commit, draft pull request (waits for the owner's visual approval), checks.

## Results

- Base: `main` `6f9372e` (#93).
- Recipes: `s1_map1_realesrgan_v16.json` `d06a67f16f7d2c35f4c64adc6b6c2873994ff867bc82c49ebc1c4e76e0d6e462`,
  `s1_map1_cpu_v17.json` `daf5027f9c3fcf3f06ae29698c803597684af9b0c7c9819598e6d08679cead6e`: each is its predecessor
  without the line of `shadow_bonnet_texture.py` and with 4 lines changed (id, version and the hashes of
  `repair_shadow.py` and `s1_generate.py`); 43 pinned sources instead of 44; inputs, toolchain, front-end methods, notes
  and the upscaler lock unchanged. v15 (`34ff024b...`) and CPU v16 (`39393827...`) byte-unchanged.
- CPU generation on the owner's originals, pinned environment (CPython 3.12.6, numpy 2.5.5, Pillow 13.0.0, scipy
  1.18.1), BelowNormal, affinity 0xF0, no GPU: CPU v16 from `main`'s tools (exported from `6f9372e`, every pinned source
  matching the recipe) 169.9 s, receipt `626c7064...` (the same receipt as #92's CPU v16 generation); CPU v17 from this
  branch 176.5 s, receipt `4fdf3c2b...`. Originals (51 files) unchanged. Of the 167 payload files (152 of them the
  front-end pack), 163 are byte-identical (their listing digest `fa43c89d...`), none added or missing; the 4 that differ,
  and why:
  - `MAP1.scrm`: header, parts, vertices, indices and the trailing data identical; 139 atlas texels differ, all RGB
    (alpha identical), all in the bonnet's material (found by `shadow_bonnet.bonnet_reference` on the repaired body) and
    inside the repaint's outline (144 texels). `main`'s repaint (`clean_atlas` of `main`'s tools) applied to the branch's
    atlas gives `main`'s atlas exactly.
  - `MAP1_hd.png`: 3,902 pixels differ, RGB only, all in the bonnet material's HD rectangle (2,955) and its 16-texel
    gutter (947); no other rectangle; `MAP1_hd.bin` identical.
  - `MAP1_cockpit.bin`: header, parts, model records, indices and atlas identical; 931 vertex colours differ, in the
    Shadow's driver, steering wheel and arms only. The cockpit stage samples the car's paint and accent colours from the
    body's texture (`cockpit3d.Car.paint`): with the vent's texels the averages move by one or two units per channel
    (the accent and suit colours in all three channels, the paint colour in one).
  - `MAP1_cockpit.json`: those three colours of the Shadow's entry.
  - Receipts: `generation.json` differs by the recipe identity, the source lock (two hashes, the removed entry), the
    export stage's import record (no longer imports the removed module; every other stage imports the same modules) and
    the rows of the four files; `content.json` by the recipe's id, SHA256 and version and the rows of the four files and
    `generation.json`.
- The geometry does not need the repaint: the in-process export of this branch (the export stage's arguments, on the
  generation's extraction) reproduces the generated `MAP1.scrm` byte for byte; seen from above on a 2 mm grid over each
  front wing, the rebuilt car shows the vent's texels exactly where the export before the repair shows them (wings:
  33,800 of 33,805 and 36,555 of 36,558 grid points, all but 4 and 1 with the same texel; the dark texels of the vent at
  the same 2,340 and 2,375 points; nowhere does the rebuilt car show a vent texel that the original does not). The few
  points of difference lie on the panel's boundary.
- Frames (CPU contents; local only, `sc/work/owner_review/20261204/bonnet/`): the release build of `main` (`ff81337`,
  no engine change since that affects the car), the orbit camera at two front quarters and head-on from above, the
  chase camera and the cockpit; noon, clear weather, seed 1, no opponents, no HUD, paused, 40 frames, vsync, one engine
  at a time (GPU at most 46 C). The bonnet shows its painted vent on both wings, symmetric and intact, against the
  repaint's plain paint; the chase camera (from behind) and the cockpit do not show the bonnet.
- Real-ESRGAN: both generations (v15 from `main`, v16 from this branch) were refused before any work by the generation's
  own GPU guard (`s1_upscaler.check_exclusive`): three processes of the owner's desktop session hold GPU contexts and are
  not on its desktop list (Cross Device Resume, the WebView2 of Windows Search, Phone Link; all started with the
  session after the PC's restart at 15:54, after the last Real-ESRGAN generations of the day). The guard was not changed
  or bypassed; adding them to its desktop list is an owner decision (as for the shell host on 2026-12-03) and a change
  to a pinned tool. The Real-ESRGAN pair is generated, and its frames rendered, when the guard gives a turn.
- `build.bat release` of this branch (third_party joined to the main checkout's) succeeds. `tools/run_ci_tests.py` in
  the pinned environment with `TSE_INSTALL_TEST_EXE` set to that build: 436 tests, 0 failures, 0 errors, 34 skipped.
  `test_no_local_paths` passes.
