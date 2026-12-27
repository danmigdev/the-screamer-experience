# #371 | Check evidence for mixed surfaces and wheel support

## Goal and scope

Determine what the current surface tags and physical samples establish
about individual wheel contacts, mixed crossings and bridge support.
Use supplied project observations only. Do not infer the original's
behaviour, change handling or edit any authoring pins.

## Investigation and verification

Review the read-only diagnostics and their inputs for a specific false
success or missing measurement. Reproduce the gap with invented data
before a narrow correction. Run focused tests and check locally supplied
evidence where available. Record results, skipped checks and remaining
dependencies on #370 and #352.

## Resulting check

The edition verifier compared geometry and racing lines between model
sets and checked that road IDs existed. With invented inputs at `6d440ca`
both sets passed with the same altered raw grip, bump, class, flags or
tyre choice. Swapping the surface tags of two adjacent triangles in one
set also passed with equal geometry and equal counts.

Check the export tyre choice and compare each referenced road kind to
the supplied DTR using the existing project classifier. Compare raw grip
at the stored float32 precision. Include material fallback entries.
Compare the tags of corresponding triangles in draw order across both
sets, including derived classes and normalized grip. Canonicalizing
the used tags permits different entry numbers. This check can miss
the same wrong face assignment in both sets. It cannot establish that
the project classification matches the original driving behaviour.

Python 3.12.6 passed 65 tests with no skips from `tools/` via
`-B -m unittest test_s2_verify_edition test_s2_scene_checks test_s2_verify test_surfaces test_s2_setup.SetupPayload test_no_local_paths`.
The negative controls above now fail verification. Tests also cover a
material-only mismatch, non-exact decimal grips, a normalized grip
change and equivalent reordered surface tables.

The read-only `s2_verify_edition.py --structure-only --require-hd`
check passed CPU and HD validation on 24 supplied prepared scenes in
12 pairs. All 96 source-backed entries agreed with the supplied road
data. Timing gates were skipped. No scene was generated or modified.

## Wheel observations and outstanding measurements

Used the [trace reader](../../tools/physics/ptrace.py) on existing
circuit controls from the opt-in build at `501d051` (SHA-256 prefix
`7b9a846bfba0`).
These were 24 automatic, clear-weather, ten-car headless runs of
215 seconds each. Checked the trace hashes, frame counts, 60 Hz
clocks, finite samples and binary support flags. Of 3,096,240 car
frames, 5,378 had two supported wheels. At least one support flag
changed on 5,058 frame pairs. A direct change from four to two
supported wheels occurred 767 times across 18 runs. At those transitions
the maximum absolute chassis height step was 0.1835 m and the peak
decrease in logged forward speed over one fixed step was 22.0001 m/s².
The two maxima were evaluated independently as `abs(py[i] - py[i-1])`
and `60 * (v[i-1] - v[i])`.

The [trace writer](../../src/PhysicsTrace.cpp) records suspension flags
and ground probes. It omits the effective surface ID for each wheel.
The counts include any loss of support, including crests, and the
speed difference alone cannot identify braking. These traces cannot
demonstrate a wet boundary, a bridge gap or a mixed-grip response.
Controlled angled crossings at several speeds, recovery, original
measurements, and frame-rate comparisons remain open. No gameplay,
native code or pinned worker inputs changed.
