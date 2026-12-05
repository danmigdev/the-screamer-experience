# Material classes by rule instead of per-material tables

Created 2026-12-05 00:10:29. Issue #84 (part, step 3 of the cleanup; steps 1 and 2 are #141 and #144). Branch
`cleanroom/materials-by-rule` from `main` (`cd2bd2b`, #144), moved onto `ea665d9` (#145, which took the next recipe
numbers first), worktree `wt/materials-rules`. Evidence, scripts and logs:
`sc/work/agent_materials_rules/20261204/` (local only, never committed). The audit of #84 (local,
`sc/work/agent_audit84/20261204/audit.md`) names the entries by id; neither this plan nor the pull request quotes a value
of the tables or a material.

## Goal

Hard rule 3 (`AGENTS.md`; `CONTRIBUTING.md` section 5): per-material numbers from the game's files (texel addresses,
sizes, material numbers) do not appear in code, comments, tests or fixtures; a material is classified by rules (its
texels, its type and flags, where and how the track uses it) or by data read from the user's files. This step covers the
three per-material tables of the audit:

- **E16** `tools/hd_materials.py` (`_OVERRIDE_KEYS`, `OVERRIDES`): classification fixes of the HD pack's material
  classes, keyed by the material's atlas address and packed size, for the six tracks.
- **E33** `tools/glass_textures.py` (`OVERRIDES`): the glass pass's per-material decisions (not pinned, not in the
  generation).
- **E34** `tools/track_variants.py` (`DIRECTION_SIGNS`): the direction-sign materials of the mirrored track variants
  (World: frozen).

The rule: track 1 and its cars produce a byte-identical payload; entries no rule reproduces keep their output (they stay
in the table, reported below by group, for the maintainers' decision); every difference on tracks 2 to 6 is listed.

## What the HD table decides (analysis)

The HD stage (`tools/hd_textures.py`) gives every material of the exported track one of 14 classes
(`hd_materials.classify`: colour statistics, structure such as edges, grain and window-like rectangles, and usage: floor,
wall or ceiling share, car parts, alpha test, texel density). The class chooses the procedural detail added to the
upscaled texture (or none for signs, painted sky and car parts), the reflectivity of polished metal, the window panes of
facades (the panes mask and the glass pass), and it is written into the pack (info bits 0..7, and bit 13 when the class is
not `classify()`'s). The street lamps (`tools/street_lamps.py`) use the same classes to find the city sections (facade,
brick, concrete and wood area along the road), and the road surfaces and terrain blend (off in the generation) use them
too.

The table holds 300 entries over the 1767 textured materials of the six tracks (17 %): track 1 30, track 2 77, track 3
56, track 4 51, track 5 44, track 6 42. Every entry changes the class `classify()` gives today (none is redundant), and
every key but three is present in a fresh export of the current tools (the three, on tracks 3, 4 and 6, belong to
objects the export now rebuilds in 3D, so they decide nothing today). They were written by hand after checking the
labelled contact sheets one by one, because `classify()` reads colour statistics, not what is painted: it cannot tell a
picture from a building, rock from concrete or planks from a plain wall when their colours match. By decided class:

| decided class | entries | what they are (from the contact sheets) |
|---|---|---|
| brick / stone | 75 | rock faces (layered and irregular), stone and castle walls with a cut-out top, cobbles, carved stone fronts |
| facade | 76 | buildings whose windows are not a regular grid of blue or dark panes: timber houses, plastered houses with shutters, brick and stone fronts, buildings with lettering on them, see-through building cut-outs |
| sign | 58 | banners and boards with lettering, posters and pictures (blue sky and dark rectangles read as windows), signs painted on walls and floors, lamp panels that must get no detail |
| metal | 41 | see-through grates, rails, fences and towers, overhead trusses and machinery, tanks |
| wood | 20 | planks (grey and brown), timber structures and wheels |
| concrete | 12 | tunnel wall panels with lamps, light poles, kerbs and slabs |
| other | 10 | light fittings, a water surface, a lattice |
| foliage, grass, dirt, marking | 8 | cacti, night-time grass, a hazard pattern |

On track 1 the 30 entries are: grey planks to wood (5), signs and banners read as facades or plain walls to sign (7),
buildings without detected windows to facade (5), rock to brick (3), tunnel wall panels and a lamp head to concrete (3),
grates and an overhead truss to metal (3), light fittings to other (4).

## The rules (`hd_materials.refine`)

`refine(f, usage, cls)` (11 rules) runs after `classify()` on every material (the HD stage and the terrain blend, through
`Material`, the street lamps' `material_classes` and the road surfaces' `_material_classes`); the first rule that applies
decides, and car parts and painted sky keep their class. The remaining table entries still win over both. Bit 13 of the pack's info word (and `"override"` in the sidecar) keeps its
meaning in the payload: the class is not `classify()`'s (now: changed by a rule or by the table, or frame 0's class on a
later frame of an animated texture); the format is unchanged.

