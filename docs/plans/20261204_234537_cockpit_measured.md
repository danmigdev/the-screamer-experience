# Cockpit layouts measured on the user's own pictures (issue #79)

Created 2026-12-04 23:45:37. Issue #79, part A. Branch `cleanroom/cockpit-measured` from `main` (`1cca6c5`), rebased
on `cd2bd2b` (#144), worktree `wt/cockpit-measure`. Evidence, scripts and logs: `sc/work/agent_cockpit_measure/20261204/`
(local only, never committed); frames for the owner: `sc/work/owner_review/20261204/cockpits/` (local only: pictures
of game-derived content are never committed or attached).

This plan quotes none of the original's values or names: it describes them, and gives differences only.

## Goal

Hard rule 3 (`AGENTS.md`; `CONTRIBUTING.md` section 5). The maintainer's decision on #79 (2026-12-04): the values that
are the remaster's own design stay in the code, documented as such; the values measured on the original cockpit
pictures are measured during the local generation from the user's own pictures, with tests on invented pictures and a
check of every car before and after. The real car models named in `tools/cockpit3d.py` (the Shadow's camera note,
written into the generated cockpit report) and in a comment of `tools/dash3d.py` go; the shape is described instead.

## Classification of every field

`tools/cockpit3d.py`, `CARS` (per car model):

| field | what it is | class | where it goes |
|---|---|---|---|
| `seat_x` | the seat's centre across the car, model space | design (the remaster's driver position; the original has no driver) | stays, documented |
| `eye` | the driver's eye height and fore-aft position, model space | design | stays, documented |
| `wipers` | one central blade or a tandem pair | design (the original has no wipers) | stays, documented |
| `gauges`: name | which instrument (speedometer, rev counter, auxiliary) | measured (what the picture shows) | **A**: read from the picture (rules on the numbers) |
| `gauges`: centre x, y | the needle's pivot in picture pixels | measured | **A** |
| `gauges`: radius | the dial's size in picture pixels | measured | **A** |
| `gauges`: zero and full-scale angles | where the scale's first and last marks are | measured | **A** |
| `gauges`: full scale | the scale's last number (and its unit) | measured (painted on the dial) | **A** |
| `binnacle` | the instrument hood's rounded rectangle in picture pixels (round 1's relief only) | measured | **B** (done: `dash3d.measure_hood`, `fit_binnacle`; below) |
| `dash_top` | the rows above which the picture is not dash (canopy struts) | measured | **C1** |

`tools/dash3d.py`, `DASH` (per car model):

