# S1-063 acceptance checkpoint

Reconciled 2026-12-02 after the owner selected S1-063. Outcome: source consolidation remains a usable bounded baseline; fresh CPU checks pass. Keep the card **Verification / partial / candidate**. This is not owner visual approval, installed M1 acceptance or release/legal clearance.

## Exact baseline

- Main: `b71084b3d5bfbffe256f7c10eea72bc50f7a4168`.
- Runtime: `build/s1_demo/bin/TheScreamerExperience.exe`.
- Runtime SHA256: `a38f6753c7b4d8be5b8d915fc2e4f71b23e9adcf17afb378f5e0c81b95782bd0`.
- Manifest: `work/s1-demo/manifest.json`.
- Manifest SHA256: `5abee38362d314d5c30a3a8b332fa0e37c97c070fc8e142738b1fac02e15783a`.
- Demo MAP1 SHA256: `344dcffe0556a0699253d7b33e861cdf70da1071c26f0f066702f961d844b1a9`.
- Cockpit SHA256: `97387a2dbbda252fef767911a8b3aa4fd3d26780e39e5d4dc9dd7d4e9e8686c9`.

All 119 source/build/shader files in the original build snapshot match retained staging hashes; current main matches those files after CRLF normalization. The build-time HEAD was an earlier commit with then-uncommitted changes, so HEAD alone was not used as source proof. The six runtime directory files, including dependencies/notices, match retained staging. All four bundle files match the manifest.

No new source changes, build, GPU session, installation, merge, commit or upload occurred in this checkpoint. The pre-existing documentation changes are preserved. Only S1-063 is updated on the board; other cards are not silently activated or completed.

## Fresh checks in this checkpoint

| Check | Result | Scope |
| --- | --- | --- |
| Actual `demo_s1.bat --check` | PASS | Real batch entry point, runtime/asset hashes, explicit local profile paths; no graphics device. |
| Synthetic Python suite | 101 passed, 0 failures/errors/skips | Nine existing repair, glazing, interior, mirror, optics, launcher and race-log test modules. Running existing mirror tests does not activate S1-064. |
| Headless menu scripts | 74 checks, 0 failed | Quick race: 25; options roundtrip: 27; pause/results: 22. Uses the existing frontend index/root exports, not a deployed repaired bundle. |
| Demo-bundle player race | PASS | Exact demo MAP1/cockpit, 130 simulated seconds, one lap, three opponents, autopilot; finish at 40.44 s. Isolated test settings/records/ghost paths. |
| Demo-bundle contacts | All five cases passed | Race, rear impact, wall strike, T-bone and sideswipe; includes model-slot swaps and exercised forced contacts. |
| Runtime/manifest/track/cockpit after native checks | Unchanged | Pre/post identities retained with exact commands. |

Contact diagnostics report zero positive body/car/wall penetration in the sampled metrics and maximum tyre penetration approximately 0.02146 mm. Existing limits remain 2 mm penetration and 1 mm initial tyre position; no threshold was weakened. This is not a claim about all surfaces, poses or damaged states.

The first suite attempt with `C:/Python312/python.exe -I` failed to import seven modules because NumPy was absent (nine actual tests passed, seven import errors). That failed attempt is retained. The successful run used the existing numerical environment at `work/agent_rally/venv/Scripts/python.exe` (NumPy 2.5.5, Pillow 13.0.0). No dependencies were installed/changed, and no Rally game work ran. Jobs were sequential, BelowNormal, affinity F0, at most four library threads.

Fresh local evidence:

- `work/agent_s1_063/20261202_005659/numpy_env/reconciliation.json`
- `work/agent_s1_063/20261202_005659/numpy_env/preflight.json`
- `work/agent_s1_063/20261202_005659/numpy_env/unit_tests.log`
- `work/agent_s1_063/20261202_005659/native/results.json`
- `work/agent_s1_063/20261202_005659/native/contacts/contacts.json`
- Failed initial environment attempt: `work/agent_s1_063/20261202_005659/unit_tests.log` and `reconciliation.json`.

The native wrapper now records the executable and bundle identities around the contact run. The older `contacts.json` recorded only its asset hash; its executable association previously depended on integration chronology rather than a self-contained runtime attestation.

## Reconciled historical evidence, not rerun

| Evidence | What remains established | What it does not establish |
| --- | --- | --- |
| Six-track zero-wall-contact runs | Recorded final-runtime results; all six current root exports still match their recorded hashes. | These are NOT six tracks containing the repaired demo Shadow. Root MAP1 and demo MAP1 have different hashes. |
| 792-view GPU coverage | Recorded runtime and manifest match the current bundle; log contains 792 samples and zero hole pixels. | Paused car-0 body-only sampling, not every dynamic pose, wheel clearance, wiper animation or future exterior mirrors. |
| Six native tyre fixtures | Retained prior passing log. | A new execution or complete installed-asset acceptance. |
| Default-DLAA, night and orbit clips | Existing contact sheets at 1/7/13 s were reopened and inspected in this checkpoint. | Fresh rendering, owner approval, full animation review or stable 60 fps. |
| Sustained runs | Recorded means about 17 ms, p99 about 30-32 ms, maximum stalls 931/991 ms; D3D12 #1328 warnings. | Cause identified, warnings fixed or performance accepted. |
| Preservation snapshot | Historical check of 129 protected files and production hashes passed. Fresh six-track root-export hashes also match. | A fresh exhaustive re-audit of every historical dirty file; authorised documentation/board edits have occurred since. |

