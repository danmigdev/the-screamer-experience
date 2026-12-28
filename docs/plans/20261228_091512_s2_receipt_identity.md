# #399 | Compare recorded scene lengths across installed tiers

## Goal and observation

The [receipt review](20261227_215642_s2_receipt_cases.md) checks
recorded indexes and assignments against each other. In an invented
pair, changing only one HD scene's declared size and updating the
receipt and checkpoint bindings left the comparison successful. The
two records could no longer describe the same file.

## Design and verification

Reproduce the discrepancy with the existing synthetic receipt fixture
before changing the reader. Include the declared length in each
assignment identity. Review nearby metadata checks against the native
installation contract. Preserve the runner, saved reports, generation
recipes and installed contents. Do not start a build or play a race.

Test a changed length, the existing owner and digest mismatches, and
any other confirmed inconsistency. Reconcile historical reports and
both latest private campaigns with their recorded receipt and index
metadata only. Keep duplicate resumes and unsupported records separate
from the accepted totals. Document results and remaining scope here.

## Reproduction and change

The original reader at `76ed44f` compared owner slot and scene SHA-256
across tiers. It required positive lengths in each receipt but accepted
different lengths for the same scene. Increasing the declared HD size
from five to six bytes kept the same digest, and the result passed.
The [reader](../../tools/s2/s2_race_cases.py) now compares slot, size
and digest. One conflicting assignment leaves the other one available.
The result can still account for every completed race even though the
receipt check fails.

Five other invented changes passed with updated receipt and index
bindings. One car named another model part. A layout named a different
sky, switched both lighting fields while keeping its identifier, or
changed its base. The last case renamed a day scene and both companion
entries to night. The reader now uses the same relationships between
these fields as `CheckS2Index` in the
[native installation check](../../src/InstalledS2.inl).
Only declared metadata is compared. The native checker remains
responsible for checking the installed bytes.

## Results

On Windows, all 37 focused checks passed without skips from `tools/`
using Python 3.12 and the prepared environment.

```
python -B -m unittest test_s2_installed_races test_s2_installed_smoke test_s2_coverage test_no_local_paths
```

The six invented changes now fail the comparison. The isolated
[report command](../../tools/s2/s2_race_report.py) returned 1 for
the different lengths, with one paired assignment, one difference
and one unmatched checkpoint. It returned 0 for each of the latest
two saved three-lap reports, one CPU versus offline HD and one CPU
versus GPU. Both summaries matched the previous results exactly.
Each accounted for 240 paired assignments and 480 finishes. Neither
had rejected or skipped starts, failures, retries or unresolved losses.

The private reconciliation covered 15 completed folders. Fourteen
passed with 3,360 bound checkpoints. Two are identical resume copies.
The 12 distinct reports comprise seven offline HD and five GPU
comparisons, with 2,880 checkpoints after removing the duplicates.
The remaining folder uses an unsupported older harness identity and
240 unwrapped records. It remains excluded. All four saved comparison
summaries matched. All 3,647 checked evidence files retained their
SHA-256, size and modification time.

The eight most recent distinct case arrays matched each other. Four
earlier arrays retained the [previously recorded differences](20261227_193620_s2_verify_matrix.md#installed-race-comparison)
in 60 trajectory, 44 final-state and 200 summary digests per run.
This comparison used only prior results. No scene, recording,
original source or recipe was changed.
Automatic runs leave the independent mode, gearbox, difficulty and
unlock evidence for all 240 pairings open.

## Separate second starting position control

The earlier two reports both used the first starting position. As every
first start won, the usual retry was never reached. A separate local
control on the same review build deliberately used the second position
on all three tiers. The setup was three laps, three rivals, autopilot,
a 630-second simulation limit and the existing finish and replay checks.
One CPU run per assignment was compared with both enhanced results.
Keep this control separate from the historical reports above.

All 720 planned starts ran. For 238 assignments the three tiers agreed
and all 714 runs finished, with 14,274,252 frames and 57,097,008 verified
poses. The remaining two assignments were the same vehicle and layout
under both lighting variants. Each failed on all three tiers. All six
trajectories matched after excluding the host clock. They ended with
no completed lap and 169 resets apiece. The simulation clock and
opponents continued. An unfinished race prevents replay verification,
so zero verified poses here does not establish a damaged replay.

On both assignments, the CPU repeats finished from grid positions one
and three and failed from two and four. Position two also failed with
one and two opponents. With no opponents, the first racing line finished
and the second failed with 182 resets and no vehicle contacts. This
changes both the starting pose and the line. It establishes that rival
traffic is unnecessary for the failure. The obstruction and appropriate
recovery behaviour remain unverified. Keep these failures open under
#399. This change does not alter driving behaviour or retry policy.