| field | class | where it goes |
|---|---|---|
| `lip_depth`, `lean`, `drop`, `bulge`, `wrap`, `lip_radius`, `half_width`, `stations`, `facia_rows`, `lip_sigma` | design (depths and the dash body's profile, metres) | stays |
| `wrap_from`, `lip_skip`, `lip_row_offset` | measured (picture columns and rows where the lip follows the picture) | **C1** |
| `plastic_boxes`, `panel_boxes`, `leather_boxes`, `rim_boxes`, `wood_boxes`, `plastic_grain`, `grains` | measured (picture boxes the materials are sampled from) | **C2** |
| `plastic_gloss`, `plastic_gain`, `leather_gain`, `colours` (colour, gloss), `tint`, `needle`, `glow`, `light`, `light_range` | design (materials, colours, the needles' look, the night tints) | stays |
| `bands`: material and step | design | stays |
| `bands`: row, `band_ref_x` | measured (picture row and column of the material boundary) | **C1** |
| `cluster`: `outline`, `closure`, `centre`, `panel_tex` | measured (the hood's outline and the panel's picture box) | **C1** |
| `cluster`: `depth`, `rho`, `panel_depth`, `flare`, `back`, `closure_wall`, `recess`, `recess_margin`, `samples`, materials | design | stays |
| `dials` of the gauges (`speed`, `rpm`, `aux`): `c`, `r` | measured (the same measurement as `CARS` gauges) | **A** |
| `dials` of the gauges: `bezel` (the 3D ring's width), `bezel_mat`, `tube`, `proud`, `in_panel`, `segments`, `res`, `lift`, `tube_mat` | design (how the remaster models the dial) | stays, documented |
| `dials`: the small dial without a needle (`c`, `r`) | measured | **C2** |
| `bolts`, `lamps` (`c`, `r`), `insets` (`box`), `blocks` (`box`), `knobs` (`c`, `r`), `pods` (`c`, `w`, `h`), `vents` (`c`, `w`, `h`, `slats`, `orient`), `hoses` (`pts`, `r`) | measured (picture positions and sizes of the details) | **C2** |
| `lamps`, `insets`: `func`, `emission`, `name`, `frame`, `radius`, `proud`, `glow`, `glow_tex`, `glow_cut`, `mat`; `vents`: `frame`, `proud`, `mirror`, `kind`; `knobs`: `length`; `hoses`: `colours`, `lift`, `coil`, `turns`, `wire`; `pods`: `frame`, `proud`; `blocks`: `proud`, `mat` | design | stays |
| `door_upper`, `door_lower`, `stack`, `glovebox`, `doors`, `glovebox_t`, `glovebox_x`, `glovebox_w`, `stack_t`, `stack_mat`, `handle_mat` | design | stays |
| the per-car comments | descriptions of each picture; one named a real car model | **A** removes the real car (a flat wedge sports car); the rest is reviewed in **C2** |

Outside the two tables, unchanged here: `cockpit3d.REF_VFOV` (the projection of the pictures, measured on the original's
in-car view in round 1), the record's `redline` (the shift lamp's threshold, one for every car) and the Shadow's own
dials (`tools/shadow_interior.py`, its design).

## Split into pull requests

- **A (this pull request)**: the gauges of `CARS` and the gauge dials' centre and radius in `DASH`, measured on the
  user's picture; the real car models removed from the camera note and the comment. New recipe revisions.
- **B**: the binnacle of `CARS` (only round 1's relief, `--round1`, uses it): measured as the hood's outline around the
  dials (an edge contour, rounded rectangle fit). No generated file changes (the generation builds round 2). Done in its
  own pull request (section "Part B" below).
- **C1**: the dashboard's shape in the picture: the hood outline and closure, the lip's skipped columns and wrap, the
  band rows, the canopy rows (`dash_top`), the panel's texture box: edge and colour segmentation of the picture.
- **C2**: the details: the material sample boxes, bolts, lamps, insets, blocks, knobs, pods, vents, hoses and the small
  dial without a needle: blob, colour-class and stripe detection (the analyses `tools/dash_analyse.py` already does).

Each stands alone and changes the generic cockpits only where its measurement differs; B, C1 and C2 come one at a time
after A.

## Measurement (A): the gauges on the user's picture

`tools/dash3d.py` `measure_gauges(rgb, mask)`, called by `cockpit3d.Art` on the car's `GAME\COCKnnAH.PKC` (read as
before, on the opaque pixels of the picture). The picture is analysed with its rows stretched 1.2 times (shown 4:3, a
round dial is a circle there). Only rules and tolerances are in the code.

1. **Candidates.** Thin bright lines (Hessian ridges) that are short and straight (tick-sized: a line through them is at
   most 16 pixels long; edges, slats and frames are longer) vote along themselves, both ways, 10 to 100 pixels away:
   ticks point at their pivot, so pivots collect votes. Curved marks that fit a circle of gauge size over a quarter turn
   (a coloured arc) give candidates too.
2. **Ticks and pivot.** Around a candidate, the radial short lines; their distances' histogram gives the ring where the
   ticks lie; the pivot is refined as the point closest to all the tick pixels' lines (weighted least squares,
   iterated). Ticks are runs of tick pixels in angle; at least 8.
3. **Scale.** The largest gap between ticks must open at the bottom (its middle within 70 degrees of 6 o'clock) and be
   at least 40 degrees: the first tick after it clockwise is the zero mark, the last before it the full-scale mark.
4. **Face.** Its radius is the inner edge (half-way up) of the brightest ring just outside the ticks (the bezel, a chrome
   ring), on the median brightness over the scale's angles. A gauge lies wholly in the picture; dials do not overlap.
5. **Numbers and full scale.** Inside the tick ring, the pixels brighter than Otsu's threshold, without the ticks and
   without long lines (a painted gloss), grouped into numbers (glyphs on one text line at most two empty columns apart;
   a group taller than the numbers is split at its own Otsu level). The numbers must sit at one distance from the
   pivot, the first at the zero mark, the last at the full-scale mark and the others evenly between. Their digits are
   counted from the columns they cover (touching digits by width, a narrow 1 keeps its cell). The scale reads 0, s, 2s,
   ...: s is the step, among the steps dial makers use (1, 2, 5, 10, 20, 25, 50, 100, ...), whose multiples have the
   counted digits (one miscount per four numbers tolerated, the best fit must be the only one).
6. **Kind.** Numbers reaching 100 or more: the speedometer (km/h). Numbers below 100: the rev counter (thousands of
   rpm). A ring of ticks without numbers that follow it is not a gauge. A coloured arc without numbers (a pixel is
   coloured when its weakest channel is below 55 % of its strongest) is an auxiliary gauge: full scale 1 (the engine's
   auxiliary value is a fraction), its ends the arc's ends. No speedometer, or two dials of one kind: the generation
   stops with an error.

`cockpit3d.py` builds the needles, the wheel's height and the record's full scales from these rows exactly as it did
from the table (`gauge_rows`); `dash3d.with_gauges` gives each gauge dial of the layout the measured centre and face
radius (the dial's bezel, tube and materials stay the remaster's design). The Shadow keeps its own dials' sweep (its
design) and takes the full scales measured on its picture. `tools/dash_analyse.py` (a developer tool, not pinned) seeds
its dial fits with the measurement.

## Comparison with the hand values, per car (differences only)

Measured on the owner's seven pictures (`scripts/run_measure.py`, `scripts/compare_cars.py`, `differences.json`). The old
hand values were pixel indices (a pixel's centre at its index): compared with the measurement's continuous coordinates
plus half a pixel. "Table": `CARS` (round 1, used by round 2 for the needles' angles, the full scales and the wheel's
height). "Layout": `DASH` (round 2's dial faces and needle pivots).

| car | gauge | centre vs table (px) | centre vs layout (px) | radius vs table / layout (px) | zero, full vs table (deg) | full scale |
|---|---|---|---|---|---|---|
| 00 | speed | +0.4, +2.1 | +0.4, -1.9 | -0.6 / +0.4 | +8.5, -7.3 | same |
| 00 | rpm | -1.8, -0.6 | -1.8, -4.6 | -0.5 / -1.5 | +5.4, -6.8 | same |
| 01 | speed | -0.1, +3.3 | -0.1, -0.7 | +1.2 / -1.8 | +8.9, -8.4 | same |
| 01 | rpm | -2.3, +3.6 | +0.7, +0.6 | +1.3 / -0.7 | +3.2, -1.6 | same |
| 02 | speed | +0.6, +1.7 | +0.6, -0.3 | +0.3 / -1.7 | +8.8, -7.4 | same |
| 02 | rpm | -1.2, +1.5 | -1.2, +1.5 | +1.3 / -1.7 | -0.9, +0.6 | same |
| 03 | speed | -0.7, +2.7 | -0.7, +0.7 | +1.2 / +1.2 | +3.6, -3.0 | same |
| 03 | rpm | +3.1, +3.5 | +3.1, +3.5 | +0.7 / -0.3 | +8.6, -6.8 | same |
| 04 | speed | -4.3, -0.2 | -0.3, -0.2 | -2.3 / +5.7 | -2.4, -2.0 | same |
| 04 | rpm | -5.9, +0.7 | +0.1, +2.7 | -1.9 / +6.1 | -6.5, +7.7 | same |
| 05 | speed | -1.0, 0.0 | 0.0, -1.0 | +2.7 / +1.7 | +3.5, -3.8 | same |
| 05 | rpm | +0.1, -0.4 | +0.1, -0.4 | +6.2 / +5.2 | +7.2, -7.8 | same |
| 06 | speed | -0.1, -1.6 | -0.1, -0.6 | +1.0 / +1.0 | -5.5, +1.3 | same |
| 06 | aux | -0.4, -0.9 | -0.4, -0.9 | -1.7 / -1.7 | -107.0, -4.5 | same |

Every full scale and every gauge's kind are read as the tables had them. Differences of more than a few pixels or degrees
were checked on the pictures (`overlays/overlay_NN_<gauge>.png`: the picture stretched 1.2 times, x5, the measured face
circle, pivot and zero / full-scale lines against the old ones):

- **The zero and full-scale angles** (3 to 9 degrees on most dials): the measured lines run from the pivot through the
  first and last marks of the scale on every dial; the old lines missed them, mostly beyond the marks (old sweeps
  wider). The measurement is right: with it the needle points at the scale's 0 and at its last number.
- **Car 00's rev counter centre** (4.6 px off the layout): the measured pivot sits on the painted pivot dot; the
  layout's centre was below it. Measurement right.
- **Car 03's rev counter centre** (3 px both ways): no pivot dot is painted; the measured pivot is where the ticks'
  lines meet (the 12 o'clock tick points straight at it). Measurement right.
- **Car 04's faces** (+6 px against the layout): the layout's face radius cut the painted ticks' outer ends; the
  measured radius is the inner edge of the painted bezel. Measurement right. The 3D bezel ring keeps its design width
  from there, so it is wider by the same amount: to review on the frames.
- **Car 05's rev counter face** (+5 to +6 px): the black face extends beyond the ticks to the bezel; the measured edge
  is that boundary. Measurement right (the face texture now includes the black band outside the ticks).
- **Car 04's table centres** (4 to 6 px): round 1's table was off; the layout (round 2) agrees with the measurement
  within 3 px.
- **Car 06's auxiliary gauge zero** (107 degrees): the painted arc starts at about 7 o'clock as a dim olive band that
  brightens to green, yellow and red; the old zero was where the band turns green. The measured scale is the whole
  painted arc. Judged right on the picture; the needle at rest now points at the arc's dim start: **for the owner's
  review** on the frames.

What changes in the all-car cockpit built on the same export (`allcars/`, cars 01 to 06; car 00 is the Shadow, whose
cockpit is byte-identical): needle pivots move by 0.6 to 9.4 mm, needle lengths by -2.9 to +9.7 mm, sweeps by the
angles above; the steering wheel's centre by 0.3 to 6.5 mm (its rim sits under the lowest measured gauge); the
instrument light with the dials; triangle counts identical.

## Generated payload

The generation builds only the Shadow's cockpit (`--cars 0`); its needles use the Shadow's own dials (design) and the
full scales measured on its picture (read as the table had them). Expected: `MAP1_cockpit.bin` byte-identical,
`MAP1_cockpit.json` differing only by the camera note (no real car), every other file byte-identical. Checked first on
the cockpit stage alone (`allcars/old_car0_*`, `allcars/new_car0_*`): the bin identical, the json differing in that one
line.

## Recipes

Pinned sources changed: `cockpit3d.py`, `dash3d.py`, and `s1_generate.py` (its defaults). As #141: new revisions
Real-ESRGAN v19 and CPU v20 that differ from v18 / CPU v19 only in id, version and those three hashes
(`scripts/pin_cockpit_measure_recipes.py`); v18 and CPU v19 byte-unchanged and no longer selectable; the contract tests
and documents name the new revisions. First prepared as v18 / CPU v19 on `1cca6c5`; `main` then gained those numbers
(#144, the plants and lamp posts of #84), so the branch was rebased on `cd2bd2b` and renumbered, and the payload
comparison redone against `cd2bd2b`'s tools.

## Tests (invented pictures only)

`tools/test_cockpit_gauges.py` (in `tools/run_ci_tests.py`): dials drawn with an invented digit font on invented
pictures: a speedometer, a rev counter and a coloured auxiliary arc (pivot within a pixel, radius, zero and full-scale
angles, full scales and kinds); other steps and positions; round parts without a numbered scale (a vent, a small clock,
ticks without numbers, a grey arc) are not gauges; no speedometer or two of a kind refused; a dial cut by the picture's
edge or on transparent pixels is not measured; the label step solver; `with_gauges`, `gauge_rows`, the layouts and the
table carry no gauge positions; the record takes the full scales by name. `tools/test_shadow_interior.py` uses invented
gauges instead of the table's. `tools/test_s1_generate.py`, `tools/test_s1_upscaler.py`: the v19 / CPU v20 contract
(v18 / CPU v19 differ only by the three source hashes, kept and no longer selectable; v17 / CPU v18 against v18 / CPU v19
by name).

## Evidence

- `run_measure.py`, `compare_cars.py`, `differences.json`, `overlays/` (the checks above).
- CPU generation with CPU v19 (`main`'s tools) and CPU v20 (this branch), payload comparison.
- Frames before and after per car (engine, CPU recipe content): `sc/work/owner_review/20261204/cockpits/`.

## Steps

- [x] 1. Classification and split.
- [x] 2. Measurement, wired into `cockpit3d.py` and `dash3d.py`; real car models removed.
- [x] 3. Comparison with the hand values on every car; overlays checked.
- [x] 4. Tests with invented pictures; the Shadow tests without the table's gauges.
- [x] 5. Recipes Real-ESRGAN v19 / CPU v20 (renumbered after #144), defaults, contract tests, documents.
- [x] 6. CPU payload comparison.
- [x] 7. Frames for the owner.
- [x] 8. Python suite (pinned environment and system Python), `test_no_local_paths`.
- [x] 9. Signed-off commit, draft pull request, checks (merged as #145).

## Results

- Base: `main` `cd2bd2b` (#144; first prepared on `1cca6c5`, #143).
- Measurement on the owner's seven pictures: every gauge found, every kind and full scale as the tables had them, about
  0.2 s per picture; the differences and their checks are in the table above.
- Recipes: `s1_map1_realesrgan_v19.json` `8885932c...`, `s1_map1_cpu_v20.json` `3b40010b...`: each is its predecessor
  with 5 lines changed (id, version and 3 of the 43 pinned source hashes: `cockpit3d.py`, `dash3d.py`,
  `s1_generate.py`); inputs, toolchain, front-end methods, notes and the upscaler lock unchanged. v18 (`76ebcde1...`)
  and CPU v19 (`b9280ab4...`) byte-unchanged.
- CPU generation on the owner's originals, pinned environment, BelowNormal, affinity 0xF0, no GPU: CPU v19 from `main`'s
  tools (exported from `cd2bd2b`) 215.5 s, receipt `47f76650...`; CPU v20 from this branch 210.5 s, receipt
  `d309b4c1...`. Of the 167 payload files (152 of them the front-end pack, 200,659,503 bytes), 166 byte-identical, none
  added or missing; `MAP1_cockpit.json` differs in one line, the Shadow's camera note (`7a331776...` -> `ec60f288...`);
  `MAP1_cockpit.bin` byte-identical (`b8d423a5...`). `generation.json` differs only by the recipe (id, version, SHA256),
  the three source hashes (source lock and import records; every stage imports the same modules) and the
  `MAP1_cockpit.json` row of its generated files; `content.json` only by the recipe's id, SHA256 and version and the rows
  of `generation.json` and `MAP1_cockpit.json`. Originals (51 files) unchanged (`comparison.json`,
  `scripts/compare_payload.py`). The same comparison before the rebase (CPU v18 from `1cca6c5`, receipt `66fc2b2d...`,
  the same as #141's, against this change numbered CPU v19) gave the same result (`comparison_first_numbering.json`).
- All-car cockpits on the same export (`allcars/`, `tools/cockpit3d.py` without `--cars`): car 00 (the Shadow)
  byte-identical record and parts; cars 01 to 06 change as described above, triangle counts identical.
- Frames (engine built from `main`'s `src/` into `build/main_1cca6c5`, the CPU content generated before the rebase,
  whose `MAP1.scrm` is the one `cd2bd2b` generates, `--cockpit` the all-car
  cockpit before / after, `--player-car N --camera interior`, 1280 x 960, vsync, 4 frames; GPU at most 46 C, at least
  10 GB free): per car a standing start (paused, needles at zero and idle) and 12 s into the race, before and after,
  and `side_by_side_carNN.png` (the whole view and the instruments). Car 00 identical. Cars 01 to 06: at rest the
  speedometer needles now lie on the scale's 0 mark (before, past it); car 04's faces show the full ticks and its 3D
  bezel ring is larger; car 06's auxiliary needle rests on the arc's dim start (before, on its green part).
- `tools/run_ci_tests.py` with `TSE_INSTALL_TEST_EXE` set to a build of `main`'s `src/` (unchanged from `1cca6c5` to
  `cd2bd2b`; this branch does not change `src/` or `shaders/`; built into `build/main_1cca6c5` with `third_party`
  junctioned to the main checkout's): in the pinned environment 483 tests, 0 failures, 0 errors, 34 skipped. With the
  system Python (not the recipe's pins): 483 tests, 3 failures, 3 errors, 34 skipped: the six tests that run the
  generation's toolchain check, the same six as on `main`. `test_no_local_paths` passes.

# Part B: round 1's binnacle

Added 2026-12-05. Issue #79, part B. Branch `cleanroom/cockpit-binnacle` from `main` (`ea665d9`, part A merged as #145),
rebased on `4c83f13` (#146, the materials of #84, which took Real-ESRGAN v20 / CPU v21) and renumbered,
worktree `wt/cockpit-b`. Evidence, scripts and logs: `sc/work/agent_cockpit_measure/20261205/b/` (local only); frames
for the owner: `sc/work/owner_review/20261205/cockpits_b/` (local only).

## What the binnacle is

`CARS[model]["binnacle"]` was a rounded rectangle (x0, y0, x1, y1, corner radius; picture pixels, the corner in
columns with the rows stretched as on the screen) that only round 1's relief reads (`Cockpit.depth`, `--round1`): the
picture inside it is pushed 4 cm back, its edge is a rim 1.8 cm nearer. The generation builds round 2, which never reads
it. The hand rectangles were drawn loosely: some on the hood's rim, some on the dark panel inside it, one around the
bolts of a flat panel that no edge on the picture bounds.

## Measurement (B): the hood on the user's picture

`tools/dash3d.py`, on the opaque pixels of the car's `GAME\COCKnnAH.PKC`, rows stretched 1.2 times, around the gauges
part A measures; only rules and tolerances are in the code.

1. **Outline** (`measure_hood`): the strongest smooth arch over the gauges. Rays leave a point centred between the
   gauges, level with the lowest dial's bottom, every half degree from 100 degrees left of 12 o'clock to 100 degrees
   right. Along each ray the edge strength is the largest change of the luminance or of either colour-opponent channel
   (red-green, yellow-blue; so a wood panel on a grey dash of the same brightness has an edge), normalised by the
   picture's 99th percentile and capped at 1 (one very strong mark counts no more than an edge). Edges inside a dial's
   bezel zone (1.3 face radii) or within 4 stretched rows of the dash's silhouette (the picture's own top edge, where the
   picture ends) do not count. A dynamic programme takes one point per ray, beyond every bezel zone and below the
   picture's transparent part, the sum of the edges as large as possible, turning about 45 degrees at most between two
   rays: one smooth contour that bridges the gaps where a dark part (a vent, a panel) touches the hood. The outline may
   run beyond the picture's sides and bottom, where it gives no point.
2. **Binnacle** (`fit_binnacle`): the rounded rectangle closest to the outline's points above the gauges' centres
   (least absolute signed distances, the same distance `Cockpit.depth` reads), its bottom 20 rows below the picture
   (`HOOD_BELOW`, the remaster's design: every hood continues below the picture's bottom edge), its corner at most half
   its width and height; a pattern search (each side, the corner, and the joint moves an arch needs) from four starting
   corners. Below the gauges' centres the hood meets vents and panels; the outline is not used there.
3. `tools/cockpit3d.py`: `CARS` carries no binnacle; `Art.binnacle()` measures it when round 1 is built (`main`,
   `--round1`), and round 1's report records it; `Cockpit.depth` reads it through `dash3d.rounded_rect_distance`.

About 0.2 s per picture. The generation does not call it (it builds round 2).

## Comparison with the hand values, per car (differences only)

Measured on the owner's seven pictures (`scripts/run_binnacle.py`, `measured.json`, `differences.json`), measured minus
hand, picture pixels (x0, x1, the corner: columns; y0, y1: rows):

| car | x0 | y0 | x1 | bottom | corner |
|---|---|---|---|---|---|
| 00 | -15.3 | +4.8 | +6.0 | 0 | +22.9 |
| 01 | +3.0 | +3.7 | +10.2 | 0 | +36.6 |
| 02 | +7.4 | -6.1 | +2.5 | +58.0 | -23.8 |
| 03 | +40.2 | +11.0 | -19.6 | 0 | +11.4 |
| 04 | -70.7 | -41.9 | +73.1 | +35.0 | +82.4 |
| 05 | -14.7 | -10.8 | +33.6 | 0 | +51.7 |
| 06 | +1.7 | -19.2 | +28.1 | 0 | +51.1 |

Every difference beyond a few pixels was checked on the picture (`overlays/binnacle_NN.png`: the picture stretched 1.2
times, x2, the measured outline's points, the measured binnacle and the hand one; `overlays/relief_carNN.png`: what each
does to round 1's relief):

- **Cars 00, 01, 05, 06** (sides and top by 2 to 34 pixels, corners 23 to 52 larger): the measured rectangle lies on the
  hood's rim (car 00's pod, car 01's hood, car 05's arched hood, car 06's cowl) and its corner follows the hood's
  rounded shoulders; the hand rectangles were tighter (on the dark panel inside the rim) or squarer. Measurement right.
- **Car 02** (the burr walnut panel under a glossy brow): sides within 8 pixels, top 6 rows higher, corner square; the
  hand rectangle closed at the wood panel's bottom, the measured one runs below the picture like every other (the hood's
  outline is measured over the dials; below them the wood meets the dark lower dash). The measured top lies between the
  wood's top edge and the brow over its left half. Close; the open bottom is the rule.
- **Car 03** (sides 20 to 40 pixels inside, top 11 rows lower): the measured rectangle follows the sweeping hood's rim on
  its inner edge (the highlight's lower edge, the strongest edge there); the hand rectangle also took in the hood's
  flanks with the knobs. The measured one is the hood's opening. Measurement right for a binnacle (the recess is the
  hood's opening).
- **Car 04** (the large differences): the car has no separate hood; its brow spans the whole dash. The measured outline
  is the brow's highlight over the dials (the strongest arch), so the binnacle is the whole brow; the hand rectangle was
  drawn around the bolts of the flat instrument area, along no edge of the picture. In round 1's relief the whole brow
  is now recessed with the rim along its top, where before only the instrument area was: **for the owner's review** on
  the frames (the brow's lower, soft edge, where the black instrument area begins, is not the strongest edge; part C1
  measures the hood's outline for round 2 and looks at this again).

## Generated payload

Expected: every generated file byte-identical (the generation builds round 2; the round 2 cockpits of all seven cars
built with `main`'s and this branch's tools are byte-identical too).

CPU v21 from `main`'s tools (exported from `4c83f13`) and CPU v22 from this branch, on the owner's originals, pinned
environment, BelowNormal, affinity 0xF0, no GPU (`scripts/generate_cockpit_b2.py`, `scripts/compare_payload_b2.py`,
`comparison_renumbered.json`): 215 s each; receipts `a806da2e...` and `ac44a4a5...`. All 167 payload files (152 of them
the front-end pack, 200,659,517 bytes) byte-identical, none added or missing (`MAP1_cockpit.bin` `b8d423a5...`,
`MAP1_cockpit.json` `ec60f288...`, `MAP1.scrm` `142475ab...`). `generation.json` differs only by the recipe (id, version,
SHA256) and the three source hashes (source lock and import records; every stage imports the same modules);
`content.json` only by the recipe's id, SHA256 and version and the row of `generation.json`. Originals (51 files)
unchanged. Before the rebase the same comparison (CPU v20 from `ea665d9`, receipt `d309b4c1...`, against this change
numbered CPU v21, receipt `5d87b84a...`) gave the same result (`comparison_first_numbering.json`).

## Recipes

Pinned sources changed: `cockpit3d.py`, `dash3d.py`, and `s1_generate.py` (its defaults). New revisions Real-ESRGAN v21
and CPU v22, each its predecessor (#146's v20 / CPU v21) with 5 lines changed (id, version and those 3 of the 43 pinned
source hashes; `scripts/pin_cockpit_b_recipes.py`); v20 and CPU v21 byte-unchanged and no longer selectable; the
contract tests and the documents name the new revisions.

`s1_map1_realesrgan_v21.json` `3c756da1...`, `s1_map1_cpu_v22.json` `fda002de...`; v20 (`01ca7544...`) and CPU v21
(`5db9a38e...`) byte-unchanged. First prepared as v20 / CPU v21 on `ea665d9`; #146 took those numbers, so the branch was
rebased on `4c83f13` and renumbered (`CONTRIBUTING.md` section 3), and the payload comparison redone against it.

## Tests (invented pictures only)

`tools/test_cockpit_hood.py` (in `tools/run_ci_tests.py`): an invented dash, hood and dials drawn on invented pictures:
a rounded hood with a rim (the binnacle on the rim, its corner), the outline over the gauges (one point per ray, on the
rim), an arch whose corner is as large as the rectangle allows, a wood-coloured panel on a grey dash of the same
brightness (found by colour alone), slatted vents beside the hood, a seam across the dash, bolts, lamps and a display
inside it (the binnacle moves by less than 2 pixels), the dash's silhouette is not the hood (a hood below it; a pod that
rises to it), no gauges or no outline over them refused, the rounded rectangle's distance, `CARS` carries no binnacle and
`Art.binnacle` measures it. `tools/test_s1_generate.py`, `tools/test_s1_upscaler.py`: the v21 / CPU v22 contract (v20 /
CPU v21 differ only by the three source hashes, kept and no longer selectable).

## Evidence and frames

- `scripts/run_binnacle.py`, `measured.json`, `differences.json`, `overlays/binnacle_NN.png`, `overlays/relief_carNN.png`.
- CPU generations (CPU v21 from `main`'s tools, CPU v22 from this branch) and `comparison_renumbered.json`.
- All seven cars' cockpits on the CPU v20 export (`allcars/`), round 2 (`old_r2_`, `new_r2_`: byte-identical) and round 1
  (`old_r1_`, `new_r1_`: the reports differ only by the binnacle now recorded; vertex and triangle counts identical).
- Frames for the owner (`sc/work/owner_review/20261205/cockpits_b/`): the engine built from `main`'s `src/`
  (`build/main_ea665d9`, `third_party` junctioned to the main checkout's), the CPU v20 content, `--cockpit` round 1's
  all-car cockpit before / after, `--player-car N --camera interior`, 1280 x 960, vsync, 4 frames, one instance at a time
  (GPU at most 41 C, at least 10 GB free): per car a standing start (paused) and 12 s into the race (`frames/`); the
  software preview with the head 10 cm to the right, where the relief shows (`tools/cockpit_preview.py`, CPU); the relief
  maps (`relief/`) and the overlays (`overlays/`); `side_by_side_carNN.png` puts them together. From the driver's eye
  round 1's relief lines up with the picture by construction: the frames before and after differ in 0.06 to 0.25 % of
  their pixels (car 06 at the standing start 1.5 %), the shading of the relief around the binnacle's rim.

## Steps (B)

- [x] 1. Measurement (`measure_hood`, `fit_binnacle`), wired into `cockpit3d.py` (round 1 only).
- [x] 2. Comparison with the hand values on every car; overlays and relief maps checked.
- [x] 3. Tests with invented pictures.
- [x] 4. Recipes Real-ESRGAN v21 / CPU v22 (renumbered after #146), defaults, contract tests, documents.
- [x] 5. CPU payload comparison; round 2 cockpits of all cars unchanged.
- [x] 6. Frames for the owner.
- [x] 7. Python suite (pinned environment and system Python), `test_no_local_paths`.
- [ ] 8. Signed-off commit, draft pull request, checks; the owner's visual approval.

## Results (B)

- Base: `main` `4c83f13` (#146; first prepared on `ea665d9`, #145). Recipes Real-ESRGAN v21 / CPU v22.
- Measurement on the owner's seven pictures: an outline and a binnacle on every car, about 0.2 s per picture; the
  differences and their checks are above.
- CPU payload: all 167 payload files byte-identical (above).
- Round 2's cockpits of all seven cars byte-identical; round 1's differ only by the relief around the binnacle.
- `tools/run_ci_tests.py` with `TSE_INSTALL_TEST_EXE` set to the build of `main`'s `src/` (this branch changes no
  `src/` or `shaders/`; `main`'s `src/` is unchanged from `ea665d9` to `4c83f13`), after the rebase: in the pinned
  environment 517 tests, 0 failures, 0 errors, 34 skipped. With the system Python (not the recipe's pins): 517 tests, 3
  failures, 3 errors, 34 skipped: the six tests that run the generation's
  toolchain check, the same six as on `main`. `test_no_local_paths` passes.
- For the owner's review: car 04's binnacle is now its whole brow (above); the frames show the change only off the
  driver's eye.
