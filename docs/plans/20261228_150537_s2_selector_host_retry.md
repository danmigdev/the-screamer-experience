# Retry a failed host check on selector re-entry (#361)

## Goal and observation

On the installed opt-in build, a transient read failure before validation of the host index can leave a stale generic notice on the disabled S2 row. Use the existing selector and synthetic installation tests to check the status after a return from Settings. Retain the public gate, notices and profile isolation.

With the previous reviewed binaries, an exclusive read-only handle on the installation marker, host current pointer or active version manifest gave the generic notice in three independent sessions. After closing each handle without writing, Back from Settings kept the generic notice. A fresh installed child verified the same files each time. The existing S2 pointer recovery worked. A locked host content index instead routed to first-run setup because the menu itself needs the index.

## Design

Distinguish a host validation exception from a completed unlisted result. A failed worker may retry once on explicit title entry, like the existing S2 retry. Keep normal polling nonblocking. Retain the directory watches and the caches for valid, absent, detached and intentionally unlisted cases. Do not retry merely because a separate optional workspace is absent. In a disposable absent fixture a directory notification caused a repeated host check with 4,573 extra process read bytes over a usual unchanged return. That difference matched the host metadata and index lengths in this fixture.

## Verification plan

Extend the existing headless installed pipe test with the three host locks. Check before and after the change, then run the installed, loose, first-run and hygiene controls. Compare re-entry on unchanged and deliberately invalidated installations with invented content. Keep tests local and silent. No original title, display session, media, gameplay or activation is involved.

## Regression control

The expanded installed regression on Python 3.12 used the prior release bootstrap and opt-in child. It failed only the three new post-return hint checks. The S2 pointer check continued to pass. The ordinary release selector, optional first-run guard and two repository hygiene checks all passed.

The change records whether a completed background check caught an exception before the host was validated. The worker clears that marker at the beginning of each new check. The selector inspects it after worker completion and retries through the existing title-entry query. A successful absence determination, detachment, inactive host version or verified selection still relies on the existing directory monitors.

## Candidate verification

On Windows with Python 3.12.6, the combined review builds from `3febf4a` used the same selector source and regression as this change. The release executable had SHA-256 prefix `67023da07b09` and the opt-in executable `d49d0fe2911b`. All 13 focused tests passed without skips. These covered the four lock cases, installed and loose selectors, held input and first run, S1 menu and profile isolation, interrupted installation, activation, rollback and repository path checks.

To repeat the targeted regression from `tools/`, set `TSE_INSTALL_TEST_EXE` to the release executable and `TSE_S2_SETUP_TEST_EXE` to its opt-in counterpart. Run `python -B -m unittest test_installation.InstallationTests.test_selector_retries_a_temporary_failure_when_returning_from_settings`. Each subtest expects the disabled row with the original notice while locked, then verification after Back, Settings focus and no launch command.

A separate private check passed 612 assertions across 20 installed headless sessions on invented content. The three host locks and the S2 pointer lock all recovered, matching fresh children. The 19 installation files retained their hashes and timestamps. With the host pointer held through the first return, the generic notice persisted. After release the second return showed the correct result for verified, detached and absent installations. A host index lock before startup still routed to first-run setup.

After recovery, all four subsequent measured returns in each of the three states matched the ordinary cached controls at 1,580 process read bytes per interval. Twelve deliberate directory invalidations with S2 absent still caused fresh checks at 6,153 bytes each. These are local process counters between script barriers, including any harness overhead. They do not measure storage latency. The notice cannot authorize a launch. Original startup, idle, optional media behavior and installed title dispatch remain outside this check.
