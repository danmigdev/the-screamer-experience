# #368 | Reject inconsistent replay data and release failed requests

## Evidence and scope

At `501d051`, the [local replay diagnostic](../S2_LOCAL_REPLAY.md)
checks each car axis independently. Three nonzero axes can still form
a collapsed frame. Contact events require two different cars or a
car and the environment. `Contacts.h` and the emitters in
`CarCollision.cpp` distinguish these targets from sliding contacts.
The decoder currently accepts self-contact or an impact with the
wrong kind of target when the checksum is valid. The command reader
also writes a pack lock and playback into the result before checking
that the requested player, grid and frame exist.

## Design and verification

Use the existing TSE recording format and invented fixtures. Exercise
structurally invalid poses and contacts with valid checksums. Check
that failed requests leave no ready playback, file guard or output
path. Retry against the same pack and verify first and last samples
and unrelated file bytes. Keep successful command arguments and the
selector unchanged. Run targeted native tests, build and compare
headless release traces. The #364 and #367 dependencies, original
timings, controls, visual review and record eligibility remain open.

## Result

- The previous opt-in executable accepted four inconsistent
  two-frame recordings through decoding. The cases were parallel
  axes, a car touching itself and both reversed impact targets. Each
  used a valid checksum and the digest of a placeholder pack. An
  intentionally different requested model stopped each case after
  decoding, before scene loading.
- The new Windows `build.bat release s2setup` returned a pose error
  for the collapsed frame and a contact error for the other three.
  Valid two-car impact and wall-scrape controls still reached the
  intentional selection mismatch. All six commands exited with code
  1 and preserved the recording and record sentinel.
- The reader now checks the absolute scalar triple product against
  single-precision epsilon after the existing axis length checks.
  This rejects a collapsed coordinate frame without imposing a
  handedness or changing stored poses. The contact checks keep
  scrapes valid against either target. Preparing a replay transfers
  the pack guard and playback only after all checks pass. Successful
  retries clear the previous diagnostic.
- `tools/test_engine_units.bat` passed all 28 executables. The
  [S2 fixture](../../tests/s2_replay_test.cpp) also passed separately.
  It checked valid and malformed contacts, coplanar axes, first
  and final poses, a 36,001-frame round trip and retry after damaged
  input, wrong selection, out-of-range frame and overwrite refusal.
  Opening the pack for writing failed while playback owned it and
  succeeded immediately after refusal. No write was performed.
- `tools/test_s1_replay.bat` passed 2,905 checks. The kept-replay
  script, selector and two repository path tests passed using the
  candidate and invented content. The existing synthetic S1 reader
  emitted file-handle warnings during fixture creation.
- `tools/check_release_baseline.py --base 501d051` passed on open
  packs. Both runs matched the release trace SHA-256
  `337e023d14f31f9689b0ec166ab2d47d0fcc0e3f9b60ac5cbdcda2f69e992d48`.

## Installed file checks

The Windows opt-in build on `501d051` plus this change had SHA-256
`1287d1c561d348cf84f71466358acc0695498137c5c9d37a142147e11f6d04c7`.
All runs used private CPU and offline HD installations with music
off. The ordinary [race harness](../../tools/s2/s2_installed_races.py)
checks in-memory playback. The following separate file checks also
exercise the changed decoder.

- The paired campaign used a fresh report, the independent catalogue,
  three laps, three rivals and four workers. All 480 runs finished
  across 240 CPU and offline HD pairs. No run failed, was refused or
  was skipped. In-memory playback checked 9,619,650 frames and
  38,478,600 car poses. The only input change from the previous
  integrated campaign was the executable digest. Every stored case,
  normalized trajectory, final sample and summary matched. Checksums
  for all 240 checkpoints in each report were verified independently.
- Three [existing TSE recordings](20261226_185149_s2_replay_diagnostics.md),
  including a five-lap run, reopened on both installations. The initial
  six traversals and six independent retries covered all four diagnostic
  camera options. Each checked the recorded clock bounds and every car
  pose. All 18 damaged, truncated and unsupported-version controls failed
  as expected. Another 36 checks refused a conflicting car, slot, grid,
  lap count, pack or record option. Recording digests and unrelated
  record sentinels remained unchanged.
- New three-lap captures sampled all 24 installed packs in both tiers
  and all 20 model choices across those samples. All 48 files passed
  the writer's exact round trip, independent CRC and pack digest
  checks, and a fresh headless playback. Paired file SHA-256 digests
  agreed. The normalized position traces and race results matched
  their earlier in-memory controls.
- The new recordings contained 962,374 frames and 3,849,496 car poses.
  The smallest absolute axis determinant exceeded 0.999999. All 3,842
  contact records passed, including impacts and scrapes with cars and
  walls. No moving props occurred in these samples.

The original recording rules, blink phase, wording, camera framing
and menu transitions remain open. No rendered or historical comparison
was made. These checks cover local developer recordings only.
