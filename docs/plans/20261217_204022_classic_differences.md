# Measure the remaining driving differences (#65)

## Goal and method

Revisit the timing gap on later laps, crash tumble, two-corner wall contact and chase projection identified in the [classic measurements](20261202_213634_s1_classic_driving_model.md). Separate observations on the original from existing design rules and their tests. Measure two successive crossings of a common line after launch. Compare the start and end of body rotation after a hard impact and separate an immediate bounce from a slide along the wall. Use the same car and view at a fixed road point for projection. Keep the original program and saves opaque.

## Checks

Reproduce the original and the engine with matched input where possible. Record any cases where the original is unavailable or the events cannot be aligned. Keep comparisons and source material private. Preserve ordinary trace hashes unless the measured result warrants a change. Obtain explicit acceptance for differences left open.

## Evidence audit for #65 and #34

The [historical driving comparison](20261202_213634_s1_classic_driving_model.md)
used a steering controller with feedback. It compared runs with different
grid positions and traffic. Sharing a steering policy does not guarantee
the same series of key presses. Small heading differences alter the next
wall contact. The [contact follow-up](20261203_140729_s1_classic_c7_contacts.md)
checked the remaster's visible body and suspension. Its recordings cannot
establish the original's crash timing or which corner determines a push.

For an independent check, use existing private native videos only. Follow
the [observation guide](../MEASURING_THE_ORIGINAL.md) and count all recorded
frames, including duplicates. Find the first change of lap numeral, the
first finish banner, the first visible zero on the countdown and the first
expiry banner. Check the original grid and the road in the same pictures.
Distinguish a stationary timeout from one while moving.

For CPU regression, exercise simultaneous front and rear contact on
different faces of an invented wall, then mirror the setup. Compare a
stepped car with the same free-running car. Check the clock's interval
with less than one displayed second remaining and verify the existing
rolling timeout input with the brake released. Quantify projection
separately by projecting reference rays through the current camera.
No driving rules change in this audit.

## What the pictures show

These are existing private captures of the supplied high-resolution game
under DOSBox 0.74-3. Use native 640 × 480 pictures with zero frame skip.
The AVI clock is 70.007141 Hz. Frames start at zero. A visible update
often spans several frames. Allow an update of uncertainty at each end.
All the runs below used fixed 110000 cycles except the four stationary
championship trials, which used maximum cycles.

### Later laps

