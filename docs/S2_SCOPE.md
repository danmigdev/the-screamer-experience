# Screamer 2 scope and evidence

[Phase 3 tracker](https://github.com/danmigdev/the-screamer-experience/issues/60) · [Activation decision](https://github.com/danmigdev/the-screamer-experience/issues/344)

## Decision on 26 December 2026

Proceed with milestone 3.01 and independent preparation of later Screamer 2 milestones in parallel. The maintainer requested this after the [Screamer 1 release](https://github.com/danmigdev/the-screamer-experience/releases/tag/v1.0.0). The first target is the **English DOS installation** present in the owner's local copy. Its matching mixed-mode disc and installed directory are two forms of the same evidence. The ZIP is a container. Other languages, standalone editions and hardware-specific builds still need their own evidence. The supported installation matrix remains subject to end-to-end testing in 3.02.

The game selector stays disabled. Exposing play requires working installation, reviewed behaviour and the applicable acceptance tests. This decision covers neither the other game projects nor public distribution of a new release. Preserve the existing standalone multiplayer path and Screamer 1 profiles, progression and command-line behaviour.

## Local evidence

The [earlier investigation](plans/20261129_110954_screamer2.md) describes the candidate layout. A fresh, read-only inspection of the supplied installed files gave the following results.

| Question | Observed | Remaining evidence and owner |
| --- | --- | --- |
| Which edition? | English menus in the running DOS edition. One installation and a companion disc index. | #347 checks alternate packaging and missing media. #345 tracks other startup paths and screen coverage. |
| Are the containers usable? | The bounded directory reader accepted 142 archives with 1,904 entries. The replay placeholder is outside the resource set. | #348 verifies payload decoding and incomplete inputs. #349 owns reproducible generation. |
| How many layouts? | Seven distinct circuit IDs and twelve lighting combinations. The high and low resolution pairs at both colour depths account for 48 graphics archives. | #352 verifies generated geometry. #353 through #359 own on-track checks. File presence cannot establish playability or availability in each mode. |
| How many cars? | Four team groups with five model slots each. The 20 identities have matching model, material and palette entries in each of four lighting and colour combinations. | #379 owns variant identity. #380 through #387 own model review and #388 owns cockpit and mirror acceptance. |
| Which audio sources? | One local effects bank and one indexed mixed-mode image with one data track and eight audio entries. | #394 checks playable boundaries and cues. A cue sheet alone cannot establish the audible mix. |

### How to repeat the counts

1. Open a user-selected copy read-only. Work from the installed resource directories. Validate DAT directories with the bounded reader in `tools/safe_scrdat.py`. Count archives and directory members separately. Do not treat replay saves or placeholder files as resource archives.
2. Use the archive naming conventions in `tools/s2/s2dat.py`. Group graphics entries by circuit and lighting. Cross-check both resolution and colour axes, the corresponding data archive, road geometry, material table and palette. Do not multiply the layout count by presentation variants.
3. Group vehicle files by team and model slot. Require the matching model, material table and colour-specific palette in every available combination. Keep bonus identities independent. Count the disc index separately and verify language on screen using a fresh profile.
4. Report missing categories, unexpected duplication and observed counts. Keep all source files, generated data, captures, original text and private paths outside the contribution.

## Mode decision on 27 December 2026

The owner approved the [Phase 3 mode table](S2_MULTIPLAYER_SCOPE.md).
Original local play stays under review. Original network and serial
links are deferred. S2 is excluded from standalone split screen,
direct host and join, automatic matchmaking, named rooms and Destruction.
Preserve the existing S1 entries, settings and progression.

## Delivery boundaries

| Area | Required before acceptance | Optional or excluded |
| --- | --- | --- |
| Original flow and driving | Measure startup, menus, rules, timing, controls, unlocks, driving, opponents, cameras and sound using owned copies. Resolve or explicitly disposition each gap. | Generated racing lines and legacy World scripts are insufficient evidence. No translated original code or embedded data. |
| Presentation and extra modes | Preserve original choices and make hardware fallback, readability and responsiveness testable. | HD additions and higher tiers require separate decisions. The mode table records standalone exclusions and outstanding original observations. |
| Installation and release | Launch through `tse.exe`, generate locally, preserve existing content and profiles, support repair and rollback. Verify release builds, full runs, replay, physical input and independent human review. | No original or derived game content in source or public artifacts. No inherited distribution clearance, target date or version. |

The shipped reference is commit `c8bc9ae9dfd843c6bd40c7dc1217a3fec9a0ebab`. Use the [Screamer 1 checks](S1_RELEASE_CHECKS.md) for historical methodology and the public release for artifact identity. #346 owns regression tests. #399 through #405 own the installed matrix, latency, frame pacing, endurance, upgrades, package review and release verification. Close Phase 3 only after reconciling all ten milestones, including recorded deferrals and the [distribution review](DISTRIBUTION_POLICY.md) for the actual package.
