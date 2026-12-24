# Keep loaded opponent tyres on the rounded tread (#263)

## Goal and prior measurement

Issue #263 reported a front-left tread overlap of 13.33 mm at frame
1830 in slot 9. Two continuous runs exceeded the 2 mm diagnostic at
frames 1796–1855 and 6466–6557. The rendering corrections must keep
the raw trace and the driving model unchanged.

## Plan

1. Test the merged release at `0d24975` with freshly generated default
   GPU content. Compare 130 seconds of raw and drawn wheel traces with
   the earlier measurements, including all ten cars and both long runs.
2. Check transformed tyre vertices and edges against road triangles
   independently. Check the arch, steering pivot, spring limits, seam
   and control. Verify both witnesses in replay, side views and reflections.
3. Recheck all seven model assignments in race, rear, wall, T-bone and
   side cases. Check classic driving and the invented bank and travel
   tests. Keep all generated content, images and traces in private storage.
4. Record the measured limits and remaining exceptions. Change engine
   code only if the merged release fails a check that requires it.

## Measurements on the merged release

The freshly generated track matches the earlier geometry byte for byte.
The default raw trace reproduced the five original diagnostic intervals.
The display trace matched the [integrated build](20261221_213802_tyre_bump_stop.md).
Rechecked all 355 raw flags, all 746 moved poses and all 215 earlier
finite-face crossings. Of their 1,075 distinct wheel poses, none
exceeded 2 mm on the displayed mesh. The largest overlap was 1.564 mm.

A closer check exposed a second problem. The original report measured
the tyre before the shoulder was rounded. At frame 1830 the historical
mesh had three submerged vertices and 13.329 mm overlap. The rounded
tread reduced the overlap to 0.373 mm. At the edges of the two runs,
the enclosing cylinder still cuts into the road while the entire
rounded tread clears it. The clearance exceeded 2 mm on 39 of 60 and
69 of 92 frames respectively. These clearances already existed before
the seam and bump-stop fixes.

| Slot 9 frame | Cylinder overlap (mm) | Vertical mesh gap (mm) | Closest triangle distance (mm) |
| --- | ---: | ---: | ---: |
| 1800 | 3.664 | 8.007 | 7.977 |
| 6468 | 2.585 | 8.027 | 7.997 |

Both have positive spring compression and grounded tyres. The geometry
check clips the actual tyre triangles against projected road faces and
checks the distance between triangle pairs independently. Neither the
nearest vertex nor a cylinder alone establishes a gap.

## Design and first trial

Only intact, sprung opponent assemblies can request a downward correction.
Measure the closest finite contact in the unsprung wheel frame. Keep
the 1 mm allowance and leave the raw steering pivots and body fit
unchanged. Pair tyre and hub across camera cuts and replay. The
reconstructed car and external driver keep their own presentation.

The spinning face is a planar alpha-tested draw. Its dark border is
visible at a low camera angle above the bank. On the first two low
views it reaches through the road even where the rubber clears it.
All 24 original split wheels in the two atlas versions have only dark
border texels outside the midpoint between the outboard sidewall and
the full rolling radius. Cutting at the sidewall itself would remove
brighter rim pixels. Compute that midpoint from the indexed tyre once
per corner and qualify only a planar alpha mesh near that sidewall.
Express the radius fraction in the existing wheel role, rejecting any
fraction that rounds into the sleeve role. Direct pixels, light depth
and ray hits use the same local circular cut at every spin angle.

The first trial faded downward travel to zero over 5% of the radius.
That closed both reported windows. It left up to 11.05 mm under the
opposite tread elsewhere in the default race. Those gaps had both
spring load and finite cylinder support. The independent measurement
of the spinning disc found room to lower the assembly. Use the same
10% search range as the upward seam test, fading over the outer half.
Keep the physical cylinder contact requirement and limit additional
extension to the stroke remaining after the axle's bump correction.
The existing upward-only callers leave this option disabled.

Full finite clipping on every flat face was costly. Cache a bottom
vertex. When it meets the finite face within the allowance and the
enclosing cylinder proves that face cannot lift the tyre, skip its
triangle loop. Other road faces still participate. Test the fast path
against a second, narrow raised seam. Test a steeper bank, a nearer
support, missing road, a bridge, an unsupported ledge, spring stops,
cuts, a non-planar rim and the role packing with invented geometry.

## Release results

Use the default ten-car order with generated content. Run the same
command twice with a separate output file, substituting
`--wheel-view-trace` for `--physics-trace` on the second pass.

```text
tse.exe --track MAP1.scrm --sim-only 130 --physics-trace race.ptrc --music off --no-damage --verbose
```

