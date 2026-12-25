# The Screamer Experience 1.0 release candidate

**Private draft for review.** This document describes the local Windows candidate. Release approval, a tagged build and publication are pending.

See the [current test results and outstanding checks](S1_RELEASE_CHECKS.md) before approving a release.

## Before you play

You need your own supported copy of Screamer (1995), 64-bit Windows 10 or 11 and a DirectX 12 graphics card. The GOG edition is the reference installation. Keep your original files. The engine builds its content on your computer.

Extract the entire Windows ZIP, open `bin/tse.exe` and choose **Install and play**. If prompted, select the folder containing `DATA` and `GFX`. Setup offers CPU textures and optional Real-ESRGAN upscaling. For existing installations, run setup again to generate the latest audio tables, stereo artwork and track metadata. See the [installation guide](INSTALLATION.md) for setup, storage and rollback.

## Changes for players

- Race all six circuits in both directions. Each standard car has automatic and manual variants. Championship progress unlocks the extra car.
- Explore the original race modes, including the championship, time attack and two obstacle challenges. Review your times, kept replays and ghosts.
- Use the mouse alongside the keyboard and controller. Click the initials and letter ring, cycle options and use the visible Back arrows. **Pause/Break** opens shared Settings over a menu or single-player race and returns to the same selection.
- **P** opens the in-race stereo. Use **Pause/Break** to visit Settings and return to the same stereo controls while the race stays paused. Adjust CD audio, sound effects including speech, and FM music independently. The enhanced engine mix is optional. Original CD music requires your own connected disc image. Local FM playback uses your generated files. Settings offers Original and Off. Profiles that previously used a music folder start with music off.
- Win a normal race against rivals on **AFTERBURNER** to unlock the optional **TSE OVERDRIVE** setting. It increases rival pace in normal races. Championship rules are unchanged.
- Select **MULTIPLAYER** for two-player local split screen, a direct network race or an online match through a self-hosted lobby. Use the same build and track on every computer. Each installation needs its own local game content. Network races continue while one player visits Settings.

## Differences and limitations

| Area | What to expect |
|---|---|
| Menus and setup | The game selector, first-run setup, settings overlay, pointer controls and exit to the selector are additions. Use the separate multiplayer entry. The original network item retains its original menu behavior. |
| Graphics and driving | The engine renders in HD with modern lighting, weather, reflections, vegetation, damage and optional upscaling. Wide displays show more of the scene. The HD vehicle models can occupy more of a replay shot. |
| Performance | Without Streamline, the game runs at native resolution without temporal anti-aliasing. Shared-memory GPUs default to raster lighting. The optional `--allow-uma-dxr` switch can be very slow. On shared-memory Low effects, the two highest-ranked headlight groups illuminate the scene. Light from distant cars can be reduced. To restore five groups, use `--look lightCars=5`. Frame rates depend on resolution and GPU. |
| Sound and replays | Some commentary triggers are estimates. Replay timing uses the measured indicator period with an independent clock. Its precise phase can differ. The engine uses its own replay files and explains playback failures in its own wording. |
| Multiplayer | Multiplayer uses arcade driving and awards no championship progress. Split screen runs two renderer instances. Up to seven players can share a network race. The lobby is self-hosted and its script is in the source checkout. Direct LAN hosting listens on all IPv4 interfaces. Neither LAN nor the relay provides authentication or encryption. Use a trusted private network or VPN. A client can continue offline with AI if the host leaves. |
| Other games | Screamer 2, Screamer Rally and Screamer World remain unavailable. |

The maintainer accepted three [replay differences](https://github.com/danmigdev/the-screamer-experience/issues/58) for 1.0. They cover HD framing, the independent blink phase and the wording for unusable replays. Other differences remain subject to review. See the [flow inventory](S1_ORIGINAL_FLOW_INVENTORY.md) and [candidate review](plans/20261224_191833_candidate_review.md).

## Credits and distribution

The Screamer Experience is an unofficial fan project. It has no affiliation with or endorsement from the rights holders of Screamer, Milestone or Virgin Interactive. Screamer and its original logos belong to their respective owners. NVIDIA, RTX and DLSS are trademarks of NVIDIA Corporation.

The project code uses the [PolyForm Noncommercial License 1.0.0](../LICENSE). Components retain their [third-party notices](../THIRD_PARTY_NOTICES.md). Keep your game files, generated content and recordings local. No soundtrack is offered with this candidate.

## Maintainer checklist

- [ ] Complete the [acceptance matrix](https://github.com/danmigdev/the-screamer-experience/issues/54) against the exact release build and content. Resolve or explicitly accept remaining differences, including performance findings.
- [ ] Agree on [performance budgets](https://github.com/danmigdev/the-screamer-experience/issues/56) and assess [frame stalls](https://github.com/danmigdev/the-screamer-experience/issues/57).
- [x] Record the three accepted replay differences for 1.0.
- [ ] Complete the [distribution review](https://github.com/danmigdev/the-screamer-experience/issues/55) for the actual release artifacts and optional integrations. Record the required rights and legal reviews under the [distribution policy](DISTRIBUTION_POLICY.md).
- [ ] Review the 15-second release video and clear its imagery and sound separately before publication.
- [ ] After approval, create the `v1.0.0` tag and verify the [release workflow](../.github/workflows/release.yml), tests, ZIP and checksum. Recheck the tagged binaries. Replace the short placeholder in the private GitHub draft with the reviewed player notes and any final known differences. Publication is a maintainer action.
