# Rising Sun closed body and real glass (#128)

## Goal and scope

Reconstruct the physical body of the owner's AUTO03 model. Preserve the
silhouette, original artwork, both paint options and all four wheel
transforms. Keep the work as a standalone local candidate stage. Wheel,
cockpit, mirror and release work belong to separate tasks.

## Measurement and design

Use the matching private CPU generation, extraction and source receipts.
Record input hashes before and after the run. Confirm the body, glazing
triangles and wheel positions against the model in the graphics archive.
Measure open edges, overlapping surfaces, panel orientation and material
roles. Look at the original and the candidate from every side before
selecting the repairs. Use the #126 common part and panel helpers as
private dependencies until they enter the shared source tree.

## Checks and evidence

Keep all source data, derived measurements, diagnostic frames and
candidate exports in the ignored run folder
`work/128_rising/20261218_142739`. Test with invented geometry. Compare
both paints and all layouts, including the night model. Require closed
opaque panels, unmodified glass triangles, valid indices and normals,
an unchanged atlas, unchanged unrelated parts and a repeatable rewrite.
Check the full sphere with steering, spin and suspension travel. Preserve
raw findings and distinguish moving wheel defects from shell defects.
The integration run covers native views, video and maintainer approval.

## Diagnosis

The CPU v47 receipt verified 356 payloads and 47 tool pins. All source
pins match this checkout, and the archive members match the extraction.
The owner's AUTO03.3DX identifies the body at slot 3 by four matching
tyres and hubs. Both manual and automatic entries select that model.
The content receipt points to the track SCRM files. This is a private
generation before the car's inclusion in the installed selection.

The eight views in `before.png` and the private chart and edge reports
show the following.

- There are 188 repeated position triangles in the day shell, including
  reversed backing panels. Repeated winding, front edge junctions and a
  one-model-unit overlap at the floor seam prevent a single closed skin.
  Remove generated backing, join the floor and follow both opposing chains
  at the front. Preserve the UVs on each side of the seams.
- The exported glass has 13 triangles. The model's straight fan has 12.
  The exporter inserts a vertex at a windscreen junction. Derive the
  expected split from the original mesh through the same polygon exporter
  and compare all glass triangles. Keep both ends of this tiny glass edge
  and move the adjacent fender seam onto its outboard end.
- All 13 mask triangles coincide with glass. One mask spans a line of
  texture samples. Convert the opaque runs per chart into physical seals.
  Original UVs were finite and in range. The fender charts use alpha over
  separate dark boards instead of real wheel openings.
- The rear wing has a folded underside with open side returns, flat tips
  and opposing upright charts with different diagonals. Close the returns
  and retain the paint on the upper surface and both sides of each post.
  Night beam projections are separate from physical bodywork.
- The upper front fenders already clear the local sweep. The shared lift
  would collapse two distinct lower edges onto a single line. Use its
  new optional switch to keep the original fender height. The default
  remains unchanged for earlier adapters.

## Implementation and CPU evidence

The standalone `tools/repair_rising_sun.py` adapter takes a source SCRM, a
separate output path, `--extract` and the forward source name in `--track`.
It depends on the shared guards and panel operations from #126. Its first
revision appends just the rebuilt body. The automatic generation hook,
recipes and the original wheels remain unchanged.

The shell keeps the two original paint options, red with grey graphics
and white with green graphics. Closed returns meet the original glass.
The fender charts now cover physical wells, with matte liners and a
separate inner skin. The wing keeps the original painted foil, folded
underside and paired uprights. Only matching artwork and positions on
the opposing upright faces permit a change of triangulation.

Private results in the run folder include the following.

- `layouts/results.jsonl` and `repeat.txt` cover two byte-identical builds
  for each of the 12 layouts. All original vertex and index prefixes,
  70 unrelated parts per layout, atlas and trailing chunks matched. Each
  layout retained all 12 applicable paint keys, original glass position
  and UV pairs, and the original wheel records. A repeated repair of
  each candidate wrote nothing. The night model dropped only the
  non-physical beam projection from the set of occupied tiles.
- `MAP1_base.png`, `MAP1_alt.png`, `MAP4_base.png` and `MAP4_alt.png` show
  eight CPU views each, including both sides, the floor, roof and wing.
  `counts2.txt` records ten closed opaque components of positive signed
  volume for each model. Short rays through the glass reached open cabin
  space on every exported triangle and every original unsplit triangle.
- `standard-views.json` retains the unmodified checker report. It exited
  with 1 on the assembled car. Of 1,584 views, 1,024 contain a total of
  4,018 reverse-only pixels, all on the original wheels. Another 178 flag
  enclosed background in the body part. The checker separately classifies
  24 views as assembly clearances.
- `sphere.jsonl` agrees with the checker on all 1,584 views. In 528 distinct
  body views there are zero reverse-only pixels and 92 views with enclosed
  background. `residual.jsonl` separates the wing from the shell at those
  views. Both are solid with zero enclosed or reverse-only pixels measured
  individually in visible areas. The 11,149 enclosed pixels come from
  the gap between the wing and the shell. No thresholds changed.
- `synthetic.txt` records 77 passing regressions and the opt-in check
  skipped without inputs. With the verified local inputs all eight
  adapter tests passed, including that check (`smalltests.txt`). The
  receipts in `deps-before.json` and `deps-after.json` agree on all files,
  including the 712 extracted members and both shared helpers.

The next wheel stage needs to repeat the assembled checks. The integration
review still needs native day and night views, engine see-through results,
the shared tests and maintainer approval.
