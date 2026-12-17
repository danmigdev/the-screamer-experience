# Original collision effects for #181

## Goal and method

Check whether the original shows visible sparks on wall and
roadside object contacts. Review existing private footage from
the [measurement workflow](../MEASURING_THE_ORIGINAL.md).
Identify contacts by picture, sound and speed changes. Compare
the last approach frame, first visible effect and last visible
effect in native video, accounting for repeated frames.
Record camera motion, effect position, duration and any
uncertainty due to occlusion or clipping.

## Checks and boundaries

Compare multiple contacts and control frames. Separate debris,
reflections and smoke from isolated bright particles. Read only
existing private captures. No new game process or desktop
capture is needed. Keep all pictures and analysis tooling local.
This plan records observations for a separate engine change.

## Setup

The [object trials](20261217_133205_original_prop_observations.md)
provide separate sound markers for a loose object and a solid
barrier. Reuse the private normal races and the first cone trial.
All five recordings are from the high resolution original under
DOSBox 0.74-3, 640 by 480, no skipped frames. The normal races
use fixed 110000 cycles and the cone trial uses maximum cycles.
All start in the near chase view on the dry first forward circuit.
The ordinary full-detail control turns right shortly after green
with the accelerator held. Compare the same approach on the two
lower detail settings. The complete race also includes fast turns
into the barriers on both sides.

The native video streams have continuous zero-based packet times
at 70.007141 frames per second. Inspect consecutive pictures in
each inclusive window below. Count an exact repeat of the previous
picture once. Use the existing audio correlation for sound member
30 on a loose object and member 67 on a wall. Read the dashboard
on the frames before and after the impact response. Speed is
displayed km/h. A pair of sounds within a run can indicate repeated
hits and cannot establish continuous pressure between them.

## What is visible

| Private trial | Video frames | Distinct consecutive pictures | Barrier sound frame | Displayed speeds | Contact |
|---|---|---|---|---|---|
| norm05 | 399 to 516 | 39 | 455.0 | 44 to 5 | Right rail, full detail |
| low01 | 395 to 496 | 40 | 440.1 | 45 to 6 | Right rail, low detail |
| med01 | 409 to 513 | 35 | 456.1 | 44 to 6 | Right rail, medium detail |
| full01 | 400 to 507 | 39 | 454.0 | 44 to 8 | Right rail, full detail |
| full01 | 1290 to 1439 | 57 | 1301.0 and 1382.2 | 197 to 174, 192 to 158 | Two glancing left contacts |
| full01 | 2630 to 2705 | 32 | 2642.3 | 317 to 198 to 123 | Right striped wall |
| full01 | 3740 to 3835 | 33 | 3758.1 and 3769.3 | 339 to 220 to 166 to 128 | Right striped wall |
| full01 | 6160 to 6240 | 27 | 6175.3, 6180.2 and 6187.2 | 329 to 268 to 220 to 202 | Sliding against the right wall |
| cone1 | 1022 to 1177 | 109 | 1077.5 | 228 to 119 | Two loose cones then the right wall |

No separate burst of sparks or trail of bright streaks could be
identified in these sequences. The full01 left contacts are about
1.16 seconds apart. The car moves away from the wall between
them. The later repeated right strikes are closer together and
occur while the car slides. The barrier, car, instruments and
tyre smoke can obscure the point where they meet.

As a colour check use native RGB with origin at the top left.
Inspect x from 156 through 305 on the left or 342 through 472
on the right and y from 275 through 454. Across 992 video frames
in the table, including 411 distinct consecutive pictures, no
pixel in those regions met all three screening conditions of
red at least 225, green at least 145 and blue at most 95.
These are analysis thresholds for bright yellow or orange.
White sparks would escape that filter, so inspect the bright
regions visually as well. In a separate tunnel sample, full01
4429 to 4515, the filter also detects the yellow rail and light
on the car. Their positions track surfaces in the picture.

In full01 at 3763 and 3768 round white puffs are visible low
behind the rear tyres. At x314 through 413 and y418 through
450, pixels with all three channels above 167 first appear
at 3763 and fall below that threshold at 3773. The bright
phase lasts about 0.14 s. A dim haze remains. In the later
slide, the same region is already bright at 6168, before the
first of the three wall sounds. No distinct particle onset at
the wall can be timed from those puffs.

In norm05 the board sound occurs at 413.0, roughly 0.60 s
before the rail cue. In cone1 the two cone sounds at 1035.5
and 1042.5 precede the wall sound by about 0.60 and 0.50 s.
The visible effects are the board tipping and the cones flying
and rotating. Inspect the external replay in full01 at 9200
to 9300 and 9978 to 10108 to check the rail and the two left
contacts from moving cameras. Neither view resolves a streak
or a bright burst at the barrier.

## Interpretation and limits

The original gives useful reference speeds, impact timing,
body movement and smoke. The observed spark count is zero
in these windows, so there is no measured spark lifetime or
speed threshold to copy. A visible burst and scrape trail
requested for #181 are a presentation choice for the modern
renderer. Use the same contacts for comparison and keep the
driving response independent of emission.

These recordings do not establish an absence of effects in
all views or conditions. In particular there is no matched
cockpit or wet run here. The five prior sessions recorded
successful private desktop verification, process exit and
desktop closure with unchanged source hashes. This review
used only the existing records and CPU decoding.
