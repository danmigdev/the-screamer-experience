# #389 | Validate the ownership of standalone fields

## Context

The [existing mode checks](20261227_205318_s2_mode_boundaries.md)
require a usable S1 field at the selector, picker and request. The
index reader can also admit duplicate car identifiers or a layout
outside the declared game. A first-match lookup cannot establish
unambiguous ownership. Check how the offline menu treats these
cases using invented data.

## Approach

Reproduce concrete gaps on the merged build. Protect the current
standalone contract while keeping valid fields, stored preferences
and S1-only controls usable. Verify a malformed field alone and
beside a good field. Inspect requests in the native harness only.
Use scoped tests, a release build if needed and baseline comparison.
Keep the [review table](../S2_MULTIPLAYER_SCOPE.md) open for the
owner. Do not introduce any live connections, standalone CLI changes,
mode decisions or newly enabled paths.

## Result

- Ten new subcases in [the mode regression](../../tools/test_s2_mode_boundaries.py)
  failed on the control build with unchanged standalone selection.
  A duplicated identity or a conflicting ownership link still allowed
  a request. One test used a pack referenced by both games under two
  spellings of the same path.
- Standalone fields now require one S1 group and unambiguous layout
  and car identities. Each must be listed once by S1 alone. A path
  resolving to the same filename under a different title disqualifies
  the affected field. The check compares resolved paths without new
  disk reads. It cannot detect hard links or inspect pack contents.
- Windows `build.bat release` passed. With `TSE_INSTALL_TEST_EXE` set
  to the candidate, all 23 focused tests passed without skips. Eight
  mode tests included all ten former failures. Five installation
  tests included a synthetic three-place grid. Its activated launcher
  passed 105 assertions across selector, multiplayer and Destruction
  scripts while preserving the player's settings bytes. Two first-run
  tests, six shared frontend tests and two path checks also passed.
  The existing synthetic S1 reader emitted file-handle warnings during
  fixture creation.
- `tools/check_release_baseline.py --base 501d051` passed. Both runs
  on open packs matched the release trace SHA-256
  `337e023d14f31f9689b0ec166ab2d47d0fcc0e3f9b60ac5cbdcda2f69e992d48`.

These are offline menu checks. Raw command-line track eligibility,
physical seats, live sessions, original linked rules, handling, scoring
and progression decisions remain outside this change.
