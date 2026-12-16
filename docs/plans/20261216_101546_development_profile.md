# Migrate the development profile once (#97)

## Goal and observation

The v0.6.1 development runtime resolves settings, records and ghost laps through
`FrontendSettings::Folder()` under `%APPDATA%\OpenScreamerRTX\`. The S1 profile,
kept replays and TIME ATTACK ghosts sit beside the settings file. The installed
launcher passes explicit paths in `profiles/default/` and must keep them.
This changes paths only. No gameplay, file format or race timing changes.

## Design

Use `%APPDATA%\TheScreamerExperience\` for the development profile. Prefer the
new directory if present. If only the old directory exists, rename the whole
directory without replacing a destination. Retain every file, including backups
and unknown subfolders. Never merge, copy or delete profiles. A failed rename
must not hide the old profile behind an empty directory. Keep the existing
fallback for unavailable roaming storage. Update help, window class and guides.

## Verification

The native fixture sets a temporary roaming path in the test process and checks
old only, both, new only, neither and a directory handle denying rename.
The engine continues using a locked directory, then migrates on a later
lookup. Legacy directory links stay in place. Previews respect the records path
passed by the installed launcher.

The first concurrency test found several processes could report the same
successful rename. A session mutex now serializes that check and rename.
Five rounds of three simultaneous preview processes in separate Unicode test
folders each reported a single migration and kept all file bytes unchanged.

The release build, all 11 native suites and all 873 checks across 16 menu
scripts passed. In a fresh installation, two rounds of boot, replay and TIME
ATTACK scripts left all seven invented files in the profile unchanged.

The local Windows ZIP passed 88 setup and installation tests and both CC0
sample checks. A menu launch with a temporary profile confirmed the window
class, the three help paths, migration of nested files and preserved settings.
With both folders present, only the new profile was used. Explicit paths and
installed previews left the development profile alone.

All 584 Python tests passed with local resources. Without them 548 passed and
36 skipped. All 11 headless comparisons matched the v0.6.1 local build,
including the existing nonzero Classic C and D exits. The classic trace SHA-256
excluding wall time was
`80b8afad63df8367ec17b6cf43257ec44ad8ff4925589e267fb9af314e433485`.
The step log and the finish and replay race log were byte-identical at
`d4415281818a2f631aa07d0ecb62b7fd778d7e835449c87e49a3b8d95c2574d2`
and `ae952814005b35958d2eac2f1d6515e0b4ae732c4b3a299f80e3de068a348567`.
