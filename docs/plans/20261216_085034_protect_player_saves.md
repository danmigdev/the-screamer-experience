# Protect existing player saves (#96)

## Goal and observation

Protect settings, records, the S1 profile, ghosts and kept replays across
missing, empty, damaged and newer files. This is a storage change only.
Keep existing formats, default paths, game rules and race timing.

Two isolated launches of the published v0.6.0 engine with invented settings
replaced both malformed JSON and a newer version with version 1 on normal
exit. Neither retained the original bytes. The menu test harness deletes its
settings before loading, so use a real menu launch for this regression.

## Design

- Keep readers non-destructive. Start fresh for absent files. Check the
  actual destination before replacement, including saves without a prior load.
- Keep damaged bytes in a unique sibling backup and log the recovery once.
  Leave newer formats, inaccessible files and existing backups untouched.
  Refuse to replace anything that cannot be checked or preserved.
- Share the file replacement policy while validating each format with its
  own reader. Distinguish structural damage from incompatible content.
  Retain atomic writes and avoid changes to unrelated JSON consumers.

## Tests and evidence

The first release build passed 873 checks across 16 menu scripts. Repeating the
real launch test retained malformed settings in a single backup with one warning
across two launches. The newer file stayed byte-identical. Normal settings kept
their custom volume.

Inspection also found two indirect writes. Retire a displaced replay only after
the profile commit succeeds. Run destructive menu fixtures in a private folder
and keep the installed profile out of the test arguments. Cover consecutive
installed menu runs with invented files.

The final release build and all 11 native suites passed, including 2,819 replay
and 900 TIME ATTACK checks. Tests cover both ghost formats, invalid payloads,
locked files, read-only files, newer versions, empty files, partial profiles
and successive backups. The shared player save test logged one recovery per
backup. JSON saves over 16 MiB stay untouched. Backup and kept replay allocation
stop after 1,000 candidate names without replacing existing backups or recordings.

All 584 Python tests passed with local resources. Without them 548 passed and
36 skipped. The ten-file Windows ZIP passed 88 setup and installation tests,
both CC0 packs, and all 873 checks across 16 menu scripts twice on the same
paths. The packaged engine repeated the settings launch regression successfully.
After a fresh installation two runs each of boot, replay and TIME ATTACK left
seven invented player files byte-identical.

All 11 headless comparisons matched the v0.6.0 local build, including the
existing nonzero Classic C and D exits. SHA-256 for the classic trace excluding
wall time was `80b8afad63df8367ec17b6cf43257ec44ad8ff4925589e267fb9af314e433485`.
The step log matched byte for byte at
`d4415281818a2f631aa07d0ecb62b7fd778d7e835449c87e49a3b8d95c2574d2`.
The finish and replay race log matched at
`ae952814005b35958d2eac2f1d6515e0b4ae732c4b3a299f80e3de068a348567`.
