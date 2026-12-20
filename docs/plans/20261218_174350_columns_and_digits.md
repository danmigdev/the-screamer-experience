# Keep a round display's lower segments clear for #154

## Measurement

Native day captures show every forward digit and neutral in its own
round lens. The default instrument view with the new lit discs still
clips part of the middle digit. Screen-space rays from the generated
eye, through the bilinearly sampled glyph at 1920 × 1080 and the normal
race field of view, hit only the lower steering shaft. All other
digits on that row are clear. A sweep on the same axis confirms that
a small taper inside the boot can restore the full digit.

## Design

The same default-eye audit found partial obstructions on the Hammer
neutral mark, the Rising Sun's last forward digit and the Panther's
shared display. All their centres were visible. Test both the edges and
the centre of each fitted switched face. Use the existing camera,
grips, shaft axis, padded steering wheel and seating adjustments.
Taper the shaft where it hides the bottom of the mark. Reduce the upper
rim padding only if it crosses a live symbol. Keep the separately
built Shadow wheel and unrelated layouts unchanged.

## Verification

Run the invented cabin and column fixtures, the opt-in fitted build and
a default-seat pixel check for each working bank. Compare steering and
instrument records, pose, index and texture data against the same
private inputs. Inspect the end positions of the seat controls and
identify any separate visibility limitations. No changes to historical
recipes, live installations or settings.

## Results

All 18 fitted cabin tests passed, including a new invented display
whose centre is visible but whose edges intersect the steering and an
opt-in build from local content. Four rebuilt wheels recover the
previously obscured strokes. Readback for these four confirms identical
camera and driver records, positions outside the affected wheel parts,
triangle indices, lamp roles, UVs and instrument textures. At the
default seat the middle round digit recovers its entire bottom stroke.
The stem can still cross a small dark area of the lens surround.

The independent builds covered all seven cars and 41 display states.
At 1920 × 1080 no projected active stroke was behind a wheel or arm.
The only obscured bright samples were along the extreme outer border
of the Shadow lens under its own bezel. The Shadow, Yankee and Bullet
steering meshes still match the prior build exactly.

The driver can independently adjust seat height and reach through ten
steps on either side of the fitted position. The travel distance is
derived from the glass, shoulders and rim. Lowering or moving back can
put a low display behind the steering wheel. Raising the seat or moving
it forward can put the same display below the windscreen view. This
trade-off remains available for drivers who prefer the road view.
Mirror adjustments affect reflected rays independently of the seat.
