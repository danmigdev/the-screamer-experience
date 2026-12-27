# #379 | Check material animation across fleet detail levels

## Goal and observation

At `c120c60`, [fleet identity checks](20261227_220041_s2_fleet_evidence.md)
cover the generated owner and draw ranges. The source verifier compares
only material type and frame count between the full and reduced indexed
tables. Either blur flag can satisfy a wheel hub. Those checks could
accept the wrong state assignments even with valid frame addresses.

## Method

Review the existing format readers and the [car](../agents/car-rebuild.md)
and [mirror](../agents/car-mirrors.md) identity procedures. Compare state
selection at a material within the same model, palette source and lighting
variant. Measure which relationships the local inventory supports before
enforcing them. Keep role detection independent of labels. Do not edit
the recipes, generation tools, assets or engine.

## Verification

Use invented valid and damaged frame assignments to demonstrate a gap,
then exercise the correction through the existing unpinned fleet checker.
Recheck the available source and generated inventories read-only with
the project Python environment. Report only aggregate counts, skipped
checks and limitations. No rendering, visual media or race is required.

## Evidence and design

The [car reader](../../tools/s2/s2_cars.py) interprets seven state bits.
Its lamp test compares frames zero and one on an intact car. The
[exporter](../../tools/s2/s2_export.py) uses that result for the lamp
draw. The previous verifier accepted a brake change even when it
required damage first. A hub could pass for the same reason.

Compare each intact brake and blur state to the stationary, unlit
frame. Use these changes for the lamp and hub roles. Keep the existing
inspection of all 128 states and the full change list in the private
report. Retain the pivot and geometry rules for corner ownership.
In the local inventory all 640 hubs had intact blur, but assigning
corners by blur flag would conflict with 320 geometric bindings.

The 40 full and reduced indexed table pairs agreed on intact brake and
blur controls at every material offset. Reduced tables dropped damage
changes on 205 materials. Compare the intact controls at each offset
within one team, model, lighting variant and palette source. Allow
different damage simplifications and different frame addresses.

## Results

Before the fix, four invented near and middle detail cases passed with
damage-only brake or blur changes. Three reduced tables with a missing
or switched intact control also passed, despite correct types, frame
counts and overall change lists. All seven now fail as expected.
Controls with a shared blur bit or simplified damage still pass.

From `tools/` with Python 3.12.6 and the pinned dependencies, run

```
python -B -m unittest test_s2_fleet test_s2_instruments test_s2_coverage test_content_index test_car_checks test_safe_scrdat test_no_local_paths
```

All 85 tests passed without skips. The checker and its fixtures are
outside the generation recipes. No recipe or pinned input changed.

On Windows, run `python -B -I tools/s2/s2_fleet.py DATDIR --index INDEX`
for each private tier. The read-only inventory and index checks passed
for 20 cars including four bonuses, 80 source variants and 240 detail
levels. Eight middle-detail hub pivots were inferred by the existing
rule. CPU, offline HD and GPU each passed 12 layouts and 24 generated
sets. SHA-256 digests of all 358 source, index, receipt and scene files
matched before and after the checks.

This verifies source frame selection and generated role coverage. It
does not establish the provenance of individual texels, visual or
animation parity, or agreement between an eventual preview and runtime
selection. Those reviews and #362 and #375 remain open. No media was
produced. No engine build or session was required.
