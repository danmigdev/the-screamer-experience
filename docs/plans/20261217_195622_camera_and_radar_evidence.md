# Race views and radar measurements for #39

## Goal

Check the original view keys, transitions, bumper placement,
radar cycle and persistence. Separate visible behaviour from
implementation choices for the modern cockpit and temporal history.

## Method

Use the supplied copy on an isolated private desktop. Begin on a
fresh profile. Observe the stationary grid with a fixed car, track
and starting position. Record native video before the first change.
Compare road landmarks across all views and measure the time between
the first changed frame and the stable destination. Try a second key
inside that interval. Compare the radar boundary, player marker
and distances to the same road edges through a complete cycle.
Use repeated presses and a long hold to distinguish tap behaviour.

## Checks and evidence

Check a subsequent launch with the prior profile copied opaquely
and an independent fresh profile. Test pause and retry separately.
Retain only trial references, measured quantities and limits of
the observations here. Verify source hashes, process exit and the
private desktop guards. Keep all original captures private.

## Results

Ten independent launches (private trials viewA through viewJ) used
the first circuit, first automatic car and a stationary grid. A through
G used the time trial. H through J used the normal race with opponents.
Each run verified the private desktop, closed the process and desktop,
and checked the supplied source hashes. Only on-screen output and
ordinary keys were used. No original save contents were inspected.

### Views

F1 removes the car from view while retaining the external instruments.
F2 adds the dashboard. F3 is the initial near chase and F4 the far chase.
The player's body disappears at the start of the inward glide. The
dashboard appears on arrival (viewA, frames 1064 and 1194). The F1 and F2
road pictures coincide after translating the F1 road up 89 logical rows.
All pixels in the F1 rectangle [155,455) x [261,303) matched in both
viewA and the independent viewH and viewJ pair. F1 to F2 took a single
visible change in viewG.

The table gives intervals from the first changed frame to the stationary
destination on the native video at 70.007 Hz. The comparison sampled a
road and car patch outside the clock and lights at 640 by 400, removing
the extra scanlines in the 480-line capture. Endpoints can vary by a
rendered frame. The interval spans duplicated video frames too.

| From | To | Private trials | Intervals in frames | Approximate seconds |
|---|---|---|---|---|
| Near | F1 | A, C, G | 117, 117, 118 | 1.68 |
| Far | F1 | D, F | 130, 130 | 1.86 |
| Far | F2 | A, C | 130, 129 | 1.85 |
| F1 | Far | A, C, F | 136, 136, 136 | 1.94 |
| F2 | Far | G | 140 | 2.00 |
| F1 | Near | D | 134 | 1.91 |
| F2 | Near | A | 138 | 1.97 |
| Near | Far | B, D, E | 89, 90, 89 | 1.28 |
| Far | Near | F | 91 | 1.30 |

For example viewA changed at frame 573 and reached F1 at 690,
then went from 818 to 954, 1064 to 1194 and 1307 to 1445. The road
patch alone cannot identify the exact time the input lock ends.
An F1 press inside the near to far glide was discarded in B and D.
An F4 press inside the near to F1 glide was discarded in G.
M still worked during the near to far transition in E.

### Bumper geometry

Use the established classic projection, horizontal centre 320,
axis row 260, focal length 256 and the chase eye setback.
The straight lane markings converge on the road horizon in F1.
Fit a level eye on the car centre line. The near and far captures
give independent estimates using the left opponent's rear tyre
contact at about (130,241) and (143,253) respectively. Project
the rays through those pixels onto the grid plane and reproject
the points to the same contact in F1 at about (62,281).
The inferred height is 1.17 and 1.18 m, with a setback of 0.45
and 0.57 m from the car reference. A second check on the car ahead
at (344,241) and (342,253) predicts (352,281) in F1, within one
pixel of the observed contact. The road-plane assumption,
tyre shadows and whole pixels limit precision. The established
look height of 300/256 m, zero chase distance and tilt, and the
existing eye setback of 128/256 m fit those observations.

### Radar and persistence

M cycles through the default zoom, twice and three times that
scale, then off and back to the default. In viewB, the separation
of the two white walls on row 258 was 10, 19, 28 pixels, absent,
then 10 again. On row 337 it was 13, 25, 37, absent, then 13.
All visible levels had the same 70 player-marker pixels in the
same area. Off also removed the dark window. A 1.7 s hold from
off advanced one step. The same cycle worked in F1 in viewG,
and off stayed off after changes to F2 and F4.

In viewE, P suspended the race at far and second zoom. Pressing
F1 and M there left both settings unchanged on return. A retry
retained both. Leaving to the main menu and using that opaque
profile in new launches restored both in a time trial (F) and
a normal race (I). A fresh profile started near at the default
zoom (A, B, D, E, G, H and J). Abrupt emulator termination during
the race in B left the defaults on restart in C. The original
offers no manual reset key. Handling a remaster reset, the 3D
cockpit and temporal history are engine decisions.
