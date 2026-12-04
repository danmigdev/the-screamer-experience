# S1-063 acceptance reconciliation

Created 2026-12-02 00:56:59. Owner explicitly selected S1-063 after reviewing the M1 order.

## Scope

Reconcile the current main/demo identities with the recorded integration acceptance, perform bounded current non-GPU checks, inspect existing visual evidence, and update S1-063 through the local board's revision-checked API. Identify missing acceptance and owner-review decisions without declaring M1 complete.

Keep S1-062/S1-064 and other deferred implementation tasks untouched. No new mirror geometry, production asset installation, original-file modification, commits, pushes or publication. Preserve all pre-existing work, including this session's distribution-policy documentation. The new local-generation distribution contract applies; the existing demo is not a distributable asset bundle.

## Steps

1. [x] Read current S1-063, source identity and original integration handoff.
2. [x] Trace source/runtime/assets to specific test evidence and distinguish coverage gaps from stale card descriptions.
3. [x] Run current bounded preflight and asset-free launcher checks; inspect retained video frames without rerunning unchanged GPU suites.
4. [x] Write an acceptance matrix and concrete owner-review checklist with remaining blockers.
5. [x] Update S1-063 using revision checks and verify the saved card (revision 41; all other cards unchanged).

## Completed checkpoint

- Fresh preflight, 119 compiled source identities, all bundle hashes and retained runtime-file comparisons pass.
- Initial system-Python suite attempt had seven NumPy import errors; preserved the failure. Rerun in an existing numerical environment passes all 101 tests without dependency changes.
- Fresh native CPU-only checks pass: 74 menu assertions, complete demo-bundle player race and five forced-contact/race cases. Runtime/manifest/track/cockpit hashes are unchanged after tests. Sequential jobs were BelowNormal with affinity F0; no GPU or agent jobs were launched.
- Reopened existing default/night/orbit contact sheets. Historical GPU evidence matches the exact manifest/runtime, but paused body-only coverage is not full M1 dynamic acceptance.
- Recorded scope differences: six-track gate uses root exports, not the repaired demo bundle; staging copies existing repaired assets rather than proving a full original-input regeneration chain.
- Acceptance matrix and owner checklist: docs/S1_063_ACCEPTANCE.md. Card remains Verification / partial / candidate. No production changes, commits or publication.
- User subsequently requested the executable name `tse.exe`; handle that as a separate bounded naming change and update references without rewriting this historical checkpoint.

## Baseline

- Main: b71084b3d5bfbffe256f7c10eea72bc50f7a4168.
- S1-063: Verification / partial / candidate; source integration previously completed.
- Historical evidence: work/agent_main_integration/20261201_225937/.
- Kanban is running locally at 127.0.0.1:8765; last observed revision 39.
- No new GPU run is initially needed. Any subsequently justified GPU work requires resource guards, exclusive GPU use and a separate scoped decision within this task.

## Progress

The prior integration report documents main promotion, tests and a 15-second default-DLAA capture. Its source plan contains historical intermediate-failure notes; do not mistake those intermediate binaries for the accepted runtime. This pass will distinguish recorded results from tests executed now.
