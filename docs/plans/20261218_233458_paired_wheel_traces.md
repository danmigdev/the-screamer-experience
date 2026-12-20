# Recheck the visible front wheels from paired traces (#255)

## Observation

The wheel check identifies the expected model by testing its recorded
suspension pivots against the local mesh. It correctly rejects a trace
of the shifted front rims in place of a physical trace. The full replay
audit needs both sets of positions.

## Design

Keep the existing pivot and slot checks against the physical record.
Accept an optional second trace from the same command using
`--wheel-view-trace` in place of `--physics-trace`. Require matching
timing, model slot, pose, steering and all other simulation fields.
Measure at the second trace's wheel centres, using its corresponding
tread contacts. Report whether each measurement used the displayed
position. Preserve the existing single-file and synthetic rig checks.

## Verification

Test an invented shift with a different gap, a different road depth, an
unrelated pose, and a displaced physical pivot. Repeat the two recorded
witnesses locally. Keep both records and the raw findings private.

## Evidence

All 18 focused tests passed. The native control and display records for
both cars were paired at frames 6492, 6493, 6538 and 6580. The checker
returned zero findings across all 32 wheel poses, with the original
thresholds. A separate complete sweep covered every recorded frame.
The paired mode is diagnostic only. It never writes to the trace,
the installed content or the physics state.
