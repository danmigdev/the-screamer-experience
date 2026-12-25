# Screamer 1 local release checks

## Current Windows candidate

The [remaining checks plan](plans/20261225_195901_s1_remaining_checks.md) describes the changes and private test conditions. The archive is private. All measurements below refer to these SHA-256 identities. Older sections cover other builds.

| Item | SHA-256 |
| --- | --- |
| Windows ZIP | `fe7622bea2e2b298506c051e989547225d27b51aaf11c311f5cd0a66278346b9` |
| Engine | `400ebca291be63cc139dbfa887c4e9cc5595ccda768fd6f6c1d39f6c7c62154d` |
| Generated content receipt | `c5db7dfccbda979f30a78e02ba1dc89f94bd2ea91207ef1cab1d3cf5148d2ab3` |

**Frame times.** On the same Windows PC, 20 matched release sessions recorded zero driving intervals above 100 ms out of 24,880. The previous build recorded three. Both runs count the first logged interval. The test covers two adapters, native resolution, raster, DLAA, all four DLSS settings, two split sessions and two 7,800-frame drives. No debug layer was enabled for these measurements. Optional NVIDIA tests used the same executable with local runtime libraries.

| Workload | Previous peak (ms) | Median (ms) | p99 (ms) | Peak (ms) |
| --- | ---: | ---: | ---: | ---: |
| RTX 4070, native 4K night rain | 31.716 | 23.188 | 32.488 | 45.978 |
| Extended native 4K night rain | 47.565 | 20.648 | 30.900 | 36.498 |
| Extended 1080p daylight | 38.248 | 16.531 | 28.004 | 33.329 |
| DLSS Quality | 101.538 | 13.808 | 15.760 | 17.711 |
| DLSS Balanced | 119.417 | 11.558 | 13.992 | 16.686 |
| Split screen, first run | 105.231 | 16.512 | 31.429 | 38.958 |
| Radeon Low, 640 by 480 | 47.817 | 23.745 | 31.282 | 33.828 |
| Radeon Low, 854 by 480 | 61.759 | 27.361 | 33.619 | 37.848 |
| Radeon, 960 by 720 | 81.976 | 65.309 | 81.781 | 84.448 |

The highest private allocation sampled in a single renderer process was 3,934.64 MiB. The split parent excludes its renderer children. Loading is separate. A native 4K start under concurrent load took 50.683 s to first present, above the proposed 45 s target. The extended night session took 41.449 s. A separate 1,200-frame repeat with less concurrent work started in 27.159 s. Its driving trace matched the slower start. In the final image, 216 of 8,294,400 pixels differed, with a maximum channel change of 13 out of 255. The old one-second driving hitch did not recur. These samples cannot rule out scheduling delays on other runs. A 160.838 ms window response during shutdown and a visible car loading wait remain distinct from driving intervals.

Streamline now allocates DLSS resources before the first visible evaluation. The driving traces matched for all 16 sessions with traces. The native 4K images matched, while the upscaled images can differ slightly. On shared-memory Low, reducing the active headlight groups changes distant illumination. At 854 by 480, `--look lightCars=5` restored the previous image exactly and raised the median to 47.632 ms. The default 960 by 720 configuration on the same adapter still falls below 30 fps in night rain.

