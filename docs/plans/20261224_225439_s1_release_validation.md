# Screamer 1 release candidate validation

## Goal and scope

Validate local phases 1 through 4 against the unified source. Leave World, Screamer 2 and Rally frozen. Preserve all prior work and the existing playable installation. The contributor certified the DCO for the whole candidate and authorized one signed-off local commit. Keep GitHub and main unchanged.

## Measured baseline

The [consolidation](20261224_220257_consolidate_s1.md) produced staged tree `961e39a2675c603508eee8eeb789520d0cf58a4f` on base `0d24975`. A 1080p run during the Python suite had a 321.754 ms frame, including 320.990 ms of update and 0.001 ms waiting for a GPU fence. The isolated repeat peaked at 33.078 ms. The two short simulations per entry and layout in the earlier matrix did not establish race completion. Seven-driver loopback passed, and physical controllers and external networking remain unverified.

## Design and verification

1. Profile the update path and distinguish execution, blocking and scheduling. Test a targeted fix where supported by evidence. Repeat long native, raster and upscaled sessions, including concurrent load. Check all intervals against 100 ms and preserve driving traces. Record resource usage and any failures.
2. Verify race completion across the generated layouts and vehicle entries, championship, unlocks, replay, audio and input with the available local fixtures. Inspect representative visual results and report any gaps that require real players or hardware.
3. Check OVERDRIVE progression and balance evidence. Exercise split screen, direct LAN and online on private loopback. Improve relay robustness and test network impairment without hosting a public service. Keep physical and WAN coverage distinct.
4. Rebuild, validate the package, notices, install, upgrade and rollback in a separate sandbox. Run native, Python and script tests. Update the release documents with the measured results. Record a separate verified local source checkpoint and replayable patch. Keep the existing checkpoint intact.

## Progress

Started from the unmodified consolidation checkpoint. The earlier acceptance report and installation remain available as controls.

The longer test exposed a limitation of the diagnostic autopilot. A manual entry remained stationary until TIME OVER because the automatic test driver never presses a gear key. Use a separate opt-in test flag. Issue individual shift presses at fixed steps using the existing shift points, without changing manual driving or existing invocations. Compare all original smoke traces.

The long simulations exposed excessive visual suspension travel in non-sliding rivals. The worst case so far reached 402.3 mm with no lateral momentum. One probe showed nearly level road beneath a shell still pitched by 0.13. Another showed opposite corners loaded well beyond the spring stroke. Rechecking full tread support and fitting the bank reduced that case to 236.2 mm, but a twisted section still lifted a different rival by 295.2 mm. Apply the existing verge reach constraint in the fitted plane to conflicting supports, after saving the contact pose. Check the actual drawn body with the unchanged 250 mm criterion and compare replay and trace results.

## Candidate checks

- Four focused reruns peaked at 200.0 mm each. The 535 native driving assertions include launch, upshift, braking and downshift checks with the diagnostic driver. The actuator follows the existing manual shift queue. It is inactive without the new opt-in flag.
- The packaged engine digest is `1e2f93ec07165896294ee2faf8f8fc567d71dd3bc88330df3f0a6b14ee32da1f`. The private v0.0.0 ZIP digest is `cd0ceb5c47ef222bfcf7bad17f4065dcddcadb858fc1baed79d59a1e0b94b2ee`. The version is the packaging tool's local placeholder. The same bytes drive the full matrix.
- The earlier 321.754 ms stall did not repeat in the 3,000-frame control running alongside the 91 repair and body tests. It peaked at 33.110 ms. No evidence proves a specific cause. Limit nested numerical worker pools by default in the Python runner and use below-normal Windows priority for the runner when started at normal priority. Keep game priority unchanged. Under frame logging, split update into controls, scene, camera/audio and overlay/effects. Record coarse thread CPU time to distinguish execution from time spent waiting. Preserve the existing wall time, CSV, thresholds and loading boundary.
- During simultaneous installation checks, the Python suite, background race simulations and a native suite, the 7,800-frame 1080p run peaked at 84.397 ms. The full trace matched the prior release. An initial native unit run caught the old timing fixture's phase count. The updated phase wall time and restore tests passed on rerun, as did all ten suites. The initial career harness invocation omitted its required scripted results. With its documented sequence, all 20 menu scripts passed 1,409 assertions.
- The new package verifier passed two clean installations, upgrade, rollback and reactivation with distinct engine hashes and the same v105 content. It verified the package inventory, notices, one generation payload, installed manifest and files, selector, installed menu and a synthetic profile. Existing installations are untouched.
- The relay bounds partial frames and slow clients and checks finite packet state. Private seven-driver runs exercised both transports, with and without simulated loss and delay. Physical XInput slots were all disconnected. External network and hands-on checks remain separate.

