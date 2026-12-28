# #376 | Validate installed lighting identity in the view comparison

## Goal and observation

An invented installed night layout still produced a successful four-camera
comparison when one index omitted or contradicted its lighting metadata.
The installed engine associates the stable track ID, base, sky, variant and
two scene names with one lighting choice. Matching camera poses and scene
bytes alone cannot demonstrate that the indexes agree with that choice.

## Design and verification

Reproduce the false positive locally with invented installed metadata.
Compare the existing race and installer checks and reuse their scene-name
rule if compatible. Limit validation to installed indexes and preserve the
loose workflow. Keep adjacent files optional unless the installed contract
requires them. Leave the rendering and camera schema unchanged.

Exercise matching day and night layouts, absent or conflicting fields,
incorrect scene stems, both rosters and loose layouts. Run focused project
tests and compare the selected CPU and both HD indexes read-only. Record
the evidence and limitations here.

## Results at a615fba

The initial probe matched four invented camera pairs with missing base,
sky or variant, conflicting sky and variant, or a switch from night to
day on one side. All five now fail. The [view checker](../../tools/s2/s2_view_pairs.py)
uses [scene_names](../../tools/s2/s2_race_cases.py) for the same lighting
rule as [CheckS2Index](../../src/InstalledS2.inl). Compare both names as
a set so roster order and translated labels remain independent.

The [installed fixtures](../../tools/test_s2_view_pairs.py) now declare
lighting and use the generated naming convention. The old map-only
fixtures had no sky and used arbitrary scene names. Against the previous
checker, the updated tests reproduced 13 false matches with four reported
camera pairs each. The five mutations on each tier, a shared incorrect
day ID and either roster changed to an opposite-lighting scene all failed
after the fix. Valid day and night, reversed sets, translated labels,
absent optional art and loose comparisons passed.

Python 3.12 passed all 76 tests across test_s2_view_pairs, test_s2_coverage,
test_s2_installed_races, test_s2_installed_smoke, test_content_index,
test_s2_product_sources and test_no_local_paths. Both installed comparisons
used the following command.

```
python -B -I tools/s2/s2_view_pairs.py CPU_INDEX HD_INDEX EXPECTED
```

CPU versus offline HD and CPU versus GPU each matched 12 layouts and
240 car selections. The 72 distinct roster scenes across the three tiers
had the expected lighting names. Selected versions, receipt and index
hashes, file inventories, sizes and modification times stayed unchanged.
Both runs reported the camera comparison as skipped.

The installed layout check does not require adjacent light or lamp files.
The [fixture reader](../../src/ScreamerScene.cpp) can return no lights.
The comparison therefore makes no claim about those files, weather,
lighting settings or visible results. Original lighting choices, moving
light reach, wet visibility, shadows and flicker still need visual review.
