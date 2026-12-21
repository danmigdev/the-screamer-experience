# Classic grid checkpoint display (#176)

## Goal and evidence

Keep the initial checkpoint allowance visible through the NORMAL GAME start
lights. The comparison reported in #176 and recorded in
[the track observations](20261217_000234_track_observations.md) saw the
original hold this figure through red. The [start-light measurements](20261204_030633_s1_front_inc5a_lights_end_playagain.md)
used timed original frames to place green at six seconds, when the
checkpoint clock starts. The [classic driving measurements](20261202_213634_s1_classic_driving_model.md)
give the existing 15-second allowance at green. Reuse
`ClassicCheckpointClock::kStart` and the existing fixed steps and time awards.

## Approach

1. Reproduce the reported race at `fd136af`. Check the HUD at the grid and
   the first green frame. Commit `e6189af` already sets a pre-start override
   in `RaceSession::S1Hud`, while the local classic telemetry callback
   supplies the generic timer sentinel until the first step.
2. Keep the display tied to the classic clock throughout that transition.
   Preserve unrelated racing modes, input, simulation, checkpoint refills
   and the generic overlay. Add regression coverage with invented data.
3. Build release, run the focused native suites and compare before/after
   headless traces and step logs. Repeat the 60 Hz check with the same
   local generated content and disposable settings. Keep all test outputs
   in ignored directories.

## Progress

- Built the unmodified release. With track 1, difficulty B, player tenth,
  nine opponents and a six-second countdown, the 480-frame NORMAL GAME
  recording already showed 15 on both red lights and the first green
  (frame 419, counted from zero). The first 14 appeared on frame 421.
- The same standalone classic race without `--s1-race-start 1` showed 20
  on the grid, although the stationary car timed out at race time 15.00.
  Both paths use the same timed single-player clock. Move the display
  choice to their shared classic telemetry callback, where the clock is
  read every frame. Leave networked races on the existing fallback.

## Changes and checks

`ClassicCheckpointClock::HudSeconds` reads the initial allowance until
the clock starts, then returns its live or stopped value. The local
classic telemetry callback now uses that value instead of relying on an
S1-only correction. The headless S1 check verifies the allowance on
every active grid frame. The synthetic clock test exercises pre-start
input, green, the first racing step and the finish.

- Both `build.bat release` runs passed. The pre-existing C4456 warning
  in `PhysicsTrace.cpp` appeared in both builds.
- Classic driving passed 527 checks, S1 menu 865 and S1 attack 1,046.
  The S1 race end, installed forward tracks, forward races and reverse
  tracks scripts passed 550 checks together. The local CPU content index
  validated with zero problems.
- Captures used 800 x 600 at 60 Hz with ray tracing, Streamline and music
  off. The standalone grid now reads 15 at frame 120. The arcade control
  PNG was byte-identical. Both standalone runs expired at race time 15.00.
- In both NORMAL GAME recordings the visible timer stayed at 15 through
  frames 90 to 420, including the first green on frame 419. It first read
  14 on frame 421. This comparison checks the displayed digits and light
  transitions. The encoded videos differ at the byte level.
- The paired runs used the same locally generated CPU track, explicit
  driving, camera and front-end paths, and disposable save locations.
  Repeating both S1 simulations with the validated development index
  reproduced their outputs. The moving run used the follower with
  reference points from the same local track and crossed the start line.
  The physics traces, both S1 race logs, pose log and all 450 fixed-step
  rows were byte-identical.

| Matched output | SHA-256 |
| --- | --- |
| NORMAL GAME physics, 16 s | `2c491fa375e9c054b43661e60f8a391813ae974cf37439e9318a148f09e66d0b` |
| Follower physics, 16 s | `6ce77249999b19a79381990374fd165e46c0c093c0a866b101f8bf48be9aae15` |
| Follower steps | `2791f1f8674dc8bd5ac52b18b60f11b09d851dd3742f65ef7a07681e02300512` |
| Standalone physics, 12 s | `2e1c7437531410128b37213770053647b089129b43561c7d2b7cb8629bc8a27d` |
| Standalone physics through timeout, 23 s | `6d4afa47bb2f9f4c4d5373c463c64a12071046c41b066b80586845cd48866a88` |
