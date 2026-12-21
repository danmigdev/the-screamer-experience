# Check the classic player at kerbs (#177)

## Report and goal

The report on the CPU v30 build identifies the rear left at frames 2171,
2263 and 2306 on track 1 and the front right at frame 2423 on track 3.
Check the loaded corner against actual road faces on the current release.
Preserve the player trajectory, the existing travel limit and the physical
diagnostic.

## Plan

Use the reported classic ten-car race with player model 0 in tenth,
difficulty B, three laps, six-second countdown and 47 s of autopilot.
Record the raw and displayed pose at 60 Hz. Compare the named corners,
full runs and support surfaces. Follow the front wheel offset through the
rendered transform. If the overlap remains, isolate the surface and
suspension behaviour on invented geometry, then compare headless traces.
If existing changes resolved it, document the reproducible evidence.

## Measured behaviour on fd136af

The local CPU v101 build no longer passes the reported locations at the
same time. The three rear-left witnesses now pass nearest their original
locations at frames 2224, 2316 and 2360. The tyre clears at these exact
frames, but within 12 m of the first two locations it crosses the road by
30.12 and 4.81 mm. Independent clipping of the displayed lower tyre faces
against the finite support triangles found 108 player wheel frames above
2 mm on track 1. The peak is 71.80 mm at the left front on frame 2304.
All four tyre and hub pairs were present, with matching centres and no
damage tilt throughout the recording.

Of the 96 front crossings, 88 clear the threshold at the physical pivot.
The same front displacement introduces two crossings in the independent
130 s control run from #263. At frames 1727 and 1728 the right front of
slot 7 clears the road by 0.980 and 0.822 mm before presentation and
overlaps it by 2.441 and 2.645 mm afterwards.

All 20 remaining crossings on the player occur exactly at the driver's
existing road-height cap. Nine of those require more than the remaining
compression. At one rear-left witness the three other wheels are at full
droop. A common vertical translation or pitching only the rear axle
would lift an opposite wheel off its support.

## Design

Limit the existing flush-front displacement using the finite tread in
all views. Retain the greatest tested safe fraction, including the
existing small vertical adjustment. For the classic player alone, check
the residual at the road-height cap, taking up unused travel before
adjusting the displayed spring plane. Bound compression and extension
at all four mounts and preserve the wheel axes. Keep raw poses before
the presentation correction, including in playback. Check the original
driving traces, front arch clearance, the control and replay.

## Implementation

Cache the lower tyre triangles alongside their matching hubs. After the
existing roll, steering, footprint and shoulder adjustments, test the
shifted tread. Only when the shift increases overlap beyond a 1.5 mm
allowance, bisect the displacement seven times and keep a tested safe
position. This also covers recorded ghosts and the pose from which a
damaged hub can detach. The new query uses the existing kerb range.
The default seam range for other cars stays unchanged.

On the reconstructed classic player's loaded corners at the height
ceiling, leave 1 mm of contact and move the tyre and hub together along
chassis up. Include any upward component of the earlier presentation
in the travel budget. Apply the remaining motion to the visible shell
only after a stop is reached. For each axle the allowable change of
roll is the difference of the two proposed compressions divided by the
signed track width, plus or minus one stroke divided by the absolute
width. Choose the value closest to zero in the common interval. At
that roll, fit each axle's height as close to zero change as its two
springs allow. These heights determine the change in pitch and heave.
An infeasible or staggered pair of axles retains its shell pose and
limits the new lift to available compression. Leave incomplete and
damage-tilted assemblies out of the classic correction.

The solver, travel and ground flags, collision box and replay data stay
unchanged. Sample the raw trace after damage, before fitting the draws.
The paired clearance checker reads the displayed shell and tests rear
movement against the original suspension axis. It continues to require
matching time, simulated chassis, travel, steering and contact flags.

## Verification

Use the release executable and a fresh output directory for each run.
Replace TSE and CONTENT with the release executable and local generated
content directory. Repeat with the corresponding circuit numbers for
tracks 2 and 3. Replace `--physics-trace` with `--wheel-view-trace` for
the second recording of each race.

