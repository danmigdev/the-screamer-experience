# TSE executable name

Created 2026-12-02 01:10:52. Owner explicitly requested the executable filename `tse.exe` while S1-063 reconciliation was completing.

## Scope

Use `tse.exe` for the shared engine build output and active launch/test defaults. Keep the product display name, saved-profile locations, protocols and game content unchanged. Preserve historical evidence filenames and old binaries; do not overwrite production assets or silently re-hash a different runtime into the accepted demo.

## Steps

1. [x] Create a small feature branch from current main, preserving existing documentation edits (`feat/tse-executable-name`).
2. [x] Update build, launch/default paths, CLI text and current usage guidance; add a filename-contract regression.
3. [x] Build into a separate directory with four-thread BelowNormal limits and run headless smoke checks.
4. [x] Make the existing accepted demo available as `tse.exe` without changing its bytes, verify hash preflight and preserve its old executable for rollback. Distinguish the newly built candidate from the renamed accepted binary.
5. [x] Record build/test evidence and update S1-063's naming checkpoint without declaring deployment/M1 complete (board revision 42; other cards unchanged). Final scoped `git diff --check` passes.

## Results

- Branch: `feat/tse-executable-name`; source changes remain uncommitted. Main ref remains b71084b.
- Build PASS: `build/tse_name_20261202_011052/bin/tse.exe`, SHA256 `882544eda936d769431df308cf1a608ec00e99cd79dbf9d3861792b1bcfaa27d`. Only C++ changes are help/log strings; display title and persistence contracts unchanged.
- New candidate checks PASS: help filename, 74 menu assertions, complete isolated demo-bundle player race, and 102 synthetic tests (including the new filename contract).
- The first smoke wrapper incorrectly expected --help to exit 0. Existing ParseArgs/wmain intentionally return 1 for help; preserved its failed log and corrected the wrapper's expected exit status, without changing program behavior. The build itself succeeded on the first attempt.
- Default demo now resolves `build/s1_demo/bin/tse.exe`, a byte-identical copy of the previously accepted executable (SHA256 a38f6753c7b4d8be5b8d915fc2e4f71b23e9adcf17afb378f5e0c81b95782bd0). Old filename retained for rollback/history. Preflight and a complete headless race pass; manifest and all assets unchanged.
- The newly compiled candidate remains separate: no checksum was changed to substitute it into the accepted demo. The retained accepted binary still has historical help/log strings; updated strings are in the new candidate.
- Neither renamed executable path has a fresh GPU run. No new visual content was produced, so no new milestone video is claimed. Historical clips remain tied to their recorded paths/hashes.
- Evidence: `work/agent_tse_name/20261202_011052/build.log`, initial `results.json`/`new_help.log`, and final `verification/results.json`/`unit_tests.log`.
- Shared World/network default-path changes and S2/Rally usage-text changes only preserve compatibility with the renamed shared executable; none of those modes was developed or run.

## Boundaries

- No commits, merges, push, publication or original/derived asset changes.
- World/S2/Rally/network feature development remains frozen. Shared executable-path compatibility edits do not add functionality or run those games.
- No new GPU rendering is required solely for a filename/log-text change. Any new binary remains a separately identified candidate until its acceptance is established.
- S1-063 reconciliation at board revision 41 remains valid for the recorded old pathname/hash; do not rewrite historical reports to imply they ran a new binary.
