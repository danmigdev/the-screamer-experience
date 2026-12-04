# Photoreal HD textures and per-texel reflectivity masks

Created 2026-11-29 00:28. Branch `feat/photoreal-textures` (worktree `wt/photoreal-textures`).
Follows phase 4 A (`20261128_232821_phase4_hd_assets.md`, HD textures via Upscayl).

Status (04:55): classification, detail, reflectivity masks and sidecars done and committed; packs
for the six tracks in `work/agent_textures/packs/`; verified on CPU only (contact sheets,
before/after crops, 3x3 tiling, pixel-identity checks, the glass pass of feat/rt-reflections run
on the packs). On-screen verification is deferred to a rendering turn (section below): the GPU
was in use by another agent for the whole run, so no engine window, no Upscayl.

## User request

"volendo puoi anche usare texture piu' fotorealistiche - le generi tu partendo dagli originali":
keep each original's colours, layout and recognisable content (markings, logos, text, windows),
add realistic material detail at the 4x resolution.

## Contracts (decided after the plan was written; these override the first plan)

- HD alpha of opaque materials = 255 - round(255 * reflectivity); 255 = not reflective.
  feat/rt-reflections reads it on every non-alpha-tested material, so every non-reflective
  material keeps 255.
- The road never reflects when dry: asphalt, markings, kerbs, grass, dirt = reflectivity 0.
  Wetness is a shader effect (feat/rt-reflections, feat/lighting-weather), not a texture property.
- Glass is NOT this branch's: `tools/glass_textures.py` (feat/rt-reflections, 73f8957) runs AFTER
  this tool on its output pack, finds the facade panes, repaints them and writes their
  reflectivity (0.62-0.86). It skips materials whose alpha is not 255. Here: panes untouched
  (no repaint, no detail), alpha 255; facades and panes marked in the sidecar.
- Shader thresholds on feat/rt-reflections: reflectivity >= 0.6 = glass, < 0.45 = opaque
  reflector, 0.45-0.6 unused. Metal here stays at 0.3-0.4 (clamped to 0.4).
- Reflective here: polished metal only where clearly metallic, conservative. Car windows
  (material type 160) are ray-traced glass through pattern bit 15, so the painted-sky class and
  all car parts stay at 255.
- Alpha-tested materials (and the rebuilt plants) keep their coverage alpha.
- `LoadHdPack` accepts v1 and v2, minimal change (feat/rt-reflections adds `SmoothNormals` right
  after it).
- Nothing derived from the game data is committed: packs, sheets and crops live in
  `work/agent_textures/` only.

## Pipeline order

```
tools\hd_textures.py  work\MAPn.scrm --out DIR [--base-pack PLAIN] [--detail 0.6]   (this branch)
tools\glass_textures.py DIR\MAPn.scrm OUT_DIR --hd DIR\MAPn_hd                     (feat/rt-reflections)
OpenScreamerRTX.exe --track OUT_DIR\MAPn.scrm
```

The engine loads `<track>_hd.bin/.png` next to the .scrm it is given, so the .scrm is placed
(hard-linked) next to each pack.

## Tool (tools/hd_textures.py + tools/hd_materials.py)

```
python tools\hd_textures.py work\MAP1.scrm [--out DIR] [--detail 0..1] [--reflect 0|1]
    [--base-pack PACK] [--contact-sheet] [--classes-only] [--cache DIR] [--no-upscayl]
    [--jobs N] [--upscayl DIR] [--model NAME]
```

- `--base-pack PACK`: upscaled base read from an existing plain pack (SCHD v1/v2): each HD
  rectangle with its real 16-texel gutter, the wrapped rectangle beyond; materials missing from
  the pack are upscaled bicubic and listed. Used for every pack of this run (no GPU).
- `--cache DIR` (network path): reused when the network inputs match by pixels (was: PNG bytes).
  `--no-upscayl`: fail instead of starting the network.
- `--out DIR`: output folder (default next to the .scrm, as before). `--jobs N`: worker pool
  for the per-material stage (default half the cores, max 8).
- Outputs: `MAPn_hd.png`, `MAPn_hd.bin` (SCHD v2), `MAPn_hd_panes.png`,
  `MAPn_hd_materials.json`, optional `MAPn_hd_classes_k.png` contact sheets.

### 1. Classification

Features from the original texels (hue / saturation / value fractions, contrast, edge density,
high-frequency energy, anisotropy, palette size, window-like repeated rectangles) plus usage from
the .scrm (area on floors / walls / ceilings, car parts, alpha test, texels per metre).
Classes: other, asphalt, marking, grass, dirt, concrete, brick/stone (also rock), metal, facade,
foliage, sky/reflection, sign, car, wood (new). Rules added this run: wood (brown, dominant
direction, edges), brown wall faces as rock, snow-covered firs as foliage, chequered start lines
with logos as signs, opaque metal never blue or window-like (ribbon windows had been metal).

