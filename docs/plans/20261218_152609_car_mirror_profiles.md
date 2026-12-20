# Mirror profile measurements for the remaining cars

## Scope and design

Use the common Tiger-stage mirror fitter, measuring one model per private
run. Each model needs its own design in proportion to its glazing and
its own paint reference, opaque attachment and optical target. Keep the
body model and the camera unchanged. Measure rear visibility through
real glazing. For a centred driver with no backlight, fit both exterior
mirrors symmetrically and keep any camera proposal separate.

| Issue | Model | Local run under work |
|---|---|---|
| #23 | Hammer | 23_hammer/20261218_152609 |
| #24 | Rising Sun | 24_rising/20261218_152609 |
| #25 | Panther | 25_panther/20261218_152609 |
| #26 | Yankee | 26_yankee/20261218_152609 |
| #27 | Bullet | 27_bullet/20261218_152609 |

## Checks

Confirm the owner's model, glazing, pivot and cockpit identity before
fitting. Record SHA-256 for the input receipts and private dependencies.
Keep optical and scene coverage separate. Check mode-specific plate
outlines, reflected rays, driver sightlines, closed accessory surfaces,
and unchanged contacts, buffers, atlas and other models. Keep failures
and limitations visible for the final native and visual review.

## Styling

Period car photographs and the owner's actual CPU views inform only
the silhouettes. All dimensions below are fitted from the individual car.