New measures (`hd_materials.structure`, added to `features()`): `axis`, the share of the strong luminance steps that run
along a texture axis (built things are drawn with straight lines, rock and wood grain are not); `orient_ent` and
`axisbins`, the spread of the gradient directions over eight sectors and the share in the two sectors on the axes;
`rect_dark`, the share of texels in repeated dark rectangles of any colour (openings and window holes, with the existing
`_repeated_rects`). The street lamps now measure the texel density of a material as the HD stage does (from the faces'
uv, kept on `TrackGeo`), since two rules use it.

All thresholds below are this project's own design values, set between the measured values of the materials they
separate on the six tracks (decisive values in brackets: the closest value on each side among the materials that pass
every other condition of the rule).

1. **Building** (to facade): base concrete, brick, other or sign; upright (wall share at least 0.9); not a horizontal
   strip (4:1); not a colourful see-through material (saturated share 0.15); coarse texels (under 50 per square metre: a
   storey painted in a few texels) over a large area (at least 500 square metres [620 / 293]); panes (blue share 0.15) or
   repeated dark openings (`rect_dark` 0.05); drawn with straight lines (`axis` at least 0.75 [0.76 / 0.55]); at most two
   hues and 46 colours [46 / 51] (a picture or a lettered sign has more).
2. **Grey timber** (to wood): base concrete, other, brick, dirt, asphalt or metal; opaque; upright (0.5); a panel (at
   least 40 texels on its short side: not a trim strip); grey (90 % [0.95 / 0.63]); its steps run across one axis (gradient
   anisotropy at least 1.55 [1.61 / 1.01]) yet point every way (`orient_ent` 0.85, `axisbins` at most 0.5: a wavering
   grain, not courses of a wall); textured (`hf` 5).
3. **Rock** (to brick/stone): the same bases; opaque; neither a floor nor a ceiling; a panel; no grain direction
   (anisotropy under 1.35 [1.30 / 1.50]); irregular (`orient_ent` 0.82 [0.826 / 0.816]); textured (`hf` 5 [5.4 / 4.9]);
   no sharp edges (edge share under 0.15 [0.14 / 0.28]); dull (mean saturation under 0.25 [0.23 / 0.32]).
4. **Rock face** (to brick/stone): the same bases; opaque; upright (0.5); a panel; dull (mean saturation under 0.15 [0.13 /
   0.16]); most strong steps off the axes (`axis` at most 0.7 [0.69 / 0.71]: strata and cracks, not courses); rough
   (luminance deviation 20 [22 / 15]); a large area (1500 square metres [3123 / 159]) with coarse texels (under 50).
5. **Stone wall with a cut-out top** (to brick/stone): see-through; upright (0.9); a panel; mostly opaque (80 % [0.88 /
   0.78]: battlements or pinnacles cut out of the top); dull (0.25 [0.21 / 0.43]); not whitewashed (white share under 0.5
   [0.29 / 0.77]); at most one hue; coarse texels (under 50) over at least 300 square metres; `axis` under 0.9.
