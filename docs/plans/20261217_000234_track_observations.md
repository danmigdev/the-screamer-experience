# Track observations (#115, #118, #119)

## Scope and method

Use isolated scratch profiles with the supplied local game and the
capture procedure in the measurement guide. Record timing from video
timestamps, repeated passes and identifiable landmarks. Use the private
menu shortcuts to reach locked races. Do not copy program logic, game
files, extracted words or original asset values. Keep raw recordings
outside the repository. Public evidence is limited to the requested
short comparisons and stills.

Compare track 1 in both directions. Check selection, loading, grid and
line, gates, timing, opponents, props, lighting, music, radar and both
camera modes. Note what was observed and what was inferred separately.
Inspect the other circuits for moving scenery. On the first circuit
check path, repetition, visibility, camera dependence, replay, contact
and sound at each detail setting. Separate frame animation from moving
geometry. Fit the observations to paths read locally by the project's
parsers, and document the format independently of the original values.

## Verification

Record the procedure, units, limits and ambiguous observations. Compare
multiple runs, retain raw evidence locally and use the findings to plan
the runtime changes and tests with invented inputs.

### Moving scenery data format (#119)

The game's DAT.DTR ANIMATIONS list pairs a model member stem with a
speed field, a zero-based path index into the circuit's ANM.SPL and a
sound reference into SOUND_FX. The model comes from the same circuit's
high-resolution graphics archive. Parse only these data records and
validate the names as single archive members. Preserve the path order
from the links. A spline starts with a count and start index followed
by nodes with position, next link and two horizontal handles, using
the existing SPL reader's coordinate convention. Handles have no
usable height. Preserve node heights independently. Do not equate
an animation row with a moving visual object. Zero-speed rows with
degenerate geometry need separate sound investigation.

The two directions use identical ANM and animation-definition files
on the local edition. A separate versioned binary sidecar carries
the source paths and triangle geometry, keeping the track, lighting
and HD files unchanged. Append any additional material frame rows
only in memory. Keep the underlying measurements distinct from the
format and verify playback through the original before deciding
timing, direction, visibility or sound.

## Forward and reverse observations (#115)

Using the private forward and reverse shortcuts on a fresh game under
DOSBox 0.74-3, high resolution, outside view, automatic and NORMAL,
stepped right six times from the first course. The seventh selection
spelled the first label backwards. The track row uses the same model.
The unlocked records list in OPTIONS still has the six forward labels.
The grid has ten positions with the player in tenth, the starting
grandstand switches sides and the lettering on the arch is seen from
behind. The radar still follows the road and the opponents pass under
the same arch in the opposite direction. The first racing section now
leads to the elevated roads. In a straight throttle run the cars split
into different lanes along the first bends. The clock begins with the
same allowance and rises on the first crossing. The sky is bright blue
in both directions with the same horizon and sunlight.

An independent byte comparison of the parsed archive members found
only the racing lines and markers differ between paired data archives
on the local edition. Both layouts have their own linked grid starts
and finish and checkpoint locations. Their camera post files are
identical. This establishes their inputs, not their camera sequence.

## Overpass observations (#118)

Used the reversed layout to reach the elevated roads quickly. Held
accelerate on the straight, then braked to a standstill below the red
overpasses. Recorded the original screen at 640 by 480, about 70 Hz.
For moving objects, sampled the clip at 30 Hz and detected changes
from a temporal median along vertical strips through the deck. Excluded
the HUD, radar and other racers. Times below are video seconds relative
to the start of the corresponding load capture, not hardcoded rates.

