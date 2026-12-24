# Screamer 1 local release checks

## December 25 candidate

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
python -B tools/check_s1_multiplayer.py --exe $engine --track "$content/MAP1.scrm" --out work/check-grid
python -B tools/check_s1_multiplayer.py --exe $engine --track "$content/MAP1.scrm" --out work/check-loss --impaired
python -B tools/check_release_upgrade.py --candidate work/rc-final --previous work/previous --previous-content work/previous-content --content $content --originals work/originals
python -B tools/check_s1_pacing.py --frames 1800 work/audit/rc-play-raster/frames.csv work/audit/rc-play-native/frames.csv
```

The full checker returns a failure for any missing finish. Use the retry command only for isolated checkpoint losses. The checker verifies the original logs and identities before retrying. Keep both result files.

## What remains

- Capture scheduler and GPU activity during a failing 4K run. Investigate the scene update delay and first-frame fence waits separately. Repeat under load and on other adapters with the same 100 ms limit.
- On a second machine and a private network, test direct play, the relay and disconnects. Repeat on a real WAN. Two players need to check split-screen input isolation. No physical XInput device was connected during this review.
- Play through the championship and unlock OVERDRIVE with human controls. Check the balance against AFTERBURNER. Review the [original flow differences](S1_ORIGINAL_FLOW_INVENTORY.md), the replay camera and blink phase, [commentary and paired mixes](S1_RACE_AUDIO.md), vehicle paint, mirrors, lighting, damage and weather across the layouts.
- Review the interactive first-run wizard and real player profiles. Confirm distribution scope, notices, rights and release media with the maintainer. Review and verify any tagged output before publication.
