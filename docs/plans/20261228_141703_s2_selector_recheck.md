# Retry a failed installed selector check on re-entry (#361)

## Goal and observation

Show the current S2 installation status when a player returns to the disabled selector after a temporary read failure. In an invented installed setup a read-only exclusive handle prevented validation of the repaired receipt or reselected pointer. After release the same running menu still reported repair, including after two returns from Settings and over one second of polling. A fresh worker and direct validation succeeded on identical bytes. Rewriting the unchanged pointer restored the correct notice. Both cases repeated on a second disposable installation.

## Design

Treat explicit re-entry to the title as a single opportunity to recheck a completed failed installation check asynchronously. Keep the existing directory monitors, verified cache, focus, disabled title, launch policy, profiles and ordinary build. Avoid file reads, joining live workers and repeated retries on the render path. Continue to fail closed while a file remains unavailable.

## Verification

Use the existing synthetic installed launcher and private same-process harness. Check the original failure, persistent damage, restoration, both transient lock cases, stable verified lookups, detachment, ordinary release and loose catalogue. Record the results, test coverage and any remaining limits. No original data, windows, media, commits or publication.

## Implementation

The opt-in probe now distinguishes entry, ordinary polling and the headless test wait. Pushing the title or popping a screen directly above it signals entry. The existing worker rechecks once if its completed status is invalid. The menu leaves a pending check alone. A completed verified, detached or unlisted result still uses the existing directory monitors. There is no new timer, repeated polling retry or filesystem read on the menu thread.

The installed regression uses a local, nonblocking named pipe with the existing timed input command. The direct installed child first observes a read-only exclusive lock on the valid selection pointer. Opening the timed input from Settings signals the test to release the lock without writing any files. Closing the pipe then lets the same menu return. Both status checks, focus, disabled buttons and lack of launch commands are asserted. Connection and exit waits are bounded. Tests of the harness with a failed child and a deliberately stalled child released the locked pointer after 0.28 s and 10 s respectively on this machine.

## Evidence and limits

- The previous opt-in build failed only the final hint check. The new installed regression passed. The ordinary and opt-in optimized builds used a local incremental compile and relink with existing project dependencies and unaffected objects.
- All 18 focused tests passed, including installed and loose selectors, held input, first run, Settings, S1 menu return, direct S2 loads, profile isolation, selection changes and local path checks. The existing synthetic S1 extraction helper emitted file-handle warnings in `scrspr.py`. The diff and new plan passed the whitespace and path checks.
- A private same-process check covered nine transitions. After the receipt or selection pointer was unlocked, the notice returned to verified on the next visit without changing any file. Actual damage or a continued lock retained the repair notice. A detached pointer remained unselected. The results matched fresh workers and direct validation. Re-entering via the menu initialization path also recovered.
- In the same check, 1,000 repeated lookups at each settled status and 50 returns with a valid cache added no read bytes. The disabled row, S1 focus and absence of launch commands were checked throughout. The installed fixture was restored and passed the full local S2 check.

Closing a file handle does not necessarily signal a directory change. A player remaining on the same screen may see the previous repair notice until the next visit or file change. The retry covers completed invalid S2 checks only. The notice cannot authorize a launch. Hardware input, display behavior and original title behavior were outside this test.

## Follow-up on a short Windows path

The clean combined build reported a repair notice for a valid selection when its directly invoked installed child used a short Windows temporary path. A resolved path passed. The selector derives its folder from the running executable. The scene validator compares a normalized scene path relative to that folder. A short directory name in just the latter can fail this comparison.

First reproduce without the file lock or pipe. Normalize the selected version with the existing Root and Child checks on the asynchronous worker. Preserve reparse checks, directory notifications, the disabled title and the existing synthetic re-entry test. Verify the direct child with a resolved path and an available short form using the same installed fixtures, including damage and detachment. No system short-name configuration is required.

The direct-child control failed twice on the valid short path, before and after the Settings return, with no lock or pipe. The resolved spelling passed for the same installation. After normalizing the selected folder, three checks passed with the default short temporary path and again with the resolved temporary path. They covered both direct child spellings on this host, a damaged scene, detachment, release of the pointer lock and refusal to install into the source through an alias. Volumes without distinct short names exercise the resolved direct child. The opt-in worker keeps the existing watches and rejection of reparse points.

All 20 focused tests passed with the updated opt-in build and the regular release build, including source symlink refusal. The private same-process probe repeated all nine transitions through the short path. The stable rows and verified returns again showed zero additional read bytes, and the restored installation passed full validation.