At the nearer viewing point, the first two vehicles crossed screen
column 396 towards the left at 32.18, 40.45, 48.75 s and 32.72,
41.48, 50.25 s. Both also travelled towards the right in between.
The two repeats measured 8.27 and 8.30 s, and 8.76 and 8.77 s.
From farther back a bus moving left across column 464 did so at
30.92 and 42.85 s, then right at 34.18 and 46.08 s. Its repeats
were 11.93 and 11.90 s. At MID the same bus crossed column 444
leftwards at 30.62 and 42.52 s and rightwards at 34.22 and 46.18 s.
At LOW the corresponding road rectangle had no moving pixels in
24 s at 20 Hz. At HI the two visible passes had no stationary period
at the crossing. These observations support constant speed along
the linked quadratic path in the horizontal plane. The periods
calculated from the local paths agree to within 0.05 s. A chord
between nodes predicts a noticeably shorter cycle for the bus.

The standalone SMOT reader passed 51 invented checks and loaded every
locally generated track sidecar. The exporter passed five invented
tests. Two runs produced the same bytes across all six track sets.
The twelve paired animation and path inputs yielded 15 moving models
across the six distinct circuits. The first has four road vehicles
and an aircraft. Look for overhead transport on the second, two trams
near the start and a helicopter on the third, elevated traffic on the
fourth, an aircraft on the fifth and a helicopter on the sixth.
These last descriptions are from the supplied data pending film checks.

## Animated assemblies

The first grid view at HI also shows a spinning model over an
animated screen. The LOW run omitted the entire assembly. At the
stationary grid, sampled the original picture at 30 Hz from 9 to
62 seconds. In the region above the screen, mean absolute RGB error
between frames at each time offset had local minima at 3.333 and
6.667 seconds. Dividing the local model's pose count by the rotation
period gives 24 poses per second. Check that against a second sample.
On this same film an aircraft crossed column 244 at 6.37, 17.30,
32.63, 43.37 and 58.37 s, alternating direction. The same-direction
repeat is about 26 s. The fitted horizontal path predicts a slightly
longer interval, so do not claim frame-perfect phase.

The UNR object header's positive count at byte 16 describes a pose
sequence. The mesh position record repeats the count and has pose
records beginning at byte 28, each 48 bytes long. Each record has a
forward and an inverse transform, each a 3 by 3 matrix in signed
1.14 fixed point and three signed file-unit offsets. The first
frame already transforms the local axes. Both fixed and moving
parts need it. Keep the emitted SCRM triangles unchanged on disk.
Record each placed block's index span during the existing export
and use a separate sidecar to apply those transforms in memory.

## Views and detail

The control runs used F1, F2, F3 and F4 for the bumper, cockpit,
near chase and far chase views. At MID the whole billboard and its
rotating model were present in every view, with framing changes.
At LOW both were absent on the starting straight. At HI and MID
the aircraft and traffic were above the road, clear of the cars.
A LOW run under load entered another course and was discarded.
The comparison for the grid clock exposed a separate fallback
timer in the new engine, filed as #176.

## Repeated comparison of directions

Compared two normal starts and two full three-lap recordings. The
first 30 frames of the loading image matched pixel for pixel. Normal
starts went green 7.071 and 7.099 seconds into the clips, after
two-second changes. The timer starts at 15 seconds. The line crossing
changed 8 to 41 forward and 6 to 41 in reverse, the latter after a
later throttle application. In the extended runs the private timer
shortcut prevented ordinary countdown. At 70.007 Hz, matching the
HUD digits gave transitions from 15 to 43 to 48 to 49 at 15.441,
74.921 and 135.915 video seconds forward and 14.613, 76.449 and
137.557 seconds reversed. These are the first crossing and both lap
boundaries. The absence of other changes under this shortcut cannot
rule out intermediate timing gates during a normal race.

The finish was tenth in both recordings, at 2 min 57.10 s and
2 min 58.47 s. Replays began roughly six seconds after finishing.
The forward camera opened high in front at an angle to the car with
the grandstand on the right, the reversed camera low over the rear.
Both showed lateral, overhead, front and rear views. The tunnel and
elevated road occurred in opposite order. The aircraft and rotating
model were visible at the start of the reverse replay. These are
sample cuts, not evidence for a fixed order of camera choices. No
reverse layout appeared in the observed forward attract rotation.

