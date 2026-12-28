# #389 Refuse a stale standalone roster before saving the draft

## Goal and observation

The [approved scope](../S2_MULTIPLAYER_SCOPE.md#standalone-modes-and-screamer-2-exclusions) requires excluded standalone requests to stop before saving. In a disposable headless menu test with invented S1 content, changing one rival's part name to the S2 vehicle namespace left the indexed S1 field eligible. Start queued a command for all six routes. The separate argument check rejected every command, but five routes had already saved changed preferences. Destruction queued a command without saving. Back kept every file intact.

The same issue occurred after the installed menu opened, with the exact generated S1 layout and car preselected. A test-only pipe paused the script after editing and before Start so the synthetic pack could be changed. All six changes made before installation startup instead failed version integrity checks. No real settings, original data, race, split seat, device or network service was used.

## Design

Reuse the existing standalone track part-table check in BuildLaunch after resolving the selected set at Start. Return an empty request for an ineligible roster before SaveDraft and command dispatch. Leave the direct guard in place. Keep menu navigation, Back, unrelated local races, installation verification and vehicle naming rules unchanged. Use readable invented rosters in standalone fixtures that previously supplied placeholder file bytes.

## Tests

Exercise valid and stale standalone requests, the selected set, cancellation and settings preservation with the native offline menu harness. Compare the synthetic installed launcher before and after menu entry on the candidate. Verify release and opt-in configurations and record any limitations. No build, staging or publication in this worktree.

## Source and regression

Based on `09e2f27`. [BuildLaunch](../../src/Frontend.cpp) checks the selected set at Start before issuing a standalone request. [The direct part check](../../src/ContentIndex.cpp) remains in [argument validation](../../src/main.cpp). No per-frame or picker reads were added. [The shared test index](../../tools/test_s1_front_flow.py) now supplies readable invented S1 rosters. A deliberately broken input in the option test retains its separate placeholder.

The [new regression](../../tools/test_s2_mode_boundaries.py) selects a second set through the saved S1 choice. The selected model is unchanged and the other body uses an invented S2 label. Every standalone Start must leave focus there with no launch, allow Back and preserve the settings bytes. A valid chosen set must still work when only the other set is stale.

The earlier review-18 Windows release and opt-in builds each failed exactly the six stale Start cases. Both queued a command for split, direct host, direct join, automatic and named relay, and Destruction. The valid selected-set control passed on each. All runs used the offline menu script. The earlier opt-in installed reproduction observed persisted changes to laps in split, automatic and named relay, the host port and laps for Host, and the direct address for Join.

## Candidate protocol

Exercise staged synthetic roots on both Windows configurations. For each of the six routes, run an intact control, change the file before bootstrap, change it after the draft opens and press Start or Back, try a truncated part table, and restore an initially refused roster before retrying Start without reopening the menu. Use temporary files and a local test-only pipe to coordinate each change. Compare settings and the synthetic career, record and ghost sentinels. Accepted requests end in a second offline option check. Keep both scripts and raw outputs private.

## Candidate results

The combined review-20 Windows candidates used the exact frontend change and both test files above. With Python 3.12 and each candidate set as `TSE_INSTALL_TEST_EXE`, all 21 selected tests passed with no skips per build. These were the 15 offline mode checks excluding the simulation-only event test, three relay exclusion checks, installed launcher settings, first-run optional title gating and the S1 Destruction menu script. The direct option controls stop at preflight or a menu script. The prior six failures now pass.

| Build | SHA-256 | Focused tests | Disposable installed trials |
|---|---|---:|---:|
| Release | `456d49532451e735745ec6b61e6e9642dfcbf9b42b585f69b8187735c7afcb1b` | 21/21 | 36/36 |
| Opt-in | `f8cd5d97061980ebbcdbb5e3a8299f170d6caf2931fbc7c205826c7577df66cc` | 21/21 | 36/36 |

Each staged installation used a synthetic two-body layout, the generated S1 index and its saved selection. The following counts are per build.

| Change and action | Result across the six routes |
|---|---|
| Mixed roster before root startup | Six installation integrity failures before menu entry |
| Mixed roster after entering a draft, then Start | Six refusals without a command or settings write. Focus remained on Start and Back returned to the original row. |
| Mixed roster after entering a draft, then Back | Six cancellations with unchanged settings |
| Truncated part table after entering a draft, then Start | Six refusals with unchanged settings and working Back |
| Intact roster and Start | Six expected S1 commands |
| Refuse the mixed roster, restore the original file and retry in the same draft | Six expected S1 commands. The first attempt left the settings unchanged. |

All 12 valid requests per build passed a second offline argument check. They preserved both games' saved selections, retained normal S1 preference updates and kept room details out of settings. Destruction left the settings bytes unchanged. The separate career, ghost and record sentinels kept their bytes and modification times throughout. Temporary fixtures were removed.

The guard uses the existing generated vehicle naming convention and checks the chosen part table at Start. It cannot certify arbitrary renamed parts or guarantee the file remains unchanged between separate reads. The direct check still runs before dispatch. No live session, manual input, original local multiplayer behaviour or full installation acceptance was tested.