Every non-car material of the six tracks (1115) was checked on the labelled contact sheets;
the rules cannot separate some groups (grey rock vs concrete, gothic towers vs rails, buildings
whose windows are not in a regular grid, night-time grass, signs painted on walls), so an
override table keyed by (texBase, texSize) fixes them: 300 entries (27 % of the non-car
materials), checked one by one. A dropped alpha-tested "stone" rule (castle walls) is kept as
overrides: it also caught chevrons, sign backs and silhouettes.

| track | materials | classes | overrides | facades with panes / facades |
|---|---|---|---|---|
| MAP1 | 277 | other 6, asphalt 1, marking 4, grass 2, dirt 1, concrete 26, brick/stone 3, metal 11, facade 55, foliage 5, sky 1, sign 41, car 113, wood 8 | 30 | 54 / 55 |
| MAP2 | 256 | other 3, asphalt 8, marking 8, grass 4, concrete 13, brick/stone 46, metal 5, facade 28, foliage 10, sky 1, sign 14, car 105, wood 11 | 77 | 25 / 28 |
| MAP3 | 284 | other 7, asphalt 14, marking 9, grass 8, concrete 17, brick/stone 29, metal 11, facade 39, foliage 5, sky 1, sign 38, car 106 | 56 | 33 / 39 |
| MAP4 | 316 | other 6, asphalt 3, marking 1, grass 2, dirt 1, concrete 49, brick/stone 5, metal 9, facade 56, foliage 4, sky 1, sign 68, car 109, wood 2 | 51 | 51 / 56 |
| MAP5 | 331 | other 11, asphalt 4, marking 2, grass 1, dirt 2, concrete 31, brick/stone 25, metal 15, facade 79, foliage 6, sky 1, sign 46, car 108 | 44 | 78 / 79 |
| MAP6 | 303 | other 8, asphalt 6, marking 3, dirt 3, concrete 23, brick/stone 15, metal 13, facade 48, foliage 9, sky 1, sign 57, car 105, wood 12 | 42 | 43 / 48 |

Contact sheets (car parts on their own last pages, overrides marked "*override", captions with
floor / wall / ceiling share, alpha test and area): `work/agent_textures/sheets/MAPn_hd_classes_k.png`.

### 2. Detail per class

Generated on the material's own HD tile with periodic FFT noise (seamless by construction, then
wrap-padded into the gutter), at the physical scale given by the texel density, as a relative
luminance modulation `rgb * (1 + d)` (hue and saturation kept, zero mean per material, clamped
to +-60 %). Height fields are relief-shaded with a baked light from the top (each octave shaded on
its own) plus cavity darkening, so the detail reads as surface and not as noise.

| class | detail |
|---|---|
| asphalt | aggregate stones in a darker binder (lit tops, shadowed sides), larger stones, voids, wear patches, sparse jagged cracks; road paint (detected in the texture) worn through in patches |
| marking | as asphalt (0.7) between the paint, paint wear on the paint |
| grass | clumps lit on top with dark gaps, per-clump and per-patch tint (yellower / bluer), short blade strokes; only on green texels (paths painted into the texture stay clean) |
| dirt | pebbles and grains with relief and cavities, soft patches |
| concrete | roughness relief, air holes, mottling and stains, rain streaks down walls |
| brick/stone, rock | coarse-to-fine relief (0.6 m to 1.5 cm), dark hollows, sparse cracks and chips, weathering |
| metal | brushed streaks along the dominant direction, gated scratches, dirt |
| wood | fibres and grain along the boards, relief, weathering, rare knots |
| foliage | leaf clusters with relief and cavities |
| facade | concrete detail at 0.7 on the walls between the windows |
| other | weak fine grain and patches |
| sign, sky/reflection, car | none (upscaled only) |

Guards: features fade out below 3.5 px (`(lambda / 3.5)^1.5`; natural grain such as aggregate,
soil and leaves only below 1.5 px), relief below 6 px; less detail where the upscaled base
already has strong texture; none on protected texels (edges, lettering, small saturated features,
lamps: bright and saturated or much brighter than the surroundings); none on window panes and
on every texel the glass pass could take for glass (its colour classes mirrored with widened
thresholds, judged on the padded tile incl. gutter, exactly untouched inside).