6. **Built wall** (brick to concrete): opaque; upright (0.5); a panel; brown (0.4 [0.74 / 0.03]); straight panels and
   seams (`axis` at least 0.85, `orient_ent` at most 0.65): built, not rock.
7. **Painted board** (facade to sign): fine texels (60 per square metre [64 / 56]) on a small area (under 300 square
   metres [253 / 436]), not a strip, with some sharp detail (edge share 0.02 [0.03 / 0.00]: lettering or a picture; a
   generated plain texture has none); or a high-contrast horizontal strip (luminance deviation 80 [86 / 68]): a banner.
8. **Banner** (other, concrete or brick to sign): upright (0.9); a horizontal strip (4:1); coloured (saturated share 0.15
   [0.18 / 0.09]) with sharp edges (0.2 [0.25 / 0.09]).
9. **Picture painted in greys** (other, concrete or brick to sign): upright (0.9); fine texels (60 per square metre) on a
   small area (under 300 square metres); high contrast (luminance deviation 70) with few colours (at most 20): a poster,
   not a wall. Without the texel density and area conditions the same contrast test also takes carved stone (a spire and
   an arch on track 3); with them, the closest material that does not fire has a deviation of 59 and 30 colours.
10. **Grate** (sign, other, concrete or brick to metal): see-through; mostly upright (0.6 [0.66 / 0.00]: a rebuilt 3D fence
   also uses its texture on the rails' tops); grey (95 % [0.99 / 0.91]); at least 45 % transparent (opaque share 0.55
   [0.48 / 0.60]); no hue; no lettering contrast (deviation under 60); no white paint (white share under 0.15 [0.03 /
   0.17]).
11. **Overhead truss** (to metal): the bases of rules 2-4; opaque; overhead (ceiling share 0.6); steps pointing every
    way (`orient_ent` 0.7 [0.73 / 0.64]); detailed (`hf` 7 [7.4 / 5.5]); dark (share of dark texels 0.2 [0.23 / 0.14]).

## Verification on the owner's extraction (all six tracks)

The six tracks were exported afresh with `main`'s tools (`cd2bd2b`, exported to the evidence folder; #145 changes none of
the tools the export and the HD stage use) and with this branch's, with the generation's export flags (`AUTO00`,
`--no-surfaces --no-terrain-blend --no-waterfalls --no-anim`; the older local exports predate the 3D props of #141 and
give some materials other usage). Local scripts (evidence folder):

- `reproduce.py`: every material's `classify()` class, `refine()` class and table entry in the HD stage's usage
  (`hd_textures.load_scrm`): which entries the rules reproduce and which materials without an entry they change.
- `verify_classes.py`: the HD stage's `Material` with `main`'s and this branch's `hd_materials` on the same exports:
  class, bit 13 and every region mask (protect, glass, paint, reflectivity, pane boxes, texel scale).
- The exports themselves compared byte for byte: the track (`.scrm`), the street lamps' lights and placements, the
  vegetation statistics.

| track | materials | entries reproduced / left | HD stage (class, bit 13, masks) | export: track, lights, lamps |
|---|---|---|---|---|
| 1 | 284 | 23 / 7 | 284 identical | identical |
| 2 | 268 | 25 / 52 | 268 identical | identical |
| 3 | 297 | 8 / 48 | 297 identical | identical |
| 4 | 328 | 12 / 39 | 323 identical, 5 differ | identical |
| 5 | 344 | 7 / 37 | 344 identical | identical |
| 6 | 316 | 9 / 33 | 312 identical, 4 differ | identical |

The road surfaces (`surfaces.py`, off in the generation) read the classes through the same code and usage as the HD
stage, so they differ exactly where the HD stage does. The cars' materials are car parts (`classify()`'s usage test) and
are left alone by `refine()`.

