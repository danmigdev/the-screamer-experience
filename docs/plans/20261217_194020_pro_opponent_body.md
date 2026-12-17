# Check the sprung body during high-speed opponent contact (#38)

## Goal and prior observations

The [difficulty comparison](20261203_215011_s1_front_inc3b_sounds_options.md)
reported four samples over 250 mm in a 75 second classic PRO race.
The opponent's body reached 392 mm from its chassis after the test driver
slid into it at about 13.5 m/s relative speed. The later
[banked turn](20261217_000706_opponent_banked_turn.md) and
[verge](20261217_102642_sliding_verge_heave.md) adjustments changed the
visual suspension. Check what still fails today. This is a diagnostic
of the engine's drawn pose and requires no new original game constants.

## Investigation and verification

- Run the headless race with private generated content, including the
  ROOKIE and NORMAL controls, and check the separate 62 second case
  on the second course. Record the worst car, time and separation.
- Trace the sprung body and its wheel support around contact. Isolate
  which part of the suspension accounts for the separation and address
  any remaining defect without changing driving or collision responses.
- Add a focused regression with invented inputs, keep the 250 mm check
  and compare gameplay and physics traces with the reference build.
  Keep all private recordings, profiles and generated content local.

## Reproduction and diagnosis

The current first course has different street posts. On that layout the
test driver hits three posts and misses the reported contact. Rebuild
the single course with the export and drive stages from `3d755c3`, the
parent of the All tracks change. Derive the follower's private reference
points from the generated driving JSON. Sort the direction triples by
position, convert metres back to original units and use the heading
`pi - yaw` wrapped to one turn. Use the same files on both engines.

Run `--driving classic --test-driver follower --difficulty C --laps 3
--opponents 9 --sim-only 75` with the track, driving data and reference
points. Record `--physics-trace`, `--trace` and `--test-step-log` with
fresh local profiles. The 13.48 m/s contact at 70.550 s is present in
both logs. The older engine returns 1. Car 6 reaches 391.9 mm at
70.567 s and exceeds the limit in four of the race's 45,010 car frames.

The opponent turns almost a quarter turn on a bank in one frame,
with zero lateral velocity. The sprung body's old tilt is now across
the wrong axes. A front bump stop lifts the whole body and both rear
tyres reach full extension. The banked-turn correction already in
`741f1bf` accounts for a yaw impulse even without sideways movement.
It brings the sprung plane toward the supported one until the mounts
fit within the suspension stroke. At the same instant the separation
falls to 7.5 mm and all four tyres have support. The current race exits
successfully with a 120.9 mm peak across all cars.

Keep the engine unchanged. Add an invented banked road to the native
tyre tests and check the body and rear wheel support after a sudden
turn in either direction.

## Evidence

- On the historical layout, all 4,501 driving rows match after removing
  wall time. All 3,601 steps match byte for byte. The step log SHA-256
  is `96b7557b3326c4e89fa832fdd0c5df3744480798fddd2cdc6e79f91ef801e848`.
  The only changes in the physics trace are car 6's body transform,
  wheel positions and suspension measurements over 88 frames. Car and
  wall penetration remains zero on both builds.
- On the current first course the same PRO follower run has identical
  physics traces on both engines. The current build also passes the
  75 second follower runs on files A, B and D.
- On the second course the 62 second ten-car autopilot reproduces the
  separate NORMAL report. The peak falls from 265.9 to 200.0 mm.
  At PRO difficulty the peak falls from 331.4 to 168.4 mm. Both
  comparisons match all 3,721 driving rows after removing wall time.
- The 75 second PRO autopilot on all twelve current layouts passes
  all 540,120 car frames. The largest offset is 198.5 mm on the
  third course in reverse.
- `tools/test_tyre_support.bat` passes with the new bank fixture.
  A private negative control with the blend disabled fails the body
  assertion. All five `tools/check_shadow_contacts.py` scenarios
  pass against the current first course, as do the two local path
  tests. The diagnostic threshold remains 250 mm.
