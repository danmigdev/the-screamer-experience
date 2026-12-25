# Screamer 1 local acceptance

This is a private integration test. The maintainer has not signed off version 1.0.
The [release draft](RELEASE_CANDIDATE.md) and [package review](plans/20261224_191833_candidate_review.md) cover distribution separately.

The [unified candidate checks](S1_RELEASE_CHECKS.md) supersede the short-run coverage and performance figures below. The earlier evidence is retained for comparison.

## Performance update

The [frame pacing report](plans/20261224_213351_race_stalls.md) covers the later performance build and its installation. The measurements below describe the previous candidate and the stalls that prompted this change.

## Previous candidate

- Base revision `0d24975` with local PR changes at `90e1ede` and `2f1b71f`, plus the [roadmap work](plans/20261224_185857_s1_roadmap.md).
- The previous engine SHA-256 was `7e1eda10188f2284ea86e9d2db4836e7c97a096e5ac7bdb4932aef645807b24f`. The [reviewed ZIP](plans/20261224_191833_candidate_review.md) is marked v0.0.0. There is no release tag.
- The installation uses CPU v105, recipe SHA-256 `443e75fa4fe021734f07968b0a3e377fcf225343c0fb8b70e192b00e0b2fd695`. The local receipt SHA-256 is `c5db7dfccbda979f30a78e02ba1dc89f94bd2ea91207ef1cab1d3cf5148d2ab3`. Both the install check and the installed runtime digest matched the package. Run `work/play/tse.exe` in the integration checkout.
- The initial integrated engine SHA-256 was `f3a6d9018b6b08cd364d62edd6a6a288d3c673f7c03a7b9ae5de57e3b86d883f`. It supplied the full matrix, videos and benchmark table below. Later engine changes bound the rendered pose of network cars after contact.
- The initial matrix uses the local Real-ESRGAN v102 generation. Recipe SHA-256 `cb5db498c05bf3284e3aa46e5a8d98f9790ed3e47a0cd2be407f50615ca57d89`. The same engine installed and verified it as a separate version. The original installation and profiles remain independent.
- Private logs, traces and videos stay under the integration checkout's ignored `work/qa` folder. No assets or user paths belong in the repository.

## Automated evidence

The initial integration suite discovered 952 tests, with 50 skipped and no failures. The 50 were exercised in separate runs with their required fixtures, including raw exports, a fitted scene, the optional graphics checks, offline dependencies and local CD audio. The loud synthetic audio diagnostic reached a gain of 0.798 against 0.800. The threshold is unchanged. The owner's disc image passed the mix test. See the [audio review](S1_RACE_AUDIO.md) for what still needs listening.

All 156 cases ran with each content version. The 156 pairs of driving traces matched. After the network changes, the packaged engine reproduced all 13 selected cases spanning every layout and entry, and passed the 39 local content tests again. The installed engine passed 1,409 assertions in 20 menu scripts.

## Coverage and remaining work

| Area | Observed | Still to check |
| --- | --- | --- |
| Layouts and entries | `tools/check_s1_candidate.py` enumerates the receipt's forward and reverse tracks and automatic and manual paint entries. Each 16-second run checks the selected car, gearbox, difficulty, green light and nonempty trace. | Inspect paint and detail visually in each camera. Short simulations do not establish full race completion. |
| Difficulty | A through E and OVERDRIVE rotate across the entries of every layout. A separate [pace check](plans/20261224_190012_optional_difficulty.md) covered 3,888 opponent laps and 60 unchanged original trace pairs. | Human handling and balance, including the final unlock. |
| Original flow | Normal, championship, time attack, cone challenges, slalom, saved replay, records, controls and setup have automated coverage. See the [inventory](S1_ORIGINAL_FLOW_INVENTORY.md) for individual differences and the [finish review](plans/20261224_190929_race_end_replay.md) for the frozen black interval. | Maintainers must decide the remaining differences. Replay camera radius, exact blink origin and unavailable recordings need review. |
| Controls and ratios | The candidate rendered 21 CPU menu previews at each of 960×720, 1280×720, 1680×720 and 1152×720. The title and graphics pages explain fallback. Pointer, keyboard and right-click were exercised on the live engine. | Physical gamepad, hot-plug and a full mixed-input playthrough across all display changes. |
| Audio | A real local CD switched tracks after a frozen race clock. A separate scripted race opened the older pack's text fallback twice, changed independent levels to 65, 80 and 70, and wrote the profile. See [race audio](S1_RACE_AUDIO.md) for the paired mixes and commentary. | Listening decisions on the 16 matched pairs, additional commentary triggers and saved replay limitations. |
| Multiplayer | All four launch requests passed. Seven drivers raced on loopback with direct UDP and again through a named relay room. The largest body offsets were 190.6 mm and 200.0 mm respectively. None of the 243,740 car frames exceeded 250 mm. Split-screen showed two live views and a remote driver in 686 of 750 samples. | Two physical machines, WAN latency, sustained network loss and live two-person input. Use a private network or VPN. The relay has no authentication or encryption. |
| Graphics and effects | Timed chase, interior, static and orbit cameras. Clear, rain, fog, rain with fog, dynamic, overcast and cloudy presets at hours spanning midnight through daylight and evening. Logs show geometry, vegetation, damage resources, contact sparks, skid segments, spray and shadows where enabled. | Human review of materials, ground relief, glass, reflection artifacts, moving lamps, tyre smoke, scorch, deformation, damaged scenery, bloom, blur, temporal history and vegetation across every layout. |
| Additional modes | Destruction has menu and audio tests. World, Screamer 2 and Rally remain unavailable. | No claim of release acceptance for the frozen projects. |

