# Comments in general terms: no values or names from the game's data files

Created 2026-12-04 18:40:54. Issue #84 (part). Branch `cleanroom/general-comments` from `main` (`e9efda7`), worktree
`wt/comments84`. Evidence, scripts and logs: `sc/work/agent_comments84/20261204/` (local only, never committed). The
audit of #84 (79 entries by file and line, quoting no values) is local too: `sc/work/agent_audit84/20261204/audit.md`.
Entries are named here by its ids.

## Goal

Hard rule 3 (`AGENTS.md`; `CONTRIBUTING.md` section 5, from #85): per-track, per-car, per-object and per-material
numbers, the names of objects, materials and sounds inside the game's files, and tables of names or values copied from
them do not appear in code, comments, tests or fixtures. This change covers the **comments and docstrings** of the
audit: each one that quotes such a value or name is rewritten so that it still describes the behaviour, the rule or the
format, in general terms ("a multi-frame material: frames of one size, the rock fixed and the water changing"). Neither
this plan nor the pull request quotes a removed value or name.

Applied with the maintainer's decisions on #84 (2026-12-04):

- Names of files and archive members may stay; names of objects inside the files, material numbers, sizes and other
  per-object values go.
- Car and track names may stay as labels (comments, documents, module names); the code never depends on them.
- Indices into the files (the n-th line, sprite, font face; a racing line's or a layout piece's index) may stay.
- Comments that record our own pipeline's measurements in general terms are fine; specific numbers measured on the
  original's content (sizes, distances, counts, frame counts, colours of named textures) and our own measurements of
  particular tracks or cars are put in general terms.
- Qualitative descriptions of the original (a track's sea, a night track, a castle gate) with a track label carry no
  value or name: kept (D01, D06 and the like).
- Real car brands (and car model names of real makers) in our own descriptions go (D15).

Not in this change: code identifiers, tables and test fixtures (other pull requests of #84; the files
`tools/test_s1_drive_data.py`, `tools/test_s1_frontend.py`, `tests/menu/`, `src/Installation.cpp` and
`tools/test_installation.py` are being changed elsewhere and are not touched here), the #79 tables (`cockpit3d.CARS`,
`dash3d.DASH`), and the Shadow guards (#86, merged).

## Entries handled

Comments rewritten in general terms (category "comment"):

| id | file | what goes |
|---|---|---|
| E01 | `tools/waterfalls.py` | the module docstring's description of the two games' animated water: material numbers and types, frame counts and sizes, track object names with their face counts and sizes, an animation object's name, its spline and its sound's name |
| E02 | `tools/flipbook.py` | a Screamer 2 object's name (the start lights) |
| E03 | `tools/crowd3d.py` | the names of the stand objects in the module docstring |
| E05 | `tools/props3d.py` | `stem_of`'s examples: invented names |
| E08 | `tools/props3d.py` | the measured chroma of two tracks' crowd strips |
| E12 | `tools/vegetation3d.py` | a palm object's name |
| E14 | `tools/street_lamps.py` | the original lamp posts' name stem in the module docstring |
| E28 | `tools/export_track.py` | a car's tyre size range and the measured oversize |
| E29 | `tools/scrtrack.py` | the size of the hole a road tile left |
| E35 | `tools/track_builder.py` | the layout format documented with original road-piece names: placeholders |
| E36 | `tools/track_builder.py` | a canyon's cliff distances, the joints' sideways offsets |
| E43 | `src/ScreamerScene.cpp` | the length of the night cars' painted light beams |
| E44 | `shaders/Water.hlsli` | the frame counts of the two games' water |
| E46 | `src/CollisionWorld.h` | a terrain face's area and height over the road |
| E47 | `src/ScreamerCollision.cpp` | the turn angle and the jump of a folded racing line |
| (#86) | `src/ScreamerScene.cpp` | `MeasureTreads`: a car's tread range in metres (found by #86 and listed there for #84, after the audit) |

Comments inside table entries that quote texts painted on the original's objects (the tables themselves stay for the
rule-based pull requests):

| id | file | what goes |
|---|---|---|
| E06 | `tools/props3d.py` | the words painted on two lettering objects |
| E11 | `tools/vegetation3d.py` | the same objects' names and words in the comment above `NOT_PLANTS` |
| E33 | `tools/glass_textures.py` | the texts of signs and a banner in the `OVERRIDES` comments (not pinned) |

Frozen code's comments, cleaned now (Screamer 2, Rally, World):

| id | file | what goes |
|---|---|---|
| F06 | `tools/rally/export_rally.py` | plant object names with their sizes |
| F09 | `tools/rally/rpack.py` | a track library's row count |
| F11 | `tools/s2/s2_cars.py` | team and menu car names, engine-sample names, car names from the data's comments (one a brand), block names, the night models' beam size and block counts; the blocks' roles by their flag bits stay |
| F15 | `tools/s2/s2_export.py` | per-track material entry counts and an entry index; a lamp halo's size |
| F16 | `tools/s2/s2_track.py` | track 1's road-kind ids (comment part; the name table stays) |
| F19 | `tools/s2/s2_lines.py` | a line's node count and length, a road-kind name (twice), a ford's depth |
| F20 | `tools/s2/s2_verify.py` | the length of a bridge gap |
| F22 | `tools/route_builder.py` | an original object name as the dropped-scenery example: placeholder |
| F23 | `tools/fork_piece.py` | an original piece name as the default straight: placeholder |

Doubtful entries resolved by the decisions:

| id | file | change |
|---|---|---|
| D02 | `tools/ground_fill.py` | two measurements of our fill on particular places in general terms; the qualitative per-track descriptions stay |
| D03 | `tools/export_track.py` | the fill's depth under a road gap, a road step height measured on a track, the hole finder's pixel counts: general terms |
| D04 | `src/ScreamerCollision.cpp` | a car's roof height and a test speed; a station along a track's line and the offsets seen there |
| D05 | `src/Vegetation.h` | a track's tile count behind a buffer size |
| D11 | `src/DamageHeat.cpp` | example flame and hot-gas lengths of the jet car (they follow from its nozzle size); the car names stay as labels |
| D15 | `tools/physics_decode.py` | real car brands and models in our own look-alike descriptions (Screamer 1, 2 and Rally): body-style descriptions |
| D21 | `tools/flipbook.py` | the range of frame counts of the scenery animations |

Real car brands elsewhere in our own text (D15): `tools/s2/s2_cars.py` (a brand in our model description and two brand
names among the bonus-car labels, used only for the tool's listing) and `tools/add_shadow_mirrors.py` (a car model of a
real maker in the styling note of the developer tool's report).

## Entries left, and why

- E14 (the `LAMP_STEMS` line), E17 (`tools/surfaces.py`), E20 (`tools/physics_decode.py`, our own Rally export's file
  name, which the code's default path also uses: F01), E24 (`tools/physics_data.py`), E45 (`src/Waterfalls.h`), F08
  (`tools/rally/export_rally.py`), F18 (`tools/s2/s2_track.py`), F21's comment (`tools/world_sources.py`): only track
  names or track labels and qualitative features, no value or object name.
- E26, E27 (`tools/export_track.py`), E39 (`src/Environment.h`), E40 (`src/Environment.cpp`), E41 (`src/Scene.h`), E42
  (`src/ScreamerScene.cpp`): a car's index as a label (the car with the exhaust glow; the models with folded faces); the
  code finds both by rule (lamp frames, face normals).
- E36's other two places (`tools/track_builder.py`): a piece index of a track's chain (an index), a start-area feature
  (qualitative). F15's far-ring colour, F16's per-track night sets and scenery checks, F19's grid in a ford
  (qualitative).
- D01, D06, D20 (qualitative with a track label), D12 (menu words: allowed), D13 (indices: allowed), D14 (format
  keywords of the data files: allowed), the rest of D11 (car names as labels).
- `tools/cockpit3d.py`: the comment with our render's texel count is in the #79 exclusion of the audit; the
  `camera_basis` note names a car model of a real maker, but it is a string written into the generated cockpit file
  (`MAP1_cockpit.json`): changing it changes the payload, so it belongs to a payload-changing pull request (with #79).
  `tools/dash3d.py`: a comment inside the `DASH` table (#79) names a car model of a real maker.
- Every entry of the categories table, code identifier and test fixture, and the program constants (P01-P07). Comments
  that document a table or a name test still in the code stay with it: the stem tables' own notes (E04, E09, E10, E15),
  the road-kind words of `tools/s2/s2_track.py`'s `road_kinds` docstring (F17 matches them), the usage text of
  `tools/rally/export_rally.py` (F01).

## Recipes

Ten of the changed tools are pinned by source hash in the current recipes (Real-ESRGAN v13, CPU v14, from #86):
`crowd3d.py`, `export_track.py`, `flipbook.py`, `ground_fill.py`, `physics_decode.py`, `props3d.py`, `scrtrack.py`,
`street_lamps.py`, `vegetation3d.py`, `waterfalls.py`. As in #70, #80 and #86: new revisions Real-ESRGAN v14 and CPU v15
that differ only in id, version and the pinned hashes of the changed sources (the ten tools and `tools/s1_generate.py`,
whose defaults point at them); v13 and CPU v14 stay byte-unchanged and no longer selectable; tests and documents name the
new revisions. The installer accepts any receipt with a nonempty recipe id and version: no change.

The only non-comment changes to pinned tools are the look-alike strings of `tools/physics_decode.py` (D15), written only
to that tool's own `cars.json`: no stage of the S1 recipes runs the decoder's `build` (the export passes
`--no-surfaces`). The C++ and HLSL changes are comments only: command-line races keep byte-identical traces by
construction.

## Tests and evidence

- `py_compile` of every changed Python file.
- `tools/test_s1_generate.py`: the v14 / CPU v15 contract (v13 / CPU v14 differ only by the eleven source hashes, kept
  and no longer selectable); the v13 / CPU v14 contract against v12 / CPU v13 by name. `tools/test_s1_upscaler.py`: the
  default recipe's file.
- CPU generation with CPU v14 (from `main`'s tools) and CPU v15 (this branch) on the owner's originals, in the pinned
  environment, BelowNormal, at most 4 cores, no GPU: every payload file byte-identical, receipts differing only by the
  recipe identity and the changed sources' hashes.
- `tools/run_ci_tests.py` with the pinned environment and with the system Python; `tools/test_no_local_paths.py`.

## Steps

- [x] 1. Rewrite the comments (entries above).
- [x] 2. Recipes Real-ESRGAN v14 / CPU v15 (`pin_general_comments_recipes.py` in the evidence folder, as #80's and #86's
      scripts), `s1_generate.py` defaults, tests and documents.
- [x] 3. Payload comparison (CPU v14 from `main`, CPU v15 from this branch).
- [x] 4. Python suite (pinned environment and system Python), `test_no_local_paths`.
- [ ] 5. Signed-off commit, pull request, checks.

## Results

- Base: `main` `e9efda7` (#86); rebased on `7452caf` (#87, #88: test fixtures, the installer and its test; no pinned
  tool, no generation stage). The payload evidence below was produced on `e9efda7`'s tools. After the rebase the suite
  has 440 tests; #88's two installation tests fail locally only because the local `tse.exe` predates #88 (its installer
  still writes the old built-in title); the pipeline builds a fresh one.
- Recipes: `s1_map1_realesrgan_v14.json` `e3a8cef654ce661feea7adc7fcce6afe51828c42805e5f6c7c52d21493b67111`,
  `s1_map1_cpu_v15.json` `c47e7de4ba1b331f5b546d15443b2d118104995bd0b355de899288618364b14c`: each is its predecessor
  with 13 lines changed (id, version and 11 of the 44 pinned source hashes: `crowd3d.py`, `export_track.py`,
  `flipbook.py`, `ground_fill.py`, `physics_decode.py`, `props3d.py`, `scrtrack.py`, `street_lamps.py`,
  `vegetation3d.py`, `waterfalls.py`, `s1_generate.py`); inputs, toolchain, front-end methods, notes and the upscaler lock
  unchanged. v13 (`584f1a8e...`) and CPU v14 (`75cb71a6...`) byte-unchanged.
- CPU generation on the owner's originals, pinned environment (CPython 3.12.6, numpy 2.5.5, Pillow 13.0.0, scipy
  1.18.1), BelowNormal, affinity 0xF0, no GPU: CPU v14 from `main`'s tools (exported from `e9efda7`, every pinned source
  matching the recipe) 172.6 s, receipt `9e12f534...` (the same receipt as #86's CPU v14 generation); CPU v15 from this
  branch 171.9 s, receipt `901b9aa0...`. 167 payload files (152 of them the front-end pack, 200,657,360 bytes)
  byte-identical, none added or missing (payload listing digest `f295aaeb...`, the same as #80's and #86's);
  `generation.json` differs only by the recipe (id, version, SHA256) and the eleven source hashes (source lock and
  import records; every stage imports the same modules); `content.json` only by the recipe's id, SHA256 and version and
  `generation.json`'s row. Originals (51 files) unchanged.
- C++ and HLSL: comments only (no local build; the pipeline builds it).
- `py_compile` of every changed Python file: OK.
- `tools/run_ci_tests.py` with `TSE_INSTALL_TEST_EXE` set to a current build of `main`: in the pinned environment 439
  tests, 0 failures, 0 errors, 34 skipped; with the system Python (not the recipe's pins) 439 tests, 3 failures, 3
  errors, 34 skipped: the six tests that run the generation's toolchain check, the same six as on `main` (#80, #86).
  `test_no_local_paths` passes in both, and again with this change's files staged.
