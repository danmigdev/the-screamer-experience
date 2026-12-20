# Hammer wheel closure (#23)

## Goal and scope

Identify the Hammer from the supplied model member and its paired paint
entries. Inspect the as-exported moving wheel meshes against the combined
body, contact and mirror sample. Only close verified open backs or missing
side faces. Keep the approved appearance, original rim artwork, exterior
silhouette, arches, wheel centres, steering axes and geometry used by
driving. Do not edit the Tiger or any other car.

## Method

Hash local inputs, confirm pivots and compare the wheels to the original
driving export. Map oriented boundary edges and material coverage. Inspect
the wheels from outside and below, at straight ahead, at each end of the
steering range, at several spin phases and through suspension travel.
Document any remaining intersections separately from open surfaces.
Preserve stock geometry and atlas bytes whenever possible. Guard the
adapter against wrong models and unrelated mesh layouts, and verify that
the same input cannot acquire duplicate caps.

## Verification

Run invented geometry and identity tests, private CPU views before and
after, then compare every unchanged range, steering pivot, contact input
and atlas. Keep the evidence in `work/23_hammer/20261218_154222/`.
Leave engine checks, trace comparison, visual approval, recipe updates and
installation to the integration session.

## Measurements

The private `inputs.json` records the extraction, v47 receipt-matched
export, combined export and sidecars. The member `AUTO02.3DX` matched all
four tyre and hub pivots. Both automatic and manual paint entries were
present. Every original wheel draw in the combined export matched v47.
The exported tyre already has tread, inner tread and both sidewalls. Its
spinning hub is a one-sided alpha-tested picture. The outline projects
beyond the rubber at some angles. A 72-view probe found no back-only
pixels on the tyres alone. Including the hub pictures introduced 2,573,
of which 524 were visible with the body in place.

Only the rim needs a reverse. The candidate uses the original cut-out
texture, UVs and vertex positions, opposite winding and normals, and the
sidewall colour as a multiplier. Full vertex alpha preserves the texture's
coverage. The append-only stage follows the shared contact and optional
mirror stages and reuses their original model and scene guards. Only the
hub ranges move. The existing body revision and contact draw are retained.
A second pass requires the exact generated reverse on every hub. It
rejects partial, stale or mismatched backs.

## Pilot result

- The four invented tests cover winding, material and geometry rejection,
  isolated changes, reused names, a repeat with no write and rollback.
  Run them with the shared `car_body` and `car_contacts` modules present.
- The private `first/verified.log` records successful identity, append-only,
  original wheel and material checks. All 13 entries and all 404 HD keys
  survived the two paint passes. The rim stayed in its original material
  class with the same alpha coverage. No material key for the rim is used
  in an alternate body remap. A repeat made no changes. The input hashes
  matched again. The MAP1 candidate SHA-256 is
  `4e00a7e0b00d64a785c0005154f3a5a0c4cb5e0fb5c4e08c12169d37b792b3c3`.
- `before-views.json` and `first-views.json` cover 1,584 assembled CPU views
  each, including both steering extremes, travel and spin. Back-only pixels
  fell from 10,145 to zero. The 70 assembly clearances and 355 body warnings
  remain recorded. In the 121 distinct body views every warned pixel fell
  outside the individual shell, spoiler and each mirror assembly. All four
  groups had zero back-only and zero enclosed pixels there. See the private
  `first/residual.json`.
- `first/compare.png` shows the rim, inner edge, both locks and the underside.
  All previously visible pixels were unchanged in those comparisons. Only
  missing edge coverage was added. The original tyre can still overlap the
  fender at extreme combined steering and travel. No arch, pivot, suspension
  or physical clearance adjustment is made by this pass. Private engine
  checks, including the driving trace, are pending.

Separate read-only probes of the other four unmodified wheel styles found
compatible cut-out quads and sidewall colours. The Hammer-only pilot was
then extended in [the follow-up checks](20261218_155241_wheel_back_checks.md).
