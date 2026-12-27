# Protect the released CLI before Screamer 2 work (#346)

## Goal and baseline

The maintainer requested the next milestone and parallel preparation of independent milestones. Preserve the shipped game while testing future content boundaries. The v1.0.0 tag and the current main branch both resolve to c8bc9ae. CI already uses invented CC0 content and a tracked-path test. Its sample check exercises simulation but does not compare the emitted trace to a reference build. The release tree remains the control.

## Design

Use a fresh worktree, build the release, and retain a matched-toolchain control. Check a public deterministic CLI drive using generated sample content and compare complete trace bytes on a matched build. Exercise the same entry point with private installed content when available. Guard all pre-existing pinned recipes while allowing new revisions. Use invented missing, mixed and unsupported identifiers to test the content boundary. Keep game data, captures and machine-specific results private.

## Verification

Run the native batch suite, the Python suite with the release executable and the public sample pack smoke tests. Deliberately change a trace byte, a recipe and a tracked path in isolated tests. Compare counts, report skipped coverage and maintain reproducible instructions. No game selector change, shared branch push or unrelated file cleanup.

## Evidence on Windows

Built the candidate and a second clean checkout of v1.0.0 on the same host with the release configuration and the same SDK. No C++ files differ. All 15 native test batches passed. The CC0 roadster and sample track produced 481 complete poses in the eight-second drive. The release and both candidate traces matched byte for byte with SHA-256 `337e023d14f31f9689b0ec166ab2d47d0fcc0e3f9b60ac5cbdcda2f69e992d48`. Compare matched builds instead of imposing a single compiler-dependent hash on future runner images.

For a private check, ran `tools/check_s1_candidate.py` against the CPU v107 installation. All 156 sixteen-second cases passed. The result matrix, including every physics trace hash, was byte-identical to the previous S1 acceptance run with SHA-256 `c78aabb50cf99b8e8899622544c4a0cd3e733efc800f15ae17b9bd8a37dae0a2`. This smoke matrix does not assert full races, graphics or sound quality.

CI builds the tagged source at its immutable revision in a separate worktree. The recipe check compares the merged PR tree to its base and uses the release revision for direct workflow runs. All 145 existing recipe files remain unchanged. The updated focused run of `test_release_baseline`, `test_no_local_paths` and `test_content_index` passed 20 tests. Negative controls rejected a one-byte difference on the second drive, an incomplete trace, edits and renames of historical recipes, a tracked user path in a temporary repository, unsupported IDs and cross-game ownership. New recipe files, relative paths and a combined valid index passed.

The first public-style Python run with the built executable selected 983 cases and had no failures or errors. It skipped 50 local checks. The separate private rerun selected exactly those 50 and all passed, including 39 race, menu and sound checks, six raw exports, one fitted body, two offline dependency checks and two graphics checks. The subsequent tracked-path negative control passed in the focused run. Public CI requires no local game files. Logs, the reference checkout and all recorded inputs stay in ignored work folders.

The built executable passed all 21 assertions in `tests/menu/selector.txt` twice, once against the S1 index and once with a local S2 circuit and all twenty S2 vehicle IDs added. Both indexes passed the development checker. The second run verified that merely discovering S2 content did not activate its selector or prevent normal navigation.

The follow-up integrated development checks compared S1 alone and the complete mixed index (24 layouts and 26 vehicle identities). Selector, multiplayer and Destruction scripts passed 21, 31 and 53 checks in each configuration. No emitted network command selected S2. Both indexes passed validation. A separate S2-only regression reached initial setup. These offline menu tests do not establish multiplayer compatibility.