**Driving and replays.** All 156 short traces matched. The matrix CSV SHA-256 is `c78aabb50cf99b8e8899622544c4a0cd3e733efc800f15ae17b9bd8a37dae0a2`. The three-lap matrix preserved the 146 autopilot finishes and ten checkpoint losses. Each of the ten finished with different inputs at its original difficulty. The combined 156 finishes cover 468 laps and 2,243,856 replay poses. The maintainer accepted the three [replay differences](RELEASE_CANDIDATE.md#differences-and-limitations) for 1.0.

**Menus, multiplayer and setup.** All 84 menu previews at four sizes matched. The two split tests each recorded 1,799 remote samples. Thirty-three local network processes exercised direct races, the relay, simulated delay and loss, automatic matching and host departure. No body measurement exceeded 250 mm in 674,730 car frames. No physical XInput device was connected. Both upgrades from v47 and v99 preserved all seven seeded profile files through rollback and reactivation. The 11-member archive passed inventory and pinned notice checks. Human play, audio and image review, separate machines, WAN tests and distribution review are still outstanding.

## Earlier pipeline startup measurements

The [startup and verification plan](plans/20261225_183017_s1_open_issues.md) identifies the baseline and the diagnostic builds. The updated ZIP SHA-256 is `0d70893e3fee95b7dfb45994fda9ee86cbda330644bff0c081c52bf3dbbf2ed6`. The updated engine SHA-256 is `402063f855d9b19d1a0cec119ae54ec3232eabdc7b07825798062697731e3c32`. The archive contains the same eleven allowed members as the preceding local build.

On an RTX 4070, a native 4K night race in rain took 47.734 seconds from session entry to first present. Preparing the ray-traced scene pipeline alongside independent graphics pipelines reduced this to 42.551 seconds. The 1,200-frame comparison reproduced the previous package's final image and driving trace. The updated run peaked at 31.716 ms over 1,199 driving intervals. Concurrent work and driver caches can affect startup. Recheck the target machine and the tagged build before distribution.

## Preceding recording, replay and shared-memory build

The [follow-up plan](plans/20261225_183017_s1_open_issues.md) covers the local build after e6e3475. The private archive SHA-256 is `73f9fb406ed6b1b19009781259fcd003b2cb55523f22723fd0a81983a78f2eab`. The engine SHA-256 is `6a876c5e6f5a4da91a4900b4e65864a4c41cce3a59b57f2c54a55efddd4bf254`. Results in the earlier sections below belong to their own builds.

| Matched workload | Median before (ms) | Median after (ms) | New p99 (ms) | New peak (ms) |
| --- | ---: | ---: | ---: | ---: |
| 1280 by 720 silent recording on RTX 4070, native raster | 33.481 | 23.471 | 42.766 | 51.534 |
| Radeon shared memory, Low 640 by 480 | 41.553 | 36.371 | 40.386 | 40.919 |
| Radeon shared memory, Low 854 by 480 | 49.113 | 43.740 | 49.768 | 52.631 |
| Radeon shared memory, 960 by 720 | 71.442 | 62.430 | 70.458 | 73.353 |

The recording had zero intervals above 100 ms out of 899, down from 54. Both files contain 900 frames at 60 fps. The driving traces match. Video compression changed, so the two H.264 outputs differ. The writer copies each frame into a bounded queue. If the encoder cannot keep up, a full queue still makes the producer wait. The output keeps its initial even dimensions across resizes. Larger frames are cropped and smaller frames padded with black.

All three Radeon reference images matched pixel for pixel. The proposed 33.33 ms median for this shared-memory GPU remains unmet in night rain. For native RTX 4070 4K, the proposed limits are 25 ms median, 35 ms p99, 100 ms per driving interval and 4 GiB private process memory. Measure loading separately against a proposed 45 s target. With `--frame-log`, the log now reports session entry to first present. In menu sessions this can be a loading image. Measure time to control separately. These targets await agreement.

The saved replay test now checks the full ordered pose sequence. Reloads of two one-lap races reproduced 3,127 and 3,368 poses, including the first after loading. This corrects the headless check and leaves the replay format unchanged. Opening shared Settings over the stereo in a menu-launched race held the simulation clock at 2.367 s through both overlays.

## Earlier December 25 candidate

The [release plan](plans/20261225_000706_s1_release.md) identifies the individual builds. The private candidate ZIP SHA-256 is `c86bd2faa9e81977d1ada7b64391bd32cf8edb0fb9c53643b5333445941a1efe`. The engine SHA-256 is `8e9cc67fe3bee9111ddaee00bb0273984f7674785de30641b1d501efa711e8db`. This is a local package. A tagged build needs its own checks.

| Check | Evidence | Limits |
| --- | --- | --- |
| Installed navigation | 1,447 checks across 21 scripts including the complete route from shared Settings through the introduction and selectors to a normal race | Synthetic input does not establish human acceptance |
| Layout | 21 distinct CPU previews at each of 960 by 720, 1280 by 720, 1680 by 720 and 1152 by 720 | CPU lists are independent of the live 3D menu scenes |
| Audio choices | Original and Off cycle and survive settings reload. A retired folder setting loads as Off. The stereo retains its independent controls | Listening review is separate |
| Release contents | Eleven allowlisted files including the engine and setup. The embedded generator contains 63 locked sources and two recipe revisions | See the [release review](RELEASE_CANDIDATE.md) for attribution, acceptance and distribution decisions |

### Frame-time investigation

Using the same 1080p workload, the first build caught a 123.203 ms frame at 4690 with 106.361 ms in a trace write. A subsequent build with a bounded trace buffer spent 19.000 ms on frame 4690. Neither run filtered startup or changed the time limit. The older 660.818 ms sample did not have per-operation data and cannot be attributed to that same call.

| Load test on one RTX 4070 | Intervals | Median (ms) | p99 (ms) | Peak (ms) | Over 100 ms |
| --- | ---: | ---: | ---: | ---: | ---: |
| 1080p, before buffering | 7,799 | 16.569 | 28.674 | 123.203 | 1 |
| 1080p, buffered | 7,799 | 16.554 | 28.459 | 38.288 | 0 |
| 4K native DXR, before buffering | 7,799 | 21.392 | 31.990 | 40.863 | 0 |

Both 1080p traces have SHA-256 `ac64978dbc5eb86aff3f10cd54fe7a53281e60a3d26e00fd865dc6aede7b1f66`. The first two 4K fixed-length comparisons at 1,200 and 900 frames reproduced both the earlier traces and the final PNG files exactly. These controlled comparisons predate the final CPU preview correction. Keep results for the tested PR revision with its CI and acceptance records.

### Checking content migration

Use the reproduction commands below with an independent previous package and its own generated content. Pass `--previous-content` to test a change of content version as well as a binary update. The checker verifies each stage against its own inventory, checks that the active menu opens, and compares the seeded profile tree byte for byte after upgrade, rollback and reactivation.

## Earlier signed integration

The release is private. The [validation log](plans/20261224_225439_s1_release_validation.md) identifies the builds and measurements. The [release notes](RELEASE_CANDIDATE.md) list the decisions still reserved for the maintainer. World, Screamer 2 and Rally remain frozen.

## Race results

The first full run rotated difficulty by paint and gearbox entry. The driver started tenth with nine rivals. An explicit test option allowed it to press the manual shift keys. No test grants the player an award.

| Measurement | First run | Separate retry |
| --- | ---: | ---: |
| Layout and vehicle combinations | 156 | 10 |
| Three-lap finishes | 146 | 10 |
| Checkpoint timeouts | 10 | 0 |
| Compared replay frames | 2,122,491 | 145,625 |
| Replay pose differences | 0 | 0 |
| Maximum body displacement | 223 mm | 200 mm |
| Car frames beyond 250 mm | 0 | 0 |

Every combination completed three laps at least once. The ten retries were on difficulty A, so the first run still records the original losses. OVERDRIVE accounted for 22 finishes in 24 attempts. In a separate matched pair with nine rivals on one layout, the fastest rival finished 3.325% sooner on OVERDRIVE and the median rival finished 3.300% sooner. See the [earlier balance study](plans/20261224_190012_optional_difficulty.md) for all twelve layouts. A human win on AFTERBURNER in a normal race with opponents unlocks OVERDRIVE.

The native suites cover manual shifts, tyres, input, menus, replay, time attack, sound, presentation and setup. The content-backed scripts passed 1,409 assertions in 20 menu scripts. The separate installed progression review covered 960 checks, some of which overlap. The original 156 short race traces matched byte for byte.

## Multiplayer

Seven drivers raced over private loopback on LAN and through a named relay room. The normal runs checked 243,740 car frames. A second pair of runs applied 8% simulated outbound message loss and 60 ms receive delay. Peak reported round trips were 120.8 to 122.0 ms across the 14 processes. All 330,140 car frames passed the same body check. Every client continued with AI after the host left. This covered 6.30 to 8.07 seconds of offline driving for LAN and 11.27 to 13.27 seconds for the relay.

The split-screen check observed two live child windows and a remote driver in 1,194 of 1,200 samples. Automated checks also cover partial relay frames, invalid states, room separation, departure, slot reuse and slow readers. The relay has no player authentication or transport encryption. Keep it private.

## Frame pacing

The [local follow-up](plans/20261224_233101_s1_pacing.md) records the offscreen preparation, trace allocation changes, low-clock controls and package reruns. The figures below describe the earlier signed candidate at `53852cd`.

**The 100 ms requirement remains open.** On one RTX 4070, 7 of 22,839 intervals exceeded 100 ms in 21 sessions. Five occurred in standard rendering paths and two in diagnostic runs using the waitable swap chain. All startup intervals count. The table shows selected sessions. Scene, tracing and competing workloads varied across runs.

| Session | Intervals | Median (ms) | p99 (ms) | Peak (ms) | Over 100 ms |
| --- | ---: | ---: | ---: | ---: | ---: |
| 1080p with concurrent tests | 7,799 | 16.571 | 28.982 | 84.397 | 0 |
| 4K native DXR with concurrent tests | 1,199 | 22.504 | 31.811 | 660.818 | 2 |
| 4K native DXR repeat | 1,199 | 21.610 | 30.774 | 32.360 | 0 |
| 4K raster | 899 | 17.080 | 31.829 | 177.189 | 1 |
| 4K DLSS Quality with local optional libraries | 1,199 | 21.753 | 30.781 | 94.400 | 0 |
| 4K rainy night, raster with VSync | 1,799 | 16.512 | 27.434 | 46.750 | 0 |
| 4K rainy night, native DXR with VSync | 1,799 | 17.855 | 29.922 | 33.052 | 0 |

On the slowest frame, scene update occupied 655.832 ms of wall time. The main thread used about 15.625 ms of CPU time over the full frame. The trace and final image matched the repeat. A separate 4K startup stall spent 165.981 ms waiting for a GPU fence. Extra GPU preparation gave no consistent improvement in alternating trials and was left out.

Mid-run samples of total device memory were 2,767 to 2,771 MiB at 1080p, 3,198 to 3,201 MiB on the native 4K repeat and 3,481 MiB in DLSS Quality. These include other processes. The game used 685 to 704, 691 to 700 and 898 to 902 handles respectively. Longer testing is needed to assess resource growth.

## Installation and regression tests

The private 11-file ZIP uses the local version placeholder v0.0.0. Its SHA-256 is `cd0ceb5c47ef222bfcf7bad17f4065dcddcadb858fc1baed79d59a1e0b94b2ee`. Setup verified the candidate and previous build in independent clean installations, then upgraded, rolled back and reactivated the candidate. Each stage checked the installed runtime, 372 generated content files, selector and menu. The test profile survived all three version changes. The player's installation remained untouched.

All ten native suites passed. The Python suite ran 970 tests with 50 skipped. All 50 passed separately with the required fixtures. A final run of 31 focused tests passed, including two new retry checks added after the main run started.

## Reproduction

Run the following PowerShell commands in the repository checkout. Set the paths to the private package, previous package, local originals and generated content. Use a new output directory for each run.

```powershell
$engine = 'work/rc-final/package/bin/tse.exe'
$content = 'work/content'
python -B tools/check_s1_candidate.py --exe $engine --content $content --out work/check-short
python -B tools/check_s1_candidate.py --exe $engine --content $content --out work/check-full --full
python -B tools/check_s1_candidate.py --exe $engine --content $content --out work/check-retry --retry-timeouts work/check-full
python -B tools/check_s1_candidate.py --exe $engine --content $content --out work/check-same-tier --retry-timeouts work/check-full --retry-inputs work/alternate-driving
python -B tools/check_s1_multiplayer.py --exe $engine --track "$content/MAP1.scrm" --out work/check-grid
python -B tools/check_s1_multiplayer.py --exe $engine --track "$content/MAP1.scrm" --out work/check-loss --impaired
python -B tools/check_release_upgrade.py --candidate work/rc-final --previous work/previous --previous-content work/previous-content --content $content --originals work/originals
python -B tools/check_s1_pacing.py --frames 1800 work/audit/rc-play-raster/frames.csv work/audit/rc-play-native/frames.csv
```

The full checker returns a failure for any missing finish. Use the retry command only for isolated checkpoint losses. The checker verifies the original logs and identities before retrying. Keep the original results and all retry reports. By default a retry uses A, or B for an original A run. For an original-tier retry, give `--retry-inputs` a private directory containing exactly one control script (`<case>.txt`) or reference path (`<case>.csv`) for each timeout. Match the original case filenames without the extension. The checker records the input digests. A finish with different driving establishes that the case is finishable. It does not erase the autopilot loss.

## What remains

- Capture scheduler and GPU activity during a failing 4K run. Investigate the scene update delay and first-frame fence waits separately. Repeat under load and on other adapters with the same 100 ms limit.
- On a second machine and a private network, test direct play, the relay and disconnects. Repeat on a real WAN. Two players need to check split-screen input isolation. No physical XInput device was connected during this review.
- Play through the championship and unlock OVERDRIVE with human controls. Check the balance against AFTERBURNER. Review the [original flow differences](S1_ORIGINAL_FLOW_INVENTORY.md), [commentary and paired mixes](S1_RACE_AUDIO.md), vehicle paint, mirrors, lighting, damage and weather across the layouts.
- Review the interactive first-run wizard and real player profiles. Confirm distribution scope, notices, rights and release media with the maintainer. Review and verify any tagged output before publication.
