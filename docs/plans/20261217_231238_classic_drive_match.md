# Match a classic drive against the original (#34)

## Goal

Provide a private moving comparison of the opening seconds on the first circuit. Compare a held accelerator through green, a bend and braking or a glancing contact if reproducible. Keep the final assessment of steering feel with the maintainer.

## Method

Use the supplied original game on an isolated desktop, with the first car, an automatic gearbox and a fixed keyboard schedule. Run the same throttle and steering sequence on the release build with its default assists off and near chase view. Keep normal settings, installations, input and desktop unaffected. Use visual cues to align the two recordings to green. Record the rates, input timing and limits of the match. Do not adjust driving or camera rules from this comparison.

## Checks

Confirm both captures advance, compare the response on either side of the control edges, inspect representative aligned frames, decode the complete comparison and retain all media locally.

## Capture and alignment

Both games ran on private desktops with disposable profiles. The three original sessions reported an unchanged installation, verified private desktop, clean exit and desktop closure. The original ran at 110000 fixed DOSBox cycles. The Windows build came from the published v0.9.0 ZIP and used locally generated content. Both views are 640 x 480. Source rates were approximately 70.007 and 60 frames per second respectively.

The private comparison in `work/driving-34.mp4` lasts 43 seconds. The two green lamps first appear together at frames 135, 465 and 810 of the 30 fps comparison, counting from zero. I checked the lamp colour on both sides, inspected steering and bend frames and decoded all 1290 frames without errors. The clip has no audio.

| Clip start | First green | Mode | Full keyboard inputs in seconds from green |
| --- | --- | --- | --- |
| 0 s | 4.5 s | Time Attack, solo | Throttle from -3.74, left 3.80 to 4.03, right 4.26 to 4.49, replace throttle with brake 6.27 to 8.84 |
| 14.5 s | 15.5 s | Normal, last of ten | Throttle from -3.94 to 7.37, left 3.46 to 3.96, right 4.87 to 5.37, brake 7.39 to 10.56 |
| 26 s | 27 s | Normal, last of ten | Hold throttle from -3.96 through the first bend |

For the solo run I requested a screenshot immediately after each original keyboard transition. All seven matched video frames byte for byte in RGB. I used their offsets from green for the Windows input script. Normal uses the key request times relative to the recording. The solo requests and their captured frames differed by up to 0.23 s. The captions show scheduled inputs. Input processing and frame presentation may differ between games.

## Measurements

I read the original HUD from video and the Windows speed display from the recorded trace. Each pair gives original / v0.9.0 in km/h.

| Run | +2 s | +4 s | +5 s | +6 s | +7 s |
| --- | --- | --- | --- | --- | --- |
| Solo | 30 / 33 | 84 / 86 | 108 / 95 | 126 / 118 | 73 / 60 |
| Normal with steering | 30 / 33 | 83 / 86 | 106 / 105 | 106 / 77 | 119 / 99 |
| Normal throttle only | 30 / 33 | 82 / 86 | 89 / 111 | 113 / 128 | 130 / 144 |

In the solo run the first positive speed appeared about 0.06 / 0.07 s after green. The Windows trace logged wall contact at race time 4.42 s, dropping from 92 to 88 km/h. The displays returned to zero about 7.69 / 7.55 s after green.

Traffic diverged early in both Normal runs. With throttle alone the Windows wall contact occurred at race time 11.16 s. The largest original speed drop came about 12.63 s after green, from 201 to 105 km/h. Different traffic, trajectories and key timing prevent isolating a change in acceleration or collision response. Slide onset and multi-lap behaviour remain outside this comparison. Driving feel still requires the maintainer's own assessment. No engine changes were made.