Differences (tracks 4 and 6, not generated today), by group:

- **Improvement, track 4 (5).** Two grey plank textures become wood: the night versions of the planks the table makes
  wood on track 1 (three more night versions stay concrete, too dark for the grain test). Rock with moss on top becomes
  stone: the night version of a track-1 rock the table makes stone. A brown building with dark windows and a dark
  building with blue windows become facades.
- **Improvement, track 6 (3).** A dark see-through frame with riveted posts becomes metal, and two ceiling fittings (a
  panel with metal fittings, a grey frame) become metal, like the ceiling fittings next to them that the table makes
  metal.
- **Neutral, track 6 (1).** A grey see-through corner piece becomes metal.
- **Regressions: none.**

The exports of all six tracks are byte-identical with both tools (the track, the street lamps' lights and placements,
the vegetation statistics): on tracks 4 and 6 the changed materials move no city section, so no lamp or floodlight
changes either.

## Entries left in the table

84 entries are reproduced by the rules and leave the table (track 1 23, track 2 25, track 3 8, track 4 12, track 5 7,
track 6 9; by class: brick/stone 35, sign 16, facade 13, metal 10, wood 6, concrete 4). 216 stay, with their output
unchanged, for the maintainers' decision (track 1 7, track 2 52, track 3 48, track 4 39, track 5 37, track 6 33). What no
rule here reproduces exactly, by decided class:

| decided class | entries (track 1) | why the rules leave them | what was tried, and what it would change |
|---|---|---|---|
| facade | 63 (1) | timber and plastered houses with small dark or shuttered windows, stone fronts, buildings with lettering, see-through building cut-outs, small facade pieces: no blue panes and no repeated dark rectangles, or a small area or fine texels | with weaker evidence (a pane share of 5 % instead of 15 %) the building rule takes track 1's tall white building, but also changes eight materials on tracks 4 and 5 the table leaves alone (building strips, hangar walls with painted lettering, walls with a window stripe) and one the table makes a sign |
| sign | 41 (1) | lettering painted on walls and floors, logos on stripes, pictures of buildings, lamp grids: plain lettering the colour statistics cannot tell from a wall or a road | a contrast and few-colours test without the board conditions also takes carved stone (rule 9 keeps only the two posters it reproduces) |
| brick / stone | 40 | cobbles and stone floors (classed as asphalt), red and brown brick walls (classed as other), carved and painted stone fronts | not attempted here: stone floors would have to be told from the road's own textures, red brick from painted wood and roofs of the same colours |
| metal | 31 | lattice towers, tanks, white or coloured grates, rails, machinery | not attempted beyond rules 10 and 11: a white see-through grate is drawn like white lettering on a see-through board (rule 10 excludes white paint for that reason) |
| wood | 14 | brown timber structures, wheels and trestles seen through | not attempted: brown see-through structures look like painted signs and fences in brown |
| other | 9 (4) | light fittings (below), a water surface | see the light fittings below |
| concrete | 8 (1) | floor slabs and kerbs classed as asphalt, tunnel pieces, a lamp head | not attempted for the floors: slabs would have to be told from the road's own textures |
| foliage, grass, marking, dirt | 7 | cacti, night-time grass, a hazard pattern, a dirt patch | single cases, none general enough |
| absent from today's export | 3 | the objects that used them are now rebuilt in 3D | none needed: they decide nothing today |

**Light fittings.** The table gives the light fittings different classes: lamp heads, a strip of lamps, a lattice and a
lamp panel go to other, a lamp head very like one of them to concrete, a ceiling lamp grid to sign (no detail), while it
leaves similar ones (a metal tube, the tunnel's ceiling lamp panels) as `classify()` has them. A rule on bright texels (at
least 10 % of the texels much brighter than their surroundings: a light fitting, class other) reproduces 3 of track 1's
entries but changes 33 other track-1 materials (lettered signs and lit facades) and 6 table decisions; nothing narrower
separates the table's own choices.