### Automatic matchmaking under simulated delay

Three packaged engines joined the same loopback relay without specifying a room. A private test scheduled each relay write with a 50 ms delay in each direction. Both clients reported round-trip estimates around 90 ms. Every trace showed both other drivers after 23 seconds of race time. All three body checks passed, with a maximum offset of 192.2 mm. This exercise used local scheduling and no intentional packet loss. It cannot establish behavior on a real wide-area network.

## Frame times

The initial QA executable ran a native 1920×1080 ten-car race with VSync and DXR on, Streamline and damage off. The trace SHA-256 was `ac64978dbc5eb86aff3f10cd54fe7a53281e60a3d26e00fd865dc6aede7b1f66`, byte-identical to the earlier joint check. The 7,799 intervals averaged 17.925 ms with a median of 16.524 ms, p99 of 28.775 ms and maximum of 33.141 ms. No interval exceeded 100 ms.

The additional runs below used the same executable with VSync off on one RTX 4070, a private desktop and no debug layer. Generation and CPU tests were also running. These are measurements under load, with different scenes. They cannot establish a controlled comparison of render modes. Memory is the sampled peak resident process memory and whole-device used memory, including other programs. The first active log time includes setup and buffered logging and is only an upper bound on time to the first live frame.

| Requested mode | Output | Scene | Intervals | Median ms | p99 ms | Peak ms | Process / device MiB | First live log s |
| --- | --- | --- | ---: | ---: | ---: | ---: | ---: | ---: |
| Native DXR | 3840×1661 | Rain, midnight | 479 | 21.37 | 28.58 | 180.08 | 2085 / 3027 | 51.72 |
| Native DXR | 3840×2160 | Rain, midnight | 899 | 24.57 | 35.85 | 282.45 | 1776 / 3149 | 11.98 |
| Quality with Streamline disabled and forced raster | 1280×800 | Fog, interior | 479 | 8.15 | 31.61 | 35.73 | 1287 / 2558 | 7.09 |
| DLAA | 1920×1080 | Clear, static | 479 | 7.48 | 32.59 | 82.71 | 1865 / 2969 | 11.34 |
| DLSS Quality | 1920×1080 | Rain and fog | 479 | 10.62 | 42.58 | 80.81 | 1906 / 2939 | 11.70 |
| DLSS Balanced | 1680×720 | Dynamic, orbit | 479 | 8.60 | 40.48 | 83.47 | 1896 / 2882 | 12.47 |
| DLSS Performance | 1920×1080 | Overcast, interior | 479 | 8.59 | 11.76 | 89.81 | 1860 / 2973 | 11.59 |
| DLSS Ultra Performance | 3840×2160 | Cloudy, night | 899 | 12.03 | 15.95 | 73.28 | 1531 / 3456 | 11.45 |

Windows initially capped the window height. The 2160-line runs include the resize on the private desktop. The engine reported 3840×2160 output for both, with 3840×2160 native and 1280×720 Ultra Performance render buffers. A separate forced-raster check with no Streamline had a full native buffer and no DXR acceleration builds.

The two native high-resolution runs exceeded 100 ms on interval 3. The fence waits were 174.685 and 277.948 ms. That identifies the wait site, without establishing which GPU work caused it. No other interval exceeded 100 ms in the listed runs. The older mid-race stalls remain unexplained. Keep #57 open. Keep #56 open for agreed budgets, repeated-session resource tracking and more hardware. The separate [fallback report](plans/20261224_192046_raster_fallback.md) covers debug-layer checks.

An additional 4K native run reached 183 ms. Forced raster reached 151.620 ms. Both waited at the fence. A later 1080p run during the build and network checks reproduced the reference trace with four intervals above 100 ms, peaking at 129.977 ms. All four spent only 0.001 ms waiting for the fence. Time was spread over update, recording, submission and events. Keep these observations separate from the high-resolution startup stalls.

The final packaged engine with v105 content matched the same 130-second physics trace byte for byte. Its 7,799 intervals at native 1080p averaged 17.153 ms, with a median of 16.515 ms, p99 of 27.163 ms and a peak of 33.188 ms. This single repeat had no interval above 100 ms. The high-resolution and intermittent stalls still need investigation.

## Reproduction

Use the real release engine and locally verified generated content. Keep each output directory private and separate. The example uses a local checkout, with content paths chosen by the tester.

```powershell
python tools/check_s1_candidate.py --exe build/localrc/bin/tse.exe --content work/content --out work/check-layouts
python tools/check_s1_multiplayer.py --exe build/localrc/bin/tse.exe --track work/content/MAP1.scrm --out work/check-grid
```

Record any failures in the local review before requesting approval to file them externally. No GitHub issue, tag or release was changed during this check.
