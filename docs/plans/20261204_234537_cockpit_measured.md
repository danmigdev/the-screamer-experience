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
| `dash_top` | the rows above which the picture is not dash (canopy struts) | measured | **C1** (done: `dash3d.measure_canopy`; below) |

`tools/dash3d.py`, `DASH` (per car model):

| field | class | where it goes |
|---|---|---|
| `lip_depth`, `lean`, `drop`, `bulge`, `wrap`, `lip_radius`, `half_width`, `stations`, `facia_rows`, `lip_sigma` | design (depths and the dash body's profile, metres) | stays |
| `wrap_from`, `lip_skip`, `lip_row_offset` | measured (picture columns and rows where the lip follows the picture) | **C1** (done: `lip_skip` measured; `wrap_from` reclassified as design, `lip_row_offset` unused; below) |
| `plastic_boxes`, `panel_boxes`, `leather_boxes`, `rim_boxes`, `wood_boxes`, `plastic_grain`, `grains` | measured (picture boxes the materials are sampled from) | **C2a** (done: `dash3d.sample_regions`; below) |
| `plastic_gloss`, `plastic_gain`, `leather_gain`, `colours` (colour, gloss), `tint`, `needle`, `glow`, `light`, `light_range` | design (materials, colours, the needles' look, the night tints) | stays |
| `bands`: material and step | design | stays |
| `bands`: row, `band_ref_x` | measured (picture row and column of the material boundary) | **C1** (done: rows measured, the column one design strip; below) |
| `cluster`: `outline`, `closure`, `centre`, `panel_tex` | measured (the hood's outline and the panel's picture box) | **C1** (done: `dash3d.measure_cluster`; below) |
| `cluster`: `depth`, `rho`, `panel_depth`, `flare`, `back`, `closure_wall`, `recess`, `recess_margin`, `samples`, materials | design | stays |
| `dials` of the gauges (`speed`, `rpm`, `aux`): `c`, `r` | measured (the same measurement as `CARS` gauges) | **A** |
| `dials` of the gauges: `bezel` (the 3D ring's width), `bezel_mat`, `tube`, `proud`, `in_panel`, `segments`, `res`, `lift`, `tube_mat` | design (how the remaster models the dial) | stays, documented |
| `dials`: the small dial without a needle (`c`, `r`) | measured | **C2b** (done: `dash3d.measure_details`; below) |
| `bolts`, `lamps` (`c`, `r`), `knobs` (`c`, `r`), `pods` (`c`, `w`, `h`) | measured (picture positions and sizes of the round details) | **C2b** (done: `dash3d.measure_details`; below) |
| `insets` (`box`), `blocks` (`box`), `vents` (`c`, `w`, `h`, `slats`, `orient`), `hoses` (`pts`, `r`) | measured (picture positions and sizes of the rectangular and linear details) | **C2c** |
| `lamps`: `func` | what each lamp shows: the remaster's choice, made by a rule on the measured lamps (a row of gear lamps; the other lamps by their order) | **C2b** (rule; below) |
| `lamps`, `insets`: `emission`, `name`, `frame`, `radius`, `proud`, `glow`, `glow_tex`, `glow_cut`, `mat`; `insets`: `func`; `vents`: `frame`, `proud`, `mirror`, `kind`; `knobs`: `length`; `hoses`: `colours`, `lift`, `coil`, `turns`, `wire`; `pods`: `frame`, `proud`; `blocks`: `proud`, `mat`; the small dial's `bezel`, `bezel_mat`, `tube` | design | stays (C2b: one value per lamp function, knob and pod, and for the small dial, in the code) |
| `door_upper`, `door_lower`, `stack`, `glovebox`, `doors`, `glovebox_t`, `glovebox_x`, `glovebox_w`, `stack_t`, `stack_mat`, `handle_mat` | design | stays |
| the per-car comments | descriptions of each picture; one named a real car model | **A** removes the real car (a flat wedge sports car); **C2a** removes the pictures' painted texts and numbers (below) |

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
  band rows, the canopy rows (`dash_top`), the panel's texture box: edge and colour segmentation of the picture. Done in
  its own pull request, stacked on B (section "Part C1" below).
- **C2**: the details: the material sample boxes, bolts, lamps, insets, blocks, knobs, pods, vents, hoses and the small
  dial without a needle: blob, colour-class and stripe detection (the analyses `tools/dash_analyse.py` already does).
  Split in three pull requests: **C2a** the materials' sample boxes and the per-car comments (section "Part C2a"
  below), **C2b** the round details (bolts, knobs, lamps with their functions, the small dial, the pod; section "Part
  C2b" below), **C2c** the rectangular and linear ones (insets and displays, blocks, vents with slats, hoses).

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
- [x] 8. Signed-off commit, draft pull request, checks; the owner's visual approval (#147: approved by the owner,
  rebased on `4c83f13` and renumbered, ready for review).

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

# Part C1: the dash's shape in the picture

Added 2026-12-05. Issue #79, part C1. Branch `cleanroom/cockpit-shape`, stacked on part B's branch
(`cleanroom/cockpit-binnacle`, #147, not yet merged; rebased onto its head after it was rebased on `4c83f13`), worktree
`wt/cockpit-c1`. Evidence, scripts and logs:
`sc/work/agent_cockpit_measure/20261205/c1/` (local only); frames for the owner:
`sc/work/owner_review/20261205/cockpits_c1/` (local only).

## What C1 covers

Round 2's layouts (`dash3d.DASH`) and one field of `cockpit3d.CARS`:

- `cluster.outline`, `closure`, `centre`: where round 2 builds the instrument cluster (its rim, inner walls, shell and
  recessed panel); `panel_tex`: the picture's box the panel shows (one layout);
- `lip_skip`: the columns where the dash body's lip is not read from the picture's silhouette (a hood forms it there);
- `bands`: the rows where the dash's material bands begin, and `band_ref_x`, the column they were read at;
- `CARS[...]["dash_top"]`: the rows above which the picture is not dash (one car's canopy).

Reclassified after looking at the pictures: `wrap_from` (where the lip starts to wrap towards the door) is the remaster's
design, not a measurement: the seven silhouettes show no feature at those columns (they are smooth there), and the
values are round numbers chosen for the modelling; it stays in the layouts, documented. `lip_row_offset` is used by no
layout (the code's default stays). `band_ref_x` becomes one design strip for every car (below).

None of this is read by the generation: it builds only the Shadow's own interior (`tools/shadow_interior.py`), and the
Shadow's picture has no canopy. The all-car cockpits (a developer build, `tools/cockpit3d.py` without `--cars`) change.

## Measurement (C1)

`tools/dash3d.py`, on the opaque pixels of the car's picture (the bands on the dash as `cockpit3d.Art` cuts it), rows
stretched 1.2 times, around the gauges part A measures and the hood's arch part B measures; only rules and tolerances
are in the code.

1. **Outline** (`measure_cluster`): the hood's arch (`measure_hood`) above the gauges' centres, smoothed along the rays
   (a running median over 15 rays, 7.5 degrees, then a Gaussian).
   - A hood wider than three quarters of the picture is the dash's own brow, not a separate hood: the cluster is the
     panel under it, its outline where the panel's colour ends going out from the dials (`panel_rays`: the panel's
     colour is the median just outside the bezel zones inside the arch; a colour within twice the median distance
     there, at least 12, is the panel's; each ray's last panel point between the last bezel zone it crosses and the
     arch).
   - Otherwise, over the hood's top (rays within 60 degrees of 12 o'clock) the rim between the panel's edge and the arch
     has one width: where the arch strays farther than the rim's median width there plus 4 stretched pixels, it follows
     the panel's edge at that width (the arch strayed onto a brow beyond the hood).
   - Down each side, from half-way down the outline's height to the dials' centres, the side turns outwards by at most
     0.35 columns per stretched row (a vent or panel the arch strays onto beside the hood is not followed); below the
     dials' centres it runs straight on as it leans just above them (never inwards, at most 0.2 outwards) to 25 rows
     below the picture, where the panel closes (40 rows below; both the remaster's design: the hoods continue below the
     picture). The outline keeps one point every 2.5 degrees of ray.
   - The centre (which side of the outline is inside) is the gauges' centre.
2. **Lip** (`lip_skip`): a separate hood whose top (rays within 30 degrees of 12 o'clock) comes within 20 stretched rows
   of the dash's silhouette forms the silhouette over its width: the lip is not read over the outline's extent.
3. **Panel texture box**: for a layout whose panel shows the picture (`panel_tex=True`, design), the outline's extent in
   the picture, down to the picture's bottom.
4. **Bands** (`measure_bands`): in the strip of columns 24 to 56 at the picture's left (design: beside every hood), the
   strip's mean colour per row (luminance and colour-opponent channels), from 12 rows below its silhouette to the bottom,
   split into one run more than the layout has bands, each at least 12 rows, as uniform as possible (least squares, an
   optimal segmentation); each band begins where the colour changes fastest within 12 rows of its run's start (a run's
   shading moves the least-squares boundary). The layouts give only each band's material and step.
5. **Canopy** (`measure_canopy`): when opaque parts rise more than a tenth of the picture's height above the silhouette
   over the gauges (canopy struts), the opaque parts above that silhouette are the car's body, and so is everything they
   reach before the dials and the picture's bottom row do, flooding over the colour edges (a watershed): above that line
   the picture is not dash. On the other six pictures nothing rises that far and nothing is cut.
6. `tools/cockpit3d.py`: `Art` cuts the canopy (`Art.canopy`); `Art.layout` gives round 2's layout on the picture
   (`dash3d.with_shape(dash3d.with_gauges(...))`); the cockpit report records the shape found (`shape`: brow or hood,
   the lip's skipped columns, the bands' rows, whether a canopy was cut). `CARS` carries no canopy rows; the layouts carry
   no outline, closure, centre, panel box, skipped columns or band rows.

About 0.45 s per picture.

## Comparison with the hand values, per car (differences only)

Measured on the owner's seven pictures (`scripts/run_shape.py`, `measured.json`, `differences.json`), measured minus
hand. Outline: along rays from below the gauges, over the part above the gauges' centres, stretched pixels (negative:
nearer the dials); ends: the outline's two ends below the picture, columns; lip: the skipped range's ends, columns;
bands: rows.

| car | kind | outline median (p10, p90) | ends left, right | lip range | bands | other |
|---|---|---|---|---|---|---|
| 00 | hood | -2.3 (-6.8, -1.1) | -0.2, -1.1 | +4, -8 | +3.5 | |
| 01 | hood | -5.9 (-13.3, -2.1) | -19.9, +24.9 | -14, +17 | -2.5, +6.5 | |
| 02 | hood | +6.1 (-2.9, +15.1) | -3.6, +20.2 | hand range gone | | panel box +2.9, -12.5, +13.3, 0 |
| 03 | hood | -11.2 (-17.2, +1.6) | +60.3, -51.3 | +66, -56 | +1.5 (column +10) | |
| 04 | brow | -1.1 (-16.7, +2.3) | +13.1, -19.2 | none, as hand | | |
| 05 | hood | -3.8 (-13.2, -0.6) | -1.4, -15.1 | none, as hand | | |
| 06 | hood | -1.8 (-5.8, +8.3) | -5.8, +22.1 | 0, +17 | | canopy rows median 0 (p10 -2.8, p90 +17.0, max 22.2) |

Checked on the pictures (`overlays/shape_NN.png`: the picture stretched 1.2 times, x2, the hand outline, lip range, band
rows, panel box and canopy line against the measured ones) and in 3D (`look/eye_cmp.png`: the CPU preview from the eye,
`main`'s all-car cockpit against this branch's):

- **Cars 00, 04, 05, 06**: the outline lies on the hand outline within a few pixels; car 04's brow is recognised and
  its cluster is the black instrument area under the brow, as the hand layout had it.
- **Car 01** (outline 6 pixels nearer the dials over the top, ends 20 to 25 columns wider): the measured outline lies on
  the hood's rim (the hand one on its outer silhouette, which the dash's own top meets); the sides keep the hood's lean
  where vents touch it. Close; the cluster's rim is slightly smaller.
- **Car 02** (the walnut panel): over its left half the outline follows the glossy brow's lower edge, 6 to 15 pixels above
  the wood (the dark shadow between them has the panel's colour, so the rim rule cannot tell), elsewhere the wood's edge.
  The hand layout's skipped lip range was the console tower beside the cluster (a detail of part C2), not the hood: no
  range is measured now, so the lip follows the tower's top there. **For the owner's review.**
- **Car 03** (outline 11 pixels nearer over the top, ends 51 to 60 columns narrower): the measured outline is the
  sweeping hood's rim on its inner edge (its strongest edge) and its sides go down at most 0.2 outwards, so they do not
  sweep out to the knob housings and the round pod as the hand outline did. **For the owner's review**: the cluster is
  narrower at the bottom.
- **Bands** (cars 00, 01, 03): within 1.5 to 6.5 rows of the hand rows, each on the picture's boundary between the two
  materials (car 01's leather begins where the tan colour begins, 6 rows below the hand row); car 03's band was read 10
  columns further left by hand (the design strip is the same for every car).
- **Car 06's canopy**: the struts and the light body beside the cowl are cut as the hand line had them; at the picture's
  far sides the measured line is up to 22 rows lower (it also takes the dark sill under the body, which no strong edge
  separates from it).

What changes in the all-car cockpit (same export; `allcars/`): car 00 (the Shadow, its own interior) is identical in
its report and its frames; cars 01 to 06 change in their cluster (car 01 and car 06 also in the dash body, by the lip's
range and the canopy); triangle counts within 8 per car; the report now records the shape found.

## Generated payload

Expected: every generated file byte-identical (the generation builds only the Shadow's own interior, which reads no
layout, and the Shadow's picture has no canopy).

CPU v22 from part B's rebased branch (the base of this one; receipt `ac44a4a5...`, from B's payload comparison against
`main`'s CPU v21) and CPU v23 from this branch (`scripts/generate_cockpit_c1b.py`, pinned environment, BelowNormal,
affinity 0xF0, no GPU, 282 s, receipt `7c818efe...`), compared file by file (`scripts/compare_payload_c1b.py`,
`comparison_renumbered.json`): all 167 payload files (152 of them the front-end pack, 200,659,517 bytes) byte-identical,
none added or missing; `generation.json` differs only by the recipe (id, version, SHA256) and the three source hashes
(source lock and import records; every stage imports the same modules); `content.json` only by the recipe's id, SHA256
and version and the row of `generation.json`. Originals (51 files) unchanged. With B's comparison, the payload is the
same as `main`'s CPU v21. (Before the rebase, CPU v21 from B's first numbering, receipt `5d87b84a...`, against this
change numbered CPU v22, receipt `34f62ea6...`, gave the same result: `comparison_first_numbering.json`.)

## Recipes

Pinned sources changed: `cockpit3d.py`, `dash3d.py`, and `s1_generate.py` (its defaults). New revisions Real-ESRGAN v22
and CPU v23, stacked on B's v21 / CPU v22, each its predecessor with 5 lines changed (id, version and those 3 of the 43
pinned source hashes; `scripts/pin_cockpit_c1_recipes.py`): `s1_map1_realesrgan_v22.json` `f30d19eb...`,
`s1_map1_cpu_v23.json` `1e72e87f...`. B's v21 (`3c756da1...`) and CPU v22 (`fda002de...`) byte-unchanged and no longer
selectable. First prepared as v21 / CPU v22 on B's first numbering; #146 took v20 / CPU v21, B was renumbered to
v21 / CPU v22, and this branch was rebased onto it and renumbered.

## Tests (invented pictures only)

`tools/test_cockpit_shape.py` (in `tools/run_ci_tests.py`): on invented dashes, hoods, dials, bands and struts: the
cluster's outline on a hood's rim, its ends and closure below the picture, its centre and extent; a hood on the dash's
silhouette skips the lip over its width, one below it does not; slatted vents touching the hood's sides are not
followed; a brow across the dash gives the panel under it; no gauges refused; band rows on two boundaries (and the
strongest one alone), shading inside a band does not move it, no bands and too many refused; no struts no canopy;
struts with a light body beside the hood cut down to the body's lower edge and nothing over the hood; the layouts and
`CARS` carry no picture values; `with_shape` (the panel box only when the layout asks); `Art.layout`.
`tools/test_shadow_interior.py`: a car with a layout gets it from its picture (`Art.layout`).
`tools/test_s1_generate.py`, `tools/test_s1_upscaler.py`: the v22 / CPU v23 contract.

## Evidence and frames

- `scripts/run_shape.py`, `measured.json`, `differences.json`, `overlays/shape_NN.png`; `look/eye_cmp.png` (the CPU preview
  from the eye, before and after, cars 01 to 06).
- The CPU generation (CPU v23) and `comparison_renumbered.json`.
- All seven cars' cockpits on the CPU v20 export (`allcars/`): round 2 before (`old_r2_`, `main`'s and B's tools, which
  build the same) and after (`new_r2_`), and round 1 after (`new_r1_`: the canopy also changes car 06's round 1 mask).
- Frames for the owner (`sc/work/owner_review/20261205/cockpits_c1/`): the engine built from `main`'s `src/` (part B's
  build), the CPU v20 content, `--cockpit` the all-car round 2 cockpit before / after, `--player-car N --camera
  interior`, 1280 x 960, vsync, 4 frames, one instance at a time (GPU at most 45 C, at least 10 GB free): per car a
  standing start (paused) and 12 s into the race (`frames/`); `side_by_side_carNN.png` with the dash at full size, the CPU
  previews from the eye and with the head 10 cm to the right, and the overlay (`overlays/`). Car 00 identical; cars 01
  to 06 differ in 3 to 8 % of the pixels (the cluster's rim and walls, car 06's dash at the sides).

