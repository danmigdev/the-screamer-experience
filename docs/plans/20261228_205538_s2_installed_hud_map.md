# #360 | Verify the installed HUD route and preview grid

## Goal and observation

At `4f7c9de39239` the installed view comparison accepted invented
matching CPU and HD scenes whose first line contained four through
eight points. The [menu](../../src/MenuView.cpp) can draw a preview
from three points. The [generic HUD](../../src/Overlay.cpp) requires
more than eight before drawing either the line or the car markers.
The [scene loader](../../src/ScreamerScene.cpp) accepts four and up.
Collision cleanup skips short lines and does not add points.

An independent change to the CPU index also passed when it declared
one grid place for a ten-line scene. The menu displays this count and
the frontend uses it to limit rivals. The [builder](../../tools/content_index.py)
writes the smaller of the line count and ten. [ContentIndex](../../src/ContentIndex.cpp)
uses the same default if the field is absent. These are engineering
checks of the existing fallback. No original-game behaviour is inferred.

## Design

Limit the correction to the offline installed map comparison in
`tools/s2/s2_view_pairs.py`. Use the first-line samples returned by
the existing reader for each roster. Below the outline sampling limit
the reader retains every point. With a longer line the stride leaves
at least the sampling limit in points. Check the fallback threshold
without requiring a long route to retain its full point count.
Validate an explicit grid against the declared lines after matching
the header and preserve the missing-field default. Leave loose indexes,
generation, the runtime and optional camera comparisons unchanged.

## Verification

Extend the invented installed map tests in `tools/test_s2_view_pairs.py`.
Reproduce the failures on the unchanged checker. Cover the eight and
nine point boundary, longer sampled loops, first and second rosters,
explicit inconsistent grid values, omitted grid and capped grid.
Run the focused tests and related offline reader tests with the pinned
Python interpreter. Check the diff. No private assets, engine launches,
rendering or change to recipes.

## Result

The two new tests failed on the original checker. The matching
four-point and eight-point fixtures and 24 invalid grid cases
returned success. An eight-point second roster alone was already
rejected for an inconsistent length. The new check identifies its
short line directly.

On the revised checker both tests passed. The nine-point loop and
the 321-point loop passed, including the latter's 161 preview samples.
For each line length `n` from four to one million, the sample count
`1 + (n - 1) // max(1, n // OUTLINE_POINTS)` exceeded eight exactly
when `n` did. This arithmetic check covered all 999,997 input lengths.
Valid one-, ten- and twelve-line headers retained their respective
grid defaults of one, ten and ten with either index field omitted.
Both CPU and HD indexes refused inconsistent explicit sizes and
boolean values.

Run from `tools/` with the pinned Python 3.12 environment.

    python -B -m unittest test_s2_view_pairs test_s2_coverage test_s2_installed_races test_s2_installed_smoke test_content_index test_s2_product_sources test_no_local_paths

All 82 tests passed without skips. The loose-index comparison still
reports its installed-map skip. The change addresses two metadata
checks only. It cannot certify actual screen visibility, readability,
marker alignment at a measured gate or the availability of a route
in the original game.