Recorded 44.1 kHz stereo. After high-pass filtering at 10 kHz,
cross-correlation of the left channels over 20 to 55 seconds gave
0.904 at an offset of about 35 ms with the reversed recording later.
The offset remained stable through 185 seconds. The 8 to 16 kHz log
spectrogram correlation was 0.780 against 0.009 for a different
course. In the replay the waveform again matched, at 0.863 to 0.899.
This supports sharing the music across directions.

## Positional sound and limitations

Aligned the stationary LOW recording by music, subtracted it and
compared right and left channel levels in 100 ms windows after
filtering from 1.7 to 4.2 kHz. At MID the overpass has peaks around
30.37, 42.37 and 54.17 s and 34.97, 46.77 and 59.27 s. These match
the two bus crossings per cycle. The LOW control had no comparable
events after stopping. On the grid, peaks swept left to right at
17.94 to 19.84 and 44.04 to 45.84 s and right to left at 30.04 to
32.34 and 56.94 to 58.74 s, around the aircraft crossings. The effect
continues outside the visible frame. Two more grid recordings showed
the same pattern with different offsets. This does not identify a
sound sample or imply a particular attenuation curve. The camera
positions differed slightly across the overpass runs. Sound playback
is separate from motion.

## Ordinary countdown control (#115)

Repeated the two directions with a normal running clock and matched
the timer on the captured frames. The first upward transition on the
forward run was from 6 to 41 at frame 1077 (15.384 s). The reverse
changed from 7 to 41 at frame 1024 (14.627 s). TOTAL and LAP began
as the car reached the checkered strip. This is consistent with the
same displayed reset, with no evidence of a fixed additive bonus.
The clock reached zero at 55.694 and 55.080 s respectively. The
forward run passed the tunnel, brick cutting and overpass before
timing out on the climb. The reversed run went under the same blue
glass overpass at 49.25 s against 48.25 s forward, through the cutting
and into the tunnel on the coast down. Neither had another upward
step in the shared section. The time-over screen appeared around
57.97 and 57.70 s. Neither control reached a later gate with time
remaining. The three-lap recordings above cover the lap boundaries.

[Paired original grid and line frames](https://github.com/danmigdev/the-screamer-experience/issues/115#issuecomment-7790239682)
and the [installed reverse comparison](https://github.com/danmigdev/the-screamer-experience/issues/116#issuecomment-7790198246).

## Scope of the motion measurements (#118)

Compared the additional original runs and installed observations in
the [environment audit](20261217_010058_environment_checks.md). The
second course has the cable car near the chapel. The third has the
two trams on the starting street and a helicopter above the road.
The fourth has traffic on the elevated roads of the night circuit.
The fifth has a plane in the harbour sky and the sixth a helicopter
over the desert. Fixed-axis animations include the fairground on
the fourth and machinery on the sixth.

[Four comparisons](https://github.com/danmigdev/the-screamer-experience/issues/18#issuecomment-7790206576) cover the rotating
model, screen, aircraft and both views of the moving vehicles. The
visible traffic and aircraft were separated from the player's
surface. No contact was observed. This does not establish a general
collision rule for inaccessible paths. The controlled views bound
visibility by detail but do not distinguish a separate object cutoff
from the engine's far plane. Use the existing measured MID and HI
view depths along the camera axis as the working limits. The exact
phase of the aircraft and the least visible vehicle's full return
were not independently timed.

## Repeat checks

On a second HI grid recording, took two independent 14-second
windows starting at video seconds 5 and 40. Downsampled to 30 Hz
and compared the luminance of the helmet region against itself at
lags within ten frames of each expected minimum. Both windows gave
minima at 100 and 200 frames, supporting a 3.333 s turn.

A longer HI stop under the elevated road showed six leftward bus
passes at screen column 310, centred near 30.70, 42.63, 54.58,
66.48, 78.43 and 90.35 s. This view alone did not isolate a second
independent cycle on that part of the road. Its timing therefore
continues to use the model and path rule established on the other
three vehicles. No extra phase or speed override was introduced.
