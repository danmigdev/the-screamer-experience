# Reverse wall contact follow-up (#202)

## Goal

The [wall end investigation](20261217_224722_reverse_wall_ends.md)
found severe contact near the tunnel exit on the sixth reverse
course. On the third reverse course the target is the junction of
the curved wall and the straight on the left after the bridge.
Decide whether the abrupt motion seen in the released engine also
occurs in the original game on the first contact at that junction.

## Method and decision

Use the same original Time Attack, automatic car, near chase camera,
timer and reverse settings as the previous trials. Follow the radar
past the roundabout and windmills, cross the red bridge, climb and
turn right. Vary when the driver steers left on this bend. Compare
the grass, low wall, nearest tree, narrowing in the radar and arch
ahead. Note the HUD speed before and after the first hit and any
abrupt movement of the visible landmarks. Separate an earlier scrape
or a later hit on the straight from a first contact at the junction.

Keep the recordings private. Compare those observations with the
existing engine trace and private CPU projection from the boundary
audit. A discrepancy needs repeatable evidence at the same location
before changing wall selection. Preserve the command-line traces and
run the shared regression for this batch.

## Early approaches on the third course

The driver held the accelerator after a short left input on the
right bend. On the way to the bend the driver used the brake to
moderate speed. Use the original 640 by 480 recordings at 70.007 Hz.
Frame numbers start at zero. The same displayed game update can
span several video frames.

| Trial | Contact | Frames | Lap clock in seconds | Speed readout |
|---|---|---|---|---|
| R11 | Bend | 7742, 7743, 7747 | 98.81, 98.87, 98.93 | 173, 68, 26 |
| R11 | Narrowing | 7898, 7899 | 101.00, 101.08 | 75, 14 |
| R14 | Bend | 8505, 8506 | 109.66, 109.73 | 181, 75 |
| R14 | Narrowing | 8538, 8539, 8544 | 110.13, 110.19, 110.26 | 81, 33, 10 |

Both second contacts occurred near the first tree, with the car on
the grass and the left side of the radar narrowing at the player
marker. In each case the tree moves rapidly to the left as the car
slows. The earlier hit was 2.23 video seconds before the second
one in R11 and 0.47 in R14. These trials locate the junction but
cannot establish how the original responds on first contact there.

## Faster first contacts

After crossing the bridge, wait until the tree canopy and the
arch come into view on the right bend. Keep accelerating and
briefly steer left, then centre the steering without braking.
R15 began the final turn at a readout of 215 and held left for
0.34 host seconds. R16 began at 233 and held left for 0.31 host
seconds. Emulation ran slower than real time. Varying host load
makes the landmarks and speed better cues than a real-time delay.

| Trial | Native frames | Lap clock at first drop | Speed readout |
|---|---|---|---|
| R15 | 7723, 7724, 7729 | 98.58 s | 236, 81, 49 |
| R16 | 7245, 7246, 7251 | 91.74 s | 252, 88, 53 |

These are first impacts at the left narrowing. There was no prior
scrape on the bend. The view moves abruptly towards the low wall.
At the second drop the car is tumbling. The second readout change
retains 60.5% and 60.2% of the intermediate speed, consistent with
the [tumble observations](20261217_225910_tumble_measurement.md).
The audited approach reads 190 just before contact and does not
tumble. Neither faster approach isolates the ordinary wall response.

## First contact without a tumble

For R21, use the brake on the bridge when the readout reaches
186 and accelerate again at 151 or below. Follow the right bend
until the narrowing is about 55 m ahead on the radar. At a
readout of 178 hold the accelerator and press left for 0.34 host
seconds. Release left and keep accelerating. There is no earlier
scrape on the bend.

| Native frame | Lap clock | Speed readout | Observation |
|---|---|---|---|
| 7400 | 93.82 s | 200 | Rear straddles the left stripe, low wall visible |
| 7404 | 93.89 s | 55 | Rear on the grass, foreground tree jumps left |
| 7409 | 93.96 s | 34 | Car rotates away from the wall towards the asphalt |

Use complete screen updates. In frames 7401 and 7406 the speed
has already changed while the upper screen still shows the previous
lap clock. The right edge of the nearest tree trunk at row 220
moves from roughly column 305 to 200 between frames 7400 and 7404.
The arch remains ahead. The car stays upright. There is another
contact further along the straight at frame 7493.

To check the location, align the white pixels in the recorded
radar with the owner's locally generated wall segments. Use the
default scale in `Overlay.cpp`, allowing for 480 rather than 400
display rows, and fit translation and rotation by minimising the
distance to the closest wall. The last approach and first reduced
speed views put the car within roughly twelve metres of the return,
with the nose aimed left across the grass. The median wall residual
is about one metre in both fits. A radar pixel spans about 2.7 m
horizontally. This locates the contact at the narrowing but cannot
identify the exact wall selected by the original.

The private 2.4 s comparison aligns frame 7401 with the recorded
engine correction at 71.300 s. The engine side projects the recorded
chase poses and local triangles without the dashboard or lighting.
Its readout goes from 190 to 53 to 27. Both games show abrupt
forward motion, severe slowing and rotation away from the barrier.
The differing entry speeds and camera response preclude claiming an
identical displacement. As on the sixth course, the observed effect
is present in the original. Retain the current driving rule.

## Engine regression

Replayed all three recorded overrides from the
[twelve-layout audit](20261217_202347_grass_boundaries.md)
on the integrated build. Its engine sources matched the merge at
`deed3b9`. All 1,201 forward third-course positions, 4,741 reverse
third-course positions and 4,081 reverse sixth-course positions
matched the corresponding audit and v0.9.0 recordings byte for
byte after dropping the leading wall-clock column. The three body
checks passed.

All 495 checks in the classic driving suite passed, including
invented wall junctions, barrier response and rough-ground handling.
The earlier audit covers both directions and checks overhead surfaces
at the tunnel. This follow-up changes documentation only.
