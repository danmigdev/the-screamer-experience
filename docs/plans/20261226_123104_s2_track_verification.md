# Fail reliably on invalid Screamer 2 exports (#352)

## Goal and observation

The existing command scans whichever SCRM files happen to exist. An empty set passes, failed geometry checks remain text, engine exit codes are printed and library exceptions are suppressed. The issue asks for all measured day and night pairs, honest per-entry results on CPU and HD exports, explicit optional omissions and a failing process result for required or invalid inputs. Use only supported format descriptions and the repository's existing parsers. Keep the selector frozen.

## Design

Inspect the inventory, exporter and engine readers first. Reconcile available source pairs with the expected lighting matrix. Check the exported geometry, texture references and animation, road coverage and grid. Check surface, checkpoint and finish evidence where the format provides it and report unavailable evidence separately. Preserve the existing command and its text reports, make failures actionable and provide a way to verify without generating previews. Keep private data local. Avoid historical recipe changes.

## Verification

Run the command against invented fixtures, including broken references, duplicate identifiers, reversed finish direction, bad surface counts, missing required data and optional variants. Register the tests in the public CPU suite. Check existing private verification logs for historical limitations without creating assets or running the original executable. Record actual results and any unavailable checks below.

## Implementation and evidence

- The measured edition inventory in `20261129_110954_screamer2.md` and the unpacked file layout in `s2_track.py` establish the required day and night archive pairs. Check every declared day and night export including both palette sets. Report absent day-only tracks' night pairs as optional. A partial pair, missing required export, duplicate identifier or empty selection fails. Bonus car exports get their own rows. `--only` is a filtered report.
- The verifier uses the existing format readers for source placements, splines, DTR road kinds, SCRM, SURF, ANM1, grid, bank, step and road checks. Check the first line at the source spline's start against its outgoing handle using the exporter's horizontal metre coordinates. Check adjacent current SCHD v2 packs, including the metadata, PNG integrity and frame references. `--require-hd` makes every missing pack fatal. Preserve the existing map and view options and add `--skip-images` to avoid all previews. An explicit simulation requires a lap and a passing body check. JSON, Markdown and individual logs preserve failures across the batch.
- SCRM v5 has no explicit timing gates. The optional private `--gates FILE` input is a verification reference keyed by base export identifier. Each entry supplies a `finish` plane and an ordered `checkpoints` list. Every plane has `point` (x, z metres), `normal` (x, z pointing forward) and a positive `half_width` in metres. Checkpoints also have distinct string `id` values. All lines must cross each finite plane once forward in the given cyclic order. See the invented fixture in `tools/test_s2_verify.py`. Missing requested evidence is fatal. Without the option timing gates are marked skipped. This is a local QA input for #345 and #349 to reconcile with future measured evidence.
- Base `c8bc9ae`, Windows, Python 3.12.6, NumPy 2.5.5 and Pillow 13.0.0. Expected a failing process for bad inputs, successful complete synthetic CPU and HD checks and no changes to adjacent suites. Running `python -B -m unittest test_content_index test_surfaces test_s2_verify test_flipbook test_animation_integration test_no_local_paths` from `tools/` passed 84 tests including 12 new tests, zero skips. The isolated subprocess returned 1 for an unknown identifier. `git diff --check` passed.
- A historical private report covers twelve base exports and a bonus car export. Two entries showed geometry problems and four simulations exited nonzero. These are historical observations only. The verification directory retained reports, with no unpacked source tree or SCRM and HD packs for a fresh run. The real edition, engine, measured timing gates and optional art and library remain unverified. In particular, retain the opaque-road diagnostic and investigate its effect on alpha-tested bridge geometry using the local files. No selector, generator, recipe or original program changes.

To repeat full verification with private inputs and a built engine, use:

```
python -B -I tools/s2/s2_verify.py DATDIR TRACKDIR OUTDIR --skip-images --require-hd --gates GATES.json --engine EXE --sim 180
```

## Follow-up with private inputs

