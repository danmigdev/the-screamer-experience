# Ordinary opponent paint generation for #37

## Goal and measurements

Give each ordinary rival access to both of its supplied paint jobs.
Keep the installed player model, the extra car and the original CLI
defaults unchanged. The separate [opponent grid study](20261217_202443_original_opponent_grid.md)
addresses which entry each slot should use.

The private drive table contains six paired bodies with distinct livery
fields, followed by a single automatic entry. Across all six forward
courses, each ordinary race mesh uses different texels for the two
frame groups. Both lamp states differ on each. There are 84 distinct
source keys and 82 alternate keys. All 84 source tiles change pixels,
including on the five bodies without a rebuilt cockpit. Their source
keys never alias a second body. The extra body's second group leaves
every material unchanged, including both exhaust states. Each reverse
course has the same car vertices and atlas as its forward pair.

## Design and verification

Use the paired entries in the local driving data. Merge their material
mappings into the same sorted SPNT v1 table used by the installed car.
Reject ambiguous mappings or source keys shared by different bodies.
The model ordinal continues to identify the cockpit, whose sparse changes
are independent of the exterior choices. Existing smaller tables remain
readable. Preserve issued recipes and pin new CPU and GPU revisions.

Use invented entries and keys for tests, including conflicts, shared
destinations and a single unpaired model. Check the enlarged HD table,
the automatic and manual cockpit colours, backward compatibility, the
receipt and both source locks. Generate one CPU pair privately for
runtime integration and compare the other pairs' keys locally.

## Initial integration

The prior player-only lock passed 95 focused tests. Rebuilding the first
CPU pair reproduced its cockpit, paint, metadata and HD outputs byte for
byte. Across twelve layouts that lock retained all original keys and
animation sequences and added 15 tiles per course. All six regenerated
automatic cockpits matched the previously installed ones.

The new GPU v40 and CPU v41 locks extend the same table. The private
CPU first-course build and reverse conversion passed track validation.
The new SPNT file is 12,220 bytes. It retains all 16 previous mappings,
the exact same 931 cockpit colour changes and the automatic cockpit
file. The shared HD table grew from 341 to 408 records. The scene and
the list of eligible player models stay unchanged.

## Final checks

The six forward builds of the cockpit and paint tables matched the
previous automatic cockpit hashes, earlier player material mappings
and sparse cockpit changes. The first course's SPNT file matched on
a repeat build. Recomputing material sets for all twelve scenes retained
the previous keys and every animation sequence. Each pair adds 82
distinct tiles relative to content without second paints.

For the first course, compare the CPU atlas with the player-only CPU
atlas by material key. Hash the RGBA bytes of each rectangle, including
the gutter. All 337 existing distinct tiles matched, with 67 additional
tiles for the other five bodies. The table counts are higher because
some animation frames reference the same rectangle.

All 96 focused tests passed, including synthetic paint keys, paired
entries, conflicts, HD validation, reverse conversion, source locks,
setup payload and local paths. GPU and CPU recipe hashes matched the
documentation. Only the CPU profile ran conversion in these checks.
