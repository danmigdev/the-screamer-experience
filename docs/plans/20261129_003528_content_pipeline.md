# Content pipeline - contributor cars and tracks

Created 2026-11-29 00:35. Branch `feat/content-pipeline` (worktree `wt/content-pipeline`).

## Goal

Let contributors create NEW cars and NEW tracks (original work only, never derived from the
game data), kept apart from the original data in packs with their own licence, and run them in
the engine with or without the original game present.

## Decisions

- Pack = folder (or .zip) with `pack.json` (manifest), `LICENSE*` file, glTF 2.0 models
  (.gltf/.glb, PNG/JPEG textures). Layout and conventions in `docs/CONTRIBUTING_CONTENT.md`.
- Axes: glTF native (metres, +Y up, front of a car towards +Z, which is Blender's -Y "front"
  view with the exporter's default +Y Up). The builder converts to the engine's left-handed
  space by negating Z (car noses then point to -Z like the original models). Negating Z is a
  reflection: the builder also swaps two corners of every triangle so the front faces stay
  clockwise on screen (corrected 02:40; verified by tests through the engine's camera math).
- Runtime: a sibling binary format `.scpk` (chunked: META, VERT, INDX, PART, TEXS, CARS, PATH,
  GRID, ENVR, SKY_) written by `tools/content/pack_build.py`; same 48-byte vertex as `.scrm`.
  The `.scrm` format and its loader are untouched.
- Textures: second texture path in the engine - a Texture2DArray with full mip chains,
  wrap addressing and anisotropic filtering (real tiling UVs, any texture size: resized to the
  pack's layer size by the builder, merged to one size by the engine). New vertex pattern
  7 = pack material: texBase = texture layer (0xFFFFFFFF = none), texSize = material flags
  (bit 0 alpha mask, bit 1 unlit/emissive, bits 8-15 cutoff, 16-23 roughness, 24-31 metallic),
  colour = base colour factor x COLOR_0. Pack materials are lit (sun + sky ambient + RT shadow
  + cheap specular/sky reflection); original content keeps its unlit path.
- Engine: `--track-pack PATH` (replaces the .scrm track), `--car-pack PATH` (repeatable),
  `--pack-cars-only` (contributed cars in every slot instead of next to the originals).
  Pack code lives in `src/ContentPack.*` (+ ScreamerScene members defined there); hooks in
  shared files are small (Scene.h interface, Renderer texture array, Scene.hlsl branch,
  main.cpp options).
- Track pack without game data: sky panorama from the pack (or the procedural gradient), car
  packs from `--car-pack` or discovered in `<content root>/cars/*` next to the track pack.
- Per-car paths: the builder makes one path per grid slot (racing line rotated to start
  abreast of the slot, lateral offset blended out over 150 m and back in over the last 120 m,
  because the engine wraps each path with fmod), so the existing kinematic AI drives them.
- Car slots: pack cars take the first slots (car 0 = followed car), original cars the rest;
  `--pack-cars-only` or no game data: pack cars in every slot. Top speed / grip per car come
  from the pack (manifest top_speed_kmh is on the engine's speedometer scale: the originals'
  60 m/s show ~250 km/h); acceleration/braking/mass are stored for the physics branch.
- Pack track + original cars also works (`--track MAPn.scrm --track-pack X`): the pack sky is
  appended to the original atlas (512 rows), the original track stays in the vertex buffer
  but is not drawn (memory only).

## Steps

1. [x] gltf_io.py: minimal glTF 2.0 reader (gltf/glb, data URIs, node TRS/matrix, primitives,
       materials, images) and writer (samples).
2. [x] make_samples.py: CC0 sample car (procedural low-poly sports car) and CC0 sample track
       (closed loop, barriers, trees, grandstand, gantry, sky panorama, racing line, grid).
3. [x] pack_build.py: manifest schema, file checks, axes/scale/budget/texture checks, report,
       conversion to .scpk; zip input; `--all DIR`.
4. [x] Engine: ContentPack loader, texture array path, shader pattern 7 (+ RT shadow alpha),
       options, car slot assignment, smoke for pack wheels.
5. [~] Verify: CPU side done (tests, headless --check-pack, CPU previews in
       work/agent_content/preview_*.png); on-screen part DEFERRED to the rendering queue, see
       "Deferred on-screen verification".
6. [x] Docs: docs/CONTRIBUTING_CONTENT.md, content/README.md, README section.
7. [x] Commit (no push, no merge, no rebase).

## Deferred on-screen verification (rendering turn)

Not run in this turn (GPU owned by another agent). Run from the worktree root
`<worktrees>/content-pipeline` after `build.bat` (release). The packs
are built in `work\agent_content\content\build\` (regenerate with
`C:\Python312\python.exe tools\content\make_samples.py work\agent_content\content` and
`C:\Python312\python.exe tools\content\pack_build.py --all work\agent_content\content`).
Screenshots go to `work\agent_content\`. Set `E=build\release\bin\OpenScreamerRTX.exe`,
`T=work\agent_content\content\build\tracks\cc0_greenhill_ring.scpk`,
`C=work\agent_content\content\build\cars\cc0_roadster.scpk`.

1. Pack track alone (car pack found in ..\cars):
   - `%E% --track-pack %T% --frames 600 --screenshot work\agent_content\shot_track_chase.png`
   - `%E% --track-pack %T% --camera static --time 25 --frames 300 --screenshot work\agent_content\shot_track_static.png`
   - `%E% --track-pack %T% --time 8 --frames 60 --no-rt --screenshot work\agent_content\shot_track_nort.png`
   Look for: sky panorama (ridges on the horizon, no seam, clouds above, not upside down);
   asphalt texture tiling along the road with edge lines (not stretched or smeared); no holes
   or see-through faces (culling: barriers, terrain, grandstand seen from the road);
   start line and grid boxes without z-fighting; terrain not poking through verges or road
   (the CPU preview's green patches are painter artefacts, the depth buffer must not show
   them); trees on the ground; RT shadows of trees, gantry, grandstand and cars on the road
   (compare with --no-rt); brightness close to the original tracks (a sunlit road about its
   texture colour, not dark or blown out); 8 roadsters in two staggered rows behind the start
   line, facing forward, wheels on the road, spinning the right way; tyre smoke when they
   drift; brake lamps lighting before corners (add --verbose for the lamp log); HUD map shows
   the loop; console: "Pack textures uploaded: 14 layers of 512x512, 10 mips".
2. Original track + pack car:
   - `%E% --track work\MAP1.scrm --car-pack %C% --frames 600 --screenshot work\agent_content\shot_map1_roadster.png`
   - `%E% --track work\MAP1.scrm --car-pack %C% --pack-cars-only --frames 600 --screenshot work\agent_content\shot_map1_roadsters_only.png`
   Look for: car 1 (camera car) is the roadster, the others the original cars; same scale as
   the originals (about 4.3 m); sitting on the road (not floating or sunk); front wheels
   steering; original content keeps its unlit look while the roadster is lit and shadowed;
   F7 toggles shadows on both; F8 (HD textures) does not affect the roadster.
3. Orbit close-ups:
   - `%E% --track work\MAP1.scrm --car-pack %C% --camera orbit --time 6 --frames 120 --screenshot work\agent_content\shot_orbit_a.png`
   - same with `--time 9` and `--time 12` (other sides), and `--track-pack %T% --camera orbit --time 6`
   Look for: red paint with white stripes over hood, roof and deck; door roundels with a black
   "7" readable (not mirrored) on both sides; dark glass; white headlights at the nose; red
   tail lamps, lit brake lamps when braking; five-spoke silver rims, black tyres with tread;
   rear wing on struts; a sun highlight and a sky reflection on the paint; no inside-out
   faces, no shading seams along the roof centre line.
4. Pack track + original cars: `%E% --track work\MAP1.scrm --track-pack %T% --frames 600 --screenshot work\agent_content\shot_greenhill_originals.png`
   Look for: original cars on Greenhill Ring, the pack sky (appended to the atlas) instead
   of MAP1's sky, no MAP1 track geometry drawn.
5. Video (15 s, the rule `--frames 900 --record <file>.mp4 --width 1920 --height 1080`):
   - `%E% --track-pack %T% --frames 900 --record docs\videos\<YYYYMMDD_HHMM>_content-pipeline_greenhill-ring.mp4 --width 1920 --height 1080`
   - optional second clip: `%E% --track work\MAP1.scrm --car-pack %C% --camera orbit --frames 900 --record docs\videos\<YYYYMMDD_HHMM>_content-pipeline_roadster-map1.mp4 --width 1920 --height 1080`
   Also note the frame times printed at exit against a MAP1-only run (pack texture array and
   lit pack shading should cost little).

## Status log

- 00:35 plan written; codebase read (ScreamerScene, Renderer, Scene.hlsl, export_track.py).
- 00:52 work stopped (machine crash at 00:56). tools/content/ recovered intact (no truncated
  functions, all files compile).
- 02:33 resumed. Rule for this run: NO RENDERING (another agent owns the GPU): code, compile and
  CPU-only tests; on-screen checks deferred (see "Deferred on-screen verification").
- 02:36 pre-crash state committed (9ac6e02).
- 02:40 correction to the axes decision: negating Z is a reflection, so it also reverses the
  winding as seen by the camera. glTF CCW front faces stay CCW on screen in the engine's
  left-handed view (XMMatrixLookAtLH, CULL_MODE_BACK, clockwise = front), i.e. they would be
  culled. The builder therefore negates Z AND swaps two indices per triangle.
- 02:50 steps 1-3 done (CPU only): gltf_io.py finished (repack .gltf <-> .glb, `info`), samples
  regenerated (crowd/chequer textures made square-friendly so the reference packs build without
  warnings), pack_build.py written (manifest schema, file/licence/forbidden-format checks,
  axes/scale/budget/texture checks, report, zip input, --all, .scpk output, read-back round
  trip), scpk.py reader + validate(), tests/test_content.py: 23 tests pass (reader features,
  both container formats byte-identical, builder rejections, path starts, winding through the
  engine's LookAtLH/PerspectiveFovLH + clockwise-front rule). Builds: car 4392 vertices / 5552
  triangles / 3 layers; track 220242 vertices / 134226 triangles / 11 layers / 8 paths.
- 03:01 step 4 done (written and compiled, NO rendering): src/ContentPack.h/.cpp (loader with
  validation, PackLoader friend of ScreamerScene, texture merge, car-pack discovery,
  --check-pack), src/PackTextures.cpp (Renderer::CreatePackTextures: Texture2DArray, full mips,
  coverage-preserving alpha mips), hooks: Scene.h (+14), ScreamerScene.h (+11),
  ScreamerScene.cpp (1 line: smoke from pack wheels), Renderer.h (+3), Renderer.cpp (slot 8 =
  t6, sampler s1 wrap, one call), Scene.hlsl (t6/s1, PackShade + early-out in PSMain,
  PackCoverage in the RT shadow test), main.cpp (options, --check-pack before any window).
  Build: release, 0 warnings (C++ /W4 and dxc). Headless --check-pack runs OK: pack track alone
  (8 cars, lap 34.4 s), car pack alone, MAP1 + pack car (10 cars, car 1 = roadster, lap 41.5 s),
  pack track + MAP1 original cars (8 cars, lap 35.9 s).
- 03:05 CPU verification: tools/content/preview.py (software renderer with the engine's camera
  and clockwise-front culling) -> work/agent_content/preview_car.png, preview_track.png: car
  outside faces only, headlights at the nose (-Z), lamps and exhaust at the tail, left on +X,
  wheels on the ground; track: grid behind the start line, cars on their slots facing along
  their paths, grandstand on the drivers' right as generated (no mirroring). Sample manifest
  now lists decal_prefixes ["road_markings"] (100 vertices on depth layer 4; lamps on 12).
  Tests 23/23 OK, packs rebuilt OK (0 warnings), --check-pack OK.
- 03:05 step 6: docs/CONTRIBUTING_CONTENT.md (rules, layout, axes + Blender export, materials,
  car/track rules, manifest reference, build, run, submitting), content/README.md,
  content/.gitignore (build/ and the generated samples are not committed: they rebuild
  identically from code), README section + layout lines + plan link. Committed 2d1f6d3.
- 03:07 merge-tree simulations (below) recorded; merged trees with main and track-variants
  compiled in the scratchpad (0 warnings) and the main merge passes --check-pack (track alone,
  MAP1 + roadster).

## Merge notes (git merge-tree --write-tree, 03:07)

Branch heads: main babfadf, feat/rt-reflections 22302b5, feat/physics 03d06d6,
feat/original-hud 1280a47, feat/track-variants 114534a, feat/effects 52026b2 (all forked at
dff00fe, like this branch).

| branch | result | conflicting files |
|---|---|---|
| main | clean (ScreamerScene.cpp/.h, main.cpp auto-merged) | - |
| feat/track-variants | clean (README auto-merged) | - |
| feat/rt-reflections | 2 conflicts | README.md, src/main.cpp |
| feat/physics | 1 conflict | README.md |
| feat/original-hud | 1 conflict | README.md |
| feat/effects | 2 conflicts | src/ScreamerScene.cpp, src/main.cpp |

Textual conflicts, all "both sides added lines at the same place", resolve by keeping both:
- README.md (rt-reflections): its ray-traced reflections paragraph and this branch's
  "Contributed cars and tracks" section, one after the other. physics / original-hud: the
  layout list, keep both entries (src/ContentPack.* and their files).
- src/main.cpp usage text (rt-reflections, effects): keep every option line; only the last
  line of the string keeps the closing `");`. effects also conflicts in Options: keep both
  member groups (effects flags and trackPack/carPacks/packCarsOnly/checkPack).
- src/ScreamerScene.cpp (effects): the smoke/contact condition. Take the effects body (tyre
  contact patches) with this branch's condition: `if (!w.spins || w.smoke)` - pack wheels are
  whole wheels (spins and smoke both true), so without it pack cars get no contact patches,
  smoke or skid marks.

Semantic follow-ups (auto-merged or compiled, but need a line when merging):
- feat/physics: Load() calls BuildCollision() (collision world from track_, car footprints
  from models_). LoadPacks replaces track_/models_/paths_ afterwards (and a pack track never
  runs Load), so add `s.BuildCollision();` at the end of PackLoader::Run (before the restart
  block); ResetCollisions() already reassigns `cars_[k].path = k` on the next Update. Also in
  BuildCollision the tyre centre line uses `!w.spins`: make it `(!w.spins || w.smoke)` so pack
  wheels set wheelX. Optionally copy the pack's CARS mass into CarModel::mass.
- feat/rt-reflections: ReflectionHitColor returns the flat vertex colour for patterns other
  than 5/6, so textured pack surfaces would look untextured (often white) in reflections. Add
  a pattern 7 case: g_packTex.SampleLevel(g_wrap, float3(uv, layer), lod) x vertex colour.
  Pack pixels take the PackShade early-out in PSMain and get no RT reflections (only the sky
  Fresnel term); route them through ApplyReflection later if wanted. Its pattern bit 15
  (glass) never reaches pack vertices: the loader masks pattern to bits 0..13.
- feat/effects: skid marks use TrackMesh() = track_, which is the pack track after LoadPacks
  (fine); check the marks on a pack track in the rendering turn.
- feat/original-hud: without game data (pack track alone) the HUD must fall back to its plain
  style; check in the rendering turn.
- Descriptor heap slot 8, t6 and s1 are used only by this branch in every merge (checked in
  the merged Renderer.cpp / Scene.hlsl).

## Known issues and limits

- Nothing has been seen on screen yet: pattern 7 shading, the texture array upload, the pack
  sky in the atlas and RT shadows of pack geometry are compiled but unverified (deferred).
- Each car counts laps from its own grid slot (its path starts there), so the lap counter
  flips 14-70 m after the start line on the sample track.
- ENVR laps, CARS acceleration / braking / mass are stored but unused (race length is the
  engine's constant 3 laps; the kinematic driver uses only top speed and grip).
- Normal, occlusion, emission and metallic-roughness textures are ignored (warned); BLEND is
  drawn as MASK; one lamp group per car.
- `--track` + `--track-pack`: the original track stays in the vertex buffer, not drawn.
- The window title still says "test scene" for a pack track without --track (title line in
  main.cpp left alone to avoid another conflict).
- The CC0 samples are generated, not committed (content/.gitignore); revisit if contributors
  should browse them on the web.
