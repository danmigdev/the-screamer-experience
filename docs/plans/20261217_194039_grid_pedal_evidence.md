# Grid accelerator observations for #170

## Goal

Check the response to the accelerator before green in the original.
Separate the rev indication, audible engine note, physical movement
and launch from the response after green.

## Method

Use the same automatic entry, track, race mode, camera and keyboard
on fresh disposable copies. Record an idle control, a press followed
by release before green, a hold through green and a press at the
transition. Capture native video with its embedded audio on a
verified private desktop. Check the actual onset against the visible
signal in each recording. Report the uncertainty where input timing
cannot be resolved.

## Checks and evidence

Compare runs at equal offsets from the first green frame. Use race
timer readings where available, count unique display updates and
check the mixer independently of the picture. Verify the source
and private desktop guards and retain all captures privately.
Installed keyboard, gamepad and regression checks are separate
from this original-game measurement.

## Initial comparison

The control set uses the first automatic on the first circuit in
the ordinary race mode, starting chase view and keyboard Up. Record
the native AVI before confirming car selection, with fixed 110000
cycles. Avoid capture shortcuts within the measured segment because
the original also uses those modifier keys for shifting. All frame
numbers are zero based. The video clock is 70.007141 Hz, with
repeated presentations between rendered updates. Green is the
first frame where the right bulb lights up. Measure the digital
gear and speed windows independently of the rev dial. Correct the
vertical stretch of the 640 by 480 output by dividing vertical
distances by 1.2. The blue needle turns about the pivot used in
the existing HUD. Report angular displacement from the idle hold.

| Private trial | Input | Green frame | First positive speed | Gear at green | km/h one second later |
| --- | --- | ---: | --- | ---: | ---: |
| idleA | No pedal | 799 | None | 0 | 0 |
| releaseA | Press then release before green | 799 | None | 0 | 0 |
| holdA | Hold from the countdown | 800 | 804 | 0 | 14 |
| greenA | First press near green | 800 | 847 | 0 | 5 |

The speed window stays at zero through the first green frame in
all four recordings. In holdA the needle starts climbing by frame
534 and reaches about 177 degrees of travel by green. The next
visible update shows first gear and 1 km/h. In releaseA it rises
by frame 529, reaches about 174 degrees and returns to within
three degrees of idle at green. It then settles fully at idle.
Neither idleA nor releaseA moves by the end of the recordings.
In greenA the first visible rev response occurs at frame 812.
The host input is scheduled near green. The video does not expose
the exact instant when a key is accepted.

The picture independently verifies that the car remains on the
grid while revving. In each raw 640 by 480 recording, compare the
road patch x 155 through 183, y 353 through 460 to its image 220
frames before green. Every pixel remained identical through green.
The first frame with over five percent of that patch changed was
nine frames after green in holdA and 52 after green in greenA.
There was no change in idleA or releaseA for at least 165 frames
after green. The visible lag between the first positive speed and
the first changed road patch was five frames in both launches.

The audio changes separately. Inspect the embedded stereo PCM
averaged to mono in a 260 ms Hann window, at 44.1 kHz. Around two
seconds before green, the revving trials have a sustained peak
near 317 Hz. Idle has a strong component near 65 Hz. Half a second
before green, releaseA returns to the idle band and holdA retains
the higher tone. The near-green press shows the higher tone after
the light. These frequencies describe the observed mix and do
not identify engine RPM. All four initial runs passed the process,
private desktop and source identity checks.

### Independent sound identification

Correlate the embedded 44.1 kHz stereo mix, averaged to mono, with
the supplied `AUTOMOTO.RAW` loop. Subtract the mean of each mixer
window and of the unsigned 8-bit source. Resample by linear
interpolation with source position `n * p / 4`, where p is the
trial pitch relative to the 11025 Hz source. Find maxima of the
full linear cross-correlation, separated by at least 85 percent
of the resampled loop length and at least 30 percent of the highest
peak. Compare distances between peaks in **audio sample frames**.

| Private trial | AVI seconds | Trial pitch | Observed successive peak intervals |
| --- | --- | ---: | --- |
| idleA | 5.35 to 11.30 | 0.5 | 70703, 70705, 70704 |
| greenA | 5.35 to 11.30 | 0.5 | 70704, 70704, 70704 |
| holdA | 8.40 to 11.40 | 2.4205 | 14615, 14597, 14591, 14592, 14588, 14587, 14593, 14593 |
| releaseA | 8.15 to 10.05 | 2.4205 | 14621, 14598, 14592, 14592 |

The shorter repeated interval during the countdown independently
connects the audible rise to the engine loop. The settled intervals
correspond to about 4.85 times the idle playback rate. They measure
the recorded mixer response for this car.