Verification files (CPU, `work/agent_textures/review/`):
- `before_after/MAPn_<class>.png`: five largest materials per class per track: HD 1:1 |
  photoreal 1:1 | HD 3x3 tiling at 1/4 | photoreal 3x3 at 1/4 | photoreal 1:1 centred on the
  corner where four tiles meet (seam check) | reflectivity x2.
- `pairs_MAP1_grass_tunnel_concrete_wood.png`, `pairs_MAP2_rock_castle_plaster.png`,
  `pairs_MAP3_road_paint_cobbles.png`, `pairs_MAP5_facades_road.png`: big 1:1 crops.
- `reflective_all.png`: every material with reflective texels, texture | mask.
Findings: no seams from the detail (the seam lines visible on some tiles are in the plain pack
too: original texture edges); lettering, logos, lamps, panes unchanged; mean brightness of the
largest materials within -2 %. Iterations: plain band noise read as pixel speckle on grass and
low-density walls (v1), relief shading and per-octave shading fixed it (v2/v3), large-scale bands
without the sub-pixel gain made speckle on distant facades (fixed), lamps were speckled (lamp
guard), white walls were excluded by the first lamp guard (fixed).

### 3. Reflectivity (alpha of opaque materials)

Only class metal, opaque, not floor: light unsaturated texels (s < 0.15, v > 0.4) minus lamps,
0.3 + 0.1 * smoothstep(v), blurred, clamped to 0.4. Everything else 255. Result (all within
0.20-0.40, all metal; checked over the whole pack incl. gutters):
- MAP1: 83 (7x71 pole, 0.39)
- MAP2: 10 and 67 (15x133 poles, 0.40 / 0.36)
- MAP3: 159 (135x55 ceiling lattice, 0.20; its lamps excluded)
- MAP4: 79 (7x71 pole, 0.33)
- MAP5: none (the container door handles were excluded as highlights)
- MAP6: 53, 54 (tanks, 0.35 / 0.27), 89 (panel, 0.23), 115, 116 (ceiling truss and grates, 0.32 / 0.31)
Guard rails and fences are alpha-tested in this game (coverage alpha), so they cannot carry
reflectivity. MAP3 floor grates (265, 266) and MAP6:193 (a distant high-rise first overridden
to metal) were removed during the review.

### 4. Sidecar SCHD v2 and the glass-pass fields

`MAPn_hd.bin`: "SCHD", u32 version 2, scale, atlas width, height, count, then per material
7 x u32: texBase, texSize, x, y, w, h, info. v1 is the same without info.

| info bits | meaning |
|---|---|
| 0..7 | class: 0 other, 1 asphalt, 2 marking, 3 grass, 4 dirt, 5 concrete, 6 brick/stone, 7 metal, 8 facade, 9 foliage, 10 sky/reflection, 11 sign, 12 car, 13 wood |
| 0x100 | alpha is coverage (alpha-tested somewhere) |
| 0x200 | alpha is reflectivity (opaque material; also set when all 255) |
| 0x400 | some texel has reflectivity > 0 |
| 0x800 | procedural detail added |
| 0x1000 | facade with window panes found (texels in `_panes.png`, boxes in the json) |
| 0x2000 | class from the override table |

- `MAPn_hd_panes.png`: 8-bit, atlas layout and size, 255 = pane texel found on a facade (left
  exactly as upscaled, alpha 255). Includes the gutters.
- `MAPn_hd_materials.json` ("SCHD-materials" v1): per material `index, base, size, w, h, rect`
  (HD rectangle without gutter), `class, class_id, info, alpha` ("coverage" / "reflectivity" /
  "opaque"), `facade, override, max_reflectivity`, `panes` (pane boxes [x, y, w, h] in atlas
  texels), `pane_texels`, `usage` (floor, wall, ceil, car shares, area_m2, texels_per_m,
  alpha_tested).
- glass_textures.py at 73f8957 reads only the first six fields (both versions) and ORs
  0x200 | 0x400 into the info word of the materials it glazes: compatible. It does its own
  facade and pane detection and does not read the class, the pane mask or the json yet; they
  are there if it wants them (e.g. restrict to class 8, or seed its detection).

### 5. Packs (`work/agent_textures/packs/`, each with its .scrm hard-linked)

Base: `work/MAP2..6_hd` (the shared plain packs, material sets identical to the current .scrm);
MAP1 from `work/agent_textures/base/MAP1_hd` (plain Upscayl pack of the current MAP1.scrm,
00:31, see the log). Detail 0.6, reflectivity on, 8 workers, while another agent used the machine.