Track 1 keeps 7 entries: four light fittings (other), a lamp head (concrete), a tall white building with small slot
windows (facade) and a ceiling lamp grid (sign). Before/after frames were not made: no rule reproduces these, and the
ones tried change many other track-1 materials as well, so the choice (a consistent light-fitting rule and the payload
change it brings, a weaker building rule, or keeping these decisions in a local review file the user's own generation
reads) is the maintainers'.

## The glass pass and the track variants

**Glass pass** (`tools/glass_textures.py`, not pinned, not in the generation): six decisions, two forcing glass on track-1
facades whose panes do not repeat (a window band cut by the texture's edge, two vertical glass strips) and four excluding
lettered signs, a banner and a wall with a coloured cap on tracks 4 and 5. The HD class separates exactly these six (the
two forced are facades, the four excluded are signs or a plain surface), so a rule was tried: the class from the pack's
info word (or, for a v1 pack, from `hd_materials` on the track's texels and usage) excludes signs and plain surfaces and
accepts facades whose panes do not repeat. Listed with `--list` on the owner's local packs of the six tracks, against
`main`'s decisions, it glazes 47 more materials and 8 fewer (track 1: 4 more and 1 fewer): the glazed materials of
`main` include signs with windows above them, and many facades with panes are rejected for good reasons (too little
glass, one region). It resists; the table stays unchanged (reverted), for the maintainers.

**Track variants** (`tools/track_variants.py`, World: frozen): the direction signs that keep the mirror on mirrored
layouts, by texel offset per track. A rule (a sign texture that is not left-right symmetric and shows arrow or chevron
shapes, against lettering, which must be unmirrored) is not a trivial change; the comment already describes the table in
general terms. Unchanged, for when World is unfrozen.

## Recipes

Pinned sources changed: `hd_materials.py` (`structure`, `refine`, `Material`, the reduced table), `street_lamps.py` (the
texel density and `refine` in `material_classes`, the faces' uv on `TrackGeo`), `surfaces.py` (the road surfaces' class
of a material also goes through `refine`, so that the surfaces keep the classes the table gave them; off in the
generation), `hd_textures.py` (its description of info bit 13 and of the classification) and `s1_generate.py` (its
defaults). As #141 and #144: new revisions Real-ESRGAN v20 and CPU v21 that differ from v19 / CPU v20 (#145's) only in id,
version and those five hashes; v19 and CPU v20 byte-unchanged and no longer selectable; the contract tests
(`test_s1_generate.py`, `test_s1_upscaler.py`) and documents (`docs/LOCAL_GENERATION.md`, `docs/REALESRGAN.md`) name the
new revisions. (This change first took v19 / CPU v20; #145, for issue #79, merged its own v19 / CPU v20 first, so this
branch moved onto it and took the next numbers, as `CONTRIBUTING.md` section 3 asks.)

## Tests (invented textures and materials only)

`tools/test_materials_rules.py` (in `tools/run_ci_tests.py`): the structure measures (straight lines along the axes,
irregular texels, repeated dark openings, a flat texture); grey timber, and planks on a floor, in a trim strip or tinted
brown; rock, and rock overhead or saturated; a large rock face and a small one; a stone wall with a cut-out top, and the
same with fine texels; a building with dark openings, and with fine texels, on a small area or as a colourful picture;
brown panels that are built and brown rock that is not; a painted board and a banner read as a facade; a picture painted
in greys, and with coarse texels or on a large area; a grey grate, and with white paint or not see-through; an overhead
truss, and the same upright; car parts and painted sky left alone; the class mark, a plain class and the table's
precedence (`Material`); the street lamps' texel density from the faces' uv and the refined class.

## Evidence

- `reproduce.py`, `verify_classes.py` and the export comparison on all six tracks with `main`'s and this branch's tools
  (above).
- The glass pass's decisions listed with `--list` on the owner's local packs of the six tracks, `main` against the rule
  that was tried (reverted).
- CPU generation with CPU v20 (`main`'s tools) and CPU v21 (this branch) on the owner's originals, in the pinned
  environment, BelowNormal, at most 4 cores, no GPU: every payload file byte-identical.

## Steps

- [x] 1. Analysis of the three tables, survey of every material of the six tracks.
- [x] 2. Rules in `hd_materials.py` (`refine`, `structure`), the street lamps' and road surfaces' classes, the table
  reduced to what no rule reproduces.
- [x] 3. Verification on the six tracks (HD stage, exports with the street lamps), `main` against branch.
- [x] 4. Tests with invented data.
- [x] 5. Recipes Real-ESRGAN v20 / CPU v21, `s1_generate.py` defaults, contract tests, documents.
- [x] 6. CPU payload comparison (CPU v20 from `main`, CPU v21 from this branch).
- [x] 7. Python suite (pinned environment and system Python), `test_no_local_paths`.
- [x] 8. Signed-off commit, pull request, checks.

## Results

- Base: `main` `ea665d9` (#145; the work started on `cd2bd2b`, #144, and #145 changes none of the tools it touches).
- Rule verification (above): track 1 identical in every material's class, bit 13 and masks (284 materials, 23 of its 30
  entries now made by the rules), and its export (track, lights, lamp placements) byte-identical; tracks 2, 3 and 5
  identical; 5 materials of track 4 and 4 of track 6 change in the HD stage, none a regression; the exports of all six
  tracks byte-identical.
- Recipes: `s1_map1_realesrgan_v20.json` `01ca7544...`, `s1_map1_cpu_v21.json` `5db9a38e...`: each is its predecessor
  with 7 lines changed (id, version and 5 of the 43 pinned source hashes: `hd_materials.py`, `hd_textures.py`,
  `s1_generate.py`, `street_lamps.py`, `surfaces.py`); inputs, toolchain, front-end methods, notes and the upscaler lock
  unchanged. v19 (`8885932c...`) and CPU v20 (`3b40010b...`) byte-unchanged.
- CPU generation on the owner's originals, pinned environment (CPython 3.12.6, numpy 2.5.5, Pillow 13.0.0, scipy
  1.18.1), BelowNormal, affinity 0xF0, no GPU: CPU v20 from `main`'s tools (exported from `ea665d9`, every pinned source
  matching the recipe) receipt `d309b4c1...` (the same receipt as #145's CPU v20 generation); CPU v21 from this branch
  receipt `a806da2e...`. 167 payload files (152 of them the front-end pack, 200,659,517 bytes) byte-identical, none added
  or missing (payload listing digest `d0056bdb...`); `generation.json` differs only by the recipe (id, version, SHA256)
  and the five source hashes (source lock and import records; every stage imports the same modules); `content.json` only
  by the recipe's id, SHA256 and version and `generation.json`'s row. Originals (51 files) unchanged. The same comparison
  before moving onto #145 (CPU v19 from `cd2bd2b`, receipt `47f76650...`, against this change's then CPU v20): every
  payload file byte-identical (listing digest `2d1e7ab2...`, the same as #141's and #144's).
- `tools/run_ci_tests.py` with `TSE_INSTALL_TEST_EXE` set to a build of `main`'s `src/` (this branch does not change
  `src/` or `shaders/`, nor does #145; built into `build/main_cd2bd2b` with `third_party` junctioned to the main
  checkout's): in the pinned environment 507 tests, 0 failures, 0 errors, 34 skipped (the 24 new ones included). With
  the system Python (not the recipe's pins): 507 tests, 3 failures, 3 errors, 34 skipped: the six tests that run the generation's toolchain check, the same six as on `main` (#141, #144). `test_no_local_paths` passes.