The raw SHA-256 stayed
`09ae8944958f907ddbc3afad2d3cb743da7e1da65dd3f6c5df16fed0af0b1714`.
The final displayed SHA-256 was
`ac64978dbc5eb86aff3f10cd54fe7a53281e60a3d26e00fd865dc6aede7b1f66`.
The raw cylinder still reports 13.327 mm at frame 1830. The independent
vertical measurement clips transformed tyre triangles against each
projected road face, including edge intersections. A positive measurement
means overlap and a negative one means clearance.

| Slot and inclusive frames | Before range (mm) | After range (mm) |
| --- | ---: | ---: |
| 9 front left, 1796–1855 | −8.007 to 0.601 | −0.874 to 0.601 |
| 9 front left, 6466–6557 | −8.027 to 0.764 | −0.878 to 0.764 |
| 6 rear right, 6485–6496 | −2.787 to 1.031 | −1.036 to 1.031 |

At frames 1800 and 6468 the remaining nearest-triangle distances
were 0.0011 mm and 0.0005 mm. Overlap at full bump at 1830 stayed
at 0.373 mm. At 6493 a seam between vertices still supports the tyre
with 1.031 mm overlap. Of 312,040 wheel poses in the default race,
2,495 moved. Every moved wheel was loaded. The independent union of
those changes and the previous 1,075 checks covered 3,270 poses.
The largest overlap was unchanged at 1.564 mm.

The upper arch check covered all 164 poses above. It tested the tyre
and eight hub angles per pose, checking original and high-resolution
alpha with point and bilinear sampling along intersections with the
shell. There were no visible intersections, even without the new
radial cut. The measurement uses texture level zero. Private replay
samples from 164 bank poses and 12 seam poses repeated three times
reproduced live displayed wheel centres within 0.033 mm.

### On-screen checks

Compared the same low, above-road cameras at 1800 and 6468 in live
raster runs and in ray-traced replay. The protruding black tab disappeared,
the contour meets the road on the rounded rubber and the rim stays
intact. At 1830 and 6537 the original tread centre already worked.
The new mask rounds the visible outline without moving that centre.
In the flat Shadow control the wheel pixels matched. The only three
changed pixels in the image were in the side window.

The bank views look across grass. To check a direct road reflection,
we used a wet, paved starting-grid shot at frame 75, matching the
camera to the wet run. The rim and its reflection stayed aligned and
the measured tread overlap was zero before and after the change.
Toggling reflections preserved byte-identical displayed traces at
both bank witnesses, the seam and the paved grid. Private 1280 × 720
captures and generated geometry stay out of the repository.

### All seven assignments

Repeated the 130-second default race and 25-second rear, wall, T-bone
and side cases with each model. Followed both swapped slots through
the repeating grid and verified pivot offsets against the chassis.
All 35 raw traces and 14 classic 12-second forward and reverse traces
matched the baseline byte for byte. All 28 collision cases reproduced
the intended contacts. Displayed shell matrices, steering, contact
counts and the Shadow control's wheel centres were unchanged.

- Of 3,865,400 wheel poses, 17,690 moved. All had spring load. Maximum
  extension was 16.698 mm and the largest overlap among those changes
  was below 0.009 mm. Reconstructing stroke from the displayed shell and
  wheel centres put all changes within 0.005 mm of the spring limits
  or inside them.
- With extension left, the largest remaining gap was 1.068 mm. Eleven
  changed poses in swapped races still had a gap over 2 mm. All were
  at full droop in slot 9, ten on the front right and one on the rear
  left. The largest was 7.744 mm. Further travel would violate the stop.
- Screened 3,253,160 split-wheel poses using a fully opaque circular
  hub bound at the actual spinning plane. Clipped the disc against
  projected edges of nearby finite road faces and checked extrema on
  the circle and clipped edges. No road intersection was found.
  Another 590 poses selected at travel and clearance extremes across
  all cases passed the upper arch test, including 4,720 spinning
  orientations.
- Swapping model 2 into the first slot still triggers the pre-existing
  body offset check on 2 of 78,010 car frames. The peak of 254.1 mm
  and both failures match the base release. This is separate from
  wheel contact.

The release build passed all 14 native test batches, 18 targeted Python
clearance tests, both example pack checks, 24 content tests and 1,296
checks across 16 menu scripts. The full Python suite ran 947 tests
with 49 skipped and no failures or errors.

### Cost

Four 130-second simulations without trace output, in candidate, base,
base, candidate order, averaged 10.125 s wall time on the base release
and 11.141 s on the candidate. Process CPU time increased by 0.132 ms
per simulated frame. Runs used the same two logical processors at
below-normal priority under shared load. This is a local cost estimate
with no GPU frames. The release build still reports the existing
shadowed-local warning in `PhysicsTrace.cpp`.
