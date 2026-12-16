# Keep recordings across content regeneration (#14)

## Goal and observation

The profile migration and safe writes landed in #97 and #96. The remaining
decision concerns recordings made by this engine after local content changes.
On v0.6.2, inspection of Frontend.cpp and main.cpp shows that VIEW RECORDS
keeps the replay link on a track or car mismatch, but drops the message at
render time. TIME ATTACK silently starts solo and a finish can overwrite the
previous ghost. The existing scripted fixtures exercise both mismatches.
This is a storage and feedback policy for our own formats. No original-game
measurements, gameplay changes or recording format changes are needed.

## Design

Share the track and car checks for both recordings. Moving a folder alone
must work. Use the existing track metadata and the car ID at the saved model
slot, with no claims of a content hash. Show a short hint on the affected
total and at car selection. Check on entry and again on use, never per frame.
Keep replay links until normal table eviction. Keep mismatched TIME ATTACK
ghosts in place until a successful replacement is ready, then preserve them
in a unique sibling backup so new runs can still be saved. Protect newer
and unreadable files as before. Document recovery and same-size limitations.

## Verification

The release build passed with the two existing shadowing warnings. All 11
native suites passed, including 919 TIME ATTACK checks. The new fixture
changes the track ID, size and model list, restores compatible data and
compares both backup files byte for byte. Review found that an incoming
recording with incomplete track metadata could displace a usable one.
The save now checks both headers, and the fixture verifies a rejected save
leaves the previous file intact. Changing cars on the same compatible track
still replaces the old run normally.

The local candidate passed 893 checks across 16 menu scripts. The installed
launcher ran the boot, replay and TIME ATTACK scripts twice each without
changing any of seven invented profile files. Its music remained external.
Both CC0 samples and all 88 packaged setup and installation tests passed.
The package contained the ten expected files and the unchanged generation
payload. The suite without local resources passed 549 tests with 36 skips.
All 585 Python tests passed with local resources, including the two menu
scripts using a synthetic content index.

All 11 headless comparisons matched the v0.6.2 local build, including the
existing exit code 1 for Classic C and D on both builds. SHA-256 values
for the deterministic outputs follow.

| Output | SHA-256 |
| --- | --- |
| Classic trace excluding wall time | `80b8afad63df8367ec17b6cf43257ec44ad8ff4925589e267fb9af314e433485` |
| Classic steps | `d4415281818a2f631aa07d0ecb62b7fd778d7e835449c87e49a3b8d95c2574d2` |
| Finish and replay race log | `ae952814005b35958d2eac2f1d6515e0b4ae732c4b3a299f80e3de068a348567` |
