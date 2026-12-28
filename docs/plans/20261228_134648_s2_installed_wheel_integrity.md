# #379 | Check generated wheel geometry across installed sets

## Goal and evidence

The [pivot review](20261228_115638_s2_fleet_pivot_identity.md)
checked each generated wheel and hub against the selected source
variant. The [range review](20261227_220041_s2_fleet_evidence.md)
checked the order and extent of generated draws. At `18f9a44` the
[fleet reviewer](../../tools/s2/s2_fleet.py) ignores the radius field
and vertex references within those draws.

[car_parts](../../tools/s2/s2_export.py) writes the same centre height
in metres for the vertical pivot and the radius of both records at
each corner. The [scene reader](../../src/ScreamerScene.cpp) loads the
two fields separately, applies its small-radius fallback and rejects
out-of-range vertex references. Test whether the reviewer accepts
invented inputs that contradict these export and runtime contracts.
Use the geometry and read-only checks from the [car](../agents/car-rebuild.md)
and [mirror](../agents/car-mirrors.md) procedures where relevant.
This is a numerical review of existing generated assets.

## Design and verification

1. Reproduce mismatches on synthetic two-owner scenes including a
   bonus slot. Keep positive controls for reordered records, repeated
   references, scenery, matching pivots and both wheel roles.
2. Check the prepared installed CPU, offline HD and GPU HD catalogues
   privately. Compare all eligible owners and corners by role across
   sets, layouts and tiers. Check that the input files are unchanged.
   Keep only aggregate outcomes. Do not generate any images, models
   or media and do not open original program or disc files.
3. For reproduced failures, extend only the unpinned reviewer with
   narrow checks derived from the export and loading contracts.
   Preserve valid older records, the report and command line. Avoid
   texture reads and unbounded allocations. Recheck all installed
   tiers plus focused synthetic, dependency and privacy tests.
4. Record limitations. This cannot establish visual quality, original
   behaviour, full suspension motion, player assignment or eventual
   preview selection. Keep the public selector and pinned recipes
   unchanged.

## Reproduction and correction

The [invented scenes](../../tools/test_s2_fleet.py) reproduced eleven
false passes. For a tyre in the first slot and a hub in a bonus slot,
the checker accepted zero, an incorrect positive radius, NaN and
infinity. It also accepted a tyre and hub with matching radii copied
from the wrong model. The first body and last hub could each reference
a vertex beyond the array while retaining valid draw ranges.

The reviewer now checks the finite stored radius against the vertical
pivot on both records. Both come from the same source expression and
float32 encoding. [RaceSession](../../src/Race.cpp) uses the loaded
radius for spin. [Suspension](../../src/ScreamerSuspension.cpp)
independently derives its support radius from tyre positions.

After confirming the contiguous draw ranges, the reviewer scans just
the car indices in blocks of at most 256 KiB. It accepts legal repeated
references, including a draw spanning multiple reads. It does not read
the atlas or require custom exports to use identical geometry settings.
No runtime, generator, report format or command line changed.

## Verification

On Windows with the prepared Python 3.12 environment, all 88 tests
passed with no skips. From `tools/` run

```text
python -B -W error::ResourceWarning -m unittest test_s2_fleet test_s2_instruments test_s2_coverage test_content_index test_car_checks test_safe_scrdat test_no_local_paths
python -B -I s2/s2_generation.py
```

The second command verified all 69 pinned inputs and dependencies.
No generation, engine launch or visual review was needed.

### Installed controls

For each active CPU, offline HD and GPU HD selection, compare the
receipt digest to the selected version and the index digest to the
receipt and prior installed race report. Verify every scene against
its receipt. Use the independent expected catalogue and
[coverage check](../../tools/s2/s2_coverage.py) to enumerate the
assignments. Each tier passed all 12 layouts, 24 generated sets and
240 assignments, including 48 bonus assignments.

The private numerical comparison used the first observed centres
by identifier and corner as its consistency reference for
`check_index`. The [earlier pivot review](20261228_115638_s2_fleet_pivot_identity.md)
provides the separate source check. Across 720 assignments the 5,760
tyre and hub records agreed with their centres, corner signs and
spin radii. None triggered the small-radius fallback. All 2,880 tyre
draws had positive lateral width and sufficient radial extent for
the suspension reader. Across 7,200 draws, positions, normals and UVs
were finite and matched in drawing order for each of the 200
identifier and role combinations across all layouts and tiers.
Rechecking all 81 selection, receipt, index and scene files found
unchanged SHA-256 digests and modification times.

### Team identity

An independent parse of all 7,200 physical part names matched their
one-based team and member to the catalogue and the recipe roster at
the zero-based owner. A separate marker trace with synthetic loads
and no file output followed both rosters in forward and reverse order
at each palette setting. All 80 export and 80 preview requests passed
the expected member number to the geometry reader.

On one CPU layout, compare each body by positions and unordered
triangles independently of vertex numbering. The four bonus bodies
were distinct. For the third league member, teams one, three and four
shared the same unique body positions. Team two differed. Retaining
repeated positions or triangle multiplicity distinguished team one
from teams three and four as well. The UVs distinguished all four.
For the second league member, team one differed from the other three
in unique positions.

A separate reviewer checked the source near-detail bodies. For the
third member all four time and palette variants showed the same split
by unique positions. Counting repeated positions or comparing source
face topology distinguished team one from teams three and four too.
UVs distinguished all four teams. The second member showed the same
daytime split. These distinctions matter for #382. A match on unique
positions alone cannot justify sharing a model across teams.

## Limits

The reviewer detects missing vertex references. An in-range reference
can still point to the wrong vertex. The cross-installation comparison
checks consistency and cannot prove that a defect common to all
exports is absent. Contact clearance through steering and suspension,
paint appearance, material transitions, other detail levels, eligibility
and live preview versus player assignment still need their own reviews.
#362, #375 and #379 remain open.
