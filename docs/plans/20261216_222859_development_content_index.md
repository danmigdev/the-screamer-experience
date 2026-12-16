# Development index for generated tracks (#105)

## Goal and observations

Give contributors a way to exercise their own generated content directly
through the existing development index. On v0.7.1, the development scanner
lists geometry, car sets and the HD flag. The installer also records driving
data, camera posts and the HUD table on the track set and the front-end
manifest on the index. The engine already reads those fields. This is a
tooling change with no new game rules or timing constants.

## Design

Use the existing development command on an export directory. Resolve optional
companions next to the correct track, check their identity against the track
and keep paths relative to the index. Keep a bare export usable. Reject a
conflict before replacing an existing index. Check explicit references with
the same rules in validation mode. Retain the installer as the product path,
preserve the frozen scanners and leave historical recipes intact.

## Verification

Use invented fixtures for complete and incomplete sets, mixed tracks,
wrong identities, no front-end pack, paths and validation. Compare a local
development index with a generated installation and use the native menu
scripts to check the handoff. Run the release build, native and Python
suites, deterministic race comparisons and the repository checks. Keep
local exports and generated indexes outside the change.

## Implementation and evidence

The existing `--work` argument accepts the directory containing the SCRM
files. A generated track uses the paths declared in `content.json`.
Standalone stages use the full filename stem, including any variant.
Camera posts and driving data must identify that stem. The HUD table can
cover several tracks in a stage directory, so the scanner checks each
radar entry and the atlas dimensions. The generated HUD also carries a
manifest. Only matching tracks receive the table. The tool checks metadata
and references. The native readers remain responsible for complete records.

The installer exposes the first model on a generated circuit. Listing all
the opponent meshes changes the car row. Use the generation evidence on
installed copies that lack `content.json` and preserve the full model list
for standalone exports. The generated and installed indexes resolved to the
same track, playable car, driving data, cameras, HUD and front-end pack.

- Nine new tests passed, including a native menu run with invented content
  and a development index outside the content folder.
- Thirteen older generations passed indexing and validation. Comparing the
  standalone export directory with v0.7.1 showed only six new S1 HUD paths
  and the timestamp changed across 25 tracks, 32 cars and five routes.
- Release build and all 11 native suites passed. Each of three menu runs
  passed 893 checks across 16 scripts, using the new index for S1 and the
  selector on CPU output, GPU output and an installed copy.
- Eleven deterministic race comparisons matched the local v0.7.1 build.
  Classic C and D reproduced the existing body alignment check failures
  on both builds. The Classic trace excluding wall time had SHA-256
  `80b8afad63df8367ec17b6cf43257ec44ad8ff4925589e267fb9af314e433485`.
  The step log had SHA-256
  `d4415281818a2f631aa07d0ecb62b7fd778d7e835449c87e49a3b8d95c2574d2`.
- Local Windows package checks passed, including 93 setup and installation
  tests, both CC0 sample packs and preservation of the installed profile.
- The full Python suite passed all 614 tests with local content. The run
  without local game files passed with 36 expected skips and no errors.
  The staged diff and repository privacy checks passed.
