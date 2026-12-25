# Finish the open Screamer 1 engineering checks

## Goal
Resolve remaining reproducible problems across the active issues as one local acceptance effort on top of the staged candidate. Preserve that candidate and patch for comparison. Leave the unrelated protected worktrees, profiles, installed files, World, Screamer 2 and Rally untouched. Keep derived evidence private.

## Measurements and approach
- #56 and #57. The last Low night rain medians on the integrated adapter were 39.053 and 47.435 ms. Investigate actual GPU costs, including depth work and overdraw. Target a 33.33 ms frame budget with an explicit low-end path and unchanged driving. Identify first-use and setup stalls. Verify repeated sessions, DLSS and split screen including the original delays.
- #54 and #239. The last batch had ten timeouts retried on a lower difficulty and two layouts without complete comparative laps. Recheck with better driving on the selected tier, without changing game rules or classic traces.
- #42, #43, #58, #69, #180, #310 and multiplayer. Check remaining automated coverage, exercise installed input and audio where possible and keep subjective or unavailable checks explicit.
- #55 and #59. Rebuild the private package when code changes. Verify provenance and package contents, identify outstanding decisions, preserve existing DCO scope, and do not release without authority.

## Tests and evidence
Compare against the previous candidate by hashes, timings, image differences and regression tests. Run affected suites, private acceptance scripts and a release build. Retain all trials and record limitations. No game-derived data in source or public artifacts.

## Windows trials and acceptance tooling
Direct timestamps on the integrated GPU at 854 by 480 showed medians of 7.69 ms in lamp depth, 27.48 ms in the opaque pass and 8.01 ms in vegetation. Limiting the existing ranked light list to two groups reduced these to 3.12, 17.91 and 4.47 ms. Keep this only on shared-memory Low effects and respect explicit light counts. No physics or timing changes. Use Streamline allocation after constants and tags with a separate token from the first actual evaluation. Two prototypes using incomplete inputs or the first frame token were rejected. A separate counter starting at zero reduced the trial peak to 19.81 ms. Check every upscaling mode.

Window probes isolated startup, car-picture preparation, resource queues and teardown. Keep window messages on the owning thread while device initialization and resource release run in the existing worker. Cache the two backdrop pictures during grid loading. Check the loading screen stays responsive and accepts close during startup.

In the enhanced live trackside view the local engine had identical near and far peaks before this change. Preserve telemetry and apply the spatial gain, pan and pitch. Countdown calls previously fell one frame behind at some accumulated steps. Reuse the display step. Verify with synthetic samples at six frame rates.

The private driver finished the ten checkpoint losses at their initial levels. The original matrix checker enforces the autopilot session label. Add a separate, explicit retry option for local controls or reference points, retaining the original tier, recording their digests and enforcing the correct session label, grid and complete replay. Reject ambiguous, empty or altered input files. Keep the existing default retry and original report intact.

## Candidate evidence

The private 11-member ZIP has SHA-256 `fe7622bea2e2b298506c051e989547225d27b51aaf11c311f5cd0a66278346b9`. The packaged and instrumented-folder engines both hash to `400ebca291be63cc139dbfa887c4e9cc5595ccda768fd6f6c1d39f6c7c62154d`. Only the two executables changed in the archive. The audit verified four notice hashes and 65 generation files. The content receipt is `c5db7dfccbda979f30a78e02ba1dc89f94bd2ea91207ef1cab1d3cf5148d2ab3`.

The full matrix was byte-identical to the previous run. SHA-256 `eb8f34055e3ed62fdfa1d4cfab3a6422bcaf4b717a8a55c9ca981cb4c7f03ac9` includes 146 finishes and ten autopilot timeouts. All ten finished at their original difficulty with alternate driving. The separate retry report hashes to `750c7584edc5f827b2a57ff603d1811a40c64d9bc30353ae37594e656cdaa289`. Combined results cover 468 laps and 2,243,856 poses. The original easier retry report also matched. In matched races all 216 rivals completed their measured lap. OVERDRIVE cut the first-place time by 3.100 to 3.704 percent and fifth-place time by 3.022 to 3.298 percent across the twelve layouts. Two of 43,229 paired player telemetry rows differed. Keep them distinct from the original-level regression checks.

All 15 native suites passed. Eighteen menu scripts passed 1,572 assertions, with 129 further checks. Eighty-four menu images at four sizes matched the previous reference. Scripted Windows pointer messages changed an option, opened records, went back through the submenus, returned from car to track selection by both arrow and right click, and started a race at 960 by 720 and 1280 by 720. The two retained replays reproduced 6,495 poses in order. The maintainer accepted HD replay framing, independent indicator phase and the playback error wording for 1.0 in #58.

On the shared-memory Radeon the Low median fell to 23.745 and 27.361 ms at the two test sizes. The explicit five-group override reproduced the original image at 854 by 480. Other quality levels still need a sufficiently powerful GPU. On the RTX 4070, DLSS Quality and Balanced peaked at 17.711 and 16.686 ms. Split-screen peaks were 38.958 and 33.100 ms. Window probes on setup and launch peaked at 68.475 and 79.556 ms, down from 452.146 and 192.196 ms. The car row still displayed loading during a one-second wait. One probe during shutdown took 160.838 ms. Closing during startup exited cleanly both with and without Streamline.

Keep the complete traces and measurements in the private QA directory. The system Python failed the generation recipe check, so run the complete suite in the pinned environment. Hardware play, listening and distribution review remain independent decisions.

## Extended checks

Twenty release sessions produced 24,880 driving intervals with a peak of 84.448 ms on the Radeon. None exceeded 100 ms. The two 7,800-frame drives peaked at 33.329 ms in daylight and 36.498 ms in native 4K night rain. Keep the 50.683 s loaded startup as a miss alongside the separate 27.159 s repeat. The two runs had identical driving traces. A total of 216 pixels differed in the final 4K image. The separate 900-frame recording peaked at 58.269 ms. See the [release checks](../S1_RELEASE_CHECKS.md) for measurements and reproduction.

The 156 short trace hashes matched the previous candidate. Both public sample packs passed. Both upgrade paths preserved all seven seeded profile files through rollback and reactivation. All 33 local network processes passed direct, relayed and automatic matching checks. The impaired runs included delay, loss and continuation after disconnect. No physical XInput device was connected.
