# #360 | Check installed map metadata against both rosters

## Goal and observation

The [scene comparison](20261227_205246_s2_geometry_evidence.md) already
pairs CPU and HD layouts by scene digest and model owner. The index
builder uses the first accepted roster to describe the route. Two
matching installations could therefore show an outline or length that
agrees with neither scene, or only with the first roster. Private
invented checks reproduced a reversed second route of equal length and
a shorter second route with the same normalized outline. Checking
availability alone accepted both.

## Design

Extend the existing offline scene comparison in tools/s2/s2_view_pairs.py
for installed S2 indexes. Compare each layout's ordered preview points,
length and line count with the normal header reader for both rosters.
Rely on the current reader's sampling and rounding. Preserve whole-set
reordering, localized captions, absence of optional HUD art, loose
development comparisons and optional camera evidence. Keep registration,
recipes, generic coverage, launch behavior, HUD and driving unchanged.

The preview dot is the first point on line zero. Different grid slots
can start at different positions. A matching outline cannot establish
a timing plane or a measured lap rule. No original timing is inferred.

## Verification

Demonstrate the gap with invented input before extending the comparison.
Cover malformed and displaced points, wrong lengths and a conflicting
second roster. Run existing view, coverage and install tests and compare
the selected CPU index with the offline HD and GPU indexes read-only.
Record observed counts, constraints and skipped evidence here.

## Results at 0257ed6

The original comparison accepted all 16 initial negative subcases.
The extended [offline comparison](../../tools/s2/s2_view_pairs.py)
rejects both second-roster mismatches even when the CPU and HD scene
digests match each other. It also rejects stale or invalid metadata in
either index. A loose index explicitly skips the installed map check.
A selected layout with reordered sets, different captions and no HUD
art passed. The tool uses the supplied index paths and cannot itself
establish which version is active.

Run from tools/ with the pinned Python environment.

    python -B -m unittest test_s2_view_pairs test_s2_coverage test_s2_installed_races test_s2_installed_smoke test_content_index test_s2_product_sources test_no_local_paths

All 66 tests passed without skips. The existing pinned sources and
generic coverage were unchanged. The repository diff check passed.

From the repository root, use the CPU index and each HD index in turn
with the same independent expected catalogue.

    python -B -I tools/s2/s2_view_pairs.py CPU_INDEX HD_INDEX EXPECTED

The two private comparisons covered 12 layouts and 240 model selections
each. All 72 roster headers across CPU, offline HD and GPU agreed with
their respective indexes. The CPU side was reused in both comparisons.
Selection pointers, receipt and index digests, inventory, file sizes
and modification times remained unchanged. Camera records were omitted
and both comparisons reported that skip. No engine launch or capture
was needed.

The check compares ordered normalized samples rounded to three decimal
places and the length rounded to tenths of a metre. It cannot detect
every change between samples or verify a shared timing origin. Keep
#360 open for independently measured gates, per-slot timing and visual
checks of the previews and live markers at both aspect ratios.

## Installed path review

The initial check classified by marker alone. Removing the marker from
an installed file could bypass both map comparisons. Match the native
ContentIndex::Load test for a case-insensitive s2-local/versions parent
of the version directory after absolute lexical normalization. Verify
that a missing marker fails there and that similar loose paths remain
usable. Repeat the installed and regression checks.

Both marker removals reproduced the bypass before the fix. The revised
comparison checks the marker before opening roster paths. Both installed
paths passed with valid markers. Removing either marker failed, including
the mixed-case path containing a parent traversal. Ordinary loose paths
and paths sharing just one parent name still skipped the installed check.
The final 66-test run and both private tier comparisons passed again with
unchanged installation inventories.
