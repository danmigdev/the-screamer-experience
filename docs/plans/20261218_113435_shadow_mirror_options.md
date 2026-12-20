# Shadow exterior mirror redesign (#21)

## Goal and measurements

Replace the flat exterior pods on the Shadow with sculpted, painted shells and attached
pedestals. The existing stage already fits two planar reflectors using the cockpit eye and
rearward targets. The thin interior assembly and the rest of the cockpit must remain intact.
The existing exterior silhouette comes from a single superellipsoid and a tube. The history
in [the previous plan](20261201_194926_shadow_mirrors.md) records the rejected shape and the
effect of actual clearance between the accessory and body on the silhouette tests.

## Method and evidence

- [x] Check the local generation manifest and archive member digests, identify the Shadow by
  its source pivots, inspect its opaque mounting area and record input hashes. Retain all
  private measurements and renders under the ignored run folder
  `work/21_shadow/20261218_113435/`.
- [x] Inspect period front, side and oblique photographs for proportions only. Render the
  previous pair and multiple tapered housing and pedestal options on the same body, with the
  same cameras and lighting. Wait for the maintainer's choice before finalising a shape.
- [x] Implement the chosen exterior geometry in the guarded stage and test float32 closure,
  winding, paint, finite unit normals, reflector aim, opaque attachment and repeat refusal.
  Check the preserved pre-mirror body, unrelated payloads and freshly generated cockpit.
- [ ] Measure sampled driver-side visibility and run CPU silhouette checks. With a reserved
  engine slot, compare traces and inspect the day, night, fallback and no-cockpit views,
  classifying every flagged silhouette region with separate body and accessory passes.
  Inspect 15-second rotation and driving clips and report the limits. Verify input hashes.
- [ ] Submit the candidate for visual review. Coordinate generation revisions and integration
  separately. No installation or release is part of this design comparison.

## Progress

Created branch `cars/21-shadow-mirrors` from `0f1de5e`. Read #21, the car procedures, the
prior calibration plan and the existing guarded stage.

### Proportion study and decision