## Steps (C1)

- [x] 1. Measurement (`measure_cluster`, `panel_rays`, `measure_bands`, `measure_canopy`, `with_shape`), wired into
  `cockpit3d.py`; `wrap_from` reclassified as design.
- [x] 2. Comparison with the hand values on every car; overlays and the 3D preview checked.
- [x] 3. Tests with invented pictures.
- [x] 4. Recipes Real-ESRGAN v22 / CPU v23 (renumbered after #146), defaults, contract tests, documents.
- [x] 5. CPU payload comparison.
- [x] 6. Frames for the owner.
- [x] 7. Python suite (pinned environment and system Python), `test_no_local_paths`.
- [x] 8. Signed-off commit, draft pull request, checks; the owner's visual approval.

## Results (C1)

- Base: part B's rebased branch (#147) on `main` `4c83f13` (first prepared on B's first head on `ea665d9`). Recipes
  Real-ESRGAN v22 / CPU v23 follow B's.
- Measurement on the owner's seven pictures: a cluster on every car (one brow, six hoods), the lip's ranges on four,
  band rows on the three layouts that have bands, a canopy on the one picture with struts; about 0.45 s per picture.
- CPU payload: all 167 payload files byte-identical (above).
- All-car cockpits: round 2 as above; round 1 differs from B's only for car 06 (its mask, by the canopy).
- `tools/run_ci_tests.py` with `TSE_INSTALL_TEST_EXE` set to the build of `main`'s `src/`, after the rebase: in the
  pinned environment 530 tests, 0 failures, 0 errors, 34 skipped. With the system Python: 530 tests, 3 failures, 3
  errors, 34 skipped: the six
  tests that run the generation's toolchain check, the same six as on `main`. `test_no_local_paths` passes.
