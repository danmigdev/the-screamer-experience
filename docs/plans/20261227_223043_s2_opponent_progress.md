# #373 | Reconcile automatic grid contacts and progress

## Goal and observation

An archived ten-car automatic control completed a followed lap and
passed its body limit while another car barely advanced after a wall
contact. Recent controls on the same scenes did not reproduce that
stall. Player race checkpoints cannot show the motion of every rival.
Measure this difference without inferring any original driving rule.

## Design and verification

Read only the native automatic-grid physics trace and its log. Validate
the requested sample span, the field names, the clock and the reported
contact totals. Measure every car over a caller-selected time window.
Highlight slow progress and isolated contacts. Avoid assigning the
other car or wall to an event when the trace cannot establish it.
Use invented tests for damaged traces and a stalled rival while the
followed car advances. Compare the archived stall with the current
layout controls. Keep all raw evidence private, the engine and pins
unchanged and the independent original measurements explicit.

## Input and interpretation

The existing driving probe now shares its strict PTRC v1 reader with
the opponent check. Automatic grid recordings begin with all cars on
their own lines at distance zero. Their 60 Hz clock includes the
initial pose. The checker allows one float32 rounding step per time
stamp. Unlike scripted player probes these runs have no countdown.

Use the native automatic mode in a private directory with fresh
settings. Save its output as `run.log`. The control used an installed
offline HD scene with no player and no change of seed. Some captures
also enabled verbose logging.

```
tse.exe --track PACK --sim-only 215 --physics-trace probe.bin --settings local.json --music off
python -B -I tools/s2/s2_opponent_probe.py run.log probe.bin --cars 10 --seconds 215 --window-s 10 --min-progress-m 1
```

For each slot, compare the unwrapped line distance at both ends of
every sliding window. The example uses one metre over ten seconds as
a caller-supplied diagnostic to find nearly stationary stretches.
Consecutive failing windows overlap. The reported span runs from the
start of the first window through the end of the last. A car can move
during that span. A valid report exits 1 if any window misses the limit.
Incomplete or inconsistent evidence exits 1 with a diagnostic.

In `CarCollision.cpp` car contacts generate an event on each car,
while wall contacts generate one event. `ScreamerCollision.cpp`
counts each car pair once. `PhysicsTrace.cpp` records each car's
events and strongest closing speed. Check the totals including scrapes.
Each frame with an odd number of events requires a wall event. A car
with more events than the other cars combined also requires at least
that excess in wall events. Attribute a peak to the wall only in
frames with one active car. The trace cannot identify a contact's
partner, location on the mesh or individual impulse.

## Results at `fb3ee44`

Pinned Python on Windows passed all 37 tests with no skips. Run
from `tools/` with the following command.

```
python -B -m unittest test_s2_opponent_probe test_s2_driving_probe test_s2_installed_races test_check_s1_races test_no_local_paths
```

Two earlier automatic drives on MAP2 failed the diagnostic in eight
of ten slots on each layout. One slot had almost 150 s of consecutive
overlapping low-progress windows. The recorded isolated peak for that
slot was 23.59 m/s at 65.067 s. Two archived MAP3 controls passed.

All 24 current controls from the integrated engine corresponding to
`501d051` passed. The executable SHA-256 was
`7b9a846bfba004875264496df8530be9f133f93db4a4b43d9bd79e37dd94b0fa`.
All ten slots in both rosters across 12 layouts were checked for
215 seconds each. The minimum progress over any ten seconds was
125.22 m. These complete traces reconciled with the native summaries.
The CLI returned 1 for the archived MAP2 day run and 0 for its current
counterpart. Logs and traces remain private.

Keep #373 open. The stored hashes identify the reviewed files but
cannot prove how they were collected. Repeated seed-controlled runs
over all grid sizes, original line choices, overtakes, sector and
championship comparisons and the #372 dependency remain outstanding.
No opponent behaviour was changed.
