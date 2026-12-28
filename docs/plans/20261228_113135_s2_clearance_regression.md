# Shallow barrier clearance and pitch (#372)

## Goal and observation

Short simulator controls showed an environment impact on several
approaches. Some cars cleared the same retained face while others made
repeated contact before the first recovery. The wall filter uses height
relative to the racing line. The solver clips the retained face to the
moving car's own height band.

Existing wall and tyre tests cover obstacles, banks and verge contacts.
They do not pair the line-height filter with a level and a pitched box
against the same shallow obstacle. Check that distinction without
changing the solver, contact thresholds or any game inputs.

## Design and verification

Use the existing synthetic wall and car fixtures in the native driving
suite. Build a vertical step and a crossing line. Check which faces are
retained, then run the ordinary contact pass at the same position and
approach velocity with a level and a nose-down car. Verify no contact
in the level case, an opposing push and impulse on the pitched car,
and separation after resolution. Vary only the line height in a second
build to exercise the passable-face decision.

Run the native driving and tyre suites and privacy checks. Use disposable
negative controls if needed to show the new assertions detect a missing
height or pitch comparison. No original-game behaviour or asset is
required. The test does not determine the intended obstacle response,
reset policy or replay state.

## Result

The fixture places an invented step across a straight segment. Both
triangles remain solid when their top is below the line's crossing
band. The level box clears the step. Pitching the same box down
produces one environment impact with an opposing normal, a positive
impulse and a push away from the face. The overlap clears and an
immediate second pass produces no further contact. Rebuilding with
only the line lower marks both triangles as crossed. Restoring the
pitched car's original pose and velocity now produces no response.

Windows x64, MSVC C++17 with optimization, baseline `0257ed6e4f`.

- `tools\test_classic_driving.bat` passed 552 checks. A local control
  without the new routine passed 547 checks. All 547 existing check
  messages matched. Both builds reported the same three pre-existing
  shadowed-local warnings in the post tests.
- `tools\test_tyre_support.bat` passed. Both checks in
  `python -B tools/test_no_local_paths.py` passed. No tests were skipped.
- Two disposable variants used the same engine objects. Holding pitch
  at zero failed only the impact check. Keeping the original line height
  in the second build failed only the filtered-face check.

The next independent measurement is to compare the clearance and
contact impulse before and after a simultaneous wall and vehicle
contact, with separate controls for each contact. Recovery, checkpoint
order, replay and the original behaviour still require their own checks.

## Separate follow-up with simultaneous contacts

A private synthetic solver control compared rear and side contacts with
and without a wall. Fourteen of 15 rear pushes against an active wall left
a small vehicle overlap after the initial velocity solve. Repeating that
solve immediately could produce another impact. The position-only pass
already used by the scene cleared all 14 overlaps.

Two scene-level runs agreed on 960 placements each. With responsive
external pose callbacks and synthetic wheel inputs, all pairs finished
separated, including 240 simultaneous vehicle and wall contacts. Damage
received 1,640 records from 640 reciprocal pairs and 360 walls. All
1,920 no-motion rechecks per run produced no additional records. These
controls do not exercise a moving driver, repeated live impacts, full
race recovery or the original's damage rules. They give no reason to
change the solver.
