# Centre the cabin mirror on the car

The driver tested the high, compact mirror and found it too far to the
left. Its mount currently follows the seating position with a fixed
inboard offset. The owner wants the mounting point on the car's centre
line. This is a placement correction to the existing Shadow interior.
Keep the thin housing style, exterior accessories, road sightline and seating
position. Refit the reflection from the real driver's eye to the rear
window. Check the lateral origin against the windscreen and wheel
geometry in the local export.

Use synthetic checks for centre alignment, head motion, bezel and
roof clearance. Measure the generated candidate separately, including
the screen edges in wide and narrow views. Compare cockpit and physics
traces, check the regenerated sidecar and validate both recipe revisions
with unchanged historical files. Keep the existing installation and
running session untouched. Store generated assets, input digests and
captures in a new private directory. Use the GPU only when free.

## Placement and checks

The local wheel pairs and windscreen confirm the model's lateral
origin. The previous mount was about 40 cm left of that origin.
Simply centring the old mirror cropped most of it in widescreen.
After comparing depths and sizes, put the glass 170 mm forward of the
windscreen header, reduce it from 250 by 48 mm to 220 by 40 mm and
fit its tilt to the existing driver and rear window. These are design
choices for the reconstructed cabin. The case clears the pane by
4.8 mm. The stalk meets the slope at its own depth, with the cap
seated about 0.15 mm into the surface.

Measured the generated Shadow cockpit at 27 sampled eye positions.
All 243 sightlines to the glass were clear and all 27 central rays
passed through the rear window. The full reflector fits at rest in
16:9. The least visible fraction in motion was 82%. At 21:9 it fits
throughout the sample. At 4:3 the right edge is cropped, leaving
45% visible at rest and 19% at the most oblique position. The
case bottom is just above horizontal at rest and descends to
1.44 degrees below it at the extreme. Keep the existing field of view.

The geometric projection covers 28.3% of the rear aperture. Allowing
for occlusion gives 27.7% at rest in widescreen, down from 62.8%.
These samples measure the window area. They cannot establish how
much of the road behind is visible at every point on a course.

## Local verification

Built a separate engine in `build/m3-centre`. Reused the verified
track and HD inputs, ran the cockpit and reverse stages and validated
the twelve layouts in a private development index. The geometry
change was confined to the same 530 mirror vertices on each layout.
The exterior, steering wheel, driving position, other cockpit vertices,
indices and atlas were unchanged. Both new recipe revisions pin only
the revised generation defaults and the mirror tool. All historical
recipe files remain intact.

Compared the third course at the same time and inspected day and
night cockpit recordings at 1, 7 and 13 seconds. Each recording
contains 900 frames at 1080p60. The right-hand bend remains visible.
Disabling shadows alone leaves the reflection on. Disabling reflections
too shows the dim sky environment, with no view of traffic behind.
The 1,200-frame cockpit and physics traces matched byte for byte
between the previous and centred mirrors. The separate test profile,
captures, traces and candidate are local in `work/mirror-centre-105900`.

All 660 Python tests in the 42 CI modules passed without skips.
The three menu scripts passed 486 checks using the twelve-layout
playtest index. Verified the pinned CPU and Real-ESRGAN source hashes
and rechecked the local inputs after testing. No installed files changed.
