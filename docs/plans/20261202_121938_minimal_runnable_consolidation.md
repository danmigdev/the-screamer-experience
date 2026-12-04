# Minimal runnable consolidation

Created 2026-12-02 12:19:38. Planning only: the owner asked for the least-effort path to consolidate the bulk of completed work into a first directly runnable current version without losing later work in other branches.

## Recommendation

Stop expanding scope for this checkpoint. Preserve every line of pending work, consolidate only the current tested dependency-complete source, and provision one stable local installation of TSE from the existing validated runtime/assets. Keep other feature branches/worktrees intact and integrate their remaining advances as later selected increments. A runnable checkpoint is not a declaration that M1 or the full release is complete.

## Verified current state (read-only inventory)

- Current branch: feat/local-install-updates. HEAD and main both point to b71084b3d5bfbffe256f7c10eea72bc50f7a4168; the latest native-installation/generation/default-quality work is still uncommitted, including new untracked source files.
- Committed feat/experience-2027 is already an ancestor of main: zero commits unique to experience, five unique to main. Do not merge that old branch again to obtain its dirty working files; Git merges do not include uncommitted changes.
- All worktrees were inspected with git status. Only sc and wt/experience are dirty in this inventory (57 and 76 porcelain entries respectively, before this new plan). Counts include grouped untracked paths, not an exact changed-file count.
- The tested native root already exists at work/agent_realesrgan/20261202_100401/attempt2/acceptance/installation/. Its selected version is generated-map1-realesrgan-v1. The source/generation/engine evidence includes 173 tests, two identical 12-file Real-ESRGAN builds, native menu/race/contact acceptance and an inspected clip.
- Current validated native installation scope is MAP1/Shadow, not all six rebuilt circuits. Existing frozen-game code/work is preserved, not reactivated.
- One concrete packaging gap: the current render log reports placeholder HUD because GAME_hud.bin is absent beside the installed track. Existing GAME_hud.bin/png pairs are available locally under work/ and historical output folders. Their presence is not yet a compatibility/provenance/visual pass for the new bundle.

## Proposed execution (not performed)

### 1. Take a non-destructive local safety snapshot

- Record every branch/tag/worktree HEAD, preferably with a local Git bundle for committed history.
- Back up tracked staged/unstaged diffs separately (binary-capable), status and changed/untracked files from the two dirty worktrees. A branch/tag alone does NOT protect uncommitted files.
- Preserve source, docs and valuable untracked experimental content locally; private settings and game-derived data must never be swept into source commits or uploads.
- Do not traverse or duplicate shared game/work/third_party junctions per worktree. Record relevant local asset identities and preserve the selected runtime/asset/profile rollback set separately.
- Do not stash, reset, clean, delete branches or remove worktrees. This protects against the consolidation operation; it is not a claim of full off-machine disaster recovery.

### 2. Checkpoint the current tested source, not every experiment

Use explicit file allowlists and two small logical source commits on the current feature branch:

1. Native tse.exe naming/startup, installation/selection/rollback and their tests/current operating documentation.
2. Safe original-input extraction/generation, Real-ESRGAN default/resources policy, associated fresh-export fixes, recipes and tests.

Keep dependency closures complete. Exclude original/derived assets, executables/models/videos, environments, credentials, local settings, .claude private configuration and unrelated pre-existing documents. Preserve those excluded files locally rather than deleting them. Inspect staged diffs; no blanket git add.

Do not import the whole dirty experience worktree: it mixes already-integrated S1 changes with unvalidated drift tuning and frozen World/S2/Rally work. Leave it intact with its snapshot and a remaining-work inventory for later targeted integration.

### 3. Prepare one stable current installation

- Reuse the exact validated native runtime and generated Real-ESRGAN MAP1 content where identities match; do not regenerate models or textures merely to rename a folder.
- Stage through the existing native backend into a NEW stable local installation directory outside the temporary acceptance tree, for example Desktop/scream/TSE (inspect the target before use). Select the approved local version there and provide a normal shortcut to its root tse.exe.
- Keep originals and the previous working runtime/assets untouched, with profiles separate from replaceable version directories. Do not silently migrate or merge old saves.
- Perform a bounded asset-dependency audit. Fix only packaging/launch gaps. For the known HUD gap, inspect the existing local pair, identify its provenance/compatibility, include it in a revised local inventory if accepted and validate it. Do not claim a fresh whole-bundle generation proof merely by adding a historical sidecar; extend the generation recipe if that proof is required.
- Keep the first installation's MAP1/Shadow scope explicit. All-six-track regeneration/index expansion is a later content increment, not a hidden prerequisite or an implied completed capability.

### 4. Small final acceptance, not another development campaign

- Check source/runtime/asset identities, required sidecars, staged-version integrity and recipe-source lock portability across the chosen source checkpoint. Address only real blockers (including any checkout line-ending/hash mismatch), not unrelated refactoring.
- Launch root tse.exe from the stable installation through its shortcut or an unrelated working directory, not just from the repository. Verify menu -> race -> exit -> relaunch and isolated saves; this catches path/resource assumptions.
- Run relevant smoke/regression gates for the final combination and inspect one guarded 15-second milestone, especially if the HUD/package inventory changed. Do not repeat unchanged expensive generation or all historical tests without a dependency reason.
- Verify activation/rollback of the new local installation. Record known remaining limits, including performance hitches and incomplete M1 visual/clearance scope. No stable-60-fps or full-release claim.

### 5. Promote the checkpoint and continue incrementally

After explicit authorization and successful acceptance, recompute ancestry, fast-forward main to the curated feature commits if still possible, and add an identifiable local runnable checkpoint tag. Do not force/reset a changed main. No push is proposed.

Keep all other branch refs, worktrees, dirty changes and snapshots. Future work branches from the current tested main where practical; recover remaining older advances as reviewed dependency-complete commits/hunks, one feature at a time. Never blindly copy old whole files over the current version or discard older branches just because some work was consolidated.

## Deliberately not prerequisites for this checkpoint

- Exterior-mirror refinement or other new model work.
- Completing every M1 criterion or marking the milestone Done.
- Graphical first-run installer, automatic downloads, signed online updates or bootstrap self-updating.
- Broad physics redesign, all-car conversion, all six newly regenerated tracks, or wider hardware certification.
- Unfreezing World/S2/Rally/network feature development, publishing or uploading game-derived content.

Those remain visible work, not lost changes. Local runnability and preservation are the immediate deliverables.

## Stop conditions

Unexpected changes during the preservation/promotion window, incomplete snapshots, unclear source/asset provenance, mismatched identities or a failing real launch block promotion. Surface the issue; do not weaken checks, alter hashes to hide it, overwrite another worktree or expand into unrelated work automatically.

## Actions taken for this plan

Only Git/status/ancestry and existing evidence/source reads were performed, plus this local plan. No safety snapshot, commit, tag, branch move, merge, asset copy, activation, build, engine run or board update has been performed by this planning task.