| track | atlas | PNG (plain pack) | time |
|---|---|---|---|
| MAP1 | 8192x4680 | 50.0 MB (44.4) | 6.7 s |
| MAP2 | 8192x4252 | 48.9 MB (42.5) | 10.1 s |
| MAP3 | 8192x4556 | 52.3 MB (43.8) | 7.9 s |
| MAP4 | 8192x5256 | 53.1 MB (47.6) | 11.6 s |
| MAP5 | 8192x4492 | 49.3 MB (44.7) | 9.5 s |
| MAP6 | 8192x4476 | 52.9 MB (48.3) | 8.0 s |

`.bin` 7-9 KB, `_panes.png` 40-100 KB, `_materials.json` 150-270 KB. Atlas sizes equal to the
plain packs (same packing), so GPU memory is unchanged.

Glass pass on these packs (CPU, 8 s per track): `work/agent_textures/glass_test/` (packs with
glass, .scrm hard-linked, `MAPn_glass_sheet.png`, logs).

## Testing: what was and was not tested

Tested (CPU):
- `--base-pack P --detail 0 --reflect 0` reproduces P's atlas pixel for pixel (MAP1, MAP3); the
  .bin differs only by the v2 info word (first six fields identical).
- Network path: `--cache work/agent_textures/cache_MAP1 --no-upscayl --detail 0 --reflect 0`
  (network outputs of the pre-crash Upscayl run, validated by pixels) reproduces the plain MAP1
  pack built by the original tool (dff00fe) pixel for pixel. So "--detail 0 = old output" holds
  on the network path too, up to running the network itself.
- Glass pass (73f8957) on the six photoreal packs vs the six plain packs: the same glazing
  decisions on every track (44, 11, 10, 35, 57, 28 materials; the only difference is that it
  skips my reflective metal, as designed), no texel changed outside the glazed materials,
  rectangles unchanged, info words changed only for glazed materials, 99.4-99.6 % of the
  repainted texels identical (the rest: soft pane borders next to frames that carry detail).
- Contract scan of the six packs: reflectivity only on metal, max 0.40, nothing >= 0.45.
- Engine: builds (below-normal priority) with LoadHdPack v1/v2.

Not tested:
- Running Upscayl (GPU busy); the bicubic fallback for materials missing from a base pack (no
  pack lacked any); anything on screen (below).

## Deferred on-screen verification (rendering turn)

From the worktree root after `build.bat` (or the merged build for the reflection checks),
in cmd: `set P=work\agent_textures` and `mkdir shots`. Same camera = same `--camera/--time`,
`--paused` so both frames match.

1. MAP1, MAP3, MAP5, plain HD vs photoreal vs original, same cameras:
   ```
   build\release\bin\OpenScreamerRTX.exe --track %P%\base\MAP1.scrm  --camera static --time 8 --paused --no-hud --frames 120 --width 1920 --height 1080 --screenshot shots\map1_static_hd.png
   build\release\bin\OpenScreamerRTX.exe --track %P%\packs\MAP1.scrm --camera static --time 8 --paused --no-hud --frames 120 --width 1920 --height 1080 --screenshot shots\map1_static_photoreal.png
   ... --no-hd ... shots\map1_static_original.png
   ```
   Repeat with `--camera chase --time 12` (road, kerbs, markings up close) and
   `--camera orbit --time 2`; MAP3 and MAP5 with `--track work\MAP3.scrm` / `work\MAP5.scrm`
   (plain) vs `%P%\packs\MAP3.scrm` / `MAP5.scrm`. (MAP1's shared `work\MAP1_hd` is stale, use
   `base\MAP1.scrm`.) In game F8 toggles original / HD. Check: material detail reads as
   asphalt, grass, stone, wood at chase distance; no shimmering or moire at distance (mips);
   no visible tiling seams; lettering, logos, lamps unchanged; no brightness shift.
2. Alpha-tested materials: MAP2 (firs), MAP5 (palms), MAP1 rails and fences: no holes, fringes or
   halos (coverage alpha copied from the plain pack).
3. Reflective metal with feat/rt-reflections (merged build): MAP2 poles (10, 67), MAP6 tanks and
   ceiling panels (53, 54, 89, 115, 116), MAP1/MAP4 poles (83 / 79), MAP3 lattice (159): faint
   reflections only there; F9 / `--no-reflections` toggles; road matte at `--wetness 0`. Then the
   full pipeline: `--track %P%\glass_test\MAP5.scrm` (photoreal + glass pass): glazed facades.
4. Frame time: `--frames 900 --no-vsync` on the plain and the photoreal pack, same camera, compare
   the "Frame times: avg / median / p99" log line (and the GPU scene pass with feat/rt-reflections'
   `tools/gpu_timing.patch` if needed). Expected unchanged: same atlas size and format.
