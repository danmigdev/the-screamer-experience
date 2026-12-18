# Chase view and driving acceptance (#65)

## Goal

Resolve which projection is measured in each chase view. Check whether
the remaster's centre and framing are close enough for driving, document
the residual differences and ask the maintainer to decide on them.

## Method and design

Repeat the [edge study](20261217_204022_classic_differences.md) against
the original captures. Check the spread of measured slopes across
views and the predictions of both reference cameras. Follow the view
and projection into the current renderer. Test the vertical location
of the road ahead and quantify the distortion at driving distances
separately from the outer edges of the frame.

Keep the symmetric driving decision. Do not tune steering or transform
the road to compensate for differences in perspective. A projection
change would need to keep visible geometry, shadows, upscaling and
reflections consistent. Retain the current projection only with an
explicit decision on any measured difference.

## Tests and evidence

Use private observations and synthetic geometry. Check both chase
distances and widescreen. Run the classic driving checks, the integrated
suite and the forward and reverse trace comparison for this batch.
Keep all game-derived evidence private.

## Recheck of the recording

Repeated the scanline measurement at native resolution on the stationary
views in the #39 study. Use the same pixels as in the earlier study and
the named screenshots after the view switch, including the second near
view from trial A. All 94 near edge locations agreed across A, D and F.
All 55 far and 49 bumper locations agreed across A, C, D, F and G.
The fitted slopes in pixels per row were −0.16526, −0.09913 and zero
respectively. This confirms repeatability for one edge. The tilted
camera predicts a slope of the opposite sign in both chase views.

## Where the difference matters

With a stationary level synthetic car at the origin, snap each chase
camera and take its eye position. Put ground markers at 5, 10, 20, 35,
60, 100 and 200 metres along the heading. At each distance sample the
centre line and points three metres to either side. Use the same eye
for both projections.

For the shifted model let d be the distance ahead of the eye, h the
eye height, p the downward pitch and x the lateral offset. The forward
depth is `z = d cos(p) + h sin(p)`. The logical column offset is
`256 x / z` and the row is `260 + 256 (h cos(p) − d sin(p)) / z`.
For the engine, use the actual `ClassicChaseCamera::ToEngine` output
that Race passes to the scene and the centred perspective from Renderer.
Compare in pixels at a height of 400, preserving the aspect ratio.

Maximum absolute differences for 126 samples at 4:3, 16:10 and 16:9
are below. Each pair is horizontal and vertical, rounded to hundredths.

| Samples | Near | Far |
| --- | --- | --- |
| All distances | 2.29, 0.79 | 2.37, 0.80 |
| From 10 m | 0.79, 0.79 | 1.15, 0.80 |
| From 20 m | 0.11, 0.79 | 0.43, 0.80 |

The centre line stayed centred to within 0.001 logical pixel. All
36 earlier reference row and aspect cases passed the symmetry and
axis checks. Tall objects near the edge can still lean visibly and
the upper corners have different coverage. These numbers describe
a level stretch of road, not all scenery, slopes or turns.

## Recommendation

Keep the current chase view for this release. The small displacement
of road markers and unchanged aim favour keeping the existing view,
HUD and scenery projections consistent. The difference in the outer
frame remains visible. This decision needs the maintainer's acceptance.
No camera or driving code changed for this comparison.
