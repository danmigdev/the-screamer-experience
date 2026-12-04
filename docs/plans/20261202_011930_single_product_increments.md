# Single product, accepted increments

Created 2026-12-02 01:19:30. Owner clarified that The Screamer Experience is always the evolving final product, not a separate showcase edition. Each accepted increment advances the same product.

## Scope

Use one canonical product launcher and current-version documentation; align S1-063 and the roadmap with the incremental model. Keep temporary candidate builds as internal validation tools only. Preserve existing runtime/assets, profile isolation, historical evidence and compatibility entry points. Do not equate product identity with completed acceptance or legal clearance.

## Steps

1. [x] Establish `tse.bat` / `tools/run_tse.py` as the canonical launch entry, keeping old entry points as compatibility delegates.
2. [x] Publish no content externally; update local current-version documentation, roadmap and S1-063 terminology (revision 43; all other cards unchanged).
3. [x] Verify canonical and compatibility preflight plus launcher regressions without a GPU run or asset migration.
4. [x] Record the owner correction for future sessions.

## Results and next proposed increment

- Eight launcher regressions pass, including compatibility-module identity and canonical batch delegation. Both batch preflights pass and emit identical launch data; no graphics device or profile creation.
- Current-version guidance is docs/CURRENT_VERSION.md. The previous documentation filename redirects there so historical evidence links remain valid. No external publication or runtime/asset/profile relocation occurred.
- Owner then proposed installation and patching as the next step. Recommend S1-039 first (versioned local install/update/validation/activation/rollback foundation), S1-045 for the guided setup interface, and S1-005 for actual installation of the accepted M1 bundle. This is a proposed sequence, not a claim that those cards are implemented or activated.
- The first installation increment should use local reviewed engine/tool packages and local original-file conversion recipes, with separated saves and explicit manifests. Defer online delivery/signing infrastructure and binary deltas until the local transactional workflow is established. Never ship original-game-derived payloads by calling them patches.

## Constraints

- Keep `tse.exe`, product display name, existing profiles and validated bundle hashes unchanged.
- Existing on-disk directories and manifest format IDs may retain historical names for compatibility. They do not define a separate product edition. Do not rewrite evidence or relocate user data merely to change terminology.
- Future accepted changes advance the one current product through normal validation and explicit activation. No automatic promotion of the separately built naming candidate.
- No commit, merge, installation, upload or frozen-project development.