5. Video (15 s): `--track %P%\packs\MAP1.scrm --camera chase --frames 900 --record
   docs\videos\<YYYYMMDD_HHMM>_photoreal-textures_map1-chase.mp4
   --width 1920 --height 1080` (and optionally MAP5 / MAP2 with the static camera).

## Merge notes

- Drift: `git diff dff00fe main -- tools/hd_textures.py` is empty, so main has no HD-tool
  changes to carry. main changed `src/ScreamerScene.cpp` only in `Step` (brake lights, banking).
- `git merge-tree --write-tree` (04:50, heads: main babfadf, feat/rt-reflections deb3508,
  feat/props3d a629029, feat/content-pipeline 649a88b, feat/damage 4c79497, feat/original-hud
  1280a47): clean with all six. `src/ScreamerScene.cpp` auto-merges with main, rt-reflections,
  content-pipeline and damage; the merged files keep the v1/v2 check (and rt-reflections'
  `SmoothNormals` right after `LoadHdPack`). No other branch touches tools/hd_*.py.
- feat/rt-reflections `tools/reflection_testpack.py` reads SCHD records with a 24-byte stride
  (v1): on a v2 pack it must use 28 bytes when version == 2 (one line, after the merge).
  `tools/glass_textures.py` already handles v2.
- After the merge, rebuild packs with this tool, then run glass_textures.py on its output. With
  Upscayl available: `hd_textures.py work\MAPn.scrm --cache DIR` (the network path), else
  `--base-pack work\MAPn_hd`. Shared `work\MAP1_hd` predates the MAP1 re-export (270 of 277
  materials): rebuild it with Upscayl, or use `work\agent_textures\base\MAP1_hd`.
- `hd_materials.glass_colours()` mirrors the colour classes of glass_textures.py `classify()`
  (with a margin); keep them in step if the glass pass changes its thresholds.

## Known issues and limits

- The override table is large (300 of 1115 non-car materials). It is keyed by atlas address,
  so it survives re-exports from the same game data; an exporter change that moves textures in
  the atlas would drop the overrides (classes fall back to the rules).
- My pane mask is broader than what the glass pass glazes (e.g. MAP1: 54 facades with panes, 43
  glazed; 87-93 % of my mask inside its repainted area on MAP1 / MAP5): it is a hint, the glass
  pass decides.
- Blue and bluish-white texels of wall materials get no detail (glass-pass guard): snow on MAP2
  rock and blue paint stay smooth.
- Very low texel density facades (1.4-2 texels/m) show a faint stucco grain (+-4 levels) on flat
  white areas at 1:1; it averages out in the mips.
- PNGs are 12-20 % larger than the plain packs (more texture entropy); load time not measured.
- The default strength 0.6 was chosen on CPU crops; the on-screen judgement may move it.

## Progress log

- 2026-11-29 00:28: plan created.
- 00:53: work stopped (machine crash at 00:56). Left: hd_materials.py, hd_textures.py changes,
  LoadHdPack v1/v2, a plain Upscayl pack of the current MAP1.scrm in
  `work/agent_textures/base/` (00:31) and the network cache `work/agent_textures/cache_MAP1/`.
- 03:54: recovered. Both Python files compile, no function cut off; the engine builds
  (below-normal priority). Committed unchanged as 2393786 ("pre-crash working state").
- 03:56: drift check (see merge notes). Base packs: `work/MAP2..6_hd` match their .scrm
  material sets exactly; `work/MAP1_hd` (00:07) predates the 00:20 MAP1 re-export (270 of 277,
  9 missing, 2 stale), so MAP1 uses `work/agent_textures/base/MAP1_hd` (277 of 277).
- 04:11: 9c042fb: --base-pack / --out / --jobs / --no-upscayl, glass contract (panes
  untouched, no glass reflectivity), sidecars, classification rules + override table after
  reviewing every non-car material of the six tracks.
- 04:15: coordinator update (glass pass committed on feat/rt-reflections): metal capped at 0.4,
  pipeline order, run the glass pass on these packs.
- 04:25: 5cf3ee7: relief-shaded detail engine (v1 band noise read as speckle), scale-aware fades,
  lamp and grass guards.
- 04:40: f461435: glass pass run on all six tracks; the detail had flipped two glazing
  decisions (MAP2 snowy rock glazed, MAP4 night facade not): guard on the glass colour classes,
  hard and incl. gutter, now identical decisions. Metal: no floors, no lamps.
- 04:45: c6c1a40: zero-mean detail per material. Final packs, sheets, crops.
- 04:50: merge-tree simulations, plan.
