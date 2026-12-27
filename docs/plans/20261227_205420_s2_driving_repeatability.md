# #369 | Compare repeated fixed-input driving probes

## Goal and observation

The [development probes](20261226_130145_s2_driving_probes.md) record
individual simulator runs. A matching finish time alone does not
show that two runs used the same controls. Establish an independent
repeatability check for local development traces. Keep the engine,
driving parameters and historical recipes unchanged.

## Design and verification

Inspect the existing trace reader and input history fields. Match
sample counts, time units and controls before computing variation in
motion. Use invented tests for malformed traces, control differences
and known deviations. Check real private engine output where available.
Do not treat simulated races as original measurements. Timing evidence
for #352 and measured original driving ranges remain independent gates.

## What the command checks

```text
python -B -I tools/s2/s2_driving_probe.py EXE SCENE NEW_REPORT_DIR --owner SLOT
```

The script selects one owner in a local generated scene and launches
the development engine with isolated temporary settings, no rivals
and music disabled. It saves the explicit command history, its hash,
the executable and scene hashes and the measurement summary in
`probe.json`. The inputs are invented commands. No game files or
profiles are copied into the report.

The headless loop advances 60 times a second and includes one final
advance. Each twelve-second capture has 721 single-car records.
Simulation time stays at zero during the three-second countdown.
The comparator checks every timestamp against this schedule with
a tolerance of one microsecond for the stored float. It rejects
truncation, repeated field names, missing fields and non-finite data.

Two or more runs must have identical control files. For longitudinal
speed, lateral velocity, yaw rate, steering and three position axes
the report shows the largest absolute deviation from the first run
and the largest per-sample population variance. The test requires
zero deviation and identical full trace digests. These are deterministic
repeatability limits for one executable on one machine.

## Results

The pinned environment passed 19 tests covering the probe, installed
race checks, release trace controls and private path detection. Injected
changes in a measured field, a digest, the clock and the input history
failed as expected. Unavailable owners failed before launching the engine.

The private run used the opt-in development build at `6a71bd6`.
On one daylight layout both generated rosters were checked on CPU
and offline HD. The 20 owners each ran three scripts twice per tier.
All 240 launches completed. The 120 repeat pairs had zero measured
deviation and identical trace hashes. Each of the 20 per-owner
reports matched its counterpart across tiers.

This checks scripted input, coasting, steering and braking in the
development simulator. It cannot certify physical input delivery,
shift points, handling or grip in the original. Other layouts,
rendered comparisons and original measurements remain open.