After the #348 archive check, ran the new source validator directly on the owner's installed copy for every present high-resolution circuit and lighting pair. All twelve combinations passed the palette and material, surface, placement, spline and start checks. Seven circuits had day data and five had night data. No fresh export, rendered frame or timing plane is implied by that result. The full command above still requires locally generated packs and independent checkpoint evidence.

## Integration findings and next checks

The fresh 215-second matrix exposed two independent faults. Both MAP2 exports had an intact ANM1 table, but animated vertices referred past the end of the atlas. The shared terrain pass wrote blend attributes into the RGB field of a still-opaque material before the S2 adapter converted it to a cutout. The private day export had 460 such animation markers and 571 cutout vertices retaining the blend tag. The original exporter reported two animated materials. The terrain format reserves its tag for opaque textures only. Keep the shared pinned generator unchanged and run its same terrain pass after the S2 cutouts, before recolouring. Verify the resulting tables against the actual atlas. Preserve failing results on invalid metadata.

The legacy opaque-only geometry check also reported a 65.3 m gap. In `CollisionWorld.cpp`, the support triangles are selected before wall opacity sampling. Support excludes ground fill, spectators, pools and faces below the normal and area limits. Test that exact filter on S2, retaining the default checker for all other callers and all quality thresholds. Verify the same files against both filters and repeat the complete generated matrix.

Both MAP3 layouts completed lap one in 120.4 seconds. The body check failed at 129.43 seconds, peaking at 323.8 mm versus a 250 mm limit. Preserve that failure for #355 and independent repeatability analysis. No driving or trace changes are part of this verification work.

For the final development inventory, support an explicit second set of cars on the same generated layout. Copy only the prepared track before adding either roster, then use the existing independent car writer on each copy. Reject duplicate specifications and truncated sets. Compare all referenced identities against the independent fleet check and the full Cartesian preflight. This is coverage before any rules on eligibility or unlocking. It cannot certify installed races.

## Full development run

After the exporter fix both MAP2 files contained 220 animation markers and no cutout carried a blend tag. The old opaque-only checker reported 98.2 percent coverage on the initial day file. Checking the same geometry using the engine's support filter reported 100 percent coverage and no gap. Of the thirteen earlier files, only the two MAP2 exports changed bytes. The engine now loaded each corrected file. The focused run of the six test modules listed above passed 87 cases including fifteen verifier tests. Added coverage for required and optional missing pairs, invalid batch selections, cutouts, ground exclusions and the independent car sets.

Generate each layout with its first roster and an explicit `--cars2 TEAM.MODEL,...` list of remaining identities. The engine supports one model per starting line in this probe. Both sets use one prepared track. Recreate each adjacent test pack with `tools/hd_textures.py FILE --cpu-upscale --jobs 2 --mlb MATERIALS` using the matching track archive. Check each with `tools/s2/s2_verify.py DATDIR TRACKDIR OUTDIR --only NAME --skip-images --skip-library --require-hd --engine EXE --sim 215`. This offline bicubic HD pack tests tables, atlas integrity and references. No claim is made for visual quality or GPU enhancement.

All 24 generated entries passed the CPU and HD checks. Each automatic drive completed the first lap. The verifier correctly returned failure on both rosters in daylight and at night for MAP2 and MAP3. The other sixteen probes passed. Each probe followed ten cars for 12,901 samples. The following table records the engine's maximum pivot displacement in millimetres and the number of car-frames beyond 250 mm.

| Layout | First roster peak | Over limit | Second roster peak | Over limit |
| --- | ---: | ---: | ---: | ---: |
| MAP2 day | 569.6 | 102 | 501.1 | 82 |
| MAP2 night | 569.6 | 102 | 429.2 | 74 |
| MAP3 day | 323.8 | 9 | 319.3 | 6 |
| MAP3 night | 323.8 | 9 | 319.3 | 6 |

Keep #354 and #355 open for vehicle support at the affected transitions. See the #369 diagnostics for the independent trace evidence. The command-line engine, body threshold and historical recipes did not change. Real timing gates, visual review, original handling comparisons and installed races are outstanding.

A final unfiltered `--require-hd --skip-images` pass without simulation returned zero. It verified all 24 road-piece libraries and both tiers. The two optional night pairs were reported absent. That structural pass is independent of the eight simulation failures above.
