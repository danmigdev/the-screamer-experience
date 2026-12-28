# Keep the S2 title out of generic race dispatch (#361)

## Goal and evidence

On the reviewed #401 tree, both builds disable the S2 selector row. The
title action nevertheless lists S2 among games that can start a generic
quick-race draft if the row is enabled. That would skip the separate startup
and installation prerequisites in #344. This is a latent routing issue.
There is no observed user path through the disabled row.

## Design

Restrict the generic title branch to the existing eligible games. Leave both
selectors disabled, preserve S1's original and fallback routes, and keep the
installation status and other menu actions unchanged. No new S2 destination
or original behaviour is inferred.

## Verification plan

Use an invented catalogue and exercise the title dispatch boundary with an
enabled copy of the disabled row in an isolated native control. Compare the
reviewed tree and candidate, checking the screen, focus, pending command and
an ordinary S1 selection. Test both build configurations. Run existing
installed and loose selector checks and S1 menu regressions.

This safeguard cannot establish the remaining startup, idle, media and input
observations or authorize public activation.

## Results

The reference was #401 (`76ed44f3d8`). For both Windows x64 release builds
(regular and `TSE_S2_SETUP`), recompiled `Frontend.cpp` with MSVC and relinked
against the matching unchanged objects.

The local native probe used an in-memory catalogue with one invented track
and car per title and no front-end pack. It opened the selector on S1,
checked that the S2 row was disabled and dispatched it unchanged. It then
copied the row, changed only the copy's enabled flag and passed it directly
to `Frontend::Activate`. The probe accessed the existing member in the test
executable only. No test entry point was added to the engine.

| Action | Reference, both builds | Candidate, both builds |
|---|---|---|
| Dispatch the actual disabled row | Stayed on the selector | Stayed on the selector |
| Dispatch the synthetic enabled copy | Entered the generic game menu with an S2 quick-race draft | Stayed on the selector with unchanged focus, game, mode, track and car, and no command |
| Press Accept on S1 without its front-end pack | Opened S1's generic game menu | Opened S1's generic game menu |

Eight focused Python tests passed on each candidate. They covered installed
and loose selector input, first run, installed S1 race dispatch, S1 with and
without its front-end pack, attract return and profile checks. A ninth test
passed with a regular bootstrap and opt-in installed child across missing,
verified, invalid, restored, loose and detached S2 cases. No focused test
was skipped. Both path checks passed. Each build's two eight-second CC0
sample traces matched its reference byte for byte, SHA-256
`337e023d14f31f9689b0ec166ab2d47d0fcc0e3f9b60ac5cbdcda2f69e992d48`.

The private enabled-row control is separate from the public menu scripts,
which can send only regular input to the disabled row. #361 remains open.
The [inventory](../S2_ORIGINAL_FLOW_INVENTORY.md#opening-and-idle-timing)
records idle timing after leaving initials. Uninterrupted startup to the
first interactive frame and idle elsewhere still need observations. Direct
validated startup, skips, timeout, interruption, return focus and re-entry
with and without optional media still need installed verification before
the [activation decision](../S2_SCOPE.md).