## Integrated workload

The private build finished 146 of 156 three-lap combinations on the original level rotation. The other ten reached TIME OVER normally, including two OVERDRIVE attempts. All ten finished in separate level A tests. This gives one complete run per combination, 468 laps and 2,268,116 replay frames matching car positions and drawn bodies. All 17 body failures from the automatic pilot passed and the largest offset across both gearboxes was 223 mm. The matched 84 automatic and 13 manual pilot comparisons preserved the outcome, lap count, times, positions and compared-frame counts. Every earlier 16-second trace matched byte for byte. The checker verifies the executable, receipt, ordered entries and each prior timeout log before a retry. The primary evidence remains intact.

The seven-driver loops logged 243,740 normal and 330,140 impaired car frames. All 28 clients and hosts passed. With seeded 8% outbound loss and 60 ms receive delay, measured peak round trips ranged from 120.8 to 122.0 ms. After host departure the six clients continued with AI for 6.30 to 8.07 seconds on LAN and 11.27 to 13.27 seconds via the relay. The split-screen windows measured 800 by 300 and 800 by 299 with 1,194 remote samples in 1,200 rows. These tests use private loopback.

## Residual performance investigation

During concurrent work, the first native 4K run peaked at 660.818 ms in frame 206. The scene occupied 655.832 ms but total main-thread CPU time for that frame was only 15.625 ms by coarse OS accounting. A second stall at frame 4 took 103.768 ms, with 89.935 ms at the fence. Repeating without and with tracing peaked at 31.649 and 32.360 ms respectively. The two traced runs matched on both image and simulation. The observed blocking event has no proven cause.

The 4K raster path showed a repeatable startup issue. The 900-frame run peaked at 177.189 ms in frame 3, with 165.981 ms in the fence wait. The measured adapter clock was 285 MHz near the first vegetation frame. Waiting on the swap chain moved the delay to acquire with peaks of 176.414 and 200.414 ms. Eight and 32 repetitions of the enabled post-processing passes still allowed peaks of 150.963 and 112.486 ms in separate diagnostic builds. Four passes took about 1.5 to 1.8 ms on the ready adapter and 3.7 to 4.7 ms at low clocks. Test bounded preparation during loading using 2.5 ms as the readiness point between those ranges. Stop after 200 ms or 64 batches even when the adapter stays slow. Apply only to native high-resolution work. The probe must never present, step the simulation, evaluate DLSS, change a system setting or omit a frame-log interval.

The bounded preparation experiment passed six diagnostic launches. In three alternating pairs the control peaks were 37.394, 42.256 and 38.110 ms. The experimental peaks were 53.750, 55.224 and 65.393 ms. Keep that experiment out of the candidate. The final two 1,800-frame VSync runs in 4K night rain peaked at 46.750 ms in raster and 33.052 ms with DXR. Across 21 candidate sessions, seven of 22,839 intervals exceeded 100 ms. Keep P0 open pending correlated scheduling and GPU traces during a failing run.

## Local release decision

The [release checks](../S1_RELEASE_CHECKS.md) record the limits of the evidence. All 50 optional tests skipped during the 970-test run passed separately. All 31 focused regression tests passed, including the two additional retry checks. The new executable and ZIP remain separate from the existing installation. No public release is approved. Human input, listening, a second machine and WAN checks, older content migration and distribution review are still outstanding.

Save a full binary patch relative to the base revision, replay it into a separate index and compare the resulting tree with the candidate before committing. Verify the commit parent and tree, the contributor's sign-off and the AI credit. Compare the other checkouts and branch tips with the preserved inventory.
