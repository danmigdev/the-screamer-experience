# Audit grass and driving boundaries in both directions (#183)

## Goal and prior observations

A player sometimes appears to strike something on the grass while a
visible gap remains to the wall. The layout and precise cause are
unknown. The [ledge audit](https://github.com/danmigdev/the-screamer-experience/issues/185)
found opponent wheels outside one driving boundary after contact.
That observation alone cannot explain a solo player's impact.

## Method

Use the local twelve-layout installation with the released driving
rules in isolated CPU tests. Start with a classic solo run. Exercise
both shoulders in each direction and repeat suspected locations with
different approach angles and speeds. Relate the swept footprint and
contact segments to the visible faces and their elevation. Separate
wall contact, rough-ground drag, suspension movement, course objects
and opponents. Compare cockpit, chase and raised views from recorded
geometry when possible.

Do not change driving rules or physical boundaries on the strength
of these measurements. Any such change needs confirmation from the
original game at the same spot.

## Evidence

Keep all source data, traces, command lines and images in private
scratch storage. Record coverage and limitations for each side of
each route, including negative results. Report reproducible failures
with their controls, timing, position, cause and regression method.

## Solo laps

All twelve classic laps finished and passed the body check. With
autopilot there were five wall hits. A private CPU observer linked
to the engine matched the first 7,201 position rows on each of the
two affected layouts after excluding wall time. It recorded the
proposed footprint, the course line correction and the separate
drawn wall query at each physics step.

On reverse circuit 2 at 46.400 s and 2,070.5 m, all four wheels
were on rough ground and the front left corner struck the sloping
wall. Speed fell from 46.1 to 42.1 m/s. On reverse circuit 6 the
front right corner brushed the wall at 55.883, 57.000, 58.167 and
59.450 s, between 2,175 and 2,323 m on asphalt. All five points
matched opaque triangles within 0.1 mm at car height. There was no
course line correction. The rectangular footprint can touch before
the curved body or tyres reach the wall. A visible gap to a wheel
alone does not establish a phantom barrier.

## Both shoulders

Sample the path every eight metres and start a fresh classic model
on each side. Approach the shoulder with full throttle and no steering
at 14 and 34 m/s. Use two degrees to follow the edge, eight degrees for
a shallow crossing and 38 degrees for a steep crossing. Stop at first
contact, 70 m or 240 physics ticks. Reject first-tick hits because
the initial footprint may already touch a barrier. These short runs
use the installed surface, car footprint and wall queries. They do
not simulate a whole approach from the grid.

Each cell gives **usable runs / runs reaching rough ground / hits on
the intended side**. The last two counts can overlap. Sides are the
driver's left and right in the direction of travel.

| Circuit | Left | Right | Findings |
| --- | ---: | ---: | --- |
| 1 forward | 1460 / 148 / 1015 | 1464 / 306 / 1411 | No isolated rough-ground barrier |
| 1 reverse | 1469 / 308 / 1330 | 1457 / 120 / 1071 | Same |
| 2 forward | 2352 / 1278 / 1818 | 2346 / 1234 / 1551 | Early line contact on a bank |
| 2 reverse | 2350 / 1270 / 1564 | 2349 / 1313 / 1868 | Sloping wall on solo lap |
| 3 forward | 2231 / 656 / 1615 | 2213 / 866 / 1833 | Abrupt correction across the verge |
| 3 reverse | 2214 / 931 / 1716 | 2255 / 700 / 1520 | Abrupt correction along the road |
| 4 forward | 2335 / 128 / 1687 | 2323 / 302 / 2009 | No isolated rough-ground barrier |
| 4 reverse | 2261 / 308 / 1861 | 2252 / 180 / 1704 | Same |
| 5 forward | 4854 / 0 / 4410 | 4829 / 0 / 4027 | No rough polygons, low barriers |
| 5 reverse | 4765 / 0 / 3914 | 4782 / 0 / 4291 | Same |
| 6 forward | 2934 / 2046 / 2139 | 2925 / 1563 / 1920 | Early line contact on a bank |
| 6 reverse | 2924 / 1513 / 1939 | 2764 / 2012 / 1937 | Abrupt correction at tunnel exit |

Of 65,136 starts, 64,108 survived the first tick. The sample includes
bends, banked roads, building gaps, height changes and covered sections.
For 5,345 intended-side hits another surface was above the car. None
of the individually reproduced hits required contact with that higher
surface. Bridge spans were not identified separately from other covers.
The spacing leaves short stretches between samples. These are spot
checks with one car, without opponents, collisions with props or a
test of every possible heading.

## Separating grass from a barrier

Of 17,182 runs with a rough wheel, 4,244 ended without any wall hit.
In the other 12,938 a drawn wall was reachable by expanding the
proposed footprint by at most 0.68 m along both local axes. This
search margin differs from the physical distance to a tyre. The actual
line correction can precede drawn contact. For example, on circuit 2
at 1,076.0 m and 27.217 s the left front probe triggered a line
correction on grass with a 0.34 m margin. On circuit 6 at 936.0 m
and 25.700 s the left probe did so with a 0.31 m margin on a banked
rough shoulder. Both had visible walls. Neither needed a kerb, a
suspension impact, another car or a roadside object to trigger the
wall response.

### Boundaries without a drawn wall hit

A 2D boundary can represent a visible low barrier. Among the 4,216
smooth-ground hits for which even a one metre expansion missed the
drawn collision mesh, all were on circuits 3 and 5. A separate
triangle search at the projected line, 0.32 m above the local road
plane, found a nearby opaque upright or sloping face in every case
within 0.64 m. Raised views show the low divider between buildings
on circuit 3 and the low roadside barriers on circuit 5. Examples
from the grid are circuit 3 at 2,520.1 m, circuit 5 at 3,723.9 m
and reverse circuit 5 at 192.4 m. No deliberately invisible barrier
was established. Intent cannot be inferred solely from the presence
of a course line.

## Reproducible large corrections

Use the first car in the first slot, solo classic, one lap, difficulty
B, a six-second countdown and 60 Hz simulation. Follow autopilot until
the listed number of completed 50 Hz steps, counting from the start
of the countdown. For the reverse cases apply its brake as a held
key, matching the engine input script. From the override onwards use
full throttle and no brake. Hold full steering on the indicated side
for the listed number of steps and then centre it. Time is relative
to green and distance is measured after the correction.

| Route and side | Steps before override | Hold | Time | Distance | Speed before and after | Correction |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| 3 forward right | 848 | 12 | 12.567 s | 367.18 m | 59.03 to 41.02 m/s | 4.476 m |
| 3 reverse left | 3790 | 12 | 71.300 s | 2,667.31 m | 43.74 to 12.31 m/s | 3.908 m |
| 6 reverse left | 3268 | 7 | 60.850 s | 2,396.38 m | 49.19 to 5.85 m/s | 3.343 m |

* [#201](https://github.com/danmigdev/the-screamer-experience/issues/201)
  covers the forward case. All wheels were on rough ground one step
  before the hit. When the front right corner leaves the grass the
  selected line is approximately four metres inboard of the visible
  wall. Resolving to that line moves the car across the whole verge.
  Starting the override four ticks earlier produced a 4.286 m
  correction at 58.69 m/s.
* [#202](https://github.com/danmigdev/the-screamer-experience/issues/202)
  covers the reverse cases. At the end of the grass and at the tunnel
  exit a short adjoining segment has the nearest midpoint. Its extended
  line causes a jump along the road even though the closest finite
  segment is only 0.70 m and 0.09 m away respectively. The drawn wall
  also participates. Using the autopilot's analogue brake and different
  overrides reproduced the same mechanism at 33.13 and 39.05 m/s.

Private input scripts reproduced all 10,023 position rows in the
unmodified engine after excluding wall time. The retained CPU
comparisons show the recorded driver's eye, chase and a raised view
before and after each response. They use the actual road and car
meshes with simplified shading, omit the dashboard and hide overhead
geometry in the raised view. No GPU capture was taken.

Two invented cases in `TestBoundaryCorrections` reproduce the solver
behaviour without game data. All 345 classic checks passed, including
real barrier response and rough-ground handling. The original game's
behaviour at these specific points remains unverified. Keep both
follow-ups open for that comparison before changing the solver or
declaring either behaviour a mismatch with the original.
