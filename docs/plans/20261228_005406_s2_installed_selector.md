# #361 | Report verified installations on the disabled selector

## Evidence and scope

The [scope decision](../S2_SCOPE.md) keeps the public title disabled.
At `666fde1` the installed launcher supplies its S1 index. A separate
S2 selection can pass `--install-s2-check` with that index unchanged.
The [notice](20261227_215411_s2_selector_notice.md) can only tell the
player what the index lists. A loose catalogue provides no evidence
of an installed selection.

## Design

For the opt-in installed engine, bind the check to its matching active
S1 version and index. Use the existing selected S2 validator and its
full inventory, tier and model checks. Keep large reads off the menu
thread. Check the selection once and invalidate the result when files
change. Cancel interrupted reads on shutdown. Retain the disabled row,
focus behavior and existing explanations for development catalogues
and ordinary builds. Never display file paths or raw validation errors.

## Verification

Use the native installed launcher with synthetic S1 and S2 fixtures.
Check the initial selector, settings and re-entry for a valid selection,
an incomplete or changed version, detachment and a loose index. Test
status refresh, cancellation, unchanged profiles and both build modes.
Run focused selector and installation tests and compare CLI traces.
This check concerns installation status only. It cannot certify play,
optional media, startup or idle behavior inside S2.

## Result

The opt-in selector binds the running version's engine and catalogue
paths to the current S1 version, its manifest and the index hash. It
then calls `LoadSelectedS2` on a worker. The existing notice now reports
checking, verified, unselected or repair needed. No S2 workspace retains
the previous missing-track notice. A loose catalogue keeps its previous
listing notice. Neither can produce a verified result.

The live menu polls completion without waiting. The headless script
can wait for the result when asserting the S2 hint. Directory change
notifications cover the installation root, active S1 version, S2
selection directory and selected S2 version. Changes invalidate a
completed or pending check, including while another page is open.
Closing the selector requests cancellation before joining the worker.
The pointer reads share deletion so that a concurrent atomic update
can replace the old pointer.

### Verification

- Both Windows release configurations built successfully. After the
  opt-in build, recompiled and relinked its installation module with
  additional cancellation checks, pointer sharing and the active S1
  version watch. Tested the refreshed binary and ordinary release.
- The [installed launcher test](../../tools/test_installation.py)
  failed on the previous engine at both verified-hint assertions. It
  passed on the candidate with the real opt-in child behind a regular
  bootstrap. It covered no slot, an active synthetic selection, a loose
  override, a changed byte with the same file length, a missing scene,
  restoration and detachment. All 17 focused Python tests passed without
  skips, including direct-load rejection, first run and S1 menus.
- In separate installed sessions, 604 scripted checks passed across the
  ordinary and opt-in builds with active and detached synthetic selections.
  Settings were absent, present but isolated, or explicitly reloaded from
  a test file. The ordinary build retained its listing notice. Installation
  and profile files stayed unchanged throughout menu use. Optional media
  was absent.
- A private same-process probe exercised the compiled menu with invented
  files. It verified Settings return after detachment, S1 activation and
  rollback, edits to the S1 manifest and index, switching among CPU,
  offline HD and GPU receipts, same-size S2 corruption and restoration.
  Replacing the selection during a 64 MiB verification produced the
  detached or invalid result. Four repeats detected both transitions.
  The process transferred zero additional read bytes across 1,000
  unchanged status lookups. Across these repeats closing a pending check
  took 118 to 183 microseconds with at most 49,152 further bytes read.
  These observations describe local storage on this machine.
- One immediate lookup in the stress probe still saw the prior label
  before the OS delivered a change notification. In a separate series
  all 32 rapid pointer swaps reached the expected result. The longest
  measured delay to the checking state in that series was 86 microseconds.
  A notification can lag a write. The notice cannot authorize a launch.
- `tools/check_release_baseline.py --base 666fde1` on the open sample
  packs matched each candidate twice against its corresponding reference.
  Every trace had SHA-256
  `337e023d14f31f9689b0ec166ab2d47d0fcc0e3f9b60ac5cbdcda2f69e992d48`.

The title stays disabled. Physical input, visible output, other storage
devices, actual media and dispatch remain outside this check.