- Hammer uses a narrow, deep pod with a slim taper and tall support,
  following the [wedge proportions](https://auto.ru/cars/used/sale/bugatti/eb_110/1129985152-a053814a/).
- Rising Sun uses a rounder case with a swept end and a tight foot,
  echoing the [low door pods](https://www.audrainautomuseum.org/collecting-moving-forward-exhibition/1990-acura-nsx).
- Panther uses the [compact oval shape](https://www.motorious.com/articles/handpicked/1992-porsche-964-turbo/)
  on a raised neck that clears its projecting rear haunches.
- Yankee uses a broad, angular blade with a wide painted return,
  like the [period door mount](https://www.mecum.com/lots/384464/1993-chevrolet-corvette-convertible/).
- Bullet uses compact raised individual reflectors on the shoulders,
  guided by the [period prototype](https://cdn-3.motorsport.com/static/img/amp/400000/440000/444000/444400/444467/s6_22629/lemans-24-hours-of-le-mans-1991-31-team-sauber-mercedes-mercedes-benz-c11-fritz-kreutzpoin.jpg).

## Measured sightlines

The first private native frames showed a pillar across the Hammer and
Bullet reflectors, clipped central plates and large bands of vehicle
body in several central views. Compare the frozen lineup3 pilot against
that first snapshot. The final CPU checks use each generated cockpit
with its normal eye, 58-degree vertical FOV and 1920 × 1080 viewport.
The driver-side samples include opaque body, accessories, cabin and
steering wheel. The shifted samples cover independent lateral, vertical
and longitudinal changes of 45, 35 and 35 mm on either side of neutral.

| Model | Side plate visible | Lowest of seven head poses | Side rays clear of rear body | Backlight area covered | Centre plate rays clear of body, cabin and driver |
|---|---:|---:|---:|---:|---:|
| Tiger | 100% | 100% | 93.2% | 40.7% | 100% |
| Hammer | 97.3% | 74.0% | 95.9% | 40.5% | 81.8% |
| Rising Sun | 98.5% | 87.7% | 87.7% | 16.8% | 71.9% |
| Panther | 86.9% | 50.8% | 77.0% | 12.9% | 81.8% |
| Yankee | 95.9% | 82.2% | 91.8% | 12.3% | 100% |
| Bullet, left | 100% | 72.6% | 94.5% | No backlight | No plate |
| Bullet, right | 100% | 100% | 94.5% | No backlight | No plate |

Use the full-resolution screenshots to judge whether the remaining
quarter-light overlap on the Panther is acceptable. The other passenger
mirrors are outside the normal driver's field. All five centre plates
fit on screen and all 121 sampled points per plate were directly visible.
The Rising Sun's narrower plate and lower aim show the opening below its
real rear wing. The Panther's aperture and the Yankee's very shallow
backlight limit how much of the rear glass fits a small, flat mirror.
These are samples. They establish neither full window coverage nor the
appearance of traffic in the engine. A centred single-seat canopy without
rear glass uses two shoulder mirrors. Keep the optional camera study
separate until the maintainer decides.

## Integrity and impacts

Each private run has a `fleet3` folder with the input hashes, its own
standalone candidate, measurements and comparison views. Each upgrade
passed the checks for closed, consistently wound parts, both real
reflectors, retained geometry buffers and contacts, stable input hashes
and a second application writing nothing. All five two-paint models use
tiles already present in both the body and its paint replacement table.

The combined private scene had SHA-256
`b81529c3b8f26197b8d6612c0bfc63ab4f5bff69fc4f30c20adc7e777c3462bb`.
The native unit probe from `cars/21-breakaway` at base `0f1de5e` used
the same Damage.cpp and Damage.h as `cars/19-combined-paints` at base
`53b030c` after line-ending normalization. Its executable had SHA-256
`9eb1cbad0fcbe8499e7fb05bd32012900e62385dd0b827a21ca7cb70954edf96`.
Each run keeps an `impact` folder and `impact.txt`. The Shadow comparison
is in `work/21_shadow/20261218_155308`.

All fourteen targeted impacts passed. The driver-left trial used the
classic mirror-only queue. The driver-right trial used ordinary damage.
Each side received the same event twice. Each of the six fitted cars
lost only that side's 830 attached vertices, including 41 reflective
vertices. Its single debris mesh had 1,312 triangles, including 40
reflective triangles. The equivalent Shadow counts were 1,086 vertices,
49 reflective vertices, 1,776 triangles and 48 reflective triangles.
The other side and an untouched second instance stayed intact. Only
tagged vertices were hidden in the body and glazing ray ranges, all
three corners together, and repair restored both sides. Classic damage
level stayed zero. These tests do not measure glass fracture or impact
frequency. Whole-body open edge counts before tessellation were zero
on the six fitted cars and 3,809 on the Shadow. Keep the latter finding
for the independent body audit.

## Shadow edge audit

The private comparison in `work/21_shadow/20261218_155308` reproduces
the native Damage.cpp MeasureEdges statistic. Count unordered nonzero
edges on exact float32 position bits across all opaque and glass faces.
The mirror comparison uses the full set of unmatched endpoints, plus
the visible assemblies isolated by tag 6.

| Private input | Body revision | Edges used once | Total length | Edges used more than twice |
|---|---:|---:|---:|---:|
| Generated v47 | -5 | 5,422 | 203.80 m | 5,237 |
| v47 plus chosen C mirrors | -6 | 5,422 | 203.80 m | 5,237 |
| Generated body53 | -7 | 3,809 | 170.64 m | 3,996 |
| Frozen lineup3 | -8 | 3,809 | 170.64 m | 3,996 |

Both versions preserve every unmatched endpoint when the exterior
mirrors are appended. Both isolated pairs have zero edges used once
or more than twice. The revised wheel openings retessellate the body
and its liners. Only 18 unmatched edges have identical endpoints across
the two unmirrored revisions. Of the 3,809 newer findings, 3,103 are
on untextured matte surfaces and 19 on glazing.

To distinguish an exact edge count from missing visible surface, sample
10%, 30%, 50%, 70% and 90% of each unmatched edge and find the nearest
other segment, including longer edges where the mesh has a T-junction.
On the earlier body, 5,420 of 5,422 have a neighbouring segment within
0.1 mm at all five stations. On the newer body 3,806 of 3,809 meet
that diagnostic distance, with another two within 1 mm. The long
outlier is the driver's lower side-window seam in both generations.
The nearest other edge can be about 12 mm away there. A separate
probe checked the actual surfaces through a 50 mm strip centred on
the seam. All 4,845 rays per revision met a near-side panel or pane
from five directions. Six per revision needed a longer ray to meet
the inclined surface. No new through gap was detected by these samples.

Preserve all native warnings and exact thresholds. The data support
separating the old shell and glazing topology from the mirror change.
Do not weld, fill or remove the glazing to reduce the count. Retain
the independent full-sphere and native visibility checks, including
attention to the left window, before acceptance.

## Open checks

Keep the full-sphere comparisons, classification of all flagged regions,
native contact traces, head movement, daytime and night driving, fallback
rendering and rotation videos in the shared integration review. The
maintainer must judge each model's shape, remaining obstructions and
partial backlight coverage. The recipe and final generation checks are
handled separately. No release is part of this step.
