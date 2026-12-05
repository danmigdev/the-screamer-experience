# The remaster's own material classes, named by material index

Created 2026-12-05 06:56:39. Issue #84 (part, step 4 of the cleanup; after #141, #144 and #146). Branch
`cleanroom/materials-by-index` from `main` (`4c83f13`, #146), moved onto `f16c859` (#147 and #148, which took the next
recipe numbers first and change none of the tools this touches), worktree `wt/materials-index`. Evidence, scripts and
logs: `sc/work/agent_materials_index/20261205/` (local only, never committed). Neither this plan nor the pull request
quotes a texel address, a size or any other value from the game's files.

## Goal

#146 left 216 entries of `tools/hd_materials.py`'s table (classes no rule reproduced), keyed by the material's texel
address and packed size: values from the game's files. The owner's decision (#84): they stay as the project's own design
choices (the class chosen by eye on the labelled contact sheets), but each material is named by its index in the track's
material file, the n-th material record, instead of its texel address and size. This follows two decisions already
recorded on #84: indices into the files are format knowledge and allowed, and the project's own design values may stay,
documented as such. No texel address, size or other value from the files remains in the table or its comments; the
three entries that today's export no longer uses are dropped.

## The format knowledge used

A track's `.MLB` starts with its material table: 16-byte entries (type, record offset, max u, max v), up to the first
record. A face names its material by its byte offset into that table (`tools/scr3d.py`: the face's material field), so
material n is the entry at offset 16 n. A textured material's record holds its frame count, its flat colour and its
frames' texel offsets; the texture the exporter writes for it (`tools/export_track.py`, `Materials.lookup`) is its first
frame with the entry's size: (texBase, texSize). The flat-colour type (128) has no texture. Measured on the owner's six
`.MLB` files: the table runs from the start to the first record (each entry 16 bytes), a few textures are shown by more
than one entry (the first entry names them), and every material of the old table has an entry.

## Design

- `hd_materials.DESIGN_CLASSES`: {track: {class: [material indices]}}, the remaster's own classes, documented as the
  project's design (chosen by eye on the contact sheets, described by kind in
  `docs/plans/20261205_001029_materials_by_rule.md`), with no address, size or other value from the files.
- `hd_materials.material_indices(mlb)`: {(texBase, texSize): n} of a `.MLB`'s textured materials, read as the exporter
  reads them; where several entries show one texture, the first names it.
- `hd_materials.design_classes(track, mlb)`: {(texBase, texSize): class} for a track's export; empty without the `.MLB`
  (every material then keeps the rules' class) or for a track without design classes.
- `hd_materials.Material(key, rgba, alpha, usage, fixed=None)`: a given class (`fixed`) replaces the rules' class: the
  design class, or frame 0's class on a later frame of an animated texture (before, both went through the table keyed by
  texel address). Bit 13 of the pack's info word keeps its meaning: the class is not `classify()`'s.
- `tools/hd_textures.py --mlb FILE`: the HD stage reads the track's `.MLB`; without it the design classes cannot be
  applied, and a warning says so. `tools/s1_generate.py` passes the extraction's `MAP1H/MAP1.MLB` (already a required
  member of the recipe's inputs; stage arguments are not recorded in the receipts).
- `tools/street_lamps.py` (`material_classes(..., mlb=)`, from the exporter's materials), `tools/surfaces.py`
  (`Source(..., mlb=)`), `tools/terrain_blend.py` (`apply(..., mlb=)`, `hd_classes(..., mlb=)`, and `--mlb` on its
  command line) and `tools/export_track.py` (which passes its `.MLB` to the surfaces and the terrain blend) use the same
  design classes.

## Verification on the owner's extraction (all six tracks)

`verify_index.py` (evidence folder) runs, on fresh exports of the six tracks (the generation's export flags), `main`'s
table (keyed by texel address and size) against this branch's design classes resolved through each track's `.MLB`, and
the HD stage's `Material` with `main`'s and this branch's `hd_materials` (class, bit 13 and every region mask: protect,
glass, paint, reflectivity, pane boxes, texel scale).

| track | table entries (used today) | design entries | resolved on the export | HD stage (class, bit 13, masks) |
|---|---|---|---|---|
| 1 | 7 (7) | 7 | the same 7 materials and classes | 284 of 284 identical |
| 2 | 52 (52) | 52 | the same 52 | 268 of 268 identical |
| 3 | 48 (47) | 47 | the same 47 | 297 of 297 identical |
| 4 | 39 (38) | 38 | the same 38 | 328 of 328 identical |
| 5 | 37 (37) | 37 | the same 37 | 344 of 344 identical |
| 6 | 33 (32) | 32 | the same 32 | 316 of 316 identical |

Every material of the six tracks gets exactly the class it had. The three dropped entries name materials whose texture
today's export does not use (their objects are rebuilt in 3D); no material resolves to a design class outside the export.

The six tracks exported with this branch's tools are byte-identical to `main`'s exports (the track, the street lamps'
lights and placements, the vegetation statistics): the street lamps, which take the `.MLB` from the exporter, give
every material the class they gave it.

## Recipes

Pinned sources changed: `hd_materials.py`, `hd_textures.py`, `street_lamps.py`, `surfaces.py`, `terrain_blend.py`,
`export_track.py` and `s1_generate.py` (its defaults and the HD stage's `--mlb`). New revisions Real-ESRGAN v23 and CPU v24 that differ from
their predecessors only in id, version and those seven hashes; the predecessors byte-unchanged and no longer selectable;
the contract tests and documents name the new revisions. The numbers are the next free ones when this is ready to merge
(`CONTRIBUTING.md` section 3; #147 and #148 for issue #79 take theirs first if they merge first).

## Tests (invented data only)

`tools/test_materials_rules.py`: the material indices of an invented `.MLB` (a flat colour without a texture, a texture
shown by two entries, a two-frame material named by its first frame, a fake reflection); design classes by index,
without a `.MLB` and for another track; the table's form (indices only, one class per material); a given class wins and
is marked; the street lamps' design class by index. `tools/test_s1_upscaler.py`: the HD stage is given the track's
`.MLB`. `tools/test_s1_generate.py`: the recipe revisions.

## Evidence

- `verify_index.py` and the export comparison on all six tracks (above).
- CPU generation with `main`'s CPU v23 and this branch's CPU v24 on the owner's originals, in the pinned environment,
  BelowNormal, at most 4 cores, no GPU: every payload file byte-identical.

## Steps

- [x] 1. The format knowledge measured on the six `.MLB` files; the table re-keyed by material index (the three unused
  entries dropped).
- [x] 2. `DESIGN_CLASSES`, `material_indices`, `design_classes`, `Material(fixed=)`, the `.MLB` passed through the HD
  stage, the street lamps, the road surfaces and the terrain blend.
- [x] 3. Verification on the six tracks (HD stage, exports), `main` against branch.
- [x] 4. Tests with invented data.
- [x] 5. Recipes Real-ESRGAN v23 / CPU v24, `s1_generate.py` defaults, contract tests, documents.
- [x] 6. CPU payload comparison (CPU v23 from `main`, CPU v24 from this branch).
- [x] 7. Python suite (pinned environment and system Python), `test_no_local_paths`.
- [x] 8. Signed-off commit, pull request, checks.

## Results

- Base: `main` `f16c859` (#148; the work started on `4c83f13`, #146; #147 and #148 change none of the tools it touches).
- Verification (above): on all six tracks the design classes resolve to exactly the materials and classes the old table
  gave on today's export (213 of its 216 entries; the 3 dropped name textures the export no longer uses), and the HD
  stage gives all 1837 materials the same class, bit 13 and masks with `main`'s tools and with this branch's; the six
  exports are byte-identical.
- Recipes: `s1_map1_realesrgan_v23.json` `67acf48a...`, `s1_map1_cpu_v24.json` `19468292...`: each is its predecessor
  with 9 lines changed (id, version and 7 of the pinned source hashes: `export_track.py`, `hd_materials.py`,
  `hd_textures.py`, `s1_generate.py`, `street_lamps.py`, `surfaces.py`, `terrain_blend.py`); inputs, toolchain,
  front-end methods, notes and the upscaler lock unchanged. v22 (`f30d19eb...`) and CPU v23 (`1e72e87f...`)
  byte-unchanged.
- CPU generation on the owner's originals, pinned environment (CPython 3.12.6, numpy 2.5.5, Pillow 13.0.0, scipy
  1.18.1), BelowNormal, affinity 0xF0, no GPU: CPU v23 from `main`'s tools (exported from `f16c859`, every pinned source
  matching the recipe) receipt `7c818efe...`; CPU v24 from this branch receipt `8f9a741c...`. 167 payload files (152 of
  them the front-end pack, 200,659,517 bytes) byte-identical, none added or missing (payload listing digest
  `d0056bdb...`, the same as #146's); `generation.json` differs only by the recipe (id, version, SHA256) and the seven
  source hashes (source lock and import records; every stage imports the same modules); `content.json` only by the
  recipe's id, SHA256 and version and `generation.json`'s row. Originals (51 files) unchanged. The same comparison
  against `4c83f13` (CPU v21, receipt `a806da2e...`, the same as #146's) and against `97d0cec` (CPU v22), before moving
  onto #147 and #148: every payload file byte-identical.
- `tools/run_ci_tests.py` with `TSE_INSTALL_TEST_EXE` set to a build of `main`'s `src/` (this branch does not change
  `src/` or `shaders/`, nor do #146 to #148; built into `build/main_4c83f13` with `third_party` junctioned to the main
  checkout's): in the pinned environment 534 tests, 0 failures, 0 errors, 34 skipped. With the system Python (not the recipe's
  pins): 534 tests, 3 failures, 3 errors, 34 skipped: the six tests that run the generation's toolchain check, the same
  six as on `main` (#141, #144, #146). `test_no_local_paths` passes.
