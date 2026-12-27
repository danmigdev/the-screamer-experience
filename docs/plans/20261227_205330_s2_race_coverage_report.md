# #399 | Account for interrupted installed race checks

## Goal and observation

The [paired race runner](20261226_173812_s2_installed_races.md) writes a
checkpoint after each pair. The final result is written only after the
batch finishes. Counting successful rows alone can overstate coverage
when a run is interrupted, and retry attempts can exceed the planned
count. The [coverage preflight](20261226_130210_s2_coverage_preflight.md)
already supplies an independent expected catalogue.

## Design

Add a read-only summary of the existing checkpoint directory. Bind every
case to its recorded inputs and expected place in the catalogue. Account
for missing, invalid, duplicated and failed observations separately.
Retain first-attempt failures even after a successful retry. Distinguish
coverage of this autopilot matrix from game acceptance. Keep the runner
and its identity stable so the previous evidence remains comparable.

## Verification

Use invented catalogues, results and partial batches. Check malformed
rows, missing checkpoints, retries, mismatched summaries and the command
exit status. Reconcile the recent private three-lap matrix with its
original inputs and one checkpoint per expected pair, without starting
new races. Keep all private files outside the contribution.

Track checks #353 through #359 and the mode, difficulty, graphics, cockpit,
extra event, multiplayer and audio decisions in #366, #374, #378, #388,
#390, #391, #393 and #398 remain dependencies of full #399 acceptance.

## Results

Run the check on a private race report directory and the unchanged
catalogue supplied to its runner.

```powershell
python -B -I tools/s2/s2_race_report.py work/check/results --expected work/check/expected.json
```

Each missing checkpoint contributes two skipped starts. Each damaged or
misplaced checkpoint contributes two rejected starts. Only recorded attempts
in valid checkpoints count towards attempted, finished and failed starts.
Retries add starts without changing the plan. A mismatch between successful
tier runs fails their pair. Matched losses after retry are counted separately
from comparison failures. A complete report requires every checkpoint and
a matching final aggregate. The command returns 1 for an incomplete report
or any failed pair. Each recorded finish must agree with the summed lap
times and replay frame count under the runner's rounding allowances.
Tests also reject a mismatched duration with internally consistent pose
counts, a non-integer pose count and a boolean displacement value.

The private three-lap run on the combined Windows opt-in build (SHA-256
`433e7c0b04730887cb224b600dd25a5fb9eccef261e6f69c17f1738abb80898e`)
used three rivals. All 240 expected pairs had valid checkpoints. The report
agreed with the final aggregate across CPU and offline HD. Of 480 planned
starts, 480 were attempted and 480 finished. None were skipped, rejected
or failed. All pairs agreed, with no retries or unresolved losses.
The executable, three runner files and independent catalogue matched the
recorded hashes. The local summary retains both installation identities
and content index hashes.

On Windows, Python 3.12.6 passed 31 checks with no skips from `tools/` using
`-B -m unittest test_s2_installed_races test_s2_installed_smoke test_s2_coverage test_no_local_paths`.
This was a read-only reconciliation of recorded results. It did not rerun
races, inspect raw replay frames or repeat earlier-game controls. Eligible
gearbox, difficulty and unlock paths, visual verification and human play
remain outside this matrix.
