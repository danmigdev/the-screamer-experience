# #354 | Preserve body clearance on supported S2 road transitions

## Observation and scope

The owner approved an S2 collision correction for this issue including
changes to affected S2 command-line trajectories. Protect the release
trace, other titles and the original behaviour of ordinary barriers.
Keep the camera reporting change separate.

In private day and night controls the same steep triangle stopped a
descending car once per lap. In four other starts the automatic driver
could not complete one lap. Repeated placement at the same spot did
not release it. An observer reproduced the original traces and tied
each first impact to this triangle. The inclined chassis put its nose
into the face even though the road continued through the contact and
the entire top stayed below the box clearance relative to local
support. A change to automatic resets masked the symptom and left the
first impact. No change to the driver or resets is proposed.

## Design

Restrict the exception to validated per-face S2 worlds and low
road transitions whose outlines intersect a driving line. Keep the
existing handling of passable materials, wall generation, real steps,
vertical clearance and ambiguous layers. Before accepting a contact,
check the ground from the incoming car centre through the clipped
wall patch and beyond. Require continuous support under this area.
Reject conflicting nearby layers, holes, missing support, overhead
surfaces and actual barriers. A sparse sampling experiment missed
holes and a second road above a drop. Requiring a single support
triangle also failed where the road uses several triangles.

## Verification

Use invented native geometry covering low transitions and preserved
barriers, both diagonals, missing and overlapping support, genuine
drops, tier ambiguity, S1 and untagged scenes. Reproduce the problem
before the fix. Run both builds, the public release physics trace,
native checks and the relevant Python checks. Repeat the previously
failed starts, compare successful controls and verify replay poses
and selection identities with private local installations. Keep all
assets, detailed data, recordings and test histories private.
This measures the supplied engine. It does not infer a historical
collision rule or an original timing plane.

## Final design and checks

Eligibility requires aligned per-face S2 tags with valid entries and
an interior crossing of a driving segment and a projected triangle
edge. A tangency or a line ending on the wall is insufficient. S1,
untagged worlds and merged courses keep the previous response.

Use the rectangle enclosing the box centre and contact patch, extended
on every side by the box clearance. The support triangles must cover
it completely. Subtract their projections from the remaining area so
overlapping faces cannot compensate for a hole. Retain the collision
if the region fragments into more than 64 pieces. The area tolerance
is one square micrometre. The interpolation allowance for a height and
the corresponding plane at the rectangle boundary is 0.1 mm. They
are numerical safeguards. Neither relaxes the body clearance.

Clipped heights must stay within the clearance band and below the
approach ceiling. A remote floor must be separated by more than twice
the clearance and farther from the tilted plane than every permitted
support height. Check both inequalities at every clipped vertex.
This protects a steep descent under a second deck.

The release driving batch ran 628 checks with no failures. The same
38 new checks against the unmodified contact code failed in exactly
four cases, the supported lip with and without remote decks under
both diagonals. The other 34 cases retained contact. An independent
invented matrix confirmed all 64 untagged outcomes stayed identical.

All four previously stalled three-lap starts finished without a
player reset in each installed quality tier, with verified replay
poses and matching results across tiers. Ten selected CPU controls
covering every other layout matched the archived results. The
ordinary-input position correction before a requested reset remains
a separate issue. The change does not establish historical behaviour,
visual acceptance, event eligibility or independent finish locations.