```text
TSE --track CONTENT/MAP1.scrm --driving-data CONTENT/MAP1_drive.json --s1-cameras CONTENT/MAP1_cameras.json --s1-front CONTENT/frontend/S1_frontend.json --s1-race-start 1 --opponents 9 --autopilot --player-car 0 --player-slot 9 --laps 3 --countdown 6 --difficulty B --sim-only 47 --music off --trace cars.csv --s1-race-log race.csv --physics-trace race.ptrc
```

The 2,821-frame physics recordings match fd136af byte for byte. The
race logs match exactly, and the position logs match after excluding
the first column (host time).

| Track | Unchanged physics SHA-256 |
|---|---|
| 1 | `196ca08ea1ce4352338b37c31afdb48d1220e3040a0b5b4f02cd9769e4e9e3a4` |
| 2 | `a241b94b450cbb41e6b9abd287e781e1b69a23a2b2bb90068137ce041a095787` |
| 3 | `e590f400e93525bb2013e2b89d54e75f02703c2ad30a759343f7607dee39c75b` |

For each circuit, a private build captured the tyre and hub
`DisplayWorld()` matrices at the end of the displayed trace. The
binary traces matched the release runs. Screen the full race with
an enclosing cylinder and the actual tread's separation from each
face plane. Include every diagnostic flag and the original witness
windows. For each remaining candidate, clip the tyre triangles against
the finite support triangles in world XZ. Use the same slope and area
limits as the road support query. Evaluate road Y minus tyre Y at
every clipped corner. See the [earlier measurements](20261221_131507_tyre_road_overlap.md).

| Track and slot | Wheel frames above 2 mm before | After | Largest overlap among retested candidates, mm |
|---|---:|---:|---:|
| 1, player | 108 | 0 | 1.579 |
| 3, player | 0 | 0 | 1.097 |
| 3, reconstructed rival | 18 | 0 | 1.514 |
| 2, reconstructed rival | 1 | 0 | 1.795 |

On track 1 the rear-left maxima within 12 m of the three reported
locations are 0.971, 0.962 and 0.003 mm. The player on track 3
is unchanged, with 0.203 mm clearance at the reported frame and
0.115 mm at frame 2432 nearest the original location. The wider
diagnostic cylinder still reports up to 16.26 mm in the displayed
track 1 run. Its readings include points outside the rounded shoulder.

Reconstruct displayed travel by projecting the wheel displacement
onto chassis up and subtracting the change of spring plane at each
mount. All player corners stay within 0.01 mm of the existing travel
limits. On track 1 the correction changed 77 player frames, including
14 shell adjustments. The largest increase in heave was 8.52 mm.
Check the entire tyre and hub meshes against the non-matte shell with
`check_shadow_clearance.Body.closest`. Across all 146 affected wheel
poses, including all four corners of each changed shell, minimum gaps
were 24.67 mm for the tyres and 32.01 mm for the hubs. No player
vehicle, footprint or wall penetration was recorded.

Repeat the five model-zero scenarios in `tools/check_car_contacts.py`
with both traces. The 130 s race and all four 25 s impact cases match
their original physical records byte for byte. Six right or left
front poses in the race and two in the sideswipe changed. The original
race witnesses now measure 1.564 and 1.548 mm. All eight corrected
poses clear the shell by at least 31.14 mm for the tread and 24.20 mm
for the hub sampled at eight spin angles. Across the five scenarios
the reconstructed slots recorded zero car, box and wall penetration
and at most 1.801 mm in the displayed road diagnostic.

For the track 1 replay, use one lap, `--player`, `--no-damage`,
`--s1-replay-out race.s1rp`, the displayed trace and 130 s of
simulation. The replay matched all 3,293 recorded frames across
13 camera cuts. Every displayed tyre centre matched the live run
exactly for all ten cars.

An instrumented track 1 pass measured the added front queries at
56 microseconds per frame for two cars and the extra classic pass at
under one microsecond on average. These are local timings during
other CPU workloads. The release build, native tyre support tests
and 18 Python clearance tests passed. No GPU or visual review was
performed. Generated scenes, local measurements and diagnostic builds
remain outside tracked files.