Use the [normal race from #132](20261217_133205_original_prop_observations.md),
private trial `full01`, first forward circuit, default automatic and chase
view, with rivals. Hold Up and steer from the radar. In AVI 0 match the
foreground pixels of the lap numeral at x 16–48, y 26–87 against PNGs 870
and 1100. For the finish use the common bright ink of the position banner
in PNGs 1250 through 1290 at intervals of ten, x 137–507 and y 214–275.

| First visible event | Frame | Interval since prior event |
|---|---:|---:|
| Second lap | 3529 | |
| Third lap | 5941 | 34.454 s |
| Finish | 8289 | 33.539 s |

These are original laps under feedback steering. The old c6 comparison
gave gaps of 0.89 and 2.64 seconds on the later laps. The c7 follow-up
already changed the sign of one gap for the same controller. Treating the
issue's estimate as a constant speed error would be misleading. A timed
sequence of the same key edges, with matched traffic and starting slot,
is still needed before drawing a conclusion about the current model.

### Stationary and moving expiry

Start a fresh championship on the first circuit with the default automatic.
Leave the controls untouched. Match the zero digit at x 304–332, y 38–97,
the expiry line at x 183–456, y 215–273 and the retry heading at
x 148–479, y 123–183. Use the bright foreground of PNGs 6 and 8 of the
first trial. The digital speed patch stayed identical to the stopped
reference until expiry in all four trials.

| Private trial | First displayed zero | Expiry banner | Retry |
|---|---:|---:|---:|
| `timeout` | 134 | 203 | 555 |
| `timeoutno` | 171 | 241 | 613 |
| `timeoutno2` | 137 | 207 | 580 |
| `timeoutno3` | 134 | 203 | 577 |

The clock shows zero for 69 or 70 frames before the banner. This
agrees with truncating positive fractions in the HUD. The visible
banner-to-retry interval spans 352 to 374 frames. The earlier
[race end study](20261204_030633_s1_front_inc5a_lights_end_playagain.md)
also distinguishes the end hold and the transition to the retry menu.

Two [special mode trials](20261217_131930_special_mode_observations.md)
show expiry in motion. The first is slalom on the first circuit and
the second is cone collection on the second. Use the final uninterrupted
zero before expiry. Earlier zeros in slalom can be followed by a gate
award. The driver held Up and steered from the radar with Left and Right.
It issued no brake key and kept Up held beyond the first stopped picture
in both trials. The private control logs still include 23 and 27 stopped
screenshots respectively. Match the digits of the panel speed window
on each frame by reading the seven illuminated segments.

| Private AVI 0 | Zero | First speed decrease after the final peak | First stopped frame | Expiry banner |
|---|---:|---:|---:|---:|
| `lap_s1easy` | 3045 | 3113 | 3286 | 3290 |
| `lap_c2aim` | 3895 | 3963 | 4138 | 4142 |

| Panel speed in km/h | At zero | +70 frames | +90 | +144 | +216 |
|---|---:|---:|---:|---:|---:|
| Slalom | 230 | 251 | 231 | 145 | 38 |
| Cones | 336 | 249 | 231 | 155 | 45 |

The cone run has a separate abrupt loss before the last peak.
From frame +70 the readings only decrease or hold. Neither run
loses more than six displayed units in one update during this interval.
The cars reach rest about 2.45 seconds later. Each banner follows the
first stopped reading by four frames.

A separate CPU probe started the two invented cars of the driving tests
on level ground at panel speed 250. At 50 Hz with Up held, the existing
`ClassicTimeOutInput` still gave 211 and 208 after 2.44 seconds. The
corresponding stopped times were 48.34 and 46.66 seconds. Applying
`ClassicRaceOverInput` from the start of that interval gave 19 and 1
at 2.44 seconds and stopped times of 2.66 and 2.46 seconds.
The observed special modes support active deceleration, with a profile
close to a held brake. The precise control law, steering availability
and transfer to ordinary races remain open. No regression assertion
requires retaining the coast-only behaviour.

### Chase projection

Use the stationary time trial in the first circuit's start slot from
the #39 study. In private `viewA`, PNG 7 is near chase, 5 far and 4
bumper. On the right of the road follow the edge between the black
billboard and its light end post. It is vertical in the bumper view.
On each indicated native scanline find the largest increase in mean
RGB between neighbouring columns and use the midpoint of that pixel
pair. Fit x as a linear function of row by least squares. The same
edge coordinates repeat in `viewC`, `viewD`, `viewF` and `viewG`.

| View | Columns | Rows | Observed dx/dy | RMS error in px | Shifted prediction | Tilted prediction |
|---|---|---|---:|---:|---:|---:|
| Near | 570–604 | 155–248 | −0.1653 | 0.33 | −0.1577 | +0.0371 |
| Far | 560–583 | 184–238 | −0.0991 | 0.29 | −0.1010 | +0.0883 |
| Bumper | 610–637 | 207–255 | 0 | 0 | 0 | +0.2324 |

To reproduce the predictions, take the fitted midpoint and draw a line
to the vertical vanishing point. In native pixels that point has x 320
and y `1.2 × (c + 256 / tan(pitch))`. The vertical scale converts the
400-line reference to the 480-line capture. For the shifted model use
c = 260 and downward pitch 10.8°, 7.2° or 0° respectively. For zero pitch
the line is vertical. For the current symmetric projection use c = 200
and subtract `atan(60 / 256)` from the pitch. The observation favours
the shifted plane under the assumed chase geometry and level grid.
This tests one physical edge. It does not uniquely calibrate the camera.

The issue wording reverses the distinction. The current remaster builds
a centred perspective and rotates its view upward. On the CPU, snap
the near and far camera over a level synthetic car, apply
`ClassicChaseCamera::ToEngine` and use the same symmetric perspective
as the renderer. Cast each reference ray through the shifted plane,
placing a point 20 metres along the original axis with offsets
`20 × (column − 320) / 256` right and `20 × (260 − row) / 256` up.
Both chase views gave the following logical coordinates.

| Reference row | Projected row | Column of left reference edge | Column of right reference edge |
|---:|---:|---:|---:|
| 0 | 38.45 | 54.52 | 585.48 |
| 200 | 200.00 | 8.44 | 631.56 |
| 260 | 260.00 | −8.67 | 648.67 |
| 400 | 429.40 | −56.99 | 696.99 |

The optical axis remains at 65 percent of the height in 4:3, 16:10
and 16:9. The discrepancy at the edges needs a rendering decision.
Changing only the projection of the main pass would leave other camera
consumers out of sync.

## Automated coverage and remaining decisions

`tools/test_classic_driving.bat` passed 357 checks on the #65 branch.
Fourteen additional assertions cover independent speed-lock samples,
slide thresholds for two nonzero factors in both directions, the last
second of the clock and simultaneous wall contacts. The negative
slide-factor fixture now reaches the zone check. Its old input failed
earlier on missing wheel anchors.

| Area | Synthetic evidence | Original evidence or outstanding check |
|---|---|---|
| Steering and symmetry | At 50 Hz a held key reaches 63 percent in 0.20 s and 95 percent in 0.58 s. Lock is 18°, 9.5° and 1° at rest, quarter speed and top speed. Mirrored inputs give zero position and angle differences. | The [model notes](20261202_204005_s1_original_driving_model.md) record the symmetric-turn decision and the endpoint angles. Retain the symmetry. |
| Slide onset | Full-stick onset brackets of ±3 percent around 45.32 and 32.81 m/s on invented stretches, identical both ways. Zero-factor stretches remain stable. | These are constructed curves. No new matched measurement of individual original bends was made. |
| Camera and launch | A yaw step leaves 0.3685 of the error after ten ticks. Steady turn lag is 0.1905 s. Start hold and launch checks pass. | The #39 pictures measure view changes and the #170 grid study compares early, late and released throttle. A view change is a different event from steering lag. |
| Wall contact | On a straight face adjoining a bevel, front and rear contacts give masks 5 and 10 on opposite sides. The deeper push moves the car 0.5672 m sideways with zero longitudinal component. Combining axes would add −0.0402 or +0.0374 m along the road. Both bevel orders pass. | The reviewed pictures do not distinguish simultaneous corner contacts. A glancing scrape alone cannot separate the two rules. |
| Tumble | A synthetic hard impact turns the body through four landings in 1.64 s. The tunnel and glancing controls pass. | The c7 recording shows the remaster. No independently timed original tumble was identified in the reviewed trials. |

The [integrated build](20261217_204022_drive_acceptance.md) preserved both
command-line traces and applied braking to the two timed challenges.
#34 still needs a matched drive and maintainer feedback. #65 remains open for
the unmatched cases and a decision on the documented differences.
This audit changed tests and documentation only.
