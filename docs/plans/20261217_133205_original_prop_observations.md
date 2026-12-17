# Original race objects and contact behaviour

## Goal

For #132, compare normal and special layouts on the first two forward circuits. Determine which objects a player or opponent can disturb, the resulting speed change, animation, sound and persistence across laps, restarts and replay. The issue covers observation only.

## Procedure

- Follow [the original measurement guide](../MEASURING_THE_ORIGINAL.md). Use a new disposable copy of the supplied high-resolution DOS edition in DOSBox 0.74-3, an empty replay folder and no saved settings for each independent run. Verify the source hashes afterwards. Select the second forward circuit with the original forward unlock on the scratch copy. The words and raw captures stay private.
- Use default automatic transmission, chase camera, full detail unless specified, normal speed, zero skipped frames and 110,000 fixed cycles. Some special-mode controls shared with #135 used maximum cycles. Hold the accelerator during the lights. Steering on longer runs uses ordinary arrow keys guided by the visible radar. Only pictures, mixer audio and timestamps inform these observations.
- Native 640 × 480 video packets gave consecutive zero-based timestamps at 70.007141 frames/s. One interval is 14.28 ms. Pictures often repeat, so the first changed picture can lag a sound or input by multiple intervals. Read integer km/h from the dashboard. Capture time is independent of host timing.
- Match effects to the embedded 44.1 kHz stereo mean. Resample a high energy 1,000-sample window from the beginning of each supplied SOUND.DAT effect at 11,025 Hz. Search normalized correlation, then offset the peak by the window position. Member indices start at zero. Verify matches against pictures and straight driving. An isolated match cannot identify which car made the sound.
- For a reproducible approach proxy use the white radar edges 4–25 pixels ahead of the player. Fit the horizontal midpoint as a linear function of image row and take the arctangent of its slope. Positive means pointing right relative to the road ahead. Report the median of the usable readings from five frames before to sixteen after the rounded sound onset. These are screen angles in degrees. Bends, quantization and other car markers limit them. Omit readings where the edges are obstructed.

## What stands on the road

| Mode | First forward circuit | Second forward circuit |
| --- | --- | --- |
| Normal | Temporary red-and-white boards on legs along the right verge before the line. Orange striped cones along the left edge on the approach back from the tunnel section. | A row of striped cones on the right after the line along the houses and through the arch. |
| Time attack | The same kinds of boards and cones remain. The solo start is farther forward. The board row is clearest on the final approach to the line. | The ordinary right-side cone row remains after the line. |
| Cone challenge | Closely spaced orange cones along the road, including the first bend. | Cone targets farther along the course. The ordinary row at the first arch is absent. |
| Slalom | Pairs of upright striped gate posts with coloured bases. | Gate posts in pairs. The ordinary cone row at the first arch is absent. |

These are directly visible examples. They do not establish an exhaustive inventory of every placement. Solid rails and walls remain separate obstacles. The normal first-circuit board can be reached from the grid with an early right turn. In the solo modes the player begins closer to the line and seeing no board at the grid alone is inconclusive.

## First board and detail controls

In three fresh full-detail normal races hold Right for about 0.55 s starting about 0.26 s after observing green, with the accelerator held throughout. Use the first nonzero dashboard reading as the timing reference. The third run here continued through all three laps.

| Trial | First motion, frame | Board effect 30, frame | Interval, frames | Correlation | Later rail effect 67, frame |
| --- | ---: | ---: | ---: | ---: | ---: |
| Short turn | 264 | 413.0 | 149.0 | 0.567 | 455.0 |
| Repeat with a retry | 266 | 414.2 | 148.2 | 0.533 | 454.1 |
| Return to driving line | 264 | 414.1 | 150.1 | 0.549 | 454.0 |

The median interval was 149.0 frames or 2.13 s, range 148.2–150.1 frames or 2.12–2.14 s. The display showed 34 km/h in all three trials. A straight control missed the board and produced no matching cue. It also spent several frames at 34 km/h. A longer right turn of about 0.85 s hit at 34 km/h at frame 420.0 with correlation 0.543. With the accelerator released after the short steering input, the board cue came at 435.9 with correlation 0.691. Speed was 20 km/h at 431, 436, 441 and 446, then 19 at 451.

The short turn produced 34 km/h through frame 427, 35 at 431 and 37 at 437. It fell from 44 to 5 km/h between frames 456 and 457 after the rail sound. In the longer turn, 34 km/h through 427 became 35 at 430 and 37 at 434, then 43 to 4 at 453–454 after the rail sound at 450.1. The board and the solid rail are separate events.

Repeat at low and medium detail with the short turn. The board stayed visible and tipped in both. The contact cue matched at frames 400.2 and 416.2, correlations 0.515 and 0.505, respectively. Both showed 34 km/h. Background scenery changed while the board remained interactive. The detail check covers this object and location.

## Speed, angle and sound

The three speed readings are taken five video frames before, at and five frames after the rounded effect 30 onset. The comparison spans about 143 ms. Rows with multiple contacts include the neighbouring hit where relevant. Absolute frame numbers refer to the individual capture for that trial.