- The [1990 sales brochure](https://www.timpelen.com/brochures/scans.asp?bro=1990b1) shows
  a slim, nearly horizontal support and a swept pod whose top surface drops towards the
  front. See the [profile](https://www.timpelen.com/brochures/img/77_7.jpg),
  [front](https://www.timpelen.com/brochures/img/77_8.jpg) and
  [three-quarter](https://www.timpelen.com/brochures/img/77_12.jpg) photographs.
  Photographs stayed in the private run folder. No textures came from them.
- CPU v45 matched all 47 tool digests and the extraction matched the generation manifest.
  The source pivots identify the Shadow. Its repaired body has no existing reflective faces
  or tagged accessories. The private run recorded 733 hashes for the input set, including
  photographs. The before/after comparison passed.
- Seven matched CPU angles in `preview03/index.html` compare the earlier stage, a swept pod,
  a low blade and a deeper teardrop. The maintainer chose **C**, a fuller crown tapering
  to an inboard nose, a low body-painted support and a dark mounting gasket. The loft
  dimensions are new art direction. The standard and manual entries have separate paint
  jobs (#19). Use a body paint material so the manual livery remaps the accessory too.
- From the SCKP eye and pitch, with the engine's default vertical FOV, all four studies
  fit the driver-side glass at rest at both 4:3 and 16:9. The baseline and C kept all
  of it at 16:9 across 27 head translations. At 4:3 the minimum projected fractions
  were 90.7% and 93.8% respectively. C has about 89% of the earlier plate area because
  of the rounded corners. Keep the rear targets, re-aim each planar face from the eye.
- On both baseline and C, 2,619 sampled rays each reached the driver-side plate without
  obstruction from the opaque body, static cabin, steering wheel, road wheels or housing.
  Every reflected centre ray and every neutral reflected sample cleared the car. Some
  inboard edge rays show the car's flank when the head moves. The passenger-side plate
  is outside the 16:9 forward view and partly obstructed from the driver's eye. These
  are geometry samples only, with flat glass shading in previews. No engine result yet.
  The raw per-component counts in `preview03/optical_study.json` can overlap.

### Selected shape C

Implement only C from the comparison. Retain the mirror calibration, guards and
revision -5 to -6 transition for a private CPU v47 candidate. Check the generation
and extraction hashes and keep new evidence in `work/21_shadow/20261218_115739/`.
Use an invented pair of mounts to check both windings, complete accessory tagging,
the painted support, the plate and the gap-free join at the body. Compare the
generated geometry against C and verify the optical samples. The separate
breakaway work can then test this pair. No engine or recipe changes here.

The private CPU v47 candidate is `candidate/MAP1.scrm` in the run above.
Its SHA-256 is `cd9b0bc9e85c4b0707a0c62cbf3d5a41d7b4f0ed4a06dc85a76754bc978f7ca5`.
The receipt matched all 356 payloads and 47 tool pins in the v47 source snapshot.
All 358 content files and all 712 extraction files retained their hashes.

- Shape C matches the selected study byte for byte in float32 positions, normals
  and indices. The 2,172 new vertices all carry accessory tag 6. Each reflector
  uses a fan of 48 triangles with pattern 8. Every directed edge has exactly one
  reverse edge and every normal agrees with its triangle winding. On each side,
  edges of the gasket intersect the opaque body and the support intersects both
  the gasket and pod. The mounts and the reflected centre rays are unchanged.
- The pod and its support sample the centre of a texel on an opaque side panel
  with matching paint. The second paint remapped all 2,496 painted triangles.
  The original vertex and index buffers, other parts, atlas and trailing bytes
  were preserved. The cockpit was regenerated for model 0 with both paint
  options. All 19 supporting files matched their v47 hashes, including the
  cockpit and second paint. A second application wrote nothing.
- All 13 mirror, 18 optics and 16 interior tests passed. The staged pair repeated
  the C projection and obstruction measurements above exactly, including all
  2,619 clear incoming driver-side rays. The passenger-side limits remain.
- At 544 by 320, the CPU sphere sweep over 528 cameras showed zero enclosed or
  back-only pixels on the isolated accessories. One back-only pixel on the
  isolated bare shell at 5.8 m, elevation -72 degrees and azimuth 45 degrees,
  was present before adding mirrors and covered by the wheels in all three
  poses. Body with mirrors and without wheels enclosed background in 21 views.
  With wheels, the 1,584 sampled views enclosed background in 70 baseline views
  (204 pixels) and 102 candidate views (240 pixels). Neither assembly exposed a
  back face. Every flagged pixel was clear on the separate body, accessory and
  wheel masks, consistent with air between parts. The raw counts remain in
  `sphere.json`. This is a sampled CPU comparison. Runtime evidence and final
  approval remain separate.

## Private engine comparison

The C design was selected by the maintainer. The standalone staging tool now reports
that choice and the damage support required by the runtime. All 49 mirror, cockpit and
local path tests passed. A private paired candidate includes the new bonnet mapping.
The same camera sequence shows the selected shells in the frontal, high and three-quarter
HD captures, the night driver's view and a 15-second orbit. An independent scripted hit
removed the entire driver's side assembly in the damage build. The other side remained
attached. The passenger-side field of view, integration with the final generator and
visual acceptance remain separate work.

The final CPU and GPU comparisons append C only after the HD material pass. Staging
the new indices first caused the bonnet to lose its car material classification. Preserve
that ordering when integrating the chosen design. The same reflection geometry, paint
sidecars and centre marking are present in both final captures.

## Driver-side aim follow-up

The owner sees too much road surface in the left exterior mirror. Re-aim the glass
to show following traffic just beyond the car's left rear corner, framed by a slim
part of the rear flank. Use the actual opaque body envelope, the driver's eye,
reflected ray directions and the visible aperture. Preserve the C design and right
mirror. Check reflected rays, repeat staging, unchanged unrelated surfaces and show
the comparison in the normal cockpit before accepting this aim.

Using the new left-hand aim, the visible flank occupies about 9.4% of 2,561
evenly sampled glass rays at rest. The previous aim showed none. The centre
elevation changed from approximately -1.39 to +0.92 degrees. Of 27 head offsets,
all retained a clear central reflection. The right assembly remained identical.
The measured inputs, sample and mesh checks are private under
`work/21_shadow/20261218_135053/`. The paired engine review uses the same HD
body with the #258 cabin generated afterwards. At the grid the retaining wall
is close to the car. A drive with opponents shows traffic alongside the rear
flank as the field leaves the grid.

The maintainer found the flank framing improved but the asphalt disappeared from view. Keep the approved C housing, its mounting points, the eye and all other mirrors fixed. Check two small downward tilts based on the eye-to-plate height difference using the same lateral silhouette solver. Compare reflection coverage, matched grid stills and moving footage. Test that the central ray now falls behind the car, with the horizon and the inner edge reference both retained.

The maintainer accepted the lower angle on the private road comparison and driving clip. The revised plate lowers the reflected centre ray by about 1.37 degrees against the preceding preview. The smaller of two tested drops leaves the road and white edge stripe under the skyline. All 14 standalone synthetic mirror tests passed. The driver-side and centre mirrors retained all 2,673 and 2,619 sampled sightlines respectively. The passenger-side pillar obstruction remains unchanged.
