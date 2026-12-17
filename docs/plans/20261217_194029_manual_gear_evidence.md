# Manual transmission observations for #35

## Goal

Measure the original manual gear controls, dashboard feedback and
effects on speed and engine speed. Keep keyboard input and visible
output separate from inference about the underlying driving model.

## Method

Use the supplied copy on an isolated desktop with a separate fresh
profile for each trial. Compare an automatic and the corresponding
manual on the same track. Read the controls from the menu, then
test taps, sustained input, releases, gear limits and direction
changes at rest and in motion. Compare speed, rev display and sound
with and without shifting. Check acceleration against elapsed race
time and distinguish an observed peak from a repeatable limit.

## Checks and evidence

Use native captures, matching dashboard regions in independent
trials. Verify desktop isolation, exit and unchanged original files.
Retain trial identifiers and measured behaviour here. Keep the
captures and measurement scripts private. This plan covers evidence
gathering only.

## Initial control checks

The original offers key configuration outside the game. With a
fresh disposable copy, run SETUP, dismiss the opening picture, go
down one row and confirm. The supplied profile shows Left Alt for
upshift and Left Ctrl for downshift (setupE, native PNG 2). The
four arrows provide acceleration, braking and steering.

For the in-game check use the first circuit in the ordinary race
mode, the second car entry and the starting chase camera. The car
selection picture confirms the manual. Start native video before
confirming the car. Avoid taking stills in the race. Both capture
hotkeys use modifiers that also operate the manual gearbox. Frame
numbers below are zero based, at 70.007141 Hz. Identify gear and
speed from the segment patterns at the bottom right and track the
blue needle about the pivot in the existing HUD.

With the accelerator held across green, manualB shows successive
gears 1 through 6 at frames 809, 951, 1048, 1142, 1224 and 1301.
Each followed a separate Left Alt press. Left Ctrl selected 5, 4,
3 and 2 at frames 1377, 1442, 1510 and 1581. In manualC, the same
pedal input raised the needle while the window stayed at 0 through
green (799). The car stayed still until Left Alt selected first
gear (1334). The first nonzero displayed speed was at 1338. Holding
the shift key three seconds caused no second shift. First gear
remained selected up to the end of the run and held 60 km/h over
the last two seconds. This is a measured first-gear limit on one
entry. Read car parameters from the local generation.

## Limits, neutral and acceleration

* With no throttle, manualD showed zero gear and speed after two
  grid upshift taps and two more after green. With the accelerator
  held, one upshift selected first (1161). A downshift returned the
  lamp to 0 at 59 km/h (1439). Three further downshifts kept it at
  0. With the pedal still held the needle stayed high while the
  rolling car slowed to 22 km/h by frame 1744. The zero lamp is
  neutral, including while rolling.
* In manualF, six individual upshifts went from 0 to 6. The top
  lamp appeared at frame 1232 at 40 km/h. Five more upshifts
  kept it there. The speed was only 45 km/h at 1605. The first
  downshift selected fifth at frame 1650. The second selected
  fourth at 1721. There was no automatic kickdown.
* In manualE a 2.8 second hold from neutral selected first once
  (857). At full throttle the displayed speed held at 60 km/h
  until the upshift at 1365, then at 85 km/h until the upshift
  at 1579. Third reached 124 by 1741. A manualB downshift from
  third to second in the opposite direction at 117 km/h (1581)
  reduced the display to 85 by 1640.

The following samples are one-second intervals from first gear
engagement, using 70 frames per second. The first three seconds
fall on the same initial stretch. Comparisons beyond that point
can include traffic and wall contact.

| Private trial | First gear frame | 1 s | 2 s | 3 s | 4 s |
| --- | ---: | ---: | ---: | ---: | ---: |
| holdA, automatic | 804 | 15 | 31 | 54 | 84 |
| manualB, early shifts | 809 | 15 | 31 | 44 | 60 |
| manualC, first held | 1334 | 15 | 32 | 54 | 60 |
| manualE, first held | 857 | 15 | 32 | 56 | 60 |

These are displayed km/h. The first automatic upshift occurred
at 58 km/h in holdA. The early manual upshift in manualB occurred
at 33 km/h, interrupting the otherwise similar acceleration curve.
All the listed runs passed the process and isolation checks and
the source hashes were unchanged.

## Rev range and preparation for the solo comparison

The dial uses the same dark blue needle in neutral and in gear.
In native video divide vertical distances by 1.2 before measuring
the angle. Average the needle pixels between radii 9 and 70 in
the captured frame, about (542, 403). In manualC the idle angle
is about 23 degrees below horizontal left. The high neutral
reading is about 154 degrees above the same reference. This gives
roughly 177 degrees of travel. At first gear engagement the needle
remains high. It then falls to about 137 degrees of travel three
seconds after engagement, before rising again to the plateau.
Shifting early in manualB reduced travel to about 89 degrees
three seconds after engagement. These are visible angles of a
smoothed instrument. The recordings do not establish an exact
internal RPM per frame.

The private control trial soloA used SETUP on a fresh copy to bind
the shifts to Z and X. Its native setup PNG 0 confirms both rows.
This keeps screenshot modifiers separate from the shift keys for
a longer drive. Enter the first solo mode as a new run, confirm
the first circuit and choose the second entry in the car row.
The selection and the one-lap starting grid appear in the game's
PNGs 5 and 6. The grid shows zero speed and gear 0. No lap was
driven in this preparation trial. Both desktop and source checks
passed.

## Solo top speed

The topManualA and topAutoA trials repeated the solo setup on
independent fresh copies. Select the second and first entries
respectively, confirm the indicated speed on PNG 5 and drive one
lap with the accelerator held. Follow the road from the visible
radar and use the speed and needle to time manual upshifts. Check
the windows up to the last frame with race instruments, excluding
the end camera. Take the published ratings from each car's own
selection screen.

| Private trial | First observed gear 1 through 6, PNG numbers | Samples at the selection rating | Highest speed relative to that rating |
| --- | --- | ---: | --- |
| topManualA | 38, 70, 79, 94, 128, 177 | 63 of 417 | 1 km/h above, PNGs 297 and 298 |
| topAutoA | 36, 64, 72, 86, 121, 166 | 47 of 434 | Equal, including PNG 188 |

Both reached the displayed rating in sixth on the first tunnel
straight. The manual's steady reading there was 3 km/h higher.
The later one-unit excursion on the open section means that the
displayed rating alone is insufficient to identify an absolute
speed clamp. There is no evidence for a universal offset across
cars. The manual stayed in sixth even when its speed subsequently
dropped. The automatic selected fifth by PNG 311, then sixth again
by 376. The two drivers encountered different turns and contacts.
The observations establish achievable speeds on this route. They
do not establish a lap-time advantage. Both trials passed all
private desktop, process and source checks.

## Upshift across green

The final pair separates a held input from a completed tap. Both
use the manual and hold the accelerator before green. In manualG
hold Left Alt about two seconds before green until roughly two
seconds after it. Gear and speed are zero at green (frame 800)
and both are one on the next update (804). No second shift occurs
until a new press (1020). After returning to first and braking to
a complete stop the lamp returns to 0 at frame 1420 without a
further gear command.

In manualH, tap and release Left Alt three times before green.
The instrument still shows 0 at green (800) and remains in 0 until
the fresh press that selects first at frame 925. Both runs passed
all four guards. A gear request held into the first live update
is therefore eligible once. Completed countdown taps do not queue
up for the start.
