# Classic opponent tyres on banked roads (#178)

## Goal and prior evidence

The CPU v30 report identifies two sustained tread-probe readings above
20 mm on track 3, at frames 2000 and 2032 for car 4, and a shorter
crossing on track 2 at frame 2135 for car 6. These are measurements
of a previous build. Check the same race configuration on the current
release using freshly generated local CPU content.

## Plan

1. Reproduce the 47-second headless races from #178 with both the
   ordinary physics trace and the displayed wheel trace. Locate the
   reported frames and review all opponent probes across each race.
2. Resolve each car's actual grid model. Test the displayed tyre mesh
   against finite road triangles independently of the enclosing cylinder,
   using the measurement method in
   [the previous tyre investigation](20261221_131507_tyre_road_overlap.md).
3. If the reported fault remains, isolate it to a synthetic test and
   make the smallest safe change to classic AI presentation. Preserve
   the raw traces, steering, contact, travel limits, replay and arches.
   Otherwise record the regression evidence and leave the engine alone.

## Verification

Keep the traces, captures and local measurements outside tracked files.
Record commands, trace hashes, geometric results and any limitations here.

## Reproduction on fd136af

The release build passed. Use a fresh working directory per run. In
this command, substitute the absolute paths of the release executable
and generated content folder for TSE and CONTENT. The local test used
the CPU v101 recipe. Repeat with MAP2 and race number 2. Repeat each
race with `--wheel-view-trace` in place of `--physics-trace`.

```text
TSE --track CONTENT/MAP3.scrm --driving-data CONTENT/MAP3_drive.json --s1-cameras CONTENT/MAP3_cameras.json --s1-front CONTENT/frontend/S1_frontend.json --s1-race-start 3 --opponents 9 --autopilot --player-car 0 --player-slot 9 --laps 3 --countdown 6 --difficulty B --sim-only 47 --music off --trace cars.csv --s1-race-log race.csv --physics-trace race.ptrc
```

All four runs completed with 2,821 frames each. For each circuit,
the race logs matched byte for byte. The position logs matched after
excluding only the first column (host time). The SHA-256 digests of
the binary traces are below.

| Circuit | Trace | SHA-256 |
|---|---|---|
| 3 | Physics | `e590f400e93525bb2013e2b89d54e75f02703c2ad30a759343f7607dee39c75b` |
| 3 | Display | `0fde49c5bb078c0f87efdc0d6f0f64d9c917e2825e7ebc5861d58dce6647016a` |
| 2 | Physics | `a241b94b450cbb41e6b9abd287e781e1b69a23a2b2bb90068137ce041a095787` |
| 2 | Display | `9d47fb24e2fcc15b6bff06e76172681dc6fbc155c63ac8575a1d97f125c9ae21` |

Use the four penetration columns from `tools/physics/ptrace.py` for
slots 0 through 8. Track 3 had zero raw readings above 2 mm. Track 2
had two isolated raw readings above 2 mm, both on another rival.
Track 2 had impacts. The centre in the trace and the steering angle
alone do not capture damage tilt.

## Independent geometry check

In a private diagnostic build, log each non-spinning tyre's
`DisplayWorld()` at the end of `ScreamerScene::TraceFrame`, indexed by
slot, axle and side as in the trace. Both display traces matched their
release counterparts byte for byte. Check every matrix translation
against the corresponding displayed centre. Use the model selected by
`s1car::RivalGrid` and the tyre triangles from the generated scene.
Verify that each raw pivot projects to the model offsets along the
chassis axes within 1 mm.

Screen all 101,556 opponent wheel poses per circuit against the finite
support faces with the area and slope limits in `CollisionWorld::TyreSupport`.
Use an enclosing cylinder and the face-plane separation of the actual
vertices to reject impossible intersections. Include all displayed
probe flags and every reported wheel within either 20 frames of its
original time or 12 m along the line of its reported location. Clip
the projected tyre triangles to each candidate road triangle in world
XZ and evaluate road Y minus tread Y at each clipped corner. Positive
values indicate overlap. Check the original times and also project
each car onto the nearest segment of racing line zero, since
[the grid](20261217_203048_rival_entries.md) and
[rival speeds](20261217_204022_opponent_motion.md) have changed.

| Circuit, slot and wheel | Reported frame | Raw probe, mm | Displayed mesh, mm | Frame nearest old location | Mesh there, mm |
|---|---:|---:|---:|---:|---:|
| 3, 4, front left | 2000 | −2.327 | −22.163 | 2011 | −1.269 |
| 3, 4, rear right | 2032 | −1.811 | −8.175 | 2038 | −10.605 |
| 2, 6, rear right | 2135 | −1.369 | −1.791 | 2079 | −1.289 |

The three checks cover 45, 41 and 75 wheel poses respectively. None
intersected the support. The measured clearance can exceed the raw
probe gap because the current shoulder is rounded. A negative reading
does not establish visually perfect contact.

## Decision and limits

The reported failures did not recur. No eligible split-wheel rival
crossed a support face by more than 2 mm on either run. The existing
[classic rival support](20261217_224729_tyre_clearance.md) already
checks the continuous tread against local road faces. A further lift
would increase the observed clearances. Leave the engine, controls,
replays, thresholds and generator unchanged.

Two separate observations limit this result.

- The reconstructed rival in slot 0 had 18 front-right mesh crossings
  over 2 mm on track 3, peaking at 4.149 mm at frame 2011, and one
  on track 2, at 4.015 mm at frame 1885. Its existing lateral wheel
  presentation is separate from the reported split-wheel cases.
- On track 2, slot 2, the raw right tyres flagged 15.503 and 28.489 mm
  at frames 1685 and 1689. The supporting triangles cleared the tyres
  by 0.271 and 0.087 mm respectively. A much larger horizontal face
  outside the support area limit crosses this section. The ordinary
  nearest-height test against it found about 17 mm of vertex overlap
  at frame 1689. Moving a wheel to that other layer could lift it
  off its road. This check does not establish that layer's visibility.

The native tyre support tests passed. The private checks, generated
matrices and logs are under `work/178/` in the issue worktree.