| Trial and target | Sound frame | Radar angle | Dashboard, km/h |
| --- | ---: | ---: | --- |
| First circuit normal, board while coasting | 436 | obscured | 20, 20, 20 |
| First circuit normal, longer turn into board | 420 | +63° | 34, 34, 34 |
| First circuit normal, left verge cone | 2827 | −9° | 164, 165, 166 |
| First circuit normal, grass and cone together | 2593 | +36° | 337, 339, 332 |
| First circuit time attack, cone | 2507 | −4° | 189, 190, 191 |
| Second circuit normal, first rightward run | 876 | +22° | 134, 135, 136 |
| Same row, following cone | 885 | +22° | 136, 137, 138 |
| Same row, returning from rail | 953 | −7° | 78, 79, 80 |
| Same row, next cone | 981 | −8° | 85, 86, 88 |
| Second circuit normal, shorter rightward run | 914 | +15° | 128, 129, 130 |
| Second circuit time attack, rightward run | 844 | +19° | 149, 150, 151 |
| First circuit cone challenge, straight acceleration | 1036 | +36° | 213, 215, 216 |
| Second circuit cone challenge, steered | 2286 | −17° | 316, 318, 319 |
| First circuit slalom, straight acceleration | 784 | 0° | 176, 177, 179 |
| Second circuit slalom, steered | 1677 | −1° | 341, 341, 341 |
| Second circuit slalom, another post | 2181 | −12° | 255, 256, 258 |

On pavement, the dashboard shows no consistent instantaneous speed loss attributable to these objects. The fast grass contact is ambiguous. The car cut onto the grass and continued slowing to 320 km/h over the following 42 frames. The readings cannot isolate the cause there or rule out a small sub-display change elsewhere. Do not infer a collision impulse, mass or damage coefficient from this sample.

For the second circuit normal test, hold Right for about 0.18 s starting 5.3 s after observing green. A shorter 0.145 s input around 5.1 s gave the other approach. In time attack start the right input around 4.8 s after green. These are host input timings to reproduce the approach on this setup. Use the arch, the right edge and the dashboard to align comparison footage.

## Motion, persistence and replay

- In the completed normal race the last board on the right was upright at frame 350. The car hid the initial contact. The board was turning on its side by 458 and lay flat on the grass near the rail at 478. In the slower coasting trial, the fallen board remained in view through frame 704, at least 2.0 s after frame 564. The displacement is local. These pictures give no world distance.
- On the next three approaches to the line, inspect frames 3438–3478, 5852–5892 and 8200–8240. The preceding board remained upright. The final spot beside the signs was empty each time. The unstruck time-attack control shows that last board at frame 3094. The race did not restore the upright obstacle between laps. The moving camera cannot establish whether the fallen model remained rendered all that time.
- The automatic replay after the three-lap finish began from the grid and used changing camera angles. It showed the board upright again, then tipping at the front of the car and dropping sideways on the grass at frames 9208, 9216, 9224 and 9240. Effect 30 matched at 9216.2 with correlation 0.521. This establishes replay of the impact and sound from a reset scene. It does not distinguish recorded poses from recomputation.
- Press Escape after impact and accept the affirmative retry. In the low-detail run the board was down at frame 470, the question appeared by 718 and the new grid restored it by 995. A fresh game also restored it.
- Ordinary cones rose, tipped and tumbled away from the contact. In the second-circuit normal run see frames 836, 881, 898 and 909. In first-circuit time attack three contacts at frames 2507, 2521 and 2535 threw cones up from the left verge as the car accelerated. Final rest points of individual cones are obscured or out of view.

## Special mode controls shared with #135

In the first cone run, two targets flew upward and to the right in quick succession and turned end over end. Effect 30 matched twice at frames 1035.5 and 1042.5 with correlations 0.646 and 0.716. The timer rose from 11 to 12 to 13 seconds. A subsequent rail impact played effect 67 at 1077.5 and reduced the display from 228 to 119 km/h at 1078–1079. On the second circuit four consecutive scores at frames 2292, 2300, 2308 and 2315 corresponded to effect 30 at 2286.1, 2293.1, 2300.1 and 2307.1.

In the first slalom run effect 30 matched at frame 784.4 with correlation 0.659. The post visibly tilted around frame 789. It tumbled along the road and changed orientation many times. In an independent steered run, a clean gate matched effect 82 at 1072.2. A later gate gave effect 30 at 2248.2 and effect 82 at 2250.3. The post was visibly disturbed as time was awarded. Contact and a successful gate can coincide.

## Opponents and limits

Run a normal race on the second circuit with the original timer shortcut in the scratch copy. Verify that the timer stays at 15 seconds on the grid, then at 43 seconds after crossing the line. Brake from roughly 108 km/h and park facing the cone row. Nine opponents lapped the stationary player between frames 4540 and 5157. Three passed on the left and six on the right, between the player and the cones. A car temporarily hid several cones at frames 4590–4608. They reappeared standing. The same 189 × 39 pixel region beginning at (374, 257) was byte-identical at frames 1850, 4480, 4650, 4899, 5235, 5400, 6200 and 8200. No effect 30 matched above 0.42 in this capture.

The opponents cleared the row or obscured it without a visible knockdown. The view cannot establish physical overlap, deliberate avoidance or a collision exemption. The ordinary moving start also showed opponents ahead of the player without a clear contact. No opponents were seen in the solo special controls.

Unresolved points are the lifetime of a fallen object once out of view, its exact trajectory and resting coordinates, whether an opponent forced through a target would displace it and whether a saved replay uses the same reset as the automatic replay. This evidence supports resetting on a fresh grid and leaving a struck placement unavailable for the remainder of a live race. The board is the direct multi-lap observation. Generalization to all placements remains an inference.
