# Installed CD music (#95)

## Goal and observed behaviour

An installed copy should play music from the player's external CUE/BIN pair.
Inspection of the launch path on main (f833704) shows that the bootstrap starts
the runtime in its version directory with no CD location. Music.cpp searches the
development tree, and FrontendBaseArgs drops even an explicit --music-cue when
building the next session. The existing player already selects the title, menu
and race songs. No change to those selections, timing or driving is intended.

## Design

- Record only the absolute location of a validated cue sheet in optional,
  installation-wide metadata, outside the immutable versions and player saves.
  Use the installer's existing lock and atomic write. Reuse the player's reader.
- Keep an explicit --music-cue first in precedence and carry the selected path
  into each front-end session. Treat an unavailable image as optional, warn once
  and continue. Leave development lookup intact when no location was configured.
- Keep the setup screen, FM music, original assets and generation recipes out of
  this change. Document the maintenance command and the lifetime of the setting.

## Tests and evidence

The setter records the optional `music_cue` field in `installation.json`. The
reader checks for one raw BINARY file, whole sectors and playable audio ranges.
An explicit path is resolved before changing directories. The player warns
once per process even when several front-end sessions open the same image.

- Both new installation scenarios failed on f833704 (unknown maintenance
  operation) and passed with the change. The tests render distinct invented
  audio for the three playlists and check the override, activation, rollback,
  damaged inputs and continued menu operation. The synthetic sound check
  creates several players and verifies one warning for a missing BIN.
- All ten native suites passed. Both CC0 packs built and ran. All 16 active
  menu scripts passed (871 checks) using isolated settings and the appropriate
  installed or development content index.
- On the owner's CD, one second from each of title, menu and race rendered
  through the installed executable matched the baseline's explicit CUE byte
  for byte. Audio stayed in temporary test directories.
- The final release build succeeded with the same two shadowed-local warnings
  as the baseline. A path with an accented character played correctly. A BIN
  opened with an exclusive lock was reported unreadable, with one warning.
  Releasing the lock restored playback on the next launch.
- The pinned Python suite passed all 548 tests with local content, none skipped.
  The new unsupported-image test also caught the earlier build that accepted
  non-binary files. The updated reader rejects them. Without local content the
  same suite passed with 34 expected skips.
- An additional local check drove the native front end from the selector to
  the intro, main page and quick race. Each session combined its real launch
  arguments with FrontendBaseArgs, parsed them and rendered non-silent audio
  from the same synthetic image using the expected playlist. This used the
  offline mixer. An optional graphical run did not start because the GPU
  availability check timed out.
- A separate installer run exposed intermittent empty redirected status output.
  On unchanged main 12 of 120 status calls returned no JSON. In an isolated
  comparison the unflushed build lost 18 of 120 pipe responses and 11 of 120
  file responses. Explicitly flushing the status/check report lost none in
  either set. This only changes reporting, leaving installed data untouched.

## Headless comparison against f833704

The eight 75-second cases each have 4,501 frames. All bytes after the first
CSV field match on every row. Only the machine wall clock is excluded. The
classic driver's step logs match in full. Three further race scenarios match
byte for byte including their pose logs and any saved replay. These are the
SHA-256 prefixes of the simulation CSV (without wall time, LF between rows)
or the complete race log for the last three scenarios.

| Case | Both builds | Exit on both |
|---|---|---|
| Classic default and file B | `80b8afad63df` | 0 |
| Classic A | `db898478d0f0` | 0 |
| Classic C | `21b8333ad93b` | 1 |
| Classic D | `93127a66a7af` | 1 |
| Classic E | `eb87bb7baf65` | 0 |
| Arcade and default autopilot | `006b8431d6aa` | 0 |
| Finish and replay | `ae952814005b` | 0 |
| Time over and restart | `aed0214a4728` | 0 |
| Race clocks | `6f8d04f5db65` | 0 |

Files C and D reproduce the pre-existing opponent body check failure (#38)
on both builds. The music change leaves those results unchanged.