- The owner reviewed the frames and approved this part as it is; car 02's rim bump and its console tower's lip range
  and car 03's narrower cluster are to be looked at again in those cars' cockpit steps (noted on #23 and #24).

# Part C2a: the materials' samples and the per-car comments

Added 2026-12-05. Issue #79, part C2, first half. C2 (the materials' sample boxes and the details) is too large for one
pull request; it is split: **C2a** (this section) the materials' sample boxes and the per-car comments, **C2b** the
details (bolts, lamps, insets, blocks, knobs, pods, vents, hoses, the small dial without a needle). Branch
`cleanroom/cockpit-details` from `main` (`f16c859`, C1 merged as #148), rebased on `815d234` (#149, the material
indices of #84, which took Real-ESRGAN v23 / CPU v24) and renumbered, worktree `wt/cockpit-c2`. Evidence, scripts and
logs: `sc/work/agent_cockpit_measure/20261205/c2/` (local only); frames for the owner:
`sc/work/owner_review/20261205/cockpits_c2/c2a/` (local only).

## What C2a covers

`dash3d.DASH`: `plastic_boxes`, `panel_boxes`, `leather_boxes`, `wood_boxes`, `plastic_grain`, `grains` (`rim_boxes` was
used by no layout; the rim's colour stays its design, twice the plastic's). The materials' gains, gloss and `colours`
stay the remaster's design. A layout now says only which sampled materials it has (`leather=True`, `wood=True`,
`plastic_grain=True`, `grains=[band material]`: design), and the picture gives their colours and texture samples. The
per-car comments describe the pictures without their painted texts and numbers (car numbers, a name painted on a car, the
words on a gauge and a window); the real car model part A removed stays out.

As for C1, the generation reads none of this (it builds only the Shadow's own interior); the all-car cockpits change.

## Measurement (C2a)

`tools/dash3d.py`, on the dash as `cockpit3d.Art` cuts it, with the layout's shape measured by C1: each material's
region by rules (`sample_regions`), its colour the region's median, its texture made from the texels of the largest
boxes inside it (`measure_samples`, `sample_boxes`, `largest_box`), put into the layout by `with_samples`;
`DashKit.setup_materials` takes the measured colours (`sample_colours`).

- **Plastic**: the dash's own surface beside and above the hood: at least 8 pixels clear of the cluster's outline (and so
  of the hood's rim), from 8 to 48 rows below the dash's top, unsaturated (HSV saturation below 60 of 255) and smooth
  (the luminance's spread in 5 x 5 pixels below 12: a surface, not a vent's slats, a grille or lettering).
- **Panel**: inside the cluster's outline, outside the dials' bezel zones, the pixels within a colour distance of 20 of
  the panel's colour: the most common colour (bins of 10 on the luminance and colour-opponent channels) within 20
  stretched pixels of the bezel zones, where the dials sit. A wood panel is the wood.
- **Leather**: the tan pixels beside the hood (the hue, saturation and value rule `cockpit3d` already uses for the
  cabin's leather).
- **Wood**: inside the cluster's outline, outside the bezel zones, the warm saturated pixels (hue below 32 of 255,
  saturation above 120; closed over the grain's darker lines).
- **A band's grain**: below the band's row (C1) and above the next band's, beside the hood, the pixels within 20 of the
  band's colour in the band strip.
- **Boxes**: the largest rectangles wholly inside the region (on 2 x 2 cells; at least 12 columns by 6 rows), four
  (five for the wood), alternating between the picture's halves when both have room, never overlapping. An empty region
  leaves the material its design colour.

About 1.2 s per picture.

## Comparison with the hand values, per car (differences only)

Measured on the owner's pictures of the six cars with a layout (`scripts/run_samples.py`, `measured_samples.json`,
`differences_samples.json`): each colour, measured minus the median of the hand boxes (RGB); for the textures, the
number of boxes measured and by hand.

| car | plastic | panel | leather | textures (measured / hand boxes) |
|---|---|---|---|---|
| 01 | -12, -12, -12 | 0 | +16, +12, +8 | plastic grain 2 / 2, leather 4 / 2 |
| 02 | 0 | 0, -4, 0 (the wood) | | wood 4 / 5 |
| 03 | -4, -4, -4 | -12, -12, -12 | | band grain 3 / 2 |
| 04 | -8, -8, -8 | -8, -8, -8 | | |
| 05 | 0 | 0 | | plastic grain 1 / 2 |
| 06 | -4, -4, -4 | -12, -12, -12 | | |

Every colour is within 16 units per channel of the hand sample's; the hand boxes sampled a few small patches, the
measurement the whole region (`overlays/samples_NN.png`: hand boxes thin, measured texture boxes thick, per material).
The texture boxes lie on the same materials as the hand ones (car 01's leather on its lower dash both sides; car 02's
wood on the walnut around the dials; car 03's band grain on its light grey lower dash; the plastic grains on the
dashes' top surfaces), in other places of those surfaces.

## Generated payload

CPU v24 from `main`'s tools (exported from `815d234`) and CPU v25 from this branch, on the owner's originals, pinned
environment, BelowNormal, affinity 0xF0, no GPU (`scripts/generate_cockpit_c2b.py`, `scripts/compare_payload_renumbered.py`,
`comparison_renumbered.json`): 272 s each (both at once); receipts `8f9a741c...` and `a3d6a787...`. All 167 payload files
(152 of them the front-end pack, 200,659,517 bytes) byte-identical, none added or missing; `generation.json` differs only
by the recipe (id, version, SHA256) and the three source hashes (source lock and import records; every stage imports the
same modules); `content.json` only by the recipe's id, SHA256 and version and the row of `generation.json`. Originals
(51 files) unchanged. Before the rebase the same comparison (CPU v23 from `f16c859`, receipt `7c818efe...`, against this
change numbered CPU v24, receipt `8e70ed2d...`) gave the same result (`comparison_first_numbering.json`).

## Recipes

Pinned sources changed: `cockpit3d.py`, `dash3d.py`, and `s1_generate.py` (its defaults). New revisions Real-ESRGAN v24
and CPU v25, each its predecessor (v23 / CPU v24, #149's) with 5 lines changed (id, version and those 3 of the 43 pinned
source hashes; `scripts/pin_cockpit_c2a_recipes.py`): `s1_map1_realesrgan_v24.json` `fe7dc0bc...`,
`s1_map1_cpu_v25.json` `3172cba4...`; v23 (`67acf48a...`) and CPU v24 (`19468292...`) byte-unchanged and no longer
selectable. First prepared as v23 / CPU v24 on `f16c859`; #149 took those numbers, so the branch was rebased on
`815d234` and renumbered (`CONTRIBUTING.md` section 3), and the payload comparison redone against it.

## Tests (invented pictures only)

`tools/test_cockpit_samples.py` (in `tools/run_ci_tests.py`): the largest rectangle in a region; sample boxes alternate
the halves, never overlap, keep the smallest size and skip too thin regions; on invented dashes: the plastic is the
dash's surface beside and above the hood, not its vent and not the hood with its rim, its colour that surface's; the
panel's colour around the dials; leather, wood (with grain lines) and a band's grain, the panel then the wood, a grain
that is not a band refused; `with_samples`; no layout carries sample boxes or colours; `Art.layout` measures them.
`tools/test_cockpit_shape.py`: the cockpit report's shape record now also carries the sampled colours.
`tools/test_s1_generate.py`, `tools/test_s1_upscaler.py`: the v24 / CPU v25 contract.

## Evidence and frames

- `scripts/run_samples.py`, `measured_samples.json`, `differences_samples.json`, `overlays/samples_NN.png`;
  `look/eye_cmp_c2a.png` (the CPU preview from the eye, before and after, cars 01 to 06).
- All seven cars' round 2 cockpits on the CPU v20 export (`allcars/old_r2_`: `main`'s tools, the same as C1's after;
  `allcars/new_r2_`): the Shadow identical; cars 01 to 06 differ only in their materials' colours and grain textures
  (vertex and triangle counts identical); the report's shape record carries the sampled colours.
- Frames for the owner (`sc/work/owner_review/20261205/cockpits_c2/c2a/`): the engine built from `main`'s `src/`
  (`build/main_f16c859` in this worktree, `third_party` junctioned to the main checkout's), the CPU v20 content (its
  `MAP1.scrm` is the one every later recipe generates), `--cockpit` the all-car round 2 cockpit before / after,
  `--player-car N --camera interior`, 1280 x 960, vsync, 4 frames, one instance at a time (GPU at most 46 C, at least
  10 GB free): per car a standing start (paused) and 12 s into the race (`frames/`), `side_by_side_carNN.png` with the
  dash at full size, the CPU previews from the eye and off axis, and the overlay (`overlays/`). Car 00 identical; cars
  02 and 04 differ in at most 0.01 % of the pixels, cars 01, 03, 05 and 06 in 0.4 to 3.3 % (the dash's colours, the
  grain textures).

## Steps (C2a)

- [x] 1. Measurement (`sample_regions`, `measure_samples`, `sample_boxes`, `with_samples`), wired into `cockpit3d.py`
  (`Art.layout`) and `DashKit.setup_materials`; the per-car comments without painted texts.
- [x] 2. Comparison with the hand boxes on every car; overlays and the 3D preview checked.
- [x] 3. Tests with invented pictures.
- [x] 4. Recipes Real-ESRGAN v24 / CPU v25 (renumbered after #149), defaults, contract tests, documents.
- [x] 5. CPU payload comparison.
- [x] 6. Frames for the owner.
- [x] 7. Python suite (pinned environment and system Python), `test_no_local_paths`.
- [ ] 8. Signed-off commit, draft pull request, checks; the owner's visual approval.

## Results (C2a)

- Base: `main` `815d234` (#149; first prepared on `f16c859`, #148). Recipes Real-ESRGAN v24 / CPU v25.
- Measurement on the six pictures with a layout: every material's region found; colours within 16 units per channel of
  the hand samples; about 1.2 s per picture.
- CPU payload: all 167 payload files byte-identical (above).
- `tools/run_ci_tests.py` with `TSE_INSTALL_TEST_EXE` set to the build of `main`'s `src/` (unchanged from `f16c859` to
  `815d234`), after the rebase: in the pinned environment 542 tests, 0 failures, 0 errors, 34 skipped. With the system
  Python: 542 tests, 3 failures, 3 errors, 34 skipped: the six
  tests that run the generation's toolchain check, the same six as on `main`. `test_no_local_paths` passes.
- For the owner's review: car 03's light grey lower dash grain, car 06's standing start, car 01's leather tint (above).

# Part C2b: the round details

Added 2026-12-05. Issue #79, part C2, second of three: **C2b** (this section) the round details: bolts, knobs, lamps with
their functions, the small dial without a needle, the pod; **C2c** the rectangular and linear ones (insets and displays,
blocks, vents with slats, hoses). Branch `cleanroom/cockpit-round-details` from `main` (`ba3ba75`, C2a merged as #150),
worktree `wt/cockpit-c2b`. Evidence, scripts and logs: `sc/work/agent_cockpit_measure/20261205/c2b/` (local only);
frames for the owner: `sc/work/owner_review/20261205/cockpits_c2/c2b/` (local only).

## The owner's rule: precision first

Decided by the owner for C2b and C2c: detect with precision. Each detector is tuned against false positives: a detail
that is not found is not built in 3D and stays painted in the picture (still visible, flat); there must never be a 3D
detail where the picture has none. Reported per car: the hand details found, missed (now flat) and invented (zero).

## What C2b covers

`dash3d.DASH`: `bolts`, `lamps` (`c`, `r`, and which function each shows), `knobs` (`c`, `r`), `pods` (`c`, `w`, `h`),
and the small dial without a needle in `dials` (`c`, `r`). The tables no longer carry any of them; `Art.layout`
measures them on the picture (`dash3d.measure_details`) and `with_details` puts them into the layout. What the remaster
builds for each (a bolt's head, a lamp's bezel and lens, a knob's length, the pod's frame and how proud it stands, the
small dial's bezel and tube, the lamps' emission) stays its design, one value per kind in the code (`LAMP_EMISSION`,
`KNOB_LENGTH`, `POD_FRAME`, `POD_PROUD`, `SMALL_DIAL`). What a lamp shows was the hand table's choice; it is now a rule
on the measured lamps (below), which gives every lamp the hand tables had found the same function.

As for C1 and C2a, the generation reads none of this (it builds only the Shadow's own interior); the all-car cockpits
change.

## Measurement (C2b)

`tools/dash3d.py`, on the stretched picture, on the dash as `cockpit3d.Art` cuts it, the dials' faces left out:

- **Round outlines** (`round_outlines`): the colour-opponent channels' scale-normalised Laplacian at radii 5 to about 45
  stretched pixels gives blobs (`round_seeds`); each seeds circles of 0.8 to 4 times its radius. Along 48 rays from a
  circle's centre the strongest colour step is found; the circle is an outline when that step lies at its radius (within
  1.5 pixels or 12 % of the radius) and is at least 4 opponent levels per pixel on 70 % of the rays whose point on the
  circle is on the dash. Circles are refined to those steps by least squares; one outline per place and size.
- **Lamps** (`measure_lamps`, `lamp_functions`): outlines of at least 8 pixels whose inside is at least 20 %
  lamp-coloured (the brightest channel at least 30 % and 14 levels above the darkest), whose rim lies on the dash (90 %),
  not inside another lamp, and in a row with at least one like lamp (centres within 3 stretched rows, radii within 15 %).
  A row of five or more is the gear lamps (neutral, then the gears, left to right); of the other lamps the rightmost is
  the shift lamp and the others, left to right, the high beam lamp and the instruments' lamps.
- **Small plain dial** (`measure_small_dials`): an outline of 12 pixels to the smallest gauge's radius whose inside is
  plain (luminance spread below 3) and not lamp-coloured, inside the cluster's outline, between the gauges.
- **Knobs** (`measure_knobs`): outlines of 5 to 9 pixels holding on 90 % of the rays, wholly on the dash, unsaturated,
  the cap at least 100 opponent levels brighter than the ring around it.
- **Pods** (`measure_pods`): dark floors beside the cluster (outside its outline and the dials' bezel zones): pixels
  darker than half the dash's median there, or lamp-coloured (a display on the floor), opened and filled, at least 18
  pixels across (as a disc of the same area) and clear of the picture's edges. Along 48 rays from the floor's centre the
  rim is where the luminance first rises halfway from the floor's to the ray's brightest (a ray must rise by 40 levels);
  an axis-aligned oval is fitted (twice, dropping the far points; the rays then start from its centre). It must hold on
  60 % of the rays (within 2 pixels or 8 %; the rim's lit side fades), be at most 1.67 times wider than tall or taller
  than wide, and hold a display (5 % of its floor lamp-coloured, the rim 40 levels lighter than the floor). The housing
  is the floor plus its design frame.
- **Bolts** (`measure_bolts`): inside the cluster's outline, clear of the dials (1.08 face radii), of the details above
  (1.3 radii) and 8 pixels inside the dash: the colour Laplacian's peaks (sigma 1.5, centred on the response's
  centroid, as a slot splits a head) whose 7 x 7 pixel head stands out of the ring 5 to 6.5 pixels around it by at least
  3 times the ring's spread (plus 4 levels), whose ring is even (90th percentile distance from its median at most 60 % of
  the head's contrast), and whose head is compact (at most 3 times longer than wide, wholly inside 11 x 11 pixels).

About 5 s per picture.

## Found, missed and invented, per car

Measured on the owner's seven pictures (`scripts/eval_details.py`, `details_eval.json`, `overlays/details_NN.png`: hand
details yellow, measured cyan) against the hand tables of `main`. Found: a hand detail with a measured one at its place.
Missed: a hand detail the rules do not find (now flat, painted in the picture). Invented: a measured detail where the
picture has none, checked on the overlays and close-ups.

| car | lamps | small dial | knobs | pod | bolts | invented |
|---|---|---|---|---|---|---|
| 00 | 7 of 7 | 1 of 1 | | | 5 of 6 | 0 |
| 01 | 9 of 9 | | | | 4 of 4 | 0 |
| 02 | | | 0 of 2 | | 8 of 8 | 0 |
| 03 | | | 4 of 4 | 1 of 1 | 6 of 6 | 0 |
| 04 | | | | | 12 of 12 | 0 |
| 05 | | | 0 of 3 | | 0 of 6 | 0 |
| 06 | 0 of 3 | | | | 4 of 8 | 0 |
| all | 16 of 19 | 1 of 1 | 4 of 9 | 1 of 1 | 39 of 50 | 0 |

61 of the tables' 80 round details are found, 19 missed, none invented. One more bolt is found that the hand table did
not have: on car 06, a screw at a corner of the lamps' panel (the picture has it: a slotted head; its twin at the other
corner sits at the panel's edge and is not taken). Car 00 is the Shadow: the cockpits build its own interior, which
reads none of these; its layout is used only where the Shadow's guard does not hold.

The missed ones: car 06's three lamps (the picture's bottom edge cuts them in half), car 05's three knobs (dark, a
highlight on one side: no bright cap) and its six bolts (dark crosses, no head), car 02's two knobs (not round in the
picture), car 06's bolts at the edges of its dial housings and one of car 00's at the hood's rim (their heads touch an
edge). Every lamp found has the function the hand table gave it.

Differences of the found ones (measured minus hand; `scripts/diff_details.py`, `differences_details.json`): lamp
centres within 2.1 pixels, radii 0.5 to 1.9 pixels larger (the outline is the lens's edge with its bezel's inner
shadow); the small dial's centre within 0.4 pixels, its radius 0.3 larger; car 03's knobs about 2 pixels smaller (the
bright cap; the hand radius took its shadow), centres within 3.2 pixels (one 4); bolts within 3.0 pixels; car 03's pod
13.5 pixels further left and 3.6 rows higher, its housing 3.6 pixels narrower and 11.4 rows taller (the measured floor
is the dark recess the picture shows; the hand oval was offset to the right and low, `look/pod_fit.png`).

## What a missed detail looks like in round 2

Checked on the frames: round 2 builds the dash's own surfaces in the sampled materials (C2a), not with the picture on
them; only the dial faces, the lamps' lenses and the insets carry the picture. So a detail that is not found is not
painted flat on the dash either: it is not seen at all (car 05's three knobs and car 06's three lamps are plain dash in
the frames after; the bolts likewise). This is for the owner to weigh against the rule's premise; a flat picture patch
where no rule finds a detail would need its own rule (where to put it) and is not part of this change.

## Generated payload

CPU v25 from `main`'s pinned sources (`ba3ba75`; the CPU v25 generation of C2a, whose recipe and every pinned source are
`main`'s) and CPU v26 from this branch, on the owner's originals, pinned environment, BelowNormal, affinity 0xF0, no GPU
(`scripts/generate_cockpit_c2b.py`, `scripts/compare_payload.py`, `comparison.json`): 184 s; receipts `a3d6a787...` and
`a450de52...`. All 167 payload files (152 of them the front-end pack, 200,659,517 bytes) byte-identical, none added or
missing; `generation.json` differs only by the recipe (id, version, SHA256) and the three source hashes (source lock and
import records; every stage imports the same modules); `content.json` only by the recipe's id, SHA256 and version and the
row of `generation.json`. Originals (51 files) unchanged.

## Recipes

Pinned sources changed: `cockpit3d.py`, `dash3d.py`, and `s1_generate.py` (its defaults). New revisions Real-ESRGAN v25
and CPU v26, each its predecessor (v24 / CPU v25, #150's) with 5 lines changed (id, version and those 3 of the 43 pinned
source hashes; `scripts/pin_cockpit_c2b_recipes.py`); v24 (`fe7dc0bc...`) and CPU v25 (`3172cba4...`) byte-unchanged and
no longer selectable.

## Tests (invented pictures only)

`tools/test_cockpit_details.py` (in `tools/run_ci_tests.py`): a row of six lamps is the gear lamps, left to right, at
their places and sizes; three lamps above the dials are the high beam, instruments and shift lamps; a lone coloured disc
and a pair of small ones are no lamps; a plain face between the dials is the small dial, not one beside the hood nor a
marked one; bright caps are knobs, not a square button nor a dark disc; a dark floor with a display beside the cluster is
a pod with its size, not one without a display nor one cut by the picture's edge; slotted heads on the panel are bolts,
not a highlight on a line, figures on lamps or a head beside the hood; nothing on a plain dash, nothing on clutter (vent
slats, square switches, lettering, grain); `with_details`; no layout carries round details.
`tools/test_cockpit_shape.py`: `Art.layout` measures the details too and the cockpit report records how many of each.
`tools/test_s1_generate.py`, `tools/test_s1_upscaler.py`: the v25 / CPU v26 contract.

## Evidence and frames

- `scripts/eval_details.py`, `details_eval.json`, `scripts/diff_details.py`, `differences_details.json`,
  `overlays/details_NN.png` (hand yellow, measured cyan), `look/` (the prototypes' overlays and the close-ups of every
  candidate the rules turned down or kept: `z_*.png`, `pod_fit.png`).
- All seven cars' round 2 cockpits on the CPU v25 content's `MAP1.scrm` (`allcars/old_r2_`: `main`'s tools;
  `allcars/new_r2_`): the Shadow's interior unchanged (44,340 triangles, it reads none of this); cars 01, 03 and 04 the
  same parts (the measured places and sizes); car 02 without its two knobs, car 05 without its three knobs and six bolts,
  car 06 without its three lamps and four of its bolts and with the screw the table lacked.
- Frames for the owner (`sc/work/owner_review/20261205/cockpits_c2/c2b/`): the engine built from `main`'s `src/`
  (`build/main_ba3ba75` in this worktree, `third_party` junctioned to the main checkout's), the CPU v25 content,
  `--cockpit` the all-car round 2 cockpit before / after, `--player-car N --camera interior`, 1280 x 960, vsync, 4
  frames, one instance at a time (GPU at most 46 C, at least 10 GB free): per car a standing start (paused) and 12 s
  into the race (`frames/`), `side_by_side_carNN.png` with the dash at full size, 2x close-ups of the regions that
  changed and the overlay of the details on the picture (`overlays/`). Pixels that differ (more than 12 levels): car 01
  0.09 %, car 02 0.24 %, car 03 1.06 % (the pod), car 04 0.05 %, car 05 0.10 %, car 06 0.16 % (`pixels_changed_percent.json`).

## Steps (C2b)

- [x] 1. Measurement (`round_outlines`, `measure_lamps`, `measure_small_dials`, `measure_knobs`, `measure_pods`,
  `measure_bolts`, `measure_details`, `with_details`), wired into `cockpit3d.py` (`Art.layout`); the tables' round
  details removed.
- [x] 2. Found, missed and invented on every car; overlays and close-ups checked.
- [x] 3. Tests with invented pictures.
- [x] 4. Recipes Real-ESRGAN v25 / CPU v26, defaults, contract tests, documents.
- [x] 5. CPU payload comparison.
- [x] 6. Frames for the owner.
- [x] 7. Python suite (pinned environment and system Python), `test_no_local_paths`.
- [ ] 8. Signed-off commit, draft pull request, checks; the owner's visual approval.

## Results (C2b)

- Base: `main` `ba3ba75` (#150). Recipes Real-ESRGAN v25 / CPU v26.
- On the owner's seven pictures: 61 of the tables' 80 round details found, 19 missed (now flat), none invented, one
  screw found that the table lacked; every lamp found shows what the table had it show; about 5 s per picture.
- CPU payload: all 167 payload files byte-identical (above).
- `tools/run_ci_tests.py` with `TSE_INSTALL_TEST_EXE` set to the build of `main`'s `src/` (`ba3ba75`): in the pinned
  environment 559 tests, 0 failures, 0 errors, 34 skipped. With the system Python: 559 tests, 3 failures, 3 errors, 34
  skipped: the six tests that run the generation's toolchain check, the same six as on `main`. `test_no_local_paths`
  passes.
- For the owner's review: car 03's pod (moved and taller), and the missed details, which are not built and, since round
  2's dash surfaces do not carry the picture, not seen either (car 05's knobs and bolts, car 06's lamps and four bolts,
  car 02's knobs).