Visual observations from retained frames: the forward road, cockpit, gauges, hands and changing rear-mirror scene are visible; night instruments are illuminated and the cabin is dark; exterior views show the accepted pre-pod body/glazing. Driver-view roof and mirror framing, instrument readability and the interior mirror's approximately 69% aperture trade-off still require owner acceptance. No owner approval is inferred from inspection by the assistant. Non-RT mode retains an environmental fallback, not a rear-scene image.

## S1-063 criteria and remaining gates

1. **Preservation and isolated integration:** historically completed. Staging is retained; no reset/cleanup or new promotion is needed for this pass.
2. **Selected S1 dependency closure:** already integrated; current compiled-source identity confirmed. Do not import older dirty World/S2/Rally/drift experiments.
3. **Explicit coherent demo bundle:** integrity and isolated launcher pass. End-to-end generation from original user inputs is not yet demonstrated by the staging script: it copies the existing repaired body/HD pair and regenerates the cockpit. Under the new distribution policy, trace and validate the original-input recipe through S1-039 before treating this as a reproducible release enhancement; a polished first-run GUI is not required for this step.
4. **Exact-candidate validation:** current synthetic/menu/player/contact results plus identity-matched historical GPU evidence support the bounded baseline. Owner visual review and S1-042 performance investigation remain open. Final M1 dynamic/visual acceptance must cover the selected final geometry under S1-008.
5. **Incremental main baseline:** source promotion is complete at b71084b. Future batches must branch from this baseline and revalidate their dependency closure; no commit/merge is authorised by this report alone.
6. **Frozen/backlog boundaries:** respected. S1-062 and S1-064 remain Backlog. Existing exterior-pod tooling is not approved exterior geometry.
7. **Distribution boundary:** original and derived assets remain local. The new policy is documented, but automated release allowlists, provenance audit and legal review are not implemented or completed here.

S1-008's current statement that combined contact work has not been performed is stale relative to both the historical and fresh results. Carry this evidence into that card when it is selected, while retaining the unproven full steering/bump/droop/moving-wheel visual scope. Do not mark the entire card Done based solely on these contact metrics.

S1-005 remains the installation gate: choose S1 targets explicitly, verify rollback and matching per-track sidecars, then test the real menu/default path on the installed bundle. The direct demo and scripted menus do not prove that deployment has occurred. New exterior-mirror geometry, if selected under S1-064, invalidates any assumption that the current pre-pod visual checks certify it.

## Owner review now

Use the existing board video links or these local clips:

- Default demo: `docs/videos/20261202_0018_main_s1_demo.mp4`.
- Night: `docs/videos/20261201_2259_s1_main_night.mp4`.
- Exterior: `docs/videos/20261201_2259_s1_main_orbit.mp4`.

Review and explicitly accept or identify corrections to:

- Forward/side visibility and comfortable driver framing, without artificially exposing instruments.
- Cockpit proportions, readable day/night instruments and visible hands/wheel behaviour.
- Bonnet/body/glazing appearance from exterior views.
- The thin interior mirror's limited aperture and RT/fallback distinction.

The requested decision is approval of the CURRENT pre-exterior-pod baseline, not approval of missing exterior-mirror work, production installation or release. S1-064 remains a separate selection. If hands-on driving is needed beyond the clips, schedule one guarded real-demo session; this checkpoint did not launch a new graphics session.

## Subsequent owner-requested filename change

After this reconciliation, the owner requested `tse.exe`. The uncommitted naming work is on `feat/tse-executable-name`; main's ref remains b71084b. Build/launcher defaults and current usage references now use that name. The default S1 demo points to `build/s1_demo/bin/tse.exe`, a byte-identical copy of the accepted runtime above; its old filename and unchanged manifest/assets are preserved. Fresh preflight and a headless race pass under the new filename.

A separate newly compiled candidate at `build/tse_name_20261202_011052/bin/tse.exe` also updates help/log text. It passes 102 synthetic tests, 74 menu assertions and an isolated demo-bundle race, but is not substituted into the accepted manifest. Neither renamed path has fresh GPU acceptance. Historical checks above retain their actual paths and dates; the new naming results do not retroactively change them.

Naming evidence: `work/agent_tse_name/20261202_011052/verification/results.json`. Plan: `docs/plans/20261202_011052_tse_executable_name.md`. The initial build succeeded; a smoke-harness assumption that --help returned 0 was corrected to the existing code's exit 1, with the initial failed check preserved.

## Current-context note (2026-12-02 20:30, added when committed to main)

This record is committed unchanged above this note. Its baseline `b71084b` is now an ancestor of main (966be20 at the time of this note). `demo_s1.bat` and the `s1_demo` runtime it names are development tooling. The product entry is `tse.exe` ([CURRENT_VERSION.md](CURRENT_VERSION.md)). The card stays **Verification / partial / candidate**. This is not owner visual approval, installed M1 acceptance or release clearance. See [CONSOLIDATION.md](CONSOLIDATION.md).
